"""The relay: the rung of the ladder where media passes through this service.

The backend is a directory, a coordinator and a relay (§1, §9.2b). When a client's own network
cannot reach a stream, the service manufactures a path: the client asks this service for the bytes
and the service fetches them from the source — directly, or through a proxy the pool proved — and
streams them back. Nothing is stored: a segment is read in bounded chunks and forgotten, a
disconnect aborts the upstream fetch, and no byte is ever written to a file.

A relay is addressed by a capability, never by a URL the client could invent. The token minted at
resolve time is bound to one item, one method and one client, expires in minutes and is redacted
everywhere. A manifest served through the relay is rewritten so every variant, segment, key,
initialisation map and subtitle points back at a relay sub-path: a client that is behind a block on
the segment host reaches it exactly as it reached the manifest.
"""

from __future__ import annotations

import base64
import binascii
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urljoin, urlsplit

from krstream.mediaproxy import MediaProxyError, MediaResponse, media_fetch

# A manifest is small; a segment is not. The manifest is the only thing ever held whole, and it is
# refused rather than streamed unrewritten when it is implausibly large.
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
CHUNK_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 30

# Answers that say the route did not carry the request: a refused exit, a dead free proxy, a
# tunnel that is not up. The request is not handed to the player with that failure while the
# ladder has another route — a segment dying mid-stream is the same failure as a manifest dying
# at the click (§9.2b.1). A 404 or the source's own 200 is its answer and is passed through.
RETRY_STATUSES = frozenset({403, 407, 425, 429, 451, 500, 502, 503, 504})
# How many routes one upstream request may spend: the named one, then at most one alternative.
# Enough for a free proxy that just died, few enough that a click is never a pool sweep — the
# ladder itself hands the next route over, and it must get its turn inside the player's window.
MAX_ROUTE_ATTEMPTS = 2

# A player gives up on a URL that has not answered within twenty seconds, and a dead free proxy
# answers nothing for that whole time. The relay therefore decides first: one attempt gets a short
# budget and the whole open a deadline below the player's, so a stalled route turns into a fast
# refusal the client reads as "next method" instead of a playback that never starts (§9.2b.6).
# A source whose whole media account is off turns every rung into a refusal, and the ladder must
# still reach its last rung inside a click: four seconds are enough for a manifest through a free
# proxy, and nine for two of them, so a spent ladder costs seconds rather than minutes. The whole
# open stays below the client's own proof of a route (twelve seconds), so the answer it hears is
# this service's refusal rather than a timeout it cannot judge.
ATTEMPT_TIMEOUT_SECONDS = 4
OPEN_BUDGET_SECONDS = 9
# A tunnel's first request pays for a free exit that may be slow after the handshake as well as for
# the source's manifest: four seconds is the proxy budget, not the VPN one. The open still closes
# below the add-on's relay probe window, so a dead exit turns into the next way instead of a hang.
VPN_ATTEMPT_TIMEOUT_SECONDS = 8
VPN_OPEN_BUDGET_SECONDS = 12
# A relayed body that stops between two chunks is the same failure as one that never opened, and
# the player must not see it: the bytes already handed over are kept and the upstream is re-asked
# from that offset on the next route, so one response survives a proxy that dies mid-segment
# (§9.2b.1, §9.2b.5). Bounded, because a route sweep is not a stream.
MAX_STREAM_RESUMES = 3
# A tunnel the click promised may have dropped between the resolve and the first segment: the relay
# brings it back inside the player's own window, not the discovery cycle's, so a rung that was named
# still plays instead of stalling the start (§9.2b.4).
VPN_START_SECONDS = 20
# An HLS player asks for one short segment at a time, so the relay sees the tunnel idle between two
# requests that belong to the same playback. Discovery tears a probe's tunnel down with settle(); it
# must not do that between segments of a stream. A VPN use protects the tunnel for a few minutes
# after the last request, while an actually active stream is protected by the limiter's slot.
VPN_PLAYBACK_GRACE_SECONDS = 600

# An edge that throttles one TCP connection below the stream's own bitrate cannot play in real time
# however correct the route is. Measured on the box for a primary: one connection carried ~205 kB/s
# under a file asking for ~214 kB/s, so the player started and starved three seconds later, while
# the same edge answered two connections at that rate. The relay therefore reads one large object
# over FANOUT_CONNECTIONS ranged windows and hands the bytes over in object order: one response to
# the player, a window of memory at a time, nothing on disk, and closing the client aborts the
# outstanding windows (§9.2b.5, §9.2b.6). The first window is small so the picture starts at once;
# the rest are large enough that two connections stay ahead of the stream.
FANOUT_CONNECTIONS = 2
FANOUT_MIN_BYTES = 8 * 1024 * 1024
FANOUT_FIRST_BYTES = 256 * 1024
FANOUT_WINDOW_BYTES = 1024 * 1024
FANOUT_WINDOW_TIMEOUT_SECONDS = 20
FANOUT_WINDOW_ATTEMPTS = 6
FANOUT_BUSY_PAUSE_SECONDS = 0.4
# An edge that counts concurrent connections answers the extra one with a precondition/limit code:
# that is not this route failing, it is the edge asking for the window to wait its turn.
FANOUT_BUSY_STATUSES = frozenset({425, 428, 429, 503})

# Headers a relay forwards from the client to the source. Everything else is dropped: the token is
# the credential, and hop-by-hop or service-only headers have no business upstream.
FORWARDED_REQUEST_HEADERS = (
    "range",
    "if-range",
    "accept",
    "accept-language",
    "content-type",
    "authorization",
    "soapaction",
    "origin",
)

# Headers the client needs back. Content-Length is recomputed when a manifest is rewritten.
FORWARDED_RESPONSE_HEADERS = (
    "content-type",
    "content-range",
    "content-length",
    "accept-ranges",
    "last-modified",
    "etag",
    "cache-control",
)

_URI_ATTRIBUTE = re.compile(r'(URI\s*=\s*")([^"]*)(")', re.IGNORECASE)
_URI_ATTRIBUTE_SINGLE = re.compile(r"(URI\s*=\s*')([^']*)(')", re.IGNORECASE)
_DASH_ATTRIBUTE = re.compile(
    r'(\b(?:media|initialization|sourceURL|href)\s*=\s*")([^"]*)(")', re.IGNORECASE
)
_DASH_ATTRIBUTE_SINGLE = re.compile(
    r"(\b(?:media|initialization|sourceURL|href)\s*=\s*')([^']*)(')", re.IGNORECASE
)
_DASH_BASE_URL = re.compile(r"(<BaseURL[^>]*>)([^<]*)(</BaseURL>)", re.IGNORECASE)
_SKIPPED_SCHEMES = ("data:", "skd:", "urn:", "about:", "blob:")


class RelayError(RuntimeError):
    """The relay could not fetch the upstream: no cache, no stored page, no silent fallback."""


# A player decides what a manifest reference is by its path extension: ffmpeg's HLS demuxer refuses
# a segment whose URL ends with no known one (``is not in allowed_extensions``). The encoded URL is
# opaque, so the real suffix travels after it and is removed before decoding; base64url never
# contains a dot, so the two can never be confused.
_TARGET_SUFFIXES = (
    ".m3u8",
    ".mpd",
    ".ts",
    ".m4s",
    ".mp4",
    ".m4v",
    ".m4a",
    ".aac",
    ".mp3",
    ".ac3",
    ".ec3",
    ".vtt",
    ".webvtt",
    ".srt",
    ".key",
    ".cmfv",
    ".cmfa",
)


def _target_suffix(url: str) -> str:
    path = urlsplit(url).path.lower()
    for suffix in _TARGET_SUFFIXES:
        if path.endswith(suffix):
            return suffix
    return ""


def encode_target(url: str, suffix: str | None = None) -> str:
    """A URL as one path segment: base64url plus the suffix a player needs to recognise it."""
    encoded = base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")
    return encoded + (_target_suffix(url) if suffix is None else suffix)


def decode_target(value: str) -> str | None:
    """The URL inside a relay sub-path, or ``None`` when the segment is not one this service made."""
    if not value:
        return None
    lowered = value.lower()
    for suffix in _TARGET_SUFFIXES:
        if lowered.endswith(suffix):
            value = value[: -len(suffix)]
            break
    padded = value + "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


@dataclass(slots=True)
class RelayGrant:
    """What one relay token allows: one item, one method, one client, for a few minutes."""

    token: str
    source: str
    item_id: str
    method: str
    url: str
    headers: dict[str, str]
    route: str | None
    verify_tls: bool
    client: str
    expires_at: datetime
    vpn: bool = False
    # The discovered endpoint this grant promised, when the rung named one. The relay dials exactly
    # this egress and no other: a tunnel from another country would change the route the client was
    # told about, and the ladder's next candidate exists precisely because this one is a guess
    # (§9.2b.4). Never part of an answer, never logged.
    endpoint: str | None = None
    allowed_hosts: set[str] = field(default_factory=set)

    @property
    def host(self) -> str:
        return urlsplit(self.url).netloc

    def allow(self, url: str) -> None:
        host = urlsplit(url).netloc
        if host:
            self.allowed_hosts.add(host)


class RelayTokens:
    """The short-lived capabilities a resolve answer hands out. Bounded, pruned, never logged."""

    def __init__(self, ttl_seconds: int = 1800, *, limit: int = 4096) -> None:
        self.ttl_seconds = max(30, ttl_seconds)
        self.limit = max(16, limit)
        self._grants: dict[str, RelayGrant] = {}
        self._lock = threading.Lock()

    def mint(
        self,
        *,
        source: str,
        item_id: str,
        method: str,
        url: str,
        headers: Mapping[str, str],
        route: str | None,
        verify_tls: bool,
        client: str,
        extra_urls: tuple[str, ...] = (),
        vpn: bool = False,
        endpoint: str | None = None,
    ) -> RelayGrant:
        grant = RelayGrant(
            secrets.token_urlsafe(32),
            source=source,
            item_id=item_id,
            method=method,
            url=url,
            headers={str(key): str(value) for key, value in headers.items() if value},
            route=route,
            verify_tls=verify_tls,
            client=client,
            vpn=vpn,
            endpoint=endpoint,
            expires_at=datetime.now(UTC) + timedelta(seconds=self.ttl_seconds),
        )
        grant.allow(url)
        for extra in extra_urls:
            grant.allow(extra)
        with self._lock:
            self._prune()
            if len(self._grants) >= self.limit:
                oldest = min(self._grants, key=lambda key: self._grants[key].expires_at)
                self._grants.pop(oldest, None)
            self._grants[grant.token] = grant
        return grant

    def get(self, token: str, *, client: str | None = None) -> RelayGrant | None:
        now = datetime.now(UTC)
        with self._lock:
            grant = self._grants.get(token)
            if grant is None:
                return None
            if grant.expires_at <= now:
                self._grants.pop(token, None)
                return None
            if client and grant.client and client != grant.client:
                return None
            # Active playback slides the capability forward: a film longer than the mint's window
            # would otherwise lose its token at the next manifest or segment request and stop
            # mid-stream. An idle token still expires exactly as before; the check above runs first.
            grant.expires_at = now + timedelta(seconds=self.ttl_seconds)
            return grant

    def allow(self, grant: RelayGrant, url: str) -> None:
        with self._lock:
            grant.allow(url)

    def _prune(self) -> None:
        now = datetime.now(UTC)
        for token in [key for key, grant in self._grants.items() if grant.expires_at <= now]:
            self._grants.pop(token, None)

    def stats(self) -> dict:
        with self._lock:
            self._prune()
            return {"tokens": len(self._grants), "ttl_seconds": self.ttl_seconds}


class _Lease:
    """One active relay stream, released exactly once."""

    def __init__(self, limiter: RelayLimiter, client: str, host: str) -> None:
        self._limiter = limiter
        self.client = client
        self.host = host
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        self._limiter._release(self.client, self.host)

    def __enter__(self) -> _Lease:
        return self

    def __exit__(self, *_exc) -> None:
        self.release()


class RelayLimiter:
    """The box is small: total, per-client and per-host caps, with a fast refusal §9.2b.6."""

    def __init__(self, *, total: int = 4, per_client: int = 2, per_host: int = 2) -> None:
        self.total = max(1, total)
        self.per_client = max(1, per_client)
        self.per_host = max(1, per_host)
        self._active = 0
        self._clients: dict[str, int] = {}
        self._hosts: dict[str, int] = {}
        self._lock = threading.Lock()

    def acquire(self, client: str, host: str) -> _Lease | None:
        with self._lock:
            if self._active >= self.total:
                return None
            if self._clients.get(client, 0) >= self.per_client:
                return None
            if self._hosts.get(host, 0) >= self.per_host:
                return None
            self._active += 1
            self._clients[client] = self._clients.get(client, 0) + 1
            self._hosts[host] = self._hosts.get(host, 0) + 1
            return _Lease(self, client, host)

    def acquire_fetch(self, host: str, count: int = 1) -> int:
        """Extra upstream fetches one stream may open for a host, from the same per-host budget.

        A stream is one client response; the fan-out reads that one object over more than one
        connection to the same host, and those connections are exactly what the per-host cap is
        for (§9.2b.6). They are taken here — as fetches, never as extra streams — so a second
        viewer is refused the fan-out, not the stream it was granted.
        """
        with self._lock:
            room = self.per_host - self._hosts.get(host, 0)
            take = max(0, min(count, room))
            if take:
                self._hosts[host] = self._hosts.get(host, 0) + take
            return take

    def release_fetch(self, host: str, count: int = 1) -> None:
        with self._lock:
            left = self._hosts.get(host, 0) - max(0, count)
            if left <= 0:
                self._hosts.pop(host, None)
            else:
                self._hosts[host] = left

    def _release(self, client: str, host: str) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)
            if self._clients.get(client, 0) <= 1:
                self._clients.pop(client, None)
            else:
                self._clients[client] -= 1
            if self._hosts.get(host, 0) <= 1:
                self._hosts.pop(host, None)
            else:
                self._hosts[host] -= 1

    def stats(self) -> dict:
        with self._lock:
            return {
                "active": self._active,
                "total": self.total,
                "per_client": self.per_client,
                "per_host": self.per_host,
                "clients": len(self._clients),
                "hosts": len(self._hosts),
            }


RelayFetch = Callable[[str, dict[str, str], str, bytes | None, int], MediaResponse]


def _default_fetch(route: str | None, verify_tls: bool) -> RelayFetch:
    """The production transport: direct, or through one proxy URL, for a GET/HEAD/POST.

    ``route`` is the proxy as the pool named it, scheme included (``http://`` or ``socks5://``): a
    media edge that answers a SOCKS exit is as usable as one behind a CONNECT proxy (§9.2b.3).
    """

    def fetch(
        url: str, headers: dict[str, str], method: str, body: bytes | None, timeout: int
    ) -> MediaResponse:
        try:
            return media_fetch(route, verify_tls, url, headers, timeout, method=method, body=body)
        except MediaProxyError as error:
            raise RelayError(f"relay fetch failed: {error}") from error

    return fetch


def _is_playlist_target(url: str) -> bool:
    """Whether this address is a playlist by its own name, before a byte of it is read."""

    path = urlsplit(url).path.lower()
    return path.endswith(".m3u8") or path.endswith(".mpd")


# An address whose body is text on purpose: a playlist or a subtitle track. Any other media address
# announced as plain text is a page some route fabricated.
_TEXT_TARGET_SUFFIXES = (".m3u8", ".mpd", ".vtt", ".webvtt", ".srt", ".ttml", ".key")
# A page or an envelope: never a piece of the stream, whatever the address asked for.
_NON_MEDIA_TYPES = (
    "text/html",
    "application/xhtml",
    "application/json",
    "text/xml",
    "application/xml",
)


def _answer_is_media(target: str, response: MediaResponse) -> bool:
    """Whether a 2xx answer carries media, rather than a page a route invented.

    A free proxy that intercepts TLS answers any address with ``200 OK`` and a few bytes of text.
    Counted as a success it becomes the route this host is remembered with, so the next click is
    handed it first and the player fails on ``OK`` (§9.2b.1, §9.2b.3). Playlists, subtitles and
    keys are text on purpose and their own address says so; anything else the route calls HTML,
    JSON or a small plain-text page is not the source's content.
    """
    content_type = _header(response.headers, "content-type").lower().split(";", 1)[0].strip()
    if not content_type:
        # No type stated: the source's own answer, let the body speak for itself.
        return True
    if content_type.startswith(("video/", "audio/")):
        return True
    if content_type.startswith(_NON_MEDIA_TYPES):
        return False
    if content_type.startswith("text/plain"):
        path = urlsplit(target).path.lower()
        if not path.endswith(_TEXT_TARGET_SUFFIXES):
            return False
        length = _content_length(response.headers)
        # An intercepting proxy's "OK" is a handful of bytes; a playlist says #EXTM3U first.
        return length is None or length >= 8
    return True


def _header(headers: Mapping[str, str], name: str) -> str:
    lowered = name.lower()
    for key, value in headers.items():
        if key.lower() == lowered:
            return value
    return ""


def _content_length(headers: Mapping[str, str]) -> int | None:
    """What the source promised, or ``None`` when it promised nothing (a live stream may not)."""
    value = _header(headers, "content-length").strip()
    if not value.isdigit():
        return None
    return int(value)


def _range_start(headers: Mapping[str, str]) -> int:
    """Where the object begins in the body we are forwarding: a seek's offset, else zero.

    ``Content-Range: bytes 100-199/2000`` means this body starts at byte 100 of the object, so a
    resume must ask the source from ``100 + bytes already forwarded`` — not from the forwarded
    count alone, or a resumed seek would play the wrong part of the file.
    """
    value = _header(headers, "content-range").strip()
    if not value.lower().startswith("bytes"):
        return 0
    _, _, span = value.partition(" ")
    start = span.split("-", 1)[0].strip()
    return int(start) if start.isdigit() else 0


def _accepts_ranges(headers: Mapping[str, str]) -> bool:
    """Whether the source advertises byte-range support for the object it just sent."""
    return "bytes" in _header(headers, "accept-ranges").lower()


def _range_total(headers: Mapping[str, str]) -> int | None:
    """The whole object's length, as ``Content-Range`` states it (``bytes 0-99/1000``)."""
    value = _header(headers, "content-range").strip()
    if not value.lower().startswith("bytes"):
        return None
    _, _, span = value.partition(" ")
    _, _, total = span.partition("/")
    return int(total) if total.isdigit() else None


def _range_last(headers: Mapping[str, str]) -> int | None:
    """The last byte this answer carries, as ``Content-Range`` states it, or ``None``.

    A player that asked for a bounded range must not be handed the rest of the object: the
    fan-out stops where the answer stops, not where the object ends.
    """
    value = _header(headers, "content-range").strip()
    if not value.lower().startswith("bytes"):
        return None
    _, _, span = value.partition(" ")
    first, _, _ = span.partition("/")
    start, _, last = first.partition("-")
    return int(last) if start.isdigit() and last.isdigit() else None


class _FanoutBody:
    """One large object read over several ranged connections, delivered in object order.

    Duck-types what :meth:`RelayEngine.stream` already reads: ``read(size)`` and ``close()``. A
    window is fetched whole into memory, the windows are handed over in order, and at most
    ``connections`` of them are in flight, so the memory a stream holds stays bounded. A window
    the edge refuses because its connection allowance is taken waits and is asked again, because
    that is the edge pacing us and not the route failing; a window that dies is an exception the
    caller treats as a route that stopped carrying the stream, and the existing resume logic then
    continues from the byte the player already had.
    """

    def __init__(
        self,
        fetch: RelayFetch,
        target: str,
        headers: Mapping[str, str],
        *,
        start: int,
        total: int,
        connections: int,
        timeout: int,
    ) -> None:
        self._fetch = fetch
        self._target = target
        self._headers = {key: value for key, value in headers.items() if key.lower() != "range"}
        self._total = total
        self._connections = max(1, connections)
        self._timeout = max(1, timeout)
        self._cursor = start
        self._submitted = 0
        self._next = 0
        self._pending: dict[int, Future[bytes]] = {}
        self._buffer = b""
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(
            max_workers=self._connections, thread_name_prefix="relay-fanout"
        )
        self._fill()

    def _fill(self) -> None:
        with self._lock:
            while len(self._pending) < self._connections and self._cursor < self._total:
                size = FANOUT_FIRST_BYTES if self._submitted == 0 else FANOUT_WINDOW_BYTES
                start = self._cursor
                end = min(start + size, self._total) - 1
                self._cursor = end + 1
                index = self._submitted
                self._submitted += 1
                self._pending[index] = self._pool.submit(self._fetch_window, start, end)

    def _fetch_window(self, start: int, end: int) -> bytes:
        want = end - start + 1
        attempt = 0
        while True:
            if self._closed.is_set():
                raise RelayError("relay stream closed")
            headers = dict(self._headers)
            headers["range"] = f"bytes={start}-{end}"
            response = self._fetch(self._target, headers, "GET", None, self._timeout)
            try:
                if response.status in FANOUT_BUSY_STATUSES:
                    attempt += 1
                    if attempt >= FANOUT_WINDOW_ATTEMPTS:
                        raise RelayError(f"window refused with {response.status}")
                    self._closed.wait(FANOUT_BUSY_PAUSE_SECONDS)
                    continue
                if response.status not in (200, 206):
                    raise RelayError(f"window answered {response.status}")
                if response.status == 200 and start and not _discard(response, start):
                    raise RelayError("window range not honoured")
                data = bytearray()
                while len(data) < want:
                    block = response.read(min(CHUNK_BYTES, want - len(data)))
                    if not block:
                        break
                    data += block
                    if self._closed.is_set():
                        raise RelayError("relay stream closed")
                if len(data) < want:
                    raise RelayError("window ended short")
                return bytes(data)
            finally:
                with suppress(Exception):
                    response.close()

    def read(self, size: int = CHUNK_BYTES) -> bytes:
        if self._buffer:
            data, self._buffer = self._buffer[:size], self._buffer[size:]
            return data
        with self._lock:
            future = self._pending.pop(self._next, None)
            if future is None:
                return b""
            self._next += 1
        data = future.result()
        self._fill()
        if len(data) > size:
            self._buffer = data[size:]
            return data[:size]
        return data

    def close(self) -> None:
        self._closed.set()
        with self._lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for future in pending:
            future.cancel()
        self._pool.shutdown(wait=False, cancel_futures=True)


def _relax_body_timeout(response: MediaResponse, timeout: int) -> None:
    """Give the opened body's socket the streaming timeout once the headers have arrived."""
    body = response.body
    if body is None:
        return
    seen: set[int] = set()
    stack = [body]
    while stack:
        current = stack.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        setter = getattr(current, "settimeout", None)
        if callable(setter):
            with suppress(Exception):
                setter(timeout)
            return
        for attr in ("fp", "raw", "_sock", "sock"):
            child = getattr(current, attr, None)
            if child is not None and id(child) not in seen:
                stack.append(child)


def _discard(response: MediaResponse, count: int) -> bool:
    """Drop ``count`` bytes of a body a server replayed because it ignored ``Range``."""
    remaining = count
    while remaining > 0:
        try:
            data = response.read(min(CHUNK_BYTES, remaining))
        except Exception:  # noqa: BLE001 - a body that dies while being skipped is a dead route
            return False
        if not data:
            return False
        remaining -= len(data)
    return True


def rewrite_hls(text: str, base_url: str, rewrite: Callable[[str], str]) -> str:
    """Point every URI in a playlist — variant, segment, key, map, subtitle — back at the relay."""
    output: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped:
            output.append(line)
            continue
        if stripped.startswith("#"):
            rewritten = _URI_ATTRIBUTE.sub(
                lambda m: f"{m.group(1)}{rewrite(m.group(2))}{m.group(3)}", line
            )
            rewritten = _URI_ATTRIBUTE_SINGLE.sub(
                lambda m: f"{m.group(1)}{rewrite(m.group(2))}{m.group(3)}", rewritten
            )
            output.append(rewritten)
            continue
        suffix = "\n" if line.endswith("\n") else ""
        output.append(rewrite(stripped) + suffix)
    return "".join(output)


def rewrite_dash(text: str, base_url: str, rewrite: Callable[[str], str]) -> str:
    """Point every DASH reference — media, init, source, href, BaseURL — back at the relay."""
    text = _DASH_ATTRIBUTE.sub(lambda m: f"{m.group(1)}{rewrite(m.group(2))}{m.group(3)}", text)
    text = _DASH_ATTRIBUTE_SINGLE.sub(
        lambda m: f"{m.group(1)}{rewrite(m.group(2))}{m.group(3)}", text
    )
    return _DASH_BASE_URL.sub(
        lambda m: f"{m.group(1)}{rewrite(m.group(2).strip())}{m.group(3)}", text
    )


class RelayEngine:
    """Mints capabilities and streams one upstream at a time, in memory only."""

    def __init__(
        self,
        *,
        token_seconds: int = 1800,
        max_streams: int = 6,
        max_client_streams: int = 4,
        max_host_streams: int = 4,
        fetch_for: Callable[[str | None, bool], RelayFetch] = _default_fetch,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        vpn: object | None = None,
        reroute: Callable[[str, str | None], list[str]] | None = None,
        outcome: Callable[[str, str | None, bool], None] | None = None,
    ) -> None:
        self.tokens = RelayTokens(token_seconds)
        self.limiter = RelayLimiter(
            total=max_streams, per_client=max_client_streams, per_host=max_host_streams
        )
        self._fetch_for = fetch_for
        self._vpn = vpn
        # The ladder is not only a click-time decision: a free proxy dies between two segments of
        # the same playback, so the relay asks the same planner for another route before it gives
        # the player a failure. Both are injected so the engine keeps no policy of its own.
        self._reroute = reroute
        self._outcome = outcome
        self.timeout_seconds = max(5, timeout_seconds)
        self._statistics = {"streams": 0, "manifests": 0, "bytes": 0, "refused": 0}
        self._last_vpn_use = 0.0
        self._lock = threading.Lock()

    # -- capabilities -------------------------------------------------------

    def mint(self, **kwargs) -> RelayGrant:
        return self.tokens.mint(**kwargs)

    def grant(self, token: str, *, client: str | None = None) -> RelayGrant | None:
        return self.tokens.get(token, client=client)

    def target(self, grant: RelayGrant, encoded: str | None) -> str | None:
        """The upstream a token request names: its own URL, or a sub-path it is allowed to reach."""
        if not encoded:
            return grant.url
        url = decode_target(encoded)
        if url is None or urlsplit(url).scheme.lower() not in ("http", "https"):
            return None
        if urlsplit(url).netloc not in grant.allowed_hosts:
            return None
        return url

    def rewrite_uri(self, grant: RelayGrant, base_url: str, uri: str) -> str:
        """Turn one manifest reference into a relay sub-path, remembering the host it needs."""
        value = (uri or "").strip()
        if not value or value.startswith("#"):
            return uri
        if value.lower().startswith(_SKIPPED_SCHEMES):
            return uri
        absolute = urljoin(base_url, value)
        parts = urlsplit(absolute)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            return uri
        self.tokens.allow(grant, absolute)
        return f"/v1/relay/{grant.token}/{encode_target(absolute)}"

    def is_manifest(self, url: str, response: MediaResponse, first: bytes = b"") -> bool:
        content_type = _header(response.headers, "content-type").lower()
        path = urlsplit(url).path.lower()
        if "mpegurl" in content_type or "dash+xml" in content_type:
            return True
        if path.endswith(".m3u8") or path.endswith(".mpd"):
            return True
        return first.startswith(b"#EXTM3U") or b"<MPD" in first[:512]

    def open(
        self,
        grant: RelayGrant,
        target: str,
        *,
        request_headers: Mapping[str, str],
        method: str = "GET",
        body: bytes | None = None,
    ) -> MediaResponse:
        headers = dict(grant.headers)
        # A playlist is not a byte range: a player that asks for one anyway (Kodi's demuxer sends
        # ``Range: bytes=0-`` on the manifest) must not make the source answer it. Media edges that
        # bind a session to the playlist refuse a ranged read of it with 403, which is exactly what
        # a whole manifest cannot fail on. Segments keep the range: that is where it matters.
        ranged = not _is_playlist_target(target)
        for name in FORWARDED_REQUEST_HEADERS:
            if not ranged and name in ("range", "if-range"):
                continue
            value = _header(request_headers, name)
            if value:
                headers[name] = value
        headers.setdefault("Accept-Encoding", "identity")
        if grant.vpn:
            # The marked transport is the kill-switch: a tunnel that is not up refuses the fetch
            # instead of quietly leaving from our own address (§9.2b.4). No failover either — a
            # different route here would leave from an address the grant never promised.
            if self._vpn is None:
                raise RelayError("vpn egress is down")
            host = urlsplit(target).netloc
            # The grant promised an egress, so that egress is what carries the bytes — a tunnel
            # standing from another endpoint is not this route. Dialling the one already in place
            # is a fast no-op, so this is paid once per stream and never per segment. A grant that
            # named no endpoint is the operator's profile or a standing tunnel, and it only needs
            # one to exist.
            if (grant.endpoint or not getattr(self._vpn, "up", False)) and not self._dial_tunnel(
                target, grant.endpoint
            ):
                raise RelayError("vpn egress is down")
            # The handshake is not the upstream's time: the fetch window starts once the tunnel
            # carries, or a slow start would leave the first segment three seconds to arrive.
            deadline = time.monotonic() + min(self.timeout_seconds, VPN_OPEN_BUDGET_SECONDS)
            try:
                response = self._fetch_checked(
                    self._vpn.fetch,
                    target,
                    headers,
                    method,
                    body,
                    timeout=self._attempt_timeout(deadline, cap=VPN_ATTEMPT_TIMEOUT_SECONDS),
                )
            except RelayError:
                # An endpoint whose handshake completes but carries no traffic (a tarpit) is a
                # failed route for this host too: without this note the ranking would keep naming
                # it first on every click, spending the player's start window each time.
                self._note_vpn(grant.endpoint, host, ok=False)
                raise
            _relax_body_timeout(response, self._body_timeout())
            self._mark_vpn_use()
            # What this fetch taught is the pool's to keep: an endpoint that carried our bytes for
            # this host is preferred for it next time, and one this host refused sinks — that is how
            # the next click's relay-vpn ways are ranked by evidence, not by guess (§9.2b.2).
            self._note_vpn(
                grant.endpoint,
                host,
                ok=response.status not in RETRY_STATUSES and _answer_is_media(target, response),
            )
            return response
        deadline = time.monotonic() + min(self.timeout_seconds, OPEN_BUDGET_SECONDS)
        host = urlsplit(target).netloc
        route = grant.route
        attempted: list[str | None] = []
        last: MediaResponse | None = None
        failure: Exception | None = None
        for _ in range(MAX_ROUTE_ATTEMPTS):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            attempted.append(route)
            fetch = self._fetch_for(route, grant.verify_tls)
            try:
                response = self._fetch_checked(
                    fetch, target, headers, method, body, timeout=self._attempt_timeout(deadline)
                )
            except RelayError as error:
                response, failure = None, error
            if (
                response is not None
                and response.status not in RETRY_STATUSES
                and _answer_is_media(target, response)
            ):
                # The route carried the request: it is this grant's route from now on, so the
                # segments that follow do not walk into the dead one again.
                _relax_body_timeout(response, self._body_timeout())
                self._note(host, route, ok=True)
                grant.route = route
                return response
            self._note(host, route, ok=False)
            if response is not None:
                # Hold the source's own answer: when no other route is left it is the answer the
                # player should see, not one this service invented.
                if last is not None:
                    with suppress(Exception):
                        last.close()
                last, failure = response, None
            next_route = self._next_route(host, attempted)
            if next_route is None:
                break
            route = next_route
        if last is not None:
            _relax_body_timeout(last, self._body_timeout())
            return last
        if failure is not None:
            raise failure
        raise RelayError("relay fetch failed: no route")

    def _body_timeout(self) -> int:
        """How long a body may pause between chunks after its route opened (§9.2b.5).

        The open is bounded by a few seconds so a dead route refuses fast; the body that follows is
        the stream itself. Keeping the open's short timeout on the same socket turned every ordinary
        gap between packets into a mid-stream abort.
        """
        return max(self.timeout_seconds, FANOUT_WINDOW_TIMEOUT_SECONDS)

    def _mark_vpn_use(self) -> None:
        with self._lock:
            self._last_vpn_use = time.monotonic()

    def busy(self) -> bool:
        """Whether a click is using the tunnel, so discovery must not settle it (§9.2b.6)."""
        with self._lock:
            recent = (
                self._last_vpn_use > 0
                and time.monotonic() - self._last_vpn_use < VPN_PLAYBACK_GRACE_SECONDS
            )
        return self.limiter.stats()["active"] > 0 or recent

    def _dial_tunnel(self, target: str, endpoint: str | None = None) -> bool:
        """Bring back a tunnel the click promised, inside the player's own start window.

        A tunnel that stood at resolve can drop before the first segment; the rung was named, so it
        is re-dialled once, bounded, for this media host. A tunnel that cannot come back is a route
        that is missing, and the player is handed the next method instead of a stream that never
        starts (§9.2b.1, §9.2b.4).

        When the grant named an endpoint, that endpoint is dialled and no other: the egress the answer
        promised is the egress that carries the bytes.
        """
        host = urlsplit(target).netloc
        try:
            if endpoint:
                pin = getattr(self._vpn, "dial_address", None)
                if pin is None:
                    return False
                return bool(
                    pin(
                        endpoint,
                        budget_seconds=VPN_START_SECONDS,
                        wait_seconds=VPN_START_SECONDS,
                        host=host,
                    )
                )
            ensure = getattr(self._vpn, "ensure", None)
            if ensure is None:
                return False
            return bool(
                ensure(
                    host,
                    budget_seconds=VPN_START_SECONDS,
                    wait_seconds=VPN_START_SECONDS,
                )
            )
        except Exception:  # noqa: BLE001 - a tunnel that cannot start is a missing route
            return False

    def _note_vpn(self, endpoint: str | None, host: str, *, ok: bool) -> None:
        """Hand the tunnelled fetch's outcome to the engine, which keeps it per (endpoint, host)."""
        note = getattr(self._vpn, "note_outcome", None)
        if note is None:
            return
        with suppress(Exception):
            note(endpoint, host, ok=ok)

    @staticmethod
    def _attempt_timeout(deadline: float, *, cap: int = ATTEMPT_TIMEOUT_SECONDS) -> int:
        """How long one upstream attempt may take: short, and never past the open's deadline."""
        remaining = deadline - time.monotonic()
        return max(3, int(min(cap, remaining)))

    def _fetch_checked(
        self,
        fetch: RelayFetch,
        target: str,
        headers: Mapping[str, str],
        method: str,
        body: bytes | None,
        *,
        timeout: int,
    ) -> MediaResponse:
        try:
            return fetch(target, dict(headers), method.upper(), body, timeout)
        except RelayError:
            raise
        except Exception as error:  # noqa: BLE001 - any transport failure is a relay failure
            raise RelayError(f"relay fetch failed: {type(error).__name__}") from error

    def _next_route(self, host: str, attempted: list[str | None]) -> str | None:
        """Another route for this host, or ``None`` when the ladder has nothing left to offer."""
        if self._reroute is None:
            return None
        try:
            candidates = self._reroute(host, attempted[-1])
        except Exception:  # noqa: BLE001 - a planner that cannot answer leaves the ladder as it is
            return None
        for address in candidates:
            if address and address not in attempted:
                return address
        return None

    def _note(self, host: str, route: str | None, *, ok: bool) -> None:
        if self._outcome is None:
            return
        # The pool is keyed by address; the route carries its scheme so the transport knows how to
        # speak to it, and only the address is the pool's business.
        address = route
        if route and "://" in route:
            address = urlsplit(route).netloc or None
        with suppress(Exception):
            self._outcome(host, address, ok)

    def read_manifest(
        self, grant: RelayGrant, url: str, response: MediaResponse
    ) -> tuple[str, str]:
        """Read a manifest whole, rewrite its references, and say which flavour it was."""
        try:
            data = response.read(MAX_MANIFEST_BYTES + 1)
        finally:
            response.close()
        if len(data) > MAX_MANIFEST_BYTES:
            raise RelayError("manifest is too large to rewrite")
        text = data.decode("utf-8", "replace")
        content_type = _header(response.headers, "content-type")
        if text.lstrip().startswith("#EXTM3U"):
            content_type = content_type or "application/vnd.apple.mpegurl"
            rewritten = rewrite_hls(text, url, lambda uri: self.rewrite_uri(grant, url, uri))
        elif "<MPD" in text[:2048]:
            content_type = content_type or "application/dash+xml"
            rewritten = rewrite_dash(text, url, lambda uri: self.rewrite_uri(grant, url, uri))
        else:
            # Not a manifest after all: hand the bytes through untouched like a segment.
            return text, content_type
        with self._lock:
            self._statistics["manifests"] += 1
        return rewritten, content_type

    def _resume(
        self,
        grant: RelayGrant,
        target: str,
        headers: Mapping[str, str],
        *,
        base: int,
        sent: int,
        attempted: list[str | None],
    ) -> tuple[MediaResponse, int | None] | None:
        """Re-ask the same upstream from the next route, or ``None`` when none answers.

        ``sent`` bytes of a body that started at object byte ``base`` have already gone to the
        player, so the source is asked for ``range: bytes={base + sent}-``. The client's own
        response is untouched — only the upstream is replaced — so a proxy that dies mid-segment
        costs the viewer nothing. A route that ignores ``Range`` is brought to the same offset by
        skipping what it replayed rather than handing the player those bytes again.
        """
        host = urlsplit(target).netloc
        offset = base + sent
        for _ in range(MAX_STREAM_RESUMES):
            route = self._next_route(host, attempted)
            if route is None:
                return None
            attempted.append(route)
            fetch = self._fetch_for(route, grant.verify_tls)
            merged = self._window_headers(grant, headers)
            for key in [name for name in merged if name.lower() in ("range", "if-range")]:
                merged.pop(key, None)
            merged["range"] = f"bytes={offset}-"
            try:
                response = self._fetch_checked(
                    fetch, target, merged, "GET", None, timeout=ATTEMPT_TIMEOUT_SECONDS
                )
            except RelayError:
                self._note(host, route, ok=False)
                continue
            if response.status not in (200, 206) or not _answer_is_media(target, response):
                with suppress(Exception):
                    response.close()
                self._note(host, route, ok=False)
                continue
            _relax_body_timeout(response, self._body_timeout())
            length = _content_length(response.headers)
            if response.status == 206:
                # The body continues at the offset we asked for.
                expected = None if length is None else sent + length
            else:
                # The source replayed the whole object: skip what the player already has.
                if offset and not _discard(response, offset):
                    with suppress(Exception):
                        response.close()
                    self._note(host, route, ok=False)
                    continue
                expected = None if length is None else max(sent, length - base)
            self._note(host, route, ok=True)
            grant.route = route
            return response, expected
        return None

    def stream(
        self,
        response: MediaResponse,
        lease: _Lease,
        *,
        grant: RelayGrant | None = None,
        target: str = "",
        request_headers: Mapping[str, str] | None = None,
    ) -> Iterator[bytes]:
        """Yield the upstream in bounded chunks and forget each one; a disconnect aborts it.

        A body that stops short of what the source promised, or a read that dies, is a route that
        stopped carrying the stream — not the end of the media. The bytes already handed over are
        counted, the upstream is re-asked from that offset on the next route the ladder has, and
        this same response carries on, so the player's stream is never restarted (§9.2b.1).
        A tunnel grant is never resumed elsewhere: its kill-switch forbids leaving from another
        address, and aborting is the honest answer (§9.2b.4).
        """
        sent = 0
        resumes = 0
        # The object offset the player's first byte corresponds to: zero for a whole-body read, a
        # seek's start for a ranged one. A resume must add it to the forwarded count (§9.2b.5).
        base = _range_start(response.headers)
        expected = _content_length(response.headers)
        host = urlsplit(target).netloc if target else ""
        attempted: list[str | None] = [grant.route] if grant is not None else []
        # A large object on a route that already proved it honours ranges is read over more than
        # one connection when the per-host budget allows it: that is what makes an edge which
        # throttles a single connection playable in real time. A route that resumes after a dead
        # window, or a manifest, or a tunnel, is streamed exactly as before.
        body: MediaResponse | _FanoutBody = response
        extra_fetches = 0
        total = _range_total(response.headers)
        last = _range_last(response.headers)
        # Where this answer stops: the object's end, or the end of the range the player asked for.
        if response.status == 206:
            limit = total if last is None else last + 1
        elif response.status == 200:
            # A full-body 200 has no Content-Range; its Content-Length is the object's length. The
            # edge can still be asked for ranged windows as long as it advertises byte ranges.
            total = _content_length(response.headers)
            limit = total
        else:
            limit = None
        if (
            grant is not None
            and not grant.vpn
            and target
            and (
                response.status == 206
                or (response.status == 200 and _accepts_ranges(response.headers))
            )
            and limit is not None
            and limit - base >= FANOUT_MIN_BYTES
            and not _is_playlist_target(target)
        ):
            extra_fetches = self.limiter.acquire_fetch(host, FANOUT_CONNECTIONS - 1)
            if extra_fetches:
                body = _FanoutBody(
                    self._fetch_for(grant.route, grant.verify_tls),
                    target,
                    self._window_headers(grant, request_headers or {}),
                    start=base,
                    total=limit,
                    connections=1 + extra_fetches,
                    timeout=max(self.timeout_seconds, FANOUT_WINDOW_TIMEOUT_SECONDS),
                )
                # The bytes the player asked for are re-read in windows; this body is not used.
                with suppress(Exception):
                    response.close()
        _relax_body_timeout(response, self._body_timeout())
        try:
            with lease:
                while True:
                    died = False
                    try:
                        data = body.read(CHUNK_BYTES)
                    except Exception:  # noqa: BLE001 - a read that dies is a route that died
                        data, died = b"", True
                    if data:
                        if grant is not None and grant.vpn:
                            self._mark_vpn_use()
                        with self._lock:
                            self._statistics["bytes"] += len(data)
                        sent += len(data)
                        yield data
                        continue
                    stopped = died or (expected is not None and sent < expected)
                    with suppress(Exception):
                        body.close()
                    if stopped and grant is not None and not grant.vpn:
                        # What this route did belongs to the pool: a body that ended early is a
                        # failure of that route for this host, whatever it did at the first byte.
                        self._note(host, grant.route, ok=False)
                    if (
                        not stopped
                        or grant is None
                        or grant.vpn
                        or resumes >= MAX_STREAM_RESUMES
                        or not target
                    ):
                        break
                    resumed = self._resume(
                        grant,
                        target,
                        request_headers or {},
                        base=base,
                        sent=sent,
                        attempted=attempted,
                    )
                    if resumed is None:
                        break
                    response, expected = resumed
                    body = response
                    resumes += 1
        finally:
            with suppress(Exception):
                body.close()
            if extra_fetches:
                self.limiter.release_fetch(host, extra_fetches)

    def _window_headers(
        self, grant: RelayGrant, request_headers: Mapping[str, str]
    ) -> dict[str, str]:
        """The headers one fan-out window is asked with: the grant's, plus the player's own.

        The client's ``Range`` is not among them — every window sets its own — while the metadata
        the stream needs (a referer, an accepted language) travels exactly as the first request
        carried it, or the edge would answer the windows differently from the object's opening.
        """
        headers = dict(grant.headers)
        for name in FORWARDED_REQUEST_HEADERS:
            if name in ("range", "if-range"):
                continue
            value = _header(request_headers, name)
            if value:
                headers[name] = value
        headers.setdefault("Accept-Encoding", "identity")
        return headers

    def stats(self) -> dict:
        with self._lock:
            statistics = dict(self._statistics)
        return {
            "enabled": True,
            "tokens": self.tokens.stats(),
            "streams": self.limiter.stats(),
            "manifests_served": statistics["manifests"],
            "bytes_passed": statistics["bytes"],
        }


__all__ = [
    "CHUNK_BYTES",
    "MAX_MANIFEST_BYTES",
    "RelayEngine",
    "RelayError",
    "RelayGrant",
    "RelayLimiter",
    "RelayTokens",
    "decode_target",
    "encode_target",
    "rewrite_dash",
    "rewrite_hls",
]
