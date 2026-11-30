"""The router: one media request, a ladder of routes, the first answer wins.

When a media edge refuses this network, the refusal is about where the request comes from — nothing
else. So the service keeps a list of routes to try, in order, and moves down it until one answers:

1. **direct** — cheapest and best when it works. Once a host has refused a direct request, direct
   is skipped for that host for a while, so a lane that cannot be reached directly does not pay for
   the refusal on every segment.
2. **the operator's proxy** — ``KRSTREAM_MEDIA_PROXY_URL``, when one is set: an explicit decision
   comes first.
3. **the sticky route** — the proxy that last worked for this host, while it keeps working. A media
   session is usually bound to the exit address that fetched it, so the same route is kept for a
   host for as long as it answers.
4. **the pool** — candidates ranked by what the service already knows: proxies that worked for this
   host, then proxies in an answering region, then the best record and the lowest latency.

Every outcome is fed back: a success makes a proxy the sticky route for that host, a failure counts
against it (a few in a row ban it for a while, see :mod:`krstream.proxypool`). The router never
silently falls back to a cached page or a stored file — when every route fails, the request fails
loudly, with the list of what was tried.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from krstream.mediaproxy import MediaProxyError, MediaResponse, RawTransport, _default_transport
from krstream.proxypool import ProxyPool, utcnow

# How long a host stays on the route that worked, without re-walking the ladder from the top.
STICKY_SECONDS = 90

# After a refused direct request for a host, how long direct is skipped for that host.
DIRECT_COOLDOWN_SECONDS = 900

# The operator's own proxy gets the same treatment as a pool member: a few failures in a row and it
# steps aside for a while, so a stale static proxy cannot block the pool behind it.
STATIC_FAILURES_BEFORE_REST = 3
STATIC_REST_MINUTES = 10

# An attempt that has not answered in this many seconds is a failed attempt: a proxy that cannot
# return headers quickly is not going to carry a segment either.
MIN_ATTEMPT_SECONDS = 4


@dataclass(frozen=True, slots=True)
class Route:
    """One thing to try: the direct fetch, or a proxy address to send it through."""

    label: str
    address: str | None = None

    @property
    def proxy(self) -> str | None:
        return f"http://{self.address}" if self.address else None

    def describe(self) -> str:
        return self.label if self.address is None else f"{self.label} {self.address}"


class ProxyRouter:
    """Routes one media request at a time, learns from the answer, and never gives up quietly."""

    def __init__(
        self,
        pool: ProxyPool,
        *,
        static_proxy: str | None = None,
        attempts: int = 8,
        direct_timeout_seconds: int = 20,
        attempt_timeout_seconds: int = 6,
        deadline_seconds: int = 20,
        transport_for: Callable[[str | None], RawTransport] = _default_transport,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.pool = pool
        self.static_proxy = static_proxy
        self.attempts = max(1, attempts)
        self.direct_timeout_seconds = direct_timeout_seconds
        self.attempt_timeout_seconds = max(MIN_ATTEMPT_SECONDS, attempt_timeout_seconds)
        self.deadline_seconds = max(5, deadline_seconds)
        self._transport_for = transport_for
        self._clock = clock
        self._lock = threading.Lock()
        self._direct_refused: dict[str, datetime] = {}
        self._static_failures = 0
        self._static_rest_until: datetime | None = None
        self._transports: dict[str | None, RawTransport] = {}
        self._statistics = {"requests": 0, "routed": 0, "failed": 0, "attempts": 0}

    @property
    def enabled(self) -> bool:
        """Configured to route: the operator's proxy, or the pool."""
        return bool(self.static_proxy) or self.pool.limit > 0

    # -- the ladder ---------------------------------------------------------

    def plan(self, host: str) -> list[Route]:
        """What would be tried for this host, in order, right now."""
        now = self._clock()
        plan: list[Route] = []
        seen: set[str | None] = set()

        def add(route: Route) -> None:
            if route.address in seen:
                return
            seen.add(route.address)
            plan.append(route)

        if not self._direct_refused_now(host, now):
            add(Route("direct"))
        if self.static_proxy and not self._static_resting(now):
            add(Route("static", _address_of(self.static_proxy)))
        sticky = self.pool.sticky(host)
        if sticky is not None:
            add(Route("sticky", sticky.address))
        for entry in self.pool.candidates(host, limit=self.attempts):
            add(Route("pool", entry.address))
        return plan

    # -- one request --------------------------------------------------------

    def fetch(
        self,
        url: str,
        headers: Mapping[str, str],
        *,
        host: str | None = None,
    ) -> MediaResponse:
        """Fetch a media address through the first route that answers, or fail loudly."""
        host = host or urlsplit(url).netloc
        started = time.monotonic()
        tried: list[str] = []
        # A route that failed during this request is not asked twice: one request, one verdict.
        excluded: set[str | None] = set()

        fresh = self._fresh_route(host)
        if fresh is not None:
            try:
                return self._attempt(fresh, url, headers, self.direct_timeout_seconds, host)
            except MediaProxyError as error:
                tried.append(f"{fresh.describe()}: {error}")
                excluded.add(fresh.address)

        for route in self.plan(host)[: self.attempts]:
            if route.address in excluded:
                continue
            if time.monotonic() - started > self.deadline_seconds:
                tried.append("deadline reached")
                break
            timeout = (
                self.direct_timeout_seconds
                if route.address is None
                else self.attempt_timeout_seconds
            )
            try:
                response = self._attempt(route, url, headers, timeout, host)
            except MediaProxyError as error:
                tried.append(f"{route.describe()}: {error}")
                continue
            self._note_ok(route, host, started)
            return response

        with self._lock:
            self._statistics["failed"] += 1
        summary = "; ".join(tried) or "no route available"
        raise MediaProxyError(f"no route carried the stream ({summary})")

    def _attempt(
        self,
        route: Route,
        url: str,
        headers: Mapping[str, str],
        timeout: int,
        host: str,
    ) -> MediaResponse:
        with self._lock:
            self._statistics["attempts"] += 1
        transport = self._transport(route.proxy)
        try:
            response = transport(url, dict(headers), timeout)
        except MediaProxyError as error:
            self._note_failure(route, host, refused=False)
            raise MediaProxyError(str(error)) from error
        except Exception as error:  # noqa: BLE001 - any transport failure is a failed attempt
            self._note_failure(route, host, refused=False)
            raise MediaProxyError(f"{type(error).__name__}: {error}") from error
        if response.status < 400:
            return response
        body = response.read(2048)
        response.close()
        detail = f"HTTP {response.status}"
        if body and b"<" not in body[:200]:
            detail += f" {body[:80].decode('utf-8', 'replace')}"
        self._note_failure(route, host, refused=response.status in (403, 451))
        raise MediaProxyError(detail)

    # -- learning -----------------------------------------------------------

    def _transport(self, proxy: str | None) -> RawTransport:
        with self._lock:
            transport = self._transports.get(proxy)
            if transport is None:
                transport = self._transport_for(proxy)
                self._transports[proxy] = transport
            return transport

    def _note_ok(self, route: Route, host: str, started: float) -> None:
        latency_ms = int((time.monotonic() - started) * 1000)
        if route.address is not None:
            self.pool.note_success(route.address, host, latency_ms)
        if route.label == "static":
            with self._lock:
                self._static_failures = 0
        with self._lock:
            self._statistics["requests"] += 1
            if route.address is not None:
                self._statistics["routed"] += 1

    def _note_failure(self, route: Route, host: str | None, *, refused: bool) -> None:
        now = self._clock()
        if route.address is None:
            if refused and host:
                with self._lock:
                    self._direct_refused[host] = now + timedelta(seconds=DIRECT_COOLDOWN_SECONDS)
            return
        if host:
            self.pool.note_failure(route.address, host)
        if route.label == "static":
            with self._lock:
                self._static_failures += 1
                if self._static_failures >= STATIC_FAILURES_BEFORE_REST:
                    self._static_rest_until = now + timedelta(minutes=STATIC_REST_MINUTES)
                    self._static_failures = 0

    def _fresh_route(self, host: str) -> Route | None:
        """The sticky route, while it is fresh enough to skip the ladder for a plain fast path."""
        sticky = self.pool.sticky(host)
        if sticky is None:
            return None
        memory = self.pool.host_memory(sticky.address, host)
        if memory is None or memory.last_ok_at is None:
            return None
        if (self._clock() - memory.last_ok_at).total_seconds() > STICKY_SECONDS:
            return None
        return Route("sticky", sticky.address)

    def _direct_refused_now(self, host: str, now: datetime) -> bool:
        with self._lock:
            until = self._direct_refused.get(host)
            if until is None:
                return False
            if until <= now:
                del self._direct_refused[host]
                return False
            return True

    def _static_resting(self, now: datetime) -> bool:
        with self._lock:
            until = self._static_rest_until
            if until is None:
                return False
            if until <= now:
                self._static_rest_until = None
                return False
            return True

    # -- reporting ----------------------------------------------------------

    def stats(self, *, hosts: tuple[str, ...] = ()) -> dict:
        with self._lock:
            statistics = dict(self._statistics)
            direct_refused = {host: _iso(until) for host, until in self._direct_refused.items()}
        return {
            "enabled": self.enabled,
            "static_proxy": bool(self.static_proxy),
            "attempts_per_request": self.attempts,
            "requests": statistics["requests"],
            "routed": statistics["routed"],
            "failed": statistics["failed"],
            "attempts": statistics["attempts"],
            "direct_refused": direct_refused,
            "pool": self.pool.stats(hosts=hosts),
        }


def _address_of(proxy_url: str) -> str:
    parts = urlsplit(proxy_url)
    return parts.netloc or proxy_url


def _iso(moment: datetime) -> str:
    from datetime import UTC

    return moment.astimezone(UTC).replace(microsecond=0).isoformat()
