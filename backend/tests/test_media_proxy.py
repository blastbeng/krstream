"""The media lane's probe transport: a small fetch that proves a route, and the types it answers with.

This service never carries media to a player, so there is no address to mint, no playlist to rewrite
and no passthrough to serve. What remains here is the probe fetch the router walks (a range request
on a manifest, the first bytes of a segment), the failure vocabulary it reports in, and the settings
that pick the operator's proxy. Every test is offline: the opener is a stub.
"""

from __future__ import annotations

import io
import ssl
from urllib.error import HTTPError

import pytest

from krstream.config import ConfigError, Settings
from krstream.mediaproxy import (
    MediaProxyError,
    MediaResponse,
    _default_transport,
    is_tls_verification_error,
)

TOKEN = "x" * 24
MEDIA_URL = "https://e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/playlist.m3u8"
PROXY = "http://proxy.invalid:3128"
BASE_SETTINGS = {
    "KRSTREAM_API_TOKEN": TOKEN,
    "KRSTREAM_ADAPTERS": "dotoritv",
}


# -- a probe's answer --------------------------------------------------------


def test_a_probe_reads_no_more_than_the_limit_it_is_given() -> None:
    response = MediaResponse(200, {}, io.BytesIO(b"0123456789"))
    assert response.read(4) == b"0123"
    assert response.read() == b"456789"
    response.close()
    assert response.body is not None and response.body.closed


def test_a_probe_without_a_body_reads_nothing_and_closes_quietly() -> None:
    response = MediaResponse(206, {"content-range": "bytes 0-3/9"})
    assert response.read() == b""
    response.close()


def test_the_headers_the_route_answered_with_are_kept_as_they_came() -> None:
    response = MediaResponse(206, {"Content-Range": "bytes 0-3/9"})
    assert response.status == 206
    assert response.headers["Content-Range"] == "bytes 0-3/9"


# -- one failure that is not about the route --------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "media fetch failed: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
        "certificate has expired (_ssl.c:1011)",
        "media fetch failed: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
        "self-signed certificate (_ssl.c:1011)",
        "media fetch failed: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
        "unable to get local issuer certificate (_ssl.c:1011)",
        "media fetch failed: hostname mismatch",
    ],
)
def test_a_certificate_that_cannot_be_verified_is_told_apart(message: str) -> None:
    assert is_tls_verification_error(message)


@pytest.mark.parametrize(
    "message",
    ["media fetch failed: connection refused", "HTTP 403", "media fetch failed: timed out"],
)
def test_a_route_that_failed_is_not_a_certificate(message: str) -> None:
    assert not is_tls_verification_error(message)


# -- the transport production uses ------------------------------------------


class FakeAnswer:
    """What an opener hands back: a status, headers, and a readable body."""

    status = 200
    headers = {"Content-Type": "application/vnd.apple.mpegurl"}

    def __init__(self, body: bytes = b"#EXTM3U\n") -> None:
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body

    def close(self) -> None:
        return None


class FakeOpener:
    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.requests: list[tuple[str, dict, int]] = []

    def open(self, request, timeout):
        self.requests.append((request.full_url, dict(request.headers), timeout))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def install(monkeypatch, answer: object) -> tuple[list[object], FakeOpener]:
    """Replace the opener builder, keeping the handlers it was given and the requests made."""
    opener = FakeOpener(answer)
    handlers: list[object] = []

    def build(*built_handlers):
        handlers.extend(built_handlers)
        return opener

    monkeypatch.setattr("krstream.mediaproxy.build_opener", build)
    return handlers, opener


def test_a_probe_without_a_proxy_does_not_borrow_the_environment_proxy(monkeypatch) -> None:
    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(None)
    assert len(handlers) == 1
    assert handlers[0].proxies == {}


def test_a_probe_goes_through_the_proxy_it_is_given(monkeypatch) -> None:
    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(PROXY)
    assert handlers[0].proxies == {"http": PROXY, "https": PROXY}


def test_a_probe_of_an_unverifiable_certificate_can_skip_verification(monkeypatch) -> None:
    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(None, verify_tls=False)
    # the proxy handler, plus a context that accepts the certificate the box cannot validate
    assert len(handlers) == 2
    assert handlers[1]._context.verify_mode == ssl.CERT_NONE
    assert handlers[1]._context.check_hostname is False

    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(None)
    assert len(handlers) == 1  # verified by default: the opener's own context is enough


def test_the_answer_a_route_gave_is_what_the_probe_returns(monkeypatch) -> None:
    handlers, opener = install(monkeypatch, FakeAnswer(b"#EXTM3U\n"))
    response = _default_transport(None)(MEDIA_URL, {"Referer": "https://source.invalid/"}, 5)
    assert response.status == 200
    assert response.headers["Content-Type"] == "application/vnd.apple.mpegurl"
    assert response.read() == b"#EXTM3U\n"
    url, headers, timeout = opener.requests[0]
    assert url == MEDIA_URL
    assert headers["Referer"] == "https://source.invalid/"
    assert timeout == 5


def test_a_route_that_does_not_answer_is_a_media_error(monkeypatch) -> None:
    install(monkeypatch, OSError("connection refused"))
    with pytest.raises(MediaProxyError, match="connection refused"):
        _default_transport(None)(MEDIA_URL, {}, 5)


def test_a_refusal_arrives_as_an_answer_so_the_ladder_can_learn_from_it(monkeypatch) -> None:
    # urllib raises on 4xx, and the router only recognises a refusal (403/451) if it sees the
    # status: on the box this is exactly how the media edge answers this network directly.
    refusal = HTTPError(
        MEDIA_URL, 403, "Forbidden", {"Content-Type": "text/plain"}, io.BytesIO(b"no")
    )
    install(monkeypatch, refusal)
    response = _default_transport(None)(MEDIA_URL, {}, 5)
    assert response.status == 403
    assert response.read() == b"no"
    response.close()


# -- the settings that pick the operator's proxy ----------------------------


def test_no_proxy_means_the_probe_goes_straight_out() -> None:
    assert Settings.from_env(dict(BASE_SETTINGS)).media_proxy_url is None


def test_a_proxy_is_accepted_and_normalised() -> None:
    settings = Settings.from_env(dict(BASE_SETTINGS, KRSTREAM_MEDIA_PROXY_URL=f"{PROXY}/"))
    assert settings.media_proxy_url == PROXY


def test_a_proxy_left_as_a_placeholder_is_refused() -> None:
    with pytest.raises(ConfigError, match="placeholder"):
        Settings.from_env(dict(BASE_SETTINGS, KRSTREAM_MEDIA_PROXY_URL="replace-with-a-proxy"))


@pytest.mark.parametrize("url", ["socks5://proxy.invalid:1080", "proxy.invalid:3128", "ftp://x"])
def test_a_media_proxy_must_be_a_plain_http_proxy(url: str) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env(dict(BASE_SETTINGS, KRSTREAM_MEDIA_PROXY_URL=url))


def test_there_is_no_per_source_routing_knob_left() -> None:
    settings = Settings.from_env(dict(BASE_SETTINGS, KRSTREAM_MEDIA_PROXY_SOURCES="dotoritv"))
    assert not hasattr(settings, "media_proxy_sources")
    assert not hasattr(settings, "media_proxy_mode")
