"""Media traffic the source's media host will not serve to us directly, and the address we give the
player instead.

The primary source lists, resolves and needs no login, but its media edge answers this network with a
refusal whatever the client sends, while it answers networks in other regions. An operator can
therefore point the service at a proxy that sits in a region the media host answers
(``KRSTREAM_MEDIA_PROXY_URL``) and name the lanes whose media goes through it
(``KRSTREAM_MEDIA_PROXY_SOURCES``). Everything else keeps going direct.

Two jobs live here:

* the outbound fetch of a media URL, through that proxy when one is configured — this is the only
  place that proxies a direct (non-DRM) stream, and it never touches DRM, which stays client-side;
* the address handed to the client: the service's own ``/v1/media/...`` path, so the player streams
  from the service and a manifest it fetches is rewritten to point back here as well.

Nothing here is a stored copy of anything: a fetch that fails is reported as a failure, loudly.
"""

from __future__ import annotations

import io
import re
import ssl
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

from krstream.httpclient import HONEST_HEADERS

# Where the passthrough is mounted, and how a playlist is recognised.
MOUNT = "/v1/media"
MANIFEST_CONTENT_TYPE = "application/vnd.apple.mpegurl"
MANIFEST_SUFFIX = ".m3u8"
MANIFEST_CONTENT_TYPES = frozenset(
    {
        MANIFEST_CONTENT_TYPE,
        "application/x-mpegurl",
        "application/mpegurl",
        "audio/x-mpegurl",
        "audio/mpegurl",
    }
)

# What the player may ask for that the source must see. Anything else it sends is ours.
PASSTHROUGH_REQUEST_HEADERS = ("range", "if-range", "accept-ranges", "icy-metadata")
# What the source answers that the player needs back.
PASSTHROUGH_RESPONSE_HEADERS = (
    "content-type",
    "content-length",
    "content-range",
    "accept-ranges",
    "cache-control",
    "etag",
    "last-modified",
    "vary",
)

CHUNK_BYTES = 256 * 1024
# A playlist and a refusal body are small and worth holding; a whole video is not.
MAX_BUFFERED_BYTES = 1024 * 1024

# ``URI="..."`` inside a tag: keys, init sections, alternative renditions.
_URI_ATTRIBUTE = re.compile(r'\bURI="(?P<uri>[^"]*)"', re.IGNORECASE)


class MediaProxyError(RuntimeError):
    """The media fetch failed: no cache, no stored page, no silent fallback."""


@dataclass(frozen=True, slots=True)
class ProxyTarget:
    """One media address, described the way :func:`proxy_path` writes it."""

    host: str
    path: str
    query: str = ""

    @property
    def url(self) -> str:
        return urlunsplit(("https", self.host, self.path or "/", self.query, ""))


@dataclass(frozen=True, slots=True)
class MediaResponse:
    """A media answer: status, headers and an open, readable body."""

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


def _default_transport(proxy_url: str | None, verify_tls: bool = True) -> RawTransport:
    """The transport production uses: straight out, or through the operator's proxy.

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
    opener = build_opener(*handlers)

    def transport(url: str, headers: dict[str, str], timeout: int) -> MediaResponse:
        try:
            response = opener.open(Request(url, headers=headers), timeout=timeout)
        except OSError as error:  # urllib.error.URLError and every socket error live under OSError
            reason = getattr(error, "reason", None) or error
            raise MediaProxyError(f"media fetch failed: {reason}") from error
        return MediaResponse(response.status, dict(response.headers), response)

    return transport


def is_manifest(url: str, content_type: str | None = None) -> bool:
    """Whether a body is a playlist whose addresses must be rewritten back to the service."""
    if content_type:
        kind = content_type.split(";", 1)[0].strip().lower()
        if kind in MANIFEST_CONTENT_TYPES:
            return True
    return urlsplit(url).path.lower().endswith(MANIFEST_SUFFIX)


def proxy_path(url: str, *, mount: str = MOUNT) -> str:
    """The service's own address for a media URL, or ``""`` when it is not a full URL."""
    parts = urlsplit(url)
    if not parts.netloc:
        return ""
    path = quote(parts.path or "/", safe="/:@")
    query = f"?{parts.query}" if parts.query else ""
    return f"{mount}/{parts.netloc}{path}{query}"


def split_proxy_path(path: str, *, mount: str = MOUNT) -> ProxyTarget | None:
    """Read back what :func:`proxy_path` wrote: the address the player is asking us for."""
    prefix = f"{mount}/"
    if not path.startswith(prefix):
        return None
    rest = path[len(prefix) :]
    host, _, tail = rest.partition("/")
    if not host or not host[0].isalnum():
        return None
    # the query arrives separately (the mount keeps the address readable), and a path that was
    # quoted on the way out is quoted no longer on the way back in
    raw_path, _, query = tail.partition("?")
    return ProxyTarget(host=host, path=unquote(raw_path) or "/", query=query)


def rewrite_manifest(text: str, base_url: str, locator: Callable[[str], str] = proxy_path) -> str:
    """Rewrite every address in a playlist so the player never has to leave the service.

    Segment lines, ``URI=`` attributes and addresses that already name a host are each resolved
    against the playlist's own address first — exactly as a player would — and then mapped to the
    local mount. Comments, tags without an address and blank lines are left alone.
    """
    out: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            out.append(line)
            continue
        if stripped.startswith("#"):
            match = _URI_ATTRIBUTE.search(line)
            if match is None:
                out.append(line)
                continue
            target = locator(_resolve(base_url, match.group("uri")))
            if not target:
                out.append(line)
                continue
            start, end = match.span("uri")
            out.append(f"{line[:start]}{target}{line[end:]}")
            continue
        target = locator(_resolve(base_url, stripped))
        out.append(target or line)
    return "\n".join(out) + "\n"


def _resolve(base_url: str, uri: str) -> str:
    if uri.startswith("//"):
        return f"https:{uri}"
    if uri.startswith(("http://", "https://")):
        return uri
    return urljoin(base_url, uri)


class MediaProxy:
    """The outbound media fetch, plus the small bookkeeping the passthrough needs.

    The passthrough only serves an address this service minted itself: :meth:`remember` records the
    host of every URL handed out at resolve time, together with the headers the source's own player
    sends with it (the player page as ``Referer``, the site as ``Origin``). The player is told our
    address and our token, so those headers have to be put back on the request on its way out.
    """

    def __init__(
        self,
        proxy_url: str | None = None,
        *,
        user_agent: str,
        timeout_seconds: int = 20,
        transport: RawTransport | None = None,
        remembered_hosts: int = 32,
        router: object | None = None,
    ) -> None:
        self.proxy_url = proxy_url
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.router = router
        self._transport = transport or _default_transport(proxy_url)
        self._limit = max(1, remembered_hosts)
        self._headers: OrderedDict[str, dict[str, str]] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        """Whether media traffic may leave through a proxy: the operator's, or the router's."""
        if self.proxy_url:
            return True
        return bool(self.router is not None and getattr(self.router, "enabled", False))

    # -- bookkeeping --------------------------------------------------------

    def remember(self, host: str, headers: Mapping[str, str]) -> None:
        """Record a media host whose address this service has just handed out."""
        if not host:
            return
        with self._lock:
            self._headers[host] = dict(headers)
            self._headers.move_to_end(host)
            while len(self._headers) > self._limit:
                self._headers.popitem(last=False)

    def headers_for(self, host: str) -> dict[str, str]:
        with self._lock:
            return dict(self._headers.get(host, {}))

    def knows(self, host: str) -> bool:
        """Whether an address on this host was minted here — the passthrough serves nothing else."""
        with self._lock:
            return host in self._headers

    def forget(self) -> None:
        with self._lock:
            self._headers.clear()

    # -- the fetch ----------------------------------------------------------

    def request_headers(self, host: str, client_headers: Mapping[str, str]) -> dict[str, str]:
        """What leaves the box: honest identification, what the source expects, nothing personal."""
        headers = dict(HONEST_HEADERS)
        headers["User-Agent"] = self.user_agent
        headers.update(self.headers_for(host))
        for name in PASSTHROUGH_REQUEST_HEADERS:
            for key, value in client_headers.items():
                if key.lower() == name and value:
                    headers[name.title()] = value
        return headers

    def open(self, url: str, headers: Mapping[str, str]) -> MediaResponse:
        """One media request, answered as an open body so a video can be streamed through.

        With a router configured the request walks the route ladder (direct, static proxy, sticky
        route, pool) and the answer comes from whichever route carried it; without one it is the
        single transport, as before.
        """
        if self.router is not None:
            return self.router.fetch(url, dict(headers))
        return self._transport(url, dict(headers), self.timeout_seconds)


def pick_response_headers(upstream: Mapping[str, str]) -> dict[str, str]:
    """The response headers the player is allowed to see, lower-cased as they arrive."""
    lowered = {str(key).lower(): str(value) for key, value in upstream.items()}
    return {name: lowered[name] for name in PASSTHROUGH_RESPONSE_HEADERS if name in lowered}


def iter_bytes(data: bytes, chunk_bytes: int = CHUNK_BYTES) -> Iterator[bytes]:
    """A buffer shaped like a stream, so small bodies and tests share one code path."""
    buffer = io.BytesIO(data)
    while chunk := buffer.read(chunk_bytes):
        yield chunk


def stream_from(response: MediaResponse, chunk_bytes: int = CHUNK_BYTES) -> Iterator[bytes]:
    """Read an open body in chunks and close it, whatever happens on the way."""
    try:
        if response.body is None:
            return
        while chunk := response.body.read(chunk_bytes):
            if chunk:
                yield chunk
    finally:
        response.close()
