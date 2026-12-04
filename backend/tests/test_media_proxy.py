"""The media lane's transport: the fetch behind the probe and behind the relay's upstream leg.

The relay itself mints the capability, rewrites playlists and enforces the caps; this module is the
bounded read those callers share (a range request on a manifest, the first bytes of a segment), the
failure vocabulary it reports in, and the settings that pick the operator's proxy. The HTTP tests are
offline (the opener is a stub); the SOCKS one runs a throwaway server on loopback, because that
connector is ours and nothing else exercises it.
"""

from __future__ import annotations

import http.server
import io
import socket
import ssl
import threading
from contextlib import suppress
from urllib.error import HTTPError

import pytest

from krstream.config import ConfigError, Settings
from krstream.mediaproxy import (
    MediaProxyError,
    MediaResponse,
    _default_transport,
    is_tls_verification_error,
    media_fetch,
)

MEDIA_URL = "https://e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/playlist.m3u8"
PROXY = "http://proxy.invalid:3128"
BASE_SETTINGS = {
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


# -- the opener the probe uses ----------------------------------------------


class FakeAnswer:
    def __init__(self, body: bytes = b"", status: int = 200) -> None:
        self.body = body
        self.status = status
        self.headers = {"Content-Type": "application/vnd.apple.mpegurl"}

    def read(self, limit: int = -1) -> bytes:
        return self.body


class FakeOpener:
    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.requests: list[tuple[str, dict, int]] = []

    def open(self, request, timeout=None):  # noqa: ANN001 - the urllib contract
        self.requests.append((request.full_url, dict(request.headers), timeout))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class FakeProxyHandler:
    def __init__(self, proxies: dict[str, str]) -> None:
        self.proxies = proxies


def install(monkeypatch, answer: object):
    handlers: list[object] = []
    opener = FakeOpener(answer)

    def build(*given):
        handlers.extend(given)
        return opener

    def proxy_handler(proxies):
        return FakeProxyHandler(proxies)

    monkeypatch.setattr("krstream.mediaproxy.build_opener", build)
    monkeypatch.setattr("krstream.mediaproxy.ProxyHandler", proxy_handler)
    return handlers, opener


def test_a_probe_without_a_proxy_does_not_borrow_the_environment_proxy(monkeypatch) -> None:
    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(None)(MEDIA_URL, {}, 5)
    assert len(handlers) == 1
    assert handlers[0].proxies == {}


def test_a_probe_goes_through_the_proxy_it_is_given(monkeypatch) -> None:
    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(PROXY)(MEDIA_URL, {}, 5)
    assert handlers[0].proxies == {"http": PROXY, "https": PROXY}


def test_a_probe_of_an_unverifiable_certificate_can_skip_verification(monkeypatch) -> None:
    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(None, verify_tls=False)(MEDIA_URL, {}, 5)
    # the proxy handler, plus a context that accepts the certificate the box cannot validate
    assert len(handlers) == 2
    assert handlers[1]._context.verify_mode == ssl.CERT_NONE
    assert handlers[1]._context.check_hostname is False

    handlers, _ = install(monkeypatch, FakeAnswer())
    _default_transport(None)(MEDIA_URL, {}, 5)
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


# -- a SOCKS exit carries the request ---------------------------------------

SEGMENT = b"segment-bytes-" * 512


class _SegmentHandler(http.server.BaseHTTPRequestHandler):
    """A tiny media origin: one segment, plain HTTP, no logging."""

    def do_GET(self) -> None:  # noqa: N802 - the BaseHTTPRequestHandler contract
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.send_header("Content-Length", str(len(SEGMENT)))
        self.end_headers()
        self.wfile.write(SEGMENT)

    def log_message(self, *args: object) -> None:
        pass


def _read_exactly(sock: socket.socket, count: int) -> bytes:
    buffer = b""
    while len(buffer) < count:
        chunk = sock.recv(count - len(buffer))
        if not chunk:
            raise AssertionError("the client closed during the SOCKS handshake")
        buffer += chunk
    return buffer


def _pump(left: socket.socket, right: socket.socket) -> None:
    """Copy both directions until both ends are done, so the tunnel behaves like a wire."""

    def copy(source: socket.socket, destination: socket.socket) -> None:
        with suppress(OSError):
            while chunk := source.recv(65536):
                destination.sendall(chunk)
        with suppress(OSError):
            destination.shutdown(socket.SHUT_WR)

    worker = threading.Thread(target=copy, args=(left, right), daemon=True)
    worker.start()
    copy(right, left)
    worker.join(timeout=5)


class Socks5Exit:
    """A one-connection SOCKS5 server, no authentication, dialling what the client asked for."""

    def __init__(self) -> None:
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(1)
        self.port = self._listener.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        try:
            client, _ = self._listener.accept()
        except OSError:
            return
        with client:
            _, offered = _read_exactly(client, 2)
            _read_exactly(client, offered)  # the methods the client offers: no-auth is chosen
            client.sendall(b"\x05\x00")
            head = _read_exactly(client, 4)
            if head[3] == 1:
                host = socket.inet_ntoa(_read_exactly(client, 4))
            elif head[3] == 3:
                host = _read_exactly(client, _read_exactly(client, 1)[0]).decode("idna")
            else:
                host = socket.inet_ntop(socket.AF_INET6, _read_exactly(client, 16))
            port = int.from_bytes(_read_exactly(client, 2), "big")
            with socket.create_connection((host, port), timeout=5) as upstream:
                client.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
                _pump(client, upstream)

    def close(self) -> None:
        self.thread.join(timeout=5)
        self._listener.close()


def test_a_media_fetch_through_a_socks5_exit_returns_the_segment() -> None:
    """The free pool mostly speaks SOCKS; until now only a CONNECT proxy could carry a byte."""
    origin = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _SegmentHandler)
    threading.Thread(target=origin.serve_forever, daemon=True).start()
    exit_ = Socks5Exit()
    try:
        url = f"http://127.0.0.1:{origin.server_address[1]}/segment.ts"
        response = media_fetch(
            f"socks5://127.0.0.1:{exit_.port}", True, url, {"Referer": "x"}, 5
        )
        assert response.status == 200
        assert response.read() == SEGMENT
        response.close()
    finally:
        exit_.close()
        origin.shutdown()
        origin.server_close()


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
