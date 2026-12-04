"""The media lane's transport, and the vocabulary its failures are reported in.

Two callers share it: the *probe* fetch the route ladder in :mod:`krstream.proxyrouter` performs — a
small, budgeted request that proves a route carries our content — and the relay's upstream fetch in
:mod:`krstream.relay`, which streams the bytes to a client that asked for that method. The transport
only reads; nothing is written to disk, and a body is abandoned when its caller stops reading.

This module is not mounted on the API by itself: the relay is the one surface that serves a body,
and it owns the capability token, the manifest rewriting and the caps.
"""

from __future__ import annotations

import http.client
import io
import socket
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

# A probe reads a playlist or the first bytes of a segment; a whole video is never held here.
MAX_BUFFERED_BYTES = 1024 * 1024


class MediaProxyError(RuntimeError):
    """The media fetch failed: no cache, no stored page, no silent fallback."""


@dataclass(frozen=True, slots=True)
class MediaResponse:
    """A probe answer: status, headers and an open, readable body."""

    status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    body: io.BufferedIOBase | None = None

    def read(self, limit: int = MAX_BUFFERED_BYTES) -> bytes:
        if self.body is None:
            return b""
        return self.body.read(limit)

    def close(self) -> None:
        if self.body is not None:
            self.body.close()


# url, headers, timeout -> a media response. Injected in tests; the default talks to the network.
RawTransport = Callable[[str, dict[str, str], int], MediaResponse]


# What the TLS layer says when the certificate, not the route, is the obstacle: expired, self-signed,
# issued for another name, or signed by a chain this box does not trust.
TLS_VERIFICATION_MARKERS = (
    "certificate_verify_failed",
    "certificate verify failed",
    "certificate has expired",
    "self-signed certificate",
    "self signed certificate",
    "hostname mismatch",
    "doesn't match",
    "unable to get local issuer certificate",
    "unable to get issuer certificate",
    "unknown ca",
)


def is_tls_verification_error(message: str) -> bool:
    """Whether a transport failure is the origin's certificate and nothing else.

    Such a failure says nothing about the route: a proxy that carried the request and handed back a
    rejected certificate worked exactly as intended. The router uses this to stop counting a broken
    certificate against a proxy, and to decide whether relaxing verification could help.
    """
    lowered = message.lower()
    return any(marker in lowered for marker in TLS_VERIFICATION_MARKERS)


# -- SOCKS ----------------------------------------------------------------
#
# Most free proxies in the regions a media edge answers for speak SOCKS, not HTTP CONNECT: a pool
# that dialled every address as an HTTP proxy could only ever use the minority that does, which is
# why it kept ranking routes that never carried a byte. The handshake is small enough to speak here,
# in the standard library, rather than adding a dependency to a slim image (§9.2b.3).

_SOCKS_SCHEMES = ("socks5", "socks5h", "socks4", "socks4a")


def _proxy_url_scheme(proxy_url: str) -> str:
    return (urlsplit(proxy_url).scheme or "http").lower()


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    buffer = b""
    while len(buffer) < count:
        chunk = sock.recv(count - len(buffer))
        if not chunk:
            raise MediaProxyError("socks proxy closed the connection")
        buffer += chunk
    return buffer


def _socks5_tunnel(
    sock: socket.socket, host: str, port: int, credentials: tuple[str, str] | None
) -> None:
    methods = b"\x00\x02" if credentials else b"\x00"
    sock.sendall(b"\x05" + bytes([len(methods)]) + methods)
    version, chosen = _recv_exact(sock, 2)
    if version != 5 or chosen == 0xFF:
        raise MediaProxyError("socks5 proxy refused every authentication method")
    if chosen == 2:
        if not credentials:
            raise MediaProxyError("socks5 proxy asked for credentials it was not given")
        user, password = (part.encode("utf-8")[:255] for part in credentials)
        sock.sendall(b"\x01" + bytes([len(user)]) + user + bytes([len(password)]) + password)
        if _recv_exact(sock, 2)[1] != 0:
            raise MediaProxyError("socks5 proxy rejected the credentials")
    elif chosen != 0:
        raise MediaProxyError(f"socks5 proxy chose an unsupported method {chosen}")
    name = host.encode("idna")
    sock.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + port.to_bytes(2, "big"))
    head = _recv_exact(sock, 4)
    if head[0] != 5 or head[1] != 0:
        raise MediaProxyError(f"socks5 proxy refused the target (code {head[1]})")
    if head[3] == 1:
        _recv_exact(sock, 6)
    elif head[3] == 4:
        _recv_exact(sock, 18)
    elif head[3] == 3:
        _recv_exact(sock, _recv_exact(sock, 1)[0] + 2)


def _socks4_tunnel(
    sock: socket.socket, host: str, port: int, *, remote_dns: bool
) -> None:
    try:
        packed = socket.inet_aton(host)
        tail = b""
    except OSError:
        if not remote_dns:
            raise MediaProxyError("socks4 cannot resolve a hostname") from None
        packed = b"\x00\x00\x00\x01"
        tail = host.encode("idna") + b"\x00"
    sock.sendall(b"\x04\x01" + port.to_bytes(2, "big") + packed + b"\x00" + tail)
    answer = _recv_exact(sock, 8)
    if answer[1] != 0x5A:
        raise MediaProxyError(f"socks4 proxy refused the target (code {answer[1]})")


def socks_tunnel(
    proxy_url: str, host: str, port: int, timeout: int | None
) -> socket.socket:
    """A socket already connected to ``host:port`` through the named proxy, in its own scheme."""
    parts = urlsplit(proxy_url)
    credentials = (parts.username, parts.password) if parts.username else None
    sock = socket.create_connection((parts.hostname or "", parts.port or 1080), timeout=timeout)
    try:
        sock.settimeout(timeout)
        scheme = _proxy_url_scheme(proxy_url)
        if scheme in ("socks5", "socks5h"):
            _socks5_tunnel(sock, host, port, credentials)
        else:
            _socks4_tunnel(sock, host, port, remote_dns=scheme == "socks4a")
        return sock
    except BaseException:
        sock.close()
        raise


class _SocksHTTPConnection(http.client.HTTPConnection):
    """An HTTP connection whose socket is a SOCKS tunnel, not a direct dial."""

    def __init__(self, host: str, port: int, *, proxy_url: str, timeout: int) -> None:
        super().__init__(host, port, timeout=timeout)
        self._proxy_url = proxy_url

    def connect(self) -> None:  # noqa: D401 - the parent's contract
        self.sock = socks_tunnel(self._proxy_url, self.host, self.port, self.timeout)


class _SocksHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, *, proxy_url: str, timeout: int) -> None:
        super().__init__(host, port, timeout=timeout)
        self._proxy_url = proxy_url

    def connect(self) -> None:
        sock = socks_tunnel(self._proxy_url, self.host, self.port, self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _socks_fetch(
    proxy_url: str,
    verify_tls: bool,
    url: str,
    headers: Mapping[str, str],
    timeout: int,
    *,
    method: str = "GET",
    body: bytes | None = None,
    follow: int = 5,
) -> MediaResponse:
    """One request through a SOCKS proxy, redirects included, as an ordinary media response."""
    target = url
    for _hop in range(follow + 1):
        parts = urlsplit(target)
        if parts.scheme not in ("http", "https"):
            raise MediaProxyError(f"unsupported scheme {parts.scheme!r}")
        secure = parts.scheme == "https"
        factory = _SocksHTTPSConnection if secure else _SocksHTTPConnection
        connection = factory(
            parts.hostname or "", parts.port or (443 if secure else 80),
            proxy_url=proxy_url, timeout=timeout,
        )
        if secure and not verify_tls:
            connection._context = ssl.create_default_context()
            connection._context.check_hostname = False
            connection._context.verify_mode = ssl.CERT_NONE
        path = parts.path or "/"
        if parts.query:
            path = f"{path}?{parts.query}"
        try:
            connection.request(method, path, body=body, headers=dict(headers))
            response = connection.getresponse()
        except OSError as error:
            connection.close()
            raise MediaProxyError(f"media fetch failed: {error}") from error
        location = response.getheader("location")
        if response.status in (301, 302, 303, 307, 308) and location:
            response.close()
            connection.close()
            target = urljoin(target, location)
            continue
        # The response owns the connection: closing it closes the tunnel.
        return MediaResponse(response.status, dict(response.getheaders()), response)
    raise MediaProxyError("too many redirects through the proxy")


def media_fetch(
    proxy_url: str | None,
    verify_tls: bool,
    url: str,
    headers: Mapping[str, str],
    timeout: int,
    *,
    method: str = "GET",
    body: bytes | None = None,
) -> MediaResponse:
    """Fetch ``url`` straight out or through any proxy this service understands (§9.2b.3)."""
    if proxy_url and _proxy_url_scheme(proxy_url) in _SOCKS_SCHEMES:
        return _socks_fetch(
            proxy_url, verify_tls, url, headers, timeout, method=method, body=body
        )
    opener = _opener(proxy_url, verify_tls)
    request = Request(url, data=body, headers=dict(headers), method=method)
    try:
        response = opener.open(request, timeout=timeout)
    except HTTPError as error:
        return MediaResponse(error.status, dict(error.headers), error)
    except OSError as error:
        reason = getattr(error, "reason", None) or error
        raise MediaProxyError(f"media fetch failed: {reason}") from error
    return MediaResponse(response.status, dict(response.headers), response)


def _opener(proxy_url: str | None, verify_tls: bool):
    """The urllib opener for a proxy (or none), built for this fetch.

    It is not cached: a pool candidate can be blacklisted, and an opener that remembered a proxy
    would keep dialling it. Building one costs nothing next to the request it carries.

    ``verify_tls=False`` speaks to a host whose certificate cannot be validated (typically an expired
    one): the address was minted by this service from the source's own page, carries public video and
    no credential, so an operator may accept the media lane without a valid chain — the router does
    it on its own only when verification is what blocked the stream, and only as a second pass.
    """
    handlers: list[object] = [
        ProxyHandler({} if not proxy_url else {"http": proxy_url, "https": proxy_url})
    ]
    if not verify_tls:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        handlers.append(HTTPSHandler(context=context))
    return build_opener(*handlers)


def _default_transport(proxy_url: str | None, verify_tls: bool = True) -> RawTransport:
    """The transport production uses: straight out, or through the named proxy, in its own scheme."""

    def transport(url: str, headers: dict[str, str], timeout: int) -> MediaResponse:
        return media_fetch(proxy_url, verify_tls, url, headers, timeout)

    return transport
