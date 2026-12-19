"""One hardened HTTP client per adapter: conditional GET, a short cache, single-flight, retry with
backoff and a per-host circuit breaker.

Politeness is enforced here rather than in every adapter, so no source module can accidentally
hammer a host. The transport is injectable: tests exercise the retry, cache and breaker logic
without a socket, and CI never touches the network.
"""

from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit, urlunsplit

from krstream.adapters.base import AdapterError

# Never disguise the client: the project name and repository are part of the request.
HONEST_HEADERS = {
    "Accept": "text/html,application/json;q=0.9,*/*;q=0.5",
    "Accept-Language": "ko,en;q=0.8",
}

# 5xx is transient; 429 is not. A rate limiter that just said "slow down" is not helped by asking
# again in the same call — each retry re-arms the refusal and empties the budget the next request
# needs. The breaker counts it, and the caller waits like it does for any other refusal.
RETRYABLE_STATUS = {500, 502, 503, 504}


class FetchError(AdapterError):
    """One request failed after the retries this client is allowed to spend."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class CircuitOpen(FetchError):
    """The per-host breaker is open: the host keeps failing, stop asking for a while."""


@dataclass(frozen=True, slots=True)
class TransportResponse:
    status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    body: str = ""
    # The address the body was finally read from. A rotating front does not die: it answers its
    # own paths with a redirect to the domain serving today, and the marker is then read off that
    # domain. Without it the caller cannot tell a front that serves from one that only forwards.
    url: str = ""


# url, headers, timeout -> response. Injected in tests; the default talks to the network.
Transport = Callable[[str, dict[str, str], int], TransportResponse]


def _urllib_transport(url: str, headers: dict[str, str], timeout: int) -> TransportResponse:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - http(s)
            body = response.read().decode("utf-8", errors="replace")
            return TransportResponse(
                response.status, dict(response.headers), body, response.geturl()
            )
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace") if error.fp else ""
        landed = error.geturl() or url
        return TransportResponse(error.code, dict(error.headers or {}), body, landed)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise FetchError(f"network error: {error}") from error


@dataclass(slots=True)
class _CachedPage:
    body: str
    etag: str | None
    last_modified: str | None
    expires_at: float
    url: str = ""


@dataclass(slots=True)
class _Breaker:
    failures: int = 0
    open_count: int = 0
    opened_at: float | None = None
    open_until: float | None = None
    half_open: bool = False
    last_error: str | None = None

    def state(self) -> str:
        if self.open_until is None:
            return "closed"
        return "half-open" if self.half_open else "open"


class HttpClient:
    """Shared by every adapter, keyed per host so one failing source cannot block another."""

    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: int = 20,
        cache_seconds: int = 600,
        breaker_failures: int = 3,
        breaker_reset_seconds: int = 60,
        max_retries: int = 1,
        transport: Transport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.cache_seconds = cache_seconds
        self.breaker_failures = breaker_failures
        self.breaker_reset_seconds = breaker_reset_seconds
        self.max_retries = max_retries
        self._transport = transport or _urllib_transport
        self._clock = clock
        self._sleep = sleep
        self._cache: dict[str, _CachedPage] = {}
        self._breakers: dict[str, _Breaker] = {}
        self._inflight: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    # -- public -------------------------------------------------------------

    def get(
        self,
        url: str,
        *,
        cache_seconds: int | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> str:
        """Return the decoded body, from cache when it is fresh and single-flight otherwise."""
        return self.get_with_url(url, cache_seconds=cache_seconds, headers=headers)[0]

    def get_with_url(
        self,
        url: str,
        *,
        cache_seconds: int | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> tuple[str, str]:
        """The decoded body and the address it was finally read from, redirects followed.

        Both callers that never care about the landing address keep ``get``. The finder asks this
        one, because a source's own redirect is how it says where it lives now.

        A request with extra headers is never served from cache: the source's answer can depend on
        those headers (a player embed and its source endpoint refuse a request without the referer
        the source itself named), so caching it under the URL alone would mix two answers.
        """
        host = urlsplit(url).netloc
        with self._guard:
            lock = self._inflight.setdefault(url, threading.Lock())
        custom = dict(headers) if headers else None
        with lock:
            now = self._clock()
            ttl = self.cache_seconds if cache_seconds is None else cache_seconds
            if custom is None:
                cached = self._cache.get(url)
                if cached is not None and ttl > 0 and now < cached.expires_at:
                    return cached.body, cached.url or url
            else:
                cached = None
                ttl = 0
            page = self._fetch(
                url,
                host,
                cached,
                ttl,
                now,
                custom_headers=custom,
                cacheable=custom is None,
            )
            return page.body, page.url or url

    def breaker_snapshot(self) -> list[dict]:
        with self._guard:
            items = list(self._breakers.items())
        snapshot = []
        for host, breaker in sorted(items):
            snapshot.append(
                {
                    "host": host,
                    "state": breaker.state(),
                    "failures": breaker.failures,
                    "last_error": breaker.last_error,
                }
            )
        return snapshot

    def clear_cache(self) -> None:
        with self._guard:
            self._cache.clear()

    # -- internals ----------------------------------------------------------

    def _breaker(self, host: str) -> _Breaker:
        with self._guard:
            return self._breakers.setdefault(host, _Breaker())

    def _fetch(
        self,
        url: str,
        host: str,
        cached: _CachedPage | None,
        ttl: int,
        now: float,
        *,
        custom_headers: Mapping[str, str] | None = None,
        cacheable: bool = True,
    ) -> _CachedPage:
        breaker = self._breaker(host)
        self._guard_breaker(breaker, now)
        headers = dict(HONEST_HEADERS, **{"User-Agent": self.user_agent})
        if cached is not None:
            if cached.etag:
                headers["If-None-Match"] = cached.etag
            if cached.last_modified:
                headers["If-Modified-Since"] = cached.last_modified
        if custom_headers:
            headers.update(custom_headers)

        attempt = 0
        while True:
            try:
                response = self._transport(url, headers, self.timeout_seconds)
            except FetchError as error:
                if self._retry(attempt, None):
                    attempt += 1
                    continue
                self._record_failure(breaker, str(error), self._clock())
                raise
            if response.status == 304 and cached is not None:
                cached.expires_at = self._clock() + ttl
                cached.url = response.url or cached.url
                self._record_success(breaker)
                return cached
            if 200 <= response.status < 300:
                page = _CachedPage(
                    body=response.body,
                    etag=response.headers.get("ETag"),
                    last_modified=response.headers.get("Last-Modified"),
                    expires_at=self._clock() + ttl,
                    url=response.url,
                )
                if cacheable:
                    with self._guard:
                        self._cache[url] = page
                self._record_success(breaker)
                return page
            if self._retry(attempt, response.status):
                attempt += 1
                continue
            # A 4xx (except an auth refusal or a rate limiter's "slow down") is an answer from a
            # healthy host, not a host failure: a page past the end of an archive (400/404) must
            # neither open the circuit nor send the finder looking for a moved front.
            if _breaker_failure(response.status):
                self._record_failure(breaker, f"HTTP {response.status}", self._clock())
            raise FetchError(f"HTTP {response.status}", status=response.status)

    def _retry(self, attempt: int, status: int | None) -> bool:
        if attempt >= self.max_retries:
            return False
        if status is not None and status not in RETRYABLE_STATUS:
            return False
        self._sleep(min(2.0**attempt, 4.0))
        return True

    def _guard_breaker(self, breaker: _Breaker, now: float) -> None:
        """Refuse the request while open; allow one probe after the cooldown."""
        if breaker.open_until is None:
            return
        if now < breaker.open_until:
            remaining = int(breaker.open_until - now)
            raise CircuitOpen(f"circuit open for another {remaining}s")
        breaker.half_open = True

    def _record_success(self, breaker: _Breaker) -> None:
        breaker.failures = 0
        breaker.open_count = 0
        breaker.opened_at = None
        breaker.open_until = None
        breaker.half_open = False
        breaker.last_error = None

    def _record_failure(self, breaker: _Breaker, message: str, now: float) -> None:
        breaker.failures += 1
        breaker.last_error = message
        if breaker.half_open or breaker.failures >= self.breaker_failures:
            breaker.open_count += 1
            cooldown = min(
                self.breaker_reset_seconds * (2 ** (breaker.open_count - 1)),
                15 * 60,
            )
            breaker.opened_at = now
            breaker.open_until = now + cooldown
            breaker.half_open = False


def make_fetcher(
    client: HttpClient,
    *,
    on_moved: Callable[[str, str], str] | None = None,
) -> Callable[..., str]:
    """The callable adapters receive, so they never see the client itself.

    ``fresh=True`` bypasses the cache for one request: a source asked again for an address must
    answer from its own pages, never from the body the refused address came out of.

    ``on_moved`` is told the requested and the landed address whenever a page answered from
    another host, and answers with the address the finder kept (or an empty string). A rotating
    front does not stop answering: it forwards every path to the domain serving today, so the
    body read through it is the *new* host's front page, not the page that was asked for. When
    the finder has proved the landed host, the same path is read there once, and the caller gets
    the page it wanted instead of a redirect's landing page.
    """

    def fetch(
        url: str,
        *,
        fresh: bool = False,
        headers: Mapping[str, str] | None = None,
    ) -> str:
        custom = dict(headers) if headers else None
        body, landed = client.get_with_url(
            url,
            cache_seconds=0 if fresh or custom else None,
            headers=custom,
        )
        if on_moved is None or _registrable_host(landed) == _registrable_host(url):
            return body
        moved = on_moved(url, landed)
        if not moved:
            return body
        parts, base = urlsplit(url), urlsplit(moved)
        target = urlunsplit((base.scheme, base.netloc, parts.path, parts.query, ""))
        try:
            retried, retried_landed = client.get_with_url(target, cache_seconds=0, headers=custom)
        except AdapterError:
            return body
        if _registrable_host(retried_landed) == _registrable_host(moved):
            return retried
        return body

    return fetch


def make_url_fetcher(client: HttpClient) -> Callable[[str], tuple[str, str]]:
    """Body and landing address, uncached: the page test of a moving front must be live."""

    def fetch(url: str) -> tuple[str, str]:
        return client.get_with_url(url, cache_seconds=0)

    return fetch


def _breaker_failure(status: int) -> bool:
    """Whether a final HTTP status says the host is failing rather than answering a refusal."""
    return status >= 500 or status in (401, 403, 429)


def _registrable_host(url: str) -> str:
    value = urlsplit(url).netloc.split("@")[-1].split(":")[0].lower()
    return value[4:] if value.startswith("www.") else value


def redact(text: str | None) -> str | None:
    """Strip anything URL-shaped from a string bound for logs or ``/v1/health``."""
    if not text:
        return text
    words = []
    for word in text.split():
        if word.startswith(("http://", "https://", "//")):
            words.append("<url>")
        else:
            words.append(word)
    return " ".join(words)


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()
