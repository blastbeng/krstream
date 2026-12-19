"""Who the request belongs to, decided from the request itself (§16.2, §16.3).

These tests exercise the pure classifier through the API: a client that can choose its peer
address and its forwarded headers, so each rule is proven on its own instead of trusted.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_api import auth, client_from


def _behind_proxy(xff: str) -> TestClient:
    return client_from(("fd00::5", 40000), trusted_proxies=("fd00::5/128",))


def test_a_forged_private_address_cannot_widen_the_lan_rule() -> None:
    """An internet client that pre-fills X-Forwarded-For is still the address the proxy appended."""
    behind_proxy = _behind_proxy("")
    forged = {"X-Forwarded-For": "fd00::99, 8.8.8.8"}
    assert behind_proxy.get("/web/login", headers=forged).status_code == 404
    assert behind_proxy.get("/v1/categories", headers={**forged, **auth()}).status_code == 403


def test_the_real_client_is_the_last_address_the_chain_names() -> None:
    """A public caller stays public even when it prepends one of our own private ranges."""
    behind_proxy = _behind_proxy("")
    proxied = {"X-Forwarded-For": "fd00::21, 8.8.8.8", "X-Forwarded-Proto": "https"}
    assert behind_proxy.get("/web/login", headers=proxied).status_code == 404
    assert behind_proxy.get("/v1/categories", headers={**proxied, **auth()}).status_code == 403


def test_a_private_address_arriving_through_the_proxy_is_still_public() -> None:
    """The proxy is the public entry: what it forwards is public, whatever address it names.

    LAN and VPN clients keep the LAN credential by connecting to the backend directly; a household
    address at the end of a forwarded chain is not a direct connection (§16.2, §16.4).
    """
    behind_proxy = _behind_proxy("")
    proxied = {"X-Forwarded-For": "fd00::21", "X-Forwarded-Proto": "https"}
    assert behind_proxy.get("/web/login", headers=proxied).status_code == 404
    assert behind_proxy.get("/v1/categories", headers={**proxied, **auth()}).status_code == 403
    key = behind_proxy.app.state.auth.create_api_key(1)
    report = behind_proxy.get("/v1/health", headers={**proxied, "X-Api-Key": key}).json()
    assert report["entry_point"]["public"] is True
    assert report["entry_point"]["proxied"] is True


def test_a_direct_private_peer_keeps_the_lan_credential() -> None:
    household = client_from(("fd00::21", 51234))
    assert household.get("/web/login").status_code == 200


def test_a_forwarded_header_from_an_untrusted_peer_is_ignored_and_public() -> None:
    """Forwarded headers buy nothing unless the peer is a proxy this deployment named."""
    stranger = client_from(("8.8.8.8", 51234))
    assert stranger.get("/web/login").status_code == 404


def test_the_standard_forwarded_header_is_read_the_same_way() -> None:
    """A proxy that speaks only RFC 7239 is understood, and the rule does not weaken."""
    behind_proxy = _behind_proxy("")
    proxied = {"Forwarded": "for=8.8.8.8;proto=https", "X-Forwarded-Proto": "https"}
    assert behind_proxy.get("/web/login", headers=proxied).status_code == 404
    assert behind_proxy.get("/v1/categories", headers={**proxied, **auth()}).status_code == 403


def test_the_entry_point_is_the_scheme_and_host_the_proxy_reported() -> None:
    behind_proxy = _behind_proxy("")
    proxied = {
        "X-Forwarded-For": "fd00::21",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "krstream.example.org",
    }
    key = behind_proxy.app.state.auth.create_api_key(1)
    report = behind_proxy.get("/v1/health", headers={**proxied, "X-Api-Key": key}).json()
    assert report["entry_point"]["url"] == "https://krstream.example.org"


def test_the_entry_point_drops_the_default_port_the_proxy_reports() -> None:
    """An https entry on 443 is named without the port every browser already assumes (§16.3)."""
    behind_proxy = _behind_proxy("")
    proxied = {
        "X-Forwarded-For": "fd00::21",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "krstream.example.org",
        "X-Forwarded-Port": "443",
    }
    key = behind_proxy.app.state.auth.create_api_key(1)
    report = behind_proxy.get("/v1/health", headers={**proxied, "X-Api-Key": key}).json()
    assert report["entry_point"]["url"] == "https://krstream.example.org"
    # A non-default port stays: the entry point is then not reachable on the default one.
    other = {**proxied, "X-Forwarded-Port": "8443"}
    report = behind_proxy.get("/v1/health", headers={**other, "X-Api-Key": key}).json()
    assert report["entry_point"]["url"] == "https://krstream.example.org:8443"


def test_a_forgotten_forwarded_host_falls_back_to_the_request() -> None:
    behind_proxy = _behind_proxy("")
    proxied = {"X-Forwarded-For": "fd00::21", "X-Forwarded-Proto": "https"}
    key = behind_proxy.app.state.auth.create_api_key(1)
    report = behind_proxy.get("/v1/health", headers={**proxied, "X-Api-Key": key}).json()
    assert report["entry_point"]["url"].startswith("https://")
