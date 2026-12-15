"""The small web interface: registration, approval, API keys and the configuration a box copies."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from krstream.api import create_app
from krstream.config import Settings
from krstream.httpclient import HttpClient
from krstream.poller import Poller
from krstream.storage import Storage

KEY = re.compile(r"krs_[A-Za-z0-9_-]+")


def make_client(**overrides) -> TestClient:
    storage = Storage(":memory:")
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {}, http)
    settings = Settings(adapters=(), **overrides)
    return TestClient(create_app(settings, storage, {}, http, poller))


def csrf(client: TestClient) -> str:
    return client.cookies.get("krstream_csrf", "")


def post(client: TestClient, path: str, data: dict | None = None):
    payload = dict(data or {})
    payload["csrf"] = csrf(client)
    return client.post(path, data=payload, follow_redirects=False)


def sign_in(client: TestClient, username: str = "admin", password: str = "admin"):
    client.get("/web/login")
    return post(client, "/web/login", {"username": username, "password": password})


def test_the_login_page_is_reachable_without_an_account() -> None:
    client = make_client()
    page = client.get("/web/login")
    assert page.status_code == 200
    assert "Sign in" in page.text
    assert csrf(client)


def test_the_form_token_matches_the_cookie_a_browser_would_submit() -> None:
    client = make_client()
    page = client.get("/web/login")
    match = re.search(r'name="csrf" value="([^"]+)"', page.text)
    assert match is not None
    assert match.group(1) == csrf(client)
    signed = client.post(
        "/web/login",
        data={"username": "admin", "password": "admin", "csrf": match.group(1)},
        follow_redirects=False,
    )
    assert signed.status_code == 303


def test_a_form_without_the_csrf_token_is_refused() -> None:
    client = make_client()
    client.get("/web/login")
    response = client.post(
        "/web/login", data={"username": "admin", "password": "admin"}, follow_redirects=False
    )
    assert response.status_code == 400


def test_the_dashboard_needs_a_session() -> None:
    client = make_client()
    response = client.get("/web/dashboard", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/web/login"


def test_registration_approval_and_the_two_ways_to_authenticate() -> None:
    app_client = make_client()
    user = TestClient(app_client.app)

    # The administrator is the bootstrap account.
    admin_page = sign_in(app_client)
    assert admin_page.status_code == 303

    user.get("/web/register")
    registered = post(
        user,
        "/web/register",
        {
            "username": "Maria",
            "password": "a-long-password",
            "password2": "a-long-password",
            "wants_api_key": "1",
        },
    )
    assert registered.status_code == 303

    waiting = sign_in(user, "maria", "a-long-password")
    assert waiting.status_code == 403
    assert "waiting for an administrator" in waiting.text

    accounts = app_client.app.state.auth.list_users()
    maria = next(row for row in accounts if row["username"] == "Maria")
    assert maria["approved"] == 0

    app_client.get("/web/admin/users")
    approved = post(app_client, f"/web/admin/users/{maria['id']}/approve")
    assert approved.status_code == 303

    signed = sign_in(user, "maria", "a-long-password")
    assert signed.status_code == 303

    dashboard = user.get("/web/dashboard")
    assert dashboard.status_code == 200
    assert "Maria" in dashboard.text
    assert "http://testserver" in dashboard.text

    created = post(user, "/web/account/api-key")
    assert created.status_code == 200
    shown = KEY.search(created.text)
    assert shown is not None

    # The key is a second proof for the API, independent of the browser session.
    api = TestClient(app_client.app)
    assert api.get("/v1/stats").status_code == 401
    assert api.get("/v1/stats", headers={"X-Api-Key": shown.group(0)}).status_code == 200
    assert api.get("/v1/stats", headers={"X-Api-Key": "krs_not-a-real-key"}).status_code == 401

    # And the password works as HTTP Basic, which is what a Kodi box sends.
    import base64

    basic = base64.b64encode(b"maria:a-long-password").decode("ascii")
    assert api.get("/v1/stats", headers={"Authorization": "Basic " + basic}).status_code == 200
    wrong = base64.b64encode(b"maria:wrong").decode("ascii")
    assert api.get("/v1/stats", headers={"Authorization": "Basic " + wrong}).status_code == 401

    # Revoking it closes that door without touching the password.
    user.get("/web/dashboard")
    revoked = post(user, "/web/account/api-key/revoke")
    assert revoked.status_code == 303
    assert api.get("/v1/stats", headers={"X-Api-Key": shown.group(0)}).status_code == 401
    assert api.get("/v1/stats", headers={"Authorization": "Basic " + basic}).status_code == 200


def test_the_address_a_box_copies_follows_the_name_the_user_opened() -> None:
    """The name the user opened is the name the operator page prints for a box to copy."""
    home = make_client()

    for origin in (
        "http://192.0.2.10:8787",
        "http://198.51.100.7:8787",
        "http://krstream.example.org",
    ):
        client = TestClient(home.app, base_url=origin)
        assert sign_in(client).status_code == 303
        page = client.get("/web/dashboard")
        assert page.status_code == 200
        assert origin in page.text


def test_forwarded_values_are_read_only_from_the_named_proxy_and_never_open_the_web_ui() -> None:
    """The proxy is the public entry: its values describe the address, not LAN rights (§16.3, §16.4).

    What the proxy reports is used for the address the backend prints, and for nothing else — a
    household address at the end of the chain does not turn a proxied call into a direct one.
    """
    proxy = ("fd00::5", 40000)
    home = make_client(public_url=None, trusted_proxies=("fd00::5/128",))
    behind = TestClient(home.app, client=proxy)
    forwarded = {
        "X-Forwarded-For": "fd00::21",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "krstream.example.org",
    }
    assert behind.get("/web/login", headers=forwarded).status_code == 404
    assert sign_in(TestClient(home.app, client=proxy, headers=forwarded)).status_code == 404

    key = home.app.state.auth.create_api_key(1)
    report = behind.get("/v1/health", headers={**forwarded, "X-Api-Key": key}).json()
    assert report["entry_point"]["url"] == "https://krstream.example.org"
    assert report["entry_point"]["proxied"] is True
    assert report["entry_point"]["public"] is True

    standard = {
        "Forwarded": "for=fd00::21;proto=https;host=krstream.example.org",
        "X-Api-Key": key,
    }
    report = behind.get("/v1/health", headers=standard).json()
    assert report["entry_point"]["url"] == "https://krstream.example.org"

    # The operator page is still reached, unchanged, on a direct household connection.
    direct = TestClient(home.app, client=("fd00::21", 40000))
    assert sign_in(direct).status_code == 303
    page = direct.get("/web/dashboard")
    assert page.status_code == 200
    assert "Sign in" not in page.text


def test_forwarded_headers_from_an_unnamed_peer_buy_nothing() -> None:
    """A forged X-Forwarded-For can never widen the LAN rule, and an untrusted forward is public."""
    home = make_client(public_url=None)
    client = TestClient(home.app, client=("203.0.113.9", 40000))
    forged = client.get(
        "/web/login",
        headers={"X-Forwarded-For": "fd00::99", "X-Forwarded-Host": "krstream.example.org"},
    )
    assert forged.status_code == 404
    assert "Sign in" not in forged.text


def test_a_pinned_public_url_wins_over_per_request_addresses() -> None:
    home = make_client(public_url="https://krstream.example.com")
    client = TestClient(home.app, base_url="http://192.0.2.44:8787")
    assert sign_in(client).status_code == 303

    page = client.get("/web/dashboard")
    assert page.status_code == 200
    assert "https://krstream.example.com" in page.text
    assert "192.0.2.44" not in page.text


def test_the_login_page_names_the_address_it_was_reached_on() -> None:
    client = make_client()
    page = client.get("/web/login", headers={"Host": "198.51.100.7:8787"})
    assert page.status_code == 200
    assert "http://198.51.100.7:8787" in page.text


def test_only_an_admin_sees_the_approval_page() -> None:
    admin = make_client()
    sign_in(admin)
    member = TestClient(admin.app)
    member.get("/web/register")
    post(
        member,
        "/web/register",
        {"username": "maria", "password": "a-long-password", "password2": "a-long-password"},
    )
    account = next(row for row in admin.app.state.auth.list_users() if row["username"] == "maria")
    admin.get("/web/admin/users")
    post(admin, f"/web/admin/users/{account['id']}/approve")
    sign_in(member, "maria", "a-long-password")

    assert member.get("/web/admin/users").status_code == 403


def test_a_disabled_account_is_refused_even_with_a_valid_password() -> None:
    admin = make_client()
    sign_in(admin)
    member = TestClient(admin.app)
    member.get("/web/register")
    post(
        member,
        "/web/register",
        {"username": "maria", "password": "a-long-password", "password2": "a-long-password"},
    )
    account = next(row for row in admin.app.state.auth.list_users() if row["username"] == "maria")
    admin.get("/web/admin/users")
    post(admin, f"/web/admin/users/{account['id']}/approve")
    assert sign_in(member, "maria", "a-long-password").status_code == 303

    admin.get("/web/admin/users")
    post(admin, f"/web/admin/users/{account['id']}/disable")

    refused = sign_in(member, "maria", "a-long-password")
    assert refused.status_code == 403
    assert "disabled" in refused.text


def test_registration_can_be_closed() -> None:
    client = make_client(registration_open=False)
    assert client.get("/web/register").status_code == 403
