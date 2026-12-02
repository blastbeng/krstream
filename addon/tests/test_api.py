from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.api import ApiError, Client, normalize_base_url  # noqa: E402, I001
from krstream.transport import TransportError  # noqa: E402


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        outcome = self.responses.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def client_with(responses, **kwargs):
    session = FakeSession(responses)
    kwargs.setdefault("cache_ttl", 120)
    return Client("http://backend.invalid:8080", "secret-token", session=session, **kwargs), session


def test_normalize_base_url_adds_scheme_and_strips_slash():
    assert normalize_base_url(" http://box:8080/ ") == "http://box:8080"
    assert normalize_base_url("box:8080") == "http://box:8080"
    with pytest.raises(ApiError) as error:
        normalize_base_url("")
    assert error.value.kind == "not-configured"


def test_get_sends_the_api_key_and_uses_the_cache():
    clock = iter([100.0, 110.0, 400.0, 401.0])
    client, session = client_with(
        [FakeResponse(200, {"ok": 1}), FakeResponse(200, {"ok": 2})],
        clock=lambda: next(clock),
    )
    first = client.get("/v1/categories")
    second = client.get("/v1/categories")
    assert first == second == {"ok": 1}
    assert len(session.calls) == 1
    assert session.calls[0][2]["headers"]["X-Api-Key"] == "secret-token"
    third = client.get("/v1/categories")
    assert third == {"ok": 2}
    assert len(session.calls) == 2


def test_no_credential_means_no_authorization_header():
    client, session = client_with([FakeResponse(200, {})])
    client.api_key = ""
    client.get("/v1/health")
    assert "Authorization" not in session.calls[0][2]["headers"]
    assert "X-Api-Key" not in session.calls[0][2]["headers"]


def test_username_and_password_are_sent_as_http_basic():
    import base64

    session = FakeSession([FakeResponse(200, {})])
    client = Client(
        "http://backend.invalid:8080",
        "",
        username="maria",
        password="a-long-password",
        auth_method="password",
        session=session,
    )
    client.get("/v1/health")
    expected = "Basic " + base64.b64encode(b"maria:a-long-password").decode("ascii")
    assert session.calls[0][2]["headers"]["Authorization"] == expected
    assert "X-Api-Key" not in session.calls[0][2]["headers"]


def test_the_api_key_wins_when_both_are_configured():
    session = FakeSession([FakeResponse(200, {})])
    client = Client(
        "http://backend.invalid:8080",
        "krs_key",
        username="maria",
        password="a-long-password",
        session=session,
    )
    client.get("/v1/health")
    assert session.calls[0][2]["headers"]["X-Api-Key"] == "krs_key"


def test_status_codes_map_to_kinds():
    client, _ = client_with(
        [
            FakeResponse(401),
            FakeResponse(503),
            FakeResponse(500, text="boom"),
            FakeResponse(200, ValueError("not json")),
        ]
    )
    with pytest.raises(ApiError) as unauthorized:
        client.get("/v1/categories")
    assert unauthorized.value.kind == "unauthorized"
    with pytest.raises(ApiError) as busy:
        client.get("/v1/categories")
    assert busy.value.kind == "busy"
    with pytest.raises(ApiError) as http:
        client.get("/v1/categories")
    assert http.value.kind == "http" and http.value.status == 500
    with pytest.raises(ApiError) as bad:
        client.get("/v1/categories")
    assert bad.value.kind == "bad-response"


def test_transport_errors_are_unreachable():
    client, session = client_with([TransportError("no route")])
    client.retries = 0  # the retry itself is covered below
    with pytest.raises(ApiError) as error:
        client.get("/v1/health")
    assert error.value.kind == "unreachable"
    assert len(session.calls) == 1


def test_resolve_posts_and_is_never_cached():
    client, session = client_with(
        [
            FakeResponse(200, {"url": "http://media.invalid/a.m3u8", "is_direct": True}),
            FakeResponse(200, {"url": "http://media.invalid/b.m3u8", "is_direct": True}),
        ]
    )
    first = client.resolve("dotoritv", "item-1")
    second = client.resolve("dotoritv", "item-1")
    assert first["url"].endswith("a.m3u8")
    assert second["url"].endswith("b.m3u8")
    assert len(session.calls) == 2
    method, url, kwargs = session.calls[0]
    assert method == "POST" and url.endswith("/v1/resolve")
    assert kwargs["json"] == {"source": "dotoritv", "id": "item-1"}


def test_the_clients_own_transport_ignores_a_borrowed_proxy(monkeypatch) -> None:
    """A stream borrows ``http_proxy`` while it plays; the service must still be reached direct."""
    monkeypatch.setenv("http_proxy", "http://203.0.113.7:8080")
    handlers = []
    build = urllib.request.build_opener

    def spy(*given):
        handlers.extend(given)
        return build(*given)

    monkeypatch.setattr(urllib.request, "build_opener", spy)
    client = Client("http://127.0.0.1:8787")
    session = client.session  # the client's own transport, built on first use
    assert session is not None

    # an empty ProxyHandler is what keeps the environment's proxy out of the add-on's own calls
    assert any(
        isinstance(handler, urllib.request.ProxyHandler) and handler.proxies == {}
        for handler in handlers
    )


def test_a_catalogue_read_is_retried_when_no_answer_arrives():
    """A refused catalogue read costs one quiet retry; the user never sees it."""
    client, session = client_with(
        [TransportError("connection refused"), FakeResponse(200, {"ok": 1})]
    )
    assert client.get("/v1/health") == {"ok": 1}
    assert len(session.calls) == 2


def test_a_click_is_not_retried_so_the_next_way_to_play_comes_sooner():
    """The plugin already holds the next method: waiting twice for a dead click only hurts."""
    client, session = client_with([TransportError("timed out")])
    with pytest.raises(ApiError) as error:
        client.resolve("dotoritv", "abc")
    assert error.value.kind == "unreachable"
    assert len(session.calls) == 1


def test_the_click_waits_long_enough_for_a_route_to_be_proven():
    """The backend probes direct then sweeps the pool; the client must outwait that, not cut it."""
    client, session = client_with([FakeResponse(200, {"methods": []})])
    client.resolve("dotoritv", "abc")
    assert session.calls[0][2]["timeout"] >= 45
    assert session.calls[0][2]["timeout"] == client.timeout
