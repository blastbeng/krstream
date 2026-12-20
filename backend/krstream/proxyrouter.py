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

One obstacle is not about the route at all: an origin whose certificate has expired or is otherwise
unverifiable. Every route then fails identically, and counting that against the proxy would empty a
working pool. So a certificate failure is counted against nobody, and — with
``KRSTREAM_MEDIA_TLS_VERIFY=auto`` — the same ladder is walked a second time without verification,
because the media lane carries the source's own public video and no credential. Once a host needs
that, the service remembers it for a while and starts there, so segments do not pay for a failed
handshake each time.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlsplit

from krstream.mediaproxy import (
    MediaProxyError,
    MediaResponse,
    RawTransport,
    _default_transport,
    is_tls_verification_error,
)
from krstream.proxypool import ProxyPool, utcnow

# How long a host stays on the route that worked, without re-walking the ladder from the top.
STICKY_SECONDS = 90

# How old a host's proof may be before a hand-off stops trusting it. A free proxy can die without
# ever being asked again by us, and a client that is told a dead address waits out its own timeout
# before asking for the next one — so an address is only named on recent memory, and a hand-off with
# none re-learns from the pool's ranking instead of repeating an old guess. A session that keeps
# playing refreshes the proof on every reported outcome, so this window only bites idle hosts.
HANDOFF_SECONDS = 900

# How long a hand-off probe may take before the answer is "nothing proved, offer the ranking".
# A free proxy does not answer quickly: measured on the box, the addresses that actually carried
# dotoritv's manifest and segments took 7.9 s and 9.9 s to the first byte of a 281-byte playlist and
# a 23 KB variant. A budget under ten seconds therefore proved nothing, the ladder then handed the
# client addresses nobody had asked, and the click died on eight 502s while a working route sat in
# the pool (§9.2b.2, §18). The budget is what a slow-but-real route needs.
HANDOFF_PROBE_SECONDS = 12

# When the ladder proves nothing, the click sweeps a wider slice of the pool before it answers: a
# free proxy dies within minutes, so the route that carries this host today is often one the ladder
# never named. The sweep is bounded by time, not by a candidate count, because a click is a click.
SWEEP_SECONDS = 18
# The whole click-time probe, ladder and sweep together, is bounded: the player asks this service
# with its own timeout (the add-on's default is 60 s), and a probe that spends it all turns a
# refusal into a timeout the user reads as a broken service. A route either answers inside this
# window or the click is answered with the honest refusal. Ten seconds of per-route patience for
# slow free proxies costs ladder waves, so the window grew with the probe budget and still leaves
# the client its own margin.
HANDOFF_TOTAL_SECONDS = 40
# Pool entries the sweep re-asks: the pool's ranking is a cache, and a stale cache must not eat the
# click's whole budget before the fresh lists are reached.
SWEEP_POOL_CANDIDATES = 12
# One sweep attempt is a cheap question, so it is given less time than a ladder attempt: more
# candidates fit in the same seconds, which is what the hit rate of a free-proxy list needs.
SWEEP_ATTEMPT_SECONDS = 6
# How many fresh candidates the sweep asks for, in parallel, per wave.
SWEEP_WORKERS = 12

# After a probe that proved nothing, how long this host is spared another one. A pool that is empty
# for a host must not cost every click eight seconds, and the background discovery is what refills it.
HANDOFF_PROBE_COOLDOWN = 120

# How long a proof answers the next hand-off without asking again. Short enough that a route that
# died since is noticed quickly, long enough that browsing a series does not probe on every click.
PROVEN_SECONDS = 120

# How long a host that needed an unverified certificate is remembered as such. Long enough that a
# media session never starts over, short enough that a repaired certificate is verified again soon.
TLS_RELAXED_SECONDS = 6 * 3600

# A proxy that answers a manifest and then trickles the media is the failure this exists for: the
# click-time probe used to read four kilobytes, which every rate-limited proxy can deliver. A route
# is now asked for a real piece of the stream and must keep up while it arrives.
CONFIRM_BYTES = 256 * 1024
CONFIRM_MIN_BYTES = 128 * 1024
CONFIRM_CHUNK = 64 * 1024
# Below this a route is too slow to play from, whichever way the answer ended. A route that delivers
# a burst and then trickles is exactly the failure this floor exists to catch, so the floor applies
# to the full read as well as to an answer that ended on its own.
CONFIRM_BYTES_PER_SECOND = 32 * 1024
# An answer that ends on its own is a segment: a few kilobytes is not a segment, it is a dribble.
CONFIRM_MIN_TAIL_BYTES = 32 * 1024

TLS_VERIFY_MODES = ("auto", "strict", "off")

# After a refused direct request for a host, how long direct is skipped for that host.
DIRECT_COOLDOWN_SECONDS = 900

# The operator's own proxy gets the same treatment as a pool member: a few failures in a row and it
# steps aside for a while, so a stale static proxy cannot block the pool behind it.
STATIC_FAILURES_BEFORE_REST = 3
STATIC_REST_MINUTES = 10

# An attempt that has not answered in this many seconds is a failed attempt: a proxy that cannot
# return headers quickly is not going to carry a segment either.
MIN_ATTEMPT_SECONDS = 4

# How many times the sticky route is asked for one request. A media session is bound to the exit
# address that fetched its playlist, so a stall there is worth one more try before the ladder gives
# the segment to an address the source will refuse.
STICKY_ATTEMPTS = 2


@dataclass(frozen=True, slots=True)
class Route:
    """One thing to try: the direct fetch, or a proxy address to send it through."""

    label: str
    address: str | None = None
    # How the proxy is dialled. Most of the free pool in the regions a media edge answers for speaks
    # SOCKS and nothing else, so the protocol is part of the route: an address is only usable with
    # the scheme it was found under (§9.2b.3).
    scheme: str = "http"

    @property
    def key(self) -> tuple[str, str | None]:
        """The identity of a route: the same address under another protocol is another route."""
        return (self.scheme, self.address)

    @property
    def proxy(self) -> str | None:
        return f"{self.scheme}://{self.address}" if self.address else None

    def describe(self) -> str:
        return self.label if self.address is None else f"{self.label} {self.address}"

    def hint(self) -> dict[str, object] | None:
        """This route as a client would name it in its own proxy settings, or nothing if it cannot.

        A player's own proxy settings speak HTTP only, so a SOCKS route is never handed out: it is
        consumed in-container by the relay, which is where the pool actually lives (§9.2b.3).
        """
        if not self.address or self.scheme != "http":
            return None
        host, _, port = self.address.rpartition(":")
        if not host or not port.isdigit():
            return None
        return {"host": host, "port": int(port), "type": "http"}


@dataclass(frozen=True, slots=True)
class _Outcome:
    """One attempt: an answer, a failure, or a certificate the box will not verify."""

    index: int
    started: float
    relaxed: bool
    response: MediaResponse | None = None
    detail: str = ""

    @property
    def certificate(self) -> bool:
        return self.response is None and is_tls_verification_error(self.detail)

    @property
    def refused(self) -> bool:
        """Whether the route answered with a refusal rather than failing to answer at all."""
        return self.detail.startswith("HTTP ")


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
        tls_verify: str = "auto",
        parallel: int = 3,
        transport_for: Callable[[str | None, bool], RawTransport] = _default_transport,
        clock: Callable[[], datetime] = utcnow,
        fresh: Callable[[], Sequence[str]] | None = None,
    ) -> None:
        self.pool = pool
        # Where new candidate addresses come from when the pool cannot carry a host: the same lists
        # the discovery cycle reads, asked at click time. Free proxies die faster than any cycle can
        # follow, so the pool is a cache of candidates, and this is the refresh behind it.
        self._fresh = fresh
        self.static_proxy = static_proxy
        self.attempts = max(1, attempts)
        self.parallel = max(1, parallel)
        self.direct_timeout_seconds = direct_timeout_seconds
        self.attempt_timeout_seconds = max(MIN_ATTEMPT_SECONDS, attempt_timeout_seconds)
        self.deadline_seconds = max(5, deadline_seconds)
        self.tls_verify = tls_verify if tls_verify in TLS_VERIFY_MODES else "auto"
        self._transport_for = transport_for
        self._clock = clock
        self._lock = threading.Lock()
        self._direct_refused: dict[str, datetime] = {}
        self._probe_failed_until: dict[str, datetime] = {}
        self._proved: dict[str, tuple[Route, datetime]] = {}
        # What the source itself said when the last probe for a host found no route. A refusal from
        # the origin (``HTTP 403``) is a different fact from a pool with nothing left, and it is the
        # one the API can state when a click finds nothing to play.
        self._refusal: dict[str, tuple[str, datetime]] = {}
        self._static_failures = 0
        self._static_rest_until: datetime | None = None
        self._tls_relaxed: dict[str, datetime] = {}
        self._transports: dict[tuple[str | None, bool], RawTransport] = {}
        self._statistics = {
            "requests": 0,
            "routed": 0,
            "failed": 0,
            "attempts": 0,
            "unverified": 0,
        }

    @property
    def enabled(self) -> bool:
        """Configured to route: the operator's proxy, or the pool."""
        return bool(self.static_proxy) or self.pool.limit > 0

    # -- the ladder ---------------------------------------------------------

    def plan(self, host: str) -> list[Route]:
        """What would be tried for this host, in order, right now."""
        now = self._clock()
        plan: list[Route] = []
        seen: set[tuple[str, str | None]] = set()

        def add(route: Route) -> None:
            if route.key in seen:
                return
            seen.add(route.key)
            plan.append(route)

        if not self._direct_refused_now(host, now):
            add(Route("direct"))
        if self.static_proxy and not self._static_resting(now):
            add(_route_of(self.static_proxy, "static"))
        sticky = self.pool.sticky(host, max_age_seconds=HANDOFF_SECONDS)
        if sticky is not None:
            add(Route("sticky", sticky.address, sticky.scheme))
        for entry in self.pool.candidates(host, limit=self.attempts):
            add(Route("pool", entry.address, entry.scheme))
        return plan

    def handed(self, host: str) -> list[Route]:
        """Routes that may be named to a client without a fresh probe (§9.2b.1).

        An explicit operator proxy is configuration and is kept; everything else must carry a
        recent success for this exact media host. A ranked pool candidate nobody has proved is a
        guess, and handing it first spends the player's start window on a 5XX before the ladder
        reaches a route that can actually carry bytes.
        """
        now = self._clock()
        routes: list[Route] = []
        seen: set[tuple[str, str | None]] = set()

        def add(route: Route) -> None:
            if route.key in seen:
                return
            seen.add(route.key)
            routes.append(route)

        if self.static_proxy and not self._static_resting(now):
            add(_route_of(self.static_proxy, "static"))
        sticky = self.pool.sticky(host, max_age_seconds=HANDOFF_SECONDS)
        if sticky is not None:
            add(Route("sticky", sticky.address, sticky.scheme))
        for entry in self.pool.proven(host, max_age_seconds=HANDOFF_SECONDS, limit=self.attempts):
            add(Route("pool", entry.address, entry.scheme))
        return routes

    def handoff(
        self,
        host: str,
        url: str,
        headers: Mapping[str, str],
    ) -> Route | None:
        """The route to name for this address, proven now when nothing recent proves it.

        The way the client starts is decided by a request, not by a ranking: when nothing recent
        proves a route, the ladder is walked once — the source directly, then the routes that could
        carry it — and the route that answered is named first. That request also settles what no
        client could settle on its own: a source that refuses this network outright (direct is then
        skipped for this host while the refusal lasts) and a source whose certificate this box will
        not verify (every later answer then tells the player to skip that check, because the media
        lane carries the source's own public video and no credential).

        A configured proxy and a sticky route with a recent success are an explicit decision, so
        they are named without asking. A proof answers the following clicks for ``PROVEN_SECONDS``,
        and a probe that found nothing rests for ``HANDOFF_PROBE_COOLDOWN``: a click costs at most
        one small request, never one per way to play.
        """
        plan = self.plan(host)
        if not plan:
            return None
        now = self._clock()
        with self._lock:
            proved = self._proved.get(host)
            if proved is not None:
                route, until = proved
                if until > now and any(item.key == route.key for item in plan):
                    return route
                if until <= now:
                    del self._proved[host]
            first = plan[0]
            if first.address is not None and first.label in ("static", "sticky"):
                return first
            until = self._probe_failed_until.get(host)
            if until is not None and until > now:
                return None
        deadline = time.monotonic() + HANDOFF_TOTAL_SECONDS
        try:
            route, response = self.fetch_with_route(
                url, headers, host=host, deadline_seconds=HANDOFF_PROBE_SECONDS
            )
        except MediaProxyError:
            # The ladder is short on purpose: it names the routes worth trying first, not every one
            # the pool holds. A click that finds nothing there sweeps the rest of the pool before it
            # gives up, because a free proxy dies within minutes and today's route for this host is
            # often one the ladder never reached.
            route = self._sweep(host, url, headers, deadline=deadline)
            if route is None:
                with self._lock:
                    self._probe_failed_until[host] = now + timedelta(seconds=HANDOFF_PROBE_COOLDOWN)
                    self._proved.pop(host, None)
                return None
            with self._lock:
                self._probe_failed_until.pop(host, None)
                self._proved[host] = (route, now + timedelta(seconds=PROVEN_SECONDS))
            return route
        if not self._confirm(route, url, headers, response):
            self._note_failure(route, host, refused=False)
            route = self._sweep(host, url, headers, deadline=deadline)
            if route is None:
                with self._lock:
                    self._probe_failed_until[host] = now + timedelta(seconds=HANDOFF_PROBE_COOLDOWN)
                    self._proved.pop(host, None)
                return None
        with self._lock:
            self._probe_failed_until.pop(host, None)
            self._proved[host] = (route, now + timedelta(seconds=PROVEN_SECONDS))
        return route

    def _confirm(self, route: Route, url: str, headers: Mapping[str, str], response) -> bool:
        """Ask the same route for the next thing the player will ask for, and for real media.

        A free proxy answers one request and drops the next often enough that a single answer is not
        proof of a route: the player fetches a playlist and then a variant or a segment, and a route
        that cannot do the second request never plays. So a route that answered a playlist is asked
        for the first address the playlist names, through the same route, before it is named to a
        client.

        Answering is not enough either: a proxy that rate-limits after a while delivers a few
        kilobytes and then trickles, which is exactly the route that hands the user a frozen picture
        minutes later. The body that should be media is therefore read as a real piece of the
        stream, and the route must keep up while it arrives.
        """
        host = urlsplit(url).netloc
        started = time.monotonic()
        try:
            body = response.read(4096)
        except Exception:  # noqa: BLE001 - a route that cannot answer is not a route
            with suppress(Exception):
                response.close()
            return False
        if not body:
            with suppress(Exception):
                response.close()
            return False
        if not body.startswith(b"#EXTM3U"):
            return self._enough_media(body, response, started, route, host)
        with suppress(Exception):
            response.close()
        # A master playlist points at a variant, a variant points at segments: the player follows
        # both. Two hops are asked for, through the same route, because that is the shape of the
        # request a playlist actually costs — a proxy that carries one connection and drops the
        # next is exactly the route that plays for a second and then dies.
        current = url
        for _hop in range(2):
            next_url = ""
            for line in body.decode("utf-8", "replace").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    next_url = urljoin(current, line)
                    break
            if not next_url:
                return True
            started = time.monotonic()
            try:
                outcome = self._run(
                    0,
                    route,
                    next_url,
                    dict(headers),
                    host,
                    False,
                    note=False,
                    # The same patience the ladder just gave this route: a variant playlist that
                    # takes ten seconds to arrive is a working route on a free proxy, and reading it
                    # on the sweep's cheaper clock proved nothing and cost the route its host proof.
                    timeout=HANDOFF_PROBE_SECONDS,
                )
            except Exception:  # noqa: BLE001 - anything that fails here is a route that did not answer
                return False
            if outcome.response is None:
                self._note_failure(
                    route,
                    host,
                    refused=False,
                    conclusive=not _looks_like_timeout(outcome.detail),
                )
                return False
            try:
                body = outcome.response.read(4096)
            except Exception:  # noqa: BLE001 - a route that cannot answer is not a route
                outcome.response.close()
                return False
            if not body:
                outcome.response.close()
                return False
            if not body.startswith(b"#EXTM3U"):
                return self._enough_media(body, outcome.response, started, route, host)
            outcome.response.close()
            current = next_url
        self._note_ok(route, host, started)
        return True

    def _enough_media(self, body: bytes, response, started: float, route: Route, host: str) -> bool:
        """Whether a route delivered a usable piece of the stream, not just its first bytes.

        The player reads this same media next, so the question is the one the player will ask: can
        this route carry a real chunk at a usable rate? A body that ends earlier than the target is
        accepted on the smaller minimum, but the rate is asked of both paths — it is the only part of
        this measurement that predicts what a two-hour playback does, so it is also the part that may
        not be thrown away.
        """
        payload = len(body)
        ended = False
        try:
            while payload < CONFIRM_BYTES:
                if response is None:
                    ended = True
                    break
                chunk = response.read(CONFIRM_CHUNK)
                if not chunk:
                    ended = True
                    break
                payload += len(chunk)
        except Exception:  # noqa: BLE001 - a read that dies is the rate-limited route this catches
            ended = True
        finally:
            if response is not None:
                with suppress(Exception):
                    response.close()
        elapsed = max(time.monotonic() - started, 0.001)
        rate = payload / elapsed
        enough = payload >= CONFIRM_MIN_BYTES or (ended and payload >= CONFIRM_MIN_TAIL_BYTES)
        if not enough or rate < CONFIRM_BYTES_PER_SECOND:
            return False
        # The rate is the verdict, not a detail of it: the box has plenty of routes that answer a
        # probe with a burst and then trickle, and those are precisely the ones that freeze the
        # picture a minute later. A route is only proved when it kept up while it arrived, and what
        # it kept up at is what the pool is told.
        self._note_ok(route, host, started, rate_bps=rate)
        return True

    def _sweep(
        self,
        host: str,
        url: str,
        headers: Mapping[str, str],
        *,
        deadline: float | None = None,
    ) -> Route | None:
        """Ask the rest of the pool, in windows, until one route carries the stream or time is up.

        Only routes the ladder did not already ask are tried, so no address is probed twice for one
        click. The first window that answers wins, and every outcome is counted: a route that failed
        here is a strike for the pool, which is what keeps a dead proxy out of the next click. The
        click has one budget for the ladder and the sweep together; ``deadline`` is that budget's end.
        """
        asked = {route.key for route in self._ladder(host)}
        found: list[Route] = [
            Route("pool", entry.address, entry.scheme)
            for entry in self.pool.candidates(host, limit=SWEEP_POOL_CANDIDATES)
        ]
        if self._fresh is not None:
            with suppress(Exception):  # a list being down is not a failed click
                found.extend(
                    route
                    for route in (_route_from_url(value) for value in self._fresh())
                    if route is not None
                )
        plan: list[Route] = []
        seen = set(asked)
        for route in found:
            if route.key in seen:
                continue
            seen.add(route.key)
            plan.append(route)
        if not plan:
            return None
        workers = max(6, SWEEP_WORKERS)
        started = time.monotonic()
        limit = (
            started + SWEEP_SECONDS if deadline is None else min(started + SWEEP_SECONDS, deadline)
        )
        position = 0
        while position < len(plan) and time.monotonic() <= limit:
            window = list(enumerate(plan))[position : position + workers]
            position += len(window)
            with ThreadPoolExecutor(max_workers=len(window)) as pool:
                outcomes = list(
                    pool.map(
                        lambda pair: self._run(
                            pair[0],
                            pair[1],
                            url,
                            dict(headers),
                            host,
                            False,
                            timeout=SWEEP_ATTEMPT_SECONDS,
                        ),
                        window,
                    )
                )
            winner = next(
                (
                    (pair, outcome)
                    for pair, outcome in zip(window, outcomes, strict=False)
                    if outcome.response
                ),
                None,
            )
            if winner is not None:
                for pair, outcome in zip(window, outcomes, strict=False):
                    route = pair[1]
                    if outcome.response is None:
                        continue
                    if self._confirm(route, url, headers, outcome.response):
                        self._note_ok(route, host, outcome.started)
                        return route
                return None
        return None

    def note_outcome(self, host: str, address: str, *, ok: bool) -> bool:
        """Record what the client saw on a handed-off route, or refuse an address we never named.

        The pool only learns from outcomes it can attribute, so the address has to be one it knows;
        an unknown one is reported as not recorded instead of being added on a client's word.
        """
        entry = self.pool.get(address)
        if entry is None:
            return False
        if ok:
            self.pool.note_success(address, host)
            with self._lock:
                self._static_rest_until = None
                # The player just proved this route for this host: the next hand-off names it
                # without spending another probe.
                self._proved[host] = (
                    Route("sticky", address, entry.scheme),
                    self._clock() + timedelta(seconds=PROVEN_SECONDS),
                )
        else:
            self.pool.note_failure(address, host)
            with self._lock:
                proved = self._proved.get(host)
                if proved is not None and proved[0].address == address:
                    del self._proved[host]
        return True

    def note_direct_refusal(self, host: str) -> None:
        """The origin refused this network on our own egress: skip direct for a while.

        The relay learns the same verdict as a click: a 403 on a route that is *us* is not a dead
        proxy to ban but a statement about our address, and the next plan must not offer direct
        again until the cooldown passes (§9.2b.2).
        """
        with self._lock:
            self._direct_refused[host] = self._clock() + timedelta(seconds=DIRECT_COOLDOWN_SECONDS)

    def refusal(self, host: str, *, seconds: int = 900) -> str | None:
        """What the source itself answered for this host, while that verdict is still recent.

        ``direct: HTTP 403`` is the answer that says the source's own media host refused this
        network; ``direct: timeout`` says only that nothing answered in time. It is kept until the
        origin answers again, and the API states it when a click finds nothing to play, so a blocked
        lane is never mistaken for a broken service.
        """
        with self._lock:
            recorded = self._refusal.get(host)
        if recorded is None:
            return None
        reason, at = recorded
        if self._clock() - at > timedelta(seconds=seconds):
            return None
        return reason

    # -- one request --------------------------------------------------------

    def fetch(
        self,
        url: str,
        headers: Mapping[str, str],
        *,
        host: str | None = None,
        deadline_seconds: float | None = None,
    ) -> MediaResponse:
        """Fetch a media address through the first route that answers, or fail loudly."""
        _, response = self.fetch_with_route(
            url, headers, host=host, deadline_seconds=deadline_seconds
        )
        return response

    def fetch_with_route(
        self,
        url: str,
        headers: Mapping[str, str],
        *,
        host: str | None = None,
        deadline_seconds: float | None = None,
    ) -> tuple[Route, MediaResponse]:
        """The same fetch, also naming the route that carried it.

        Used to prove a hand-off route: the body is closed at once, so only a manifest's first
        answer is ever read, and what the service learns is which address the client can use.
        """
        host = host or urlsplit(url).netloc
        deadline = self.deadline_seconds if deadline_seconds is None else max(5, deadline_seconds)
        plan = self._ladder(host)
        # A route that failed during this request is not asked twice: one request, one verdict. A
        # certificate failure is the exception — it is not this route's verdict, so the route stays
        # pending for the pass that speaks without verification.
        verdicts: dict[int, str] = {}
        pending = list(range(len(plan)))
        certificate_obstacle = False
        passes = self._tls_passes(host)
        last_pass = len(passes) - 1

        for index_of_pass, relaxed in enumerate(passes):
            # Each pass gets the deadline afresh: the second one exists because the first hit an
            # obstacle that had nothing to do with the routes it tried.
            started = time.monotonic()
            postponed: list[int] = []
            answer: _Outcome | None = None

            # Direct first, then the route this host already answered on, each on its own: the cheap
            # route when it works, and no parallel handshakes for a media session that is healthy.
            # Only when those are spent is the pool hedged, because that is where dead routes are.
            prelude = [index for index in pending if _is_solo(plan[index])]
            for index in prelude:
                route = plan[index]
                # A media session is usually bound to the exit address that fetched its playlist, so
                # when that one route stalls the answer is to ask it again, not to hand the segment
                # to an address the source will refuse. A refusal, on the other hand, is final.
                rounds = STICKY_ATTEMPTS if route.label == "sticky" else 1
                outcome = None
                for number in range(rounds):
                    last = number == rounds - 1
                    # The caller's budget bounds this attempt, not only the pass: a host that
                    # answers nothing must not turn one click into the sum of every route's
                    # timeout (§9.2b.6).
                    outcome = self._run(
                        index,
                        route,
                        url,
                        headers,
                        host,
                        relaxed,
                        note=last,
                        timeout=_left_for(
                            started,
                            deadline,
                            self.direct_timeout_seconds
                            if route.address is None
                            else self.attempt_timeout_seconds,
                        ),
                    )
                    if outcome.response is not None or (not last and outcome.refused):
                        break
                if outcome is not None and outcome.response is not None:
                    answer = outcome
                    break
                certificate_obstacle = (
                    self._file(plan, verdicts, postponed, outcome, host=host)
                    or certificate_obstacle
                )
            if answer is None:
                # The pool is raced in windows of ``parallel``: with free proxies a dead route is
                # common, and a player should not wait for one failure after another — the first
                # route in the window that answers wins, and the better-ranked one wins ties.
                answer, certificate_obstacle = self._race(
                    [index for index in pending if index not in prelude],
                    plan,
                    url,
                    headers,
                    host,
                    relaxed,
                    started,
                    verdicts,
                    postponed,
                    certificate_obstacle,
                    deadline,
                )
            if answer is not None:
                winner = plan[answer.index]
                self._note_ok(winner, host, answer.started, relaxed=answer.relaxed)
                return winner, answer.response  # type: ignore[return-value]

            pending = postponed
            if index_of_pass == last_pass:
                break
            if not certificate_obstacle:
                break
            # The certificate is the obstacle: nothing more to learn from verified attempts, so the
            # ladder is walked again without verification instead of spending the budget on it.
            pending = list(range(len(plan)))

        direct = next(
            (
                verdicts[index]
                for index, route in enumerate(plan)
                if route.address is None and index in verdicts
            ),
            None,
        )
        with self._lock:
            self._statistics["failed"] += 1
            # The origin's own answer is the useful half of a failed probe: it tells a lane the
            # source's CDN will not serve from a pool that has simply not found a route yet. A
            # route's own failure is not recorded here, because it names a third-party address
            # that says nothing about the source. When this pass never asked the origin, an answer
            # a previous pass read stands: the click's message must not degrade to "no route
            # answered" just because the ladder resumed from the pool (§9.2b.9).
            previous = self._refusal.get(host)
            recent = previous is not None and self._clock() - previous[1] <= timedelta(seconds=900)
            if direct is not None or not recent:
                self._refusal[host] = (direct or "no route answered", self._clock())
        tried = [verdicts[index] for index in sorted(verdicts)]
        if certificate_obstacle and self.tls_verify == "strict":
            tried.append(
                "the origin's certificate cannot be verified (KRSTREAM_MEDIA_TLS_VERIFY=strict)"
            )
        summary = "; ".join(tried) or "no route available"
        raise MediaProxyError(f"no route carried the stream ({summary})")

    def _race(
        self,
        indices: list[int],
        plan: list[Route],
        url: str,
        headers: Mapping[str, str],
        host: str,
        relaxed: bool,
        started: float,
        verdicts: dict[int, str],
        postponed: list[int],
        certificate_obstacle: bool,
        deadline: float,
    ) -> tuple[_Outcome | None, bool]:
        """Walk the pool in windows, one attempt per route: the best-ranked answer of a window wins."""
        position = 0
        while position < len(indices):
            if time.monotonic() - started > deadline:
                for index in indices[position:]:
                    verdicts[index] = f"{plan[index].describe()}: not tried: deadline reached"
                break
            window = indices[position : position + self.parallel]
            outcomes = self._gather(
                window,
                plan,
                url,
                headers,
                host,
                relaxed,
                timeout=_left_for(started, deadline, self.attempt_timeout_seconds),
            )
            winner = next((outcome for outcome in outcomes if outcome.response is not None), None)
            for outcome in outcomes:
                if outcome.response is not None:
                    if outcome is not winner:
                        outcome.response.close()  # a second answer nobody asked for
                    continue
                certificate_obstacle = (
                    self._file(plan, verdicts, postponed, outcome, host=host)
                    or certificate_obstacle
                )
            if winner is not None:
                return winner, certificate_obstacle
            position += len(window)
        return None, certificate_obstacle

    def _gather(
        self,
        window: list[int],
        plan: list[Route],
        url: str,
        headers: Mapping[str, str],
        host: str,
        relaxed: bool,
        *,
        timeout: int | None = None,
    ) -> list[_Outcome]:
        """One window of attempts, in rank order: one at a time, or a few at a time when hedged."""
        if self.parallel <= 1 or len(window) == 1:
            return [
                self._run(index, plan[index], url, headers, host, relaxed, timeout=timeout)
                for index in window
            ]
        with ThreadPoolExecutor(max_workers=len(window)) as pool:
            futures = [
                pool.submit(
                    self._run, index, plan[index], url, headers, host, relaxed, timeout=timeout
                )
                for index in window
            ]
            return [future.result() for future in futures]

    def _run(
        self,
        index: int,
        route: Route,
        url: str,
        headers: Mapping[str, str],
        host: str,
        relaxed: bool,
        *,
        note: bool = True,
        timeout: int | None = None,
    ) -> _Outcome:
        """One attempt, never raised: the caller files the verdict.

        ``note=False`` is for a retry of the same route: only the outcome that settles the request
        is counted, so one stall cannot take the route a media session is bound to out of this host.
        """
        if timeout is None:
            timeout = (
                self.direct_timeout_seconds
                if route.address is None
                else self.attempt_timeout_seconds
            )
        started = time.monotonic()
        try:
            response = self._attempt(route, url, headers, timeout, host, relaxed=relaxed, note=note)
        except MediaProxyError as error:
            return _Outcome(index=index, started=started, relaxed=relaxed, detail=str(error))
        return _Outcome(index=index, started=started, relaxed=relaxed, response=response)

    def _file(
        self,
        plan: list[Route],
        verdicts: dict[int, str],
        postponed: list[int],
        outcome: _Outcome,
        *,
        host: str,
    ) -> bool:
        """Record a failed attempt. Returns whether the origin's certificate was the obstacle.

        A certificate failure says nothing about the route, so in ``auto`` mode the route is not
        spent: it is postponed for the pass that speaks without verification.

        The origin's own refusal is remembered here, not only when the whole ladder fails: a pool
        route that answers the playlist and then drops the segment leaves no route either, and the
        click's refusal still has to say who refused it.
        """
        route = plan[outcome.index]
        if not outcome.certificate:
            verdicts[outcome.index] = f"{route.describe()}: {outcome.detail}"
            if route.address is None and outcome.refused:
                with self._lock:
                    self._refusal[host] = (verdicts[outcome.index], self._clock())
            return False
        verdicts[outcome.index] = f"{route.describe()}: {outcome.detail} (origin certificate)"
        if self.tls_verify == "auto":
            postponed.append(outcome.index)
        return True

    def _ladder(self, host: str) -> list[Route]:
        """The plan for this request: the fresh sticky route first, then the ladder, no repeats."""
        plan: list[Route] = []
        fresh = self._fresh_route(host)
        if fresh is not None:
            plan.append(fresh)
        for route in self.plan(host)[: self.attempts]:
            if all(route.key != seen.key for seen in plan):
                plan.append(route)
        return plan

    def _tls_passes(self, host: str) -> list[bool]:
        """Which TLS settings to try, in order. ``True`` means the certificate is not verified."""
        if self.tls_verify == "off":
            return [True]
        if self.tls_verify == "strict":
            return [False]
        return [True] if self._tls_relaxed_now(host) else [False, True]

    def _attempt(
        self,
        route: Route,
        url: str,
        headers: Mapping[str, str],
        timeout: int,
        host: str,
        *,
        relaxed: bool = False,
        note: bool = True,
    ) -> MediaResponse:
        with self._lock:
            self._statistics["attempts"] += 1
        transport = self._transport(route.proxy, verify_tls=not relaxed)
        try:
            response = transport(url, dict(headers), timeout)
        except MediaProxyError as error:
            self._note_transport_error(route, host, str(error), note=note)
            raise MediaProxyError(str(error)) from error
        except Exception as error:  # noqa: BLE001 - any transport failure is a failed attempt
            self._note_transport_error(route, host, f"{type(error).__name__}: {error}", note=note)
            raise MediaProxyError(f"{type(error).__name__}: {error}") from error
        if response.status < 400:
            return response
        try:
            body = response.read(2048)
        except Exception as error:  # noqa: BLE001 - a body that never arrives is a failed route
            # A refusal whose body stalls is the same verdict as a refusal: this route did not carry
            # the stream. Letting the read error escape would abort the whole click on the first
            # slow proxy instead of moving down the ladder.
            detail = (
                f"HTTP {response.status} with an unreadable body ({type(error).__name__}: {error})"
            )
            with suppress(Exception):
                response.close()
            if note:
                self._note_failure(route, host, refused=response.status in (403, 451))
            raise MediaProxyError(detail) from error
        with suppress(Exception):
            response.close()
        detail = f"HTTP {response.status}"
        outage = _origin_outage(body)
        if outage is not None:
            # The media edge answered with its own "domain switched off" landing page. It is named
            # in the verdict so the operator reads what the source said — but it is not a conclusion:
            # a CDN page can be served to one region and not to another, so the ladder keeps going
            # and only an exhausted one reports the host blocked (§9.2b.9, §18). The status stays in
            # the detail too, so the verdict is still the wire's.
            detail += f" the source's own CDN says {outage}"
            if host:
                with self._lock:
                    self._refusal[host] = (f"{route.describe()}: {detail}", self._clock())
        elif body and b"<" not in body[:200]:
            detail += f" {body[:80].decode('utf-8', 'replace')}"
        if note:
            self._note_failure(route, host, refused=response.status in (403, 451))
        raise MediaProxyError(detail)

    def _note_transport_error(
        self, route: Route, host: str | None, detail: str, *, note: bool = True
    ) -> None:
        """File a transport failure as what it is: a refusal of the route, or only our patience.

        A rejected certificate is the origin's problem, not the route's: nothing is counted. A
        timeout is our own clock, not the route's answer — it is counted, never banned, because the
        alternative was a working-and-slow address losing the host proof it had earned.
        """
        if not note or is_tls_verification_error(detail):
            return
        self._note_failure(route, host, refused=False, conclusive=not _looks_like_timeout(detail))

    # -- learning -----------------------------------------------------------

    def _transport(self, proxy: str | None, *, verify_tls: bool) -> RawTransport:
        key = (proxy, verify_tls)
        with self._lock:
            transport = self._transports.get(key)
            if transport is None:
                transport = self._transport_for(proxy, verify_tls)
                self._transports[key] = transport
            return transport

    def _note_ok(
        self,
        route: Route,
        host: str,
        started: float,
        *,
        relaxed: bool = False,
        rate_bps: float | None = None,
    ) -> None:
        """A route carried something. The rate it carried it at travels with the success.

        Latency alone cannot tell a fast route from a route that answers quickly and then trickles —
        that is the difference the pool's capacity dimension exists for (§9.2b.2), and the proof is
        the only place we ever measure it. A success with no rate is a playlist that was never
        read as media: it still counts, it just teaches the pool nothing about throughput.
        """
        latency_ms = int((time.monotonic() - started) * 1000)
        if route.address is not None:
            self.pool.note_success(route.address, host, latency_ms, capacity_bps=rate_bps)
        if route.label == "static":
            with self._lock:
                self._static_failures = 0
        if relaxed:
            self._remember_tls_relaxed(host)
        with self._lock:
            # Only the origin answering again proves the source stopped refusing this network: a
            # pool route that carries the playlist says something about that route, not about the
            # source's own answer, and the click's refusal still has to name it.
            if route.address is None:
                self._refusal.pop(host, None)
            self._statistics["requests"] += 1
            if route.address is not None:
                self._statistics["routed"] += 1
            if relaxed:
                self._statistics["unverified"] += 1

    def _note_failure(
        self,
        route: Route,
        host: str | None,
        *,
        refused: bool,
        conclusive: bool = True,
    ) -> None:
        now = self._clock()
        if route.address is None:
            if refused and host:
                with self._lock:
                    self._direct_refused[host] = now + timedelta(seconds=DIRECT_COOLDOWN_SECONDS)
            return
        if host:
            self.pool.note_failure(route.address, host, conclusive=conclusive)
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
        return Route("sticky", sticky.address, sticky.scheme)

    def _direct_refused_now(self, host: str, now: datetime) -> bool:
        with self._lock:
            until = self._direct_refused.get(host)
            if until is None:
                return False
            if until <= now:
                del self._direct_refused[host]
                return False
            return True

    def _remember_tls_relaxed(self, host: str) -> None:
        with self._lock:
            self._tls_relaxed[host] = self._clock() + timedelta(seconds=TLS_RELAXED_SECONDS)

    def tls_relaxed(self, host: str) -> bool:
        """Whether this host's certificate was proven unusable and the probes skip checking it.

        The player needs the same fact: Kodi refuses a certificate it cannot verify, so a route for
        such a host has to say so or the stream never opens, whatever the proxy does.
        """
        return self._tls_relaxed_now(host)

    def _tls_relaxed_now(self, host: str) -> bool:
        now = self._clock()
        with self._lock:
            until = self._tls_relaxed.get(host)
            if until is None:
                return False
            if until <= now:
                del self._tls_relaxed[host]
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
            tls_relaxed = {host: _iso(until) for host, until in self._tls_relaxed.items()}
        return {
            "enabled": self.enabled,
            "static_proxy": bool(self.static_proxy),
            "attempts_per_request": self.attempts,
            "parallel_attempts": self.parallel,
            "tls_verify": self.tls_verify,
            "tls_relaxed_hosts": tls_relaxed,
            "requests": statistics["requests"],
            "routed": statistics["routed"],
            "failed": statistics["failed"],
            "attempts": statistics["attempts"],
            "unverified": statistics["unverified"],
            "direct_refused": direct_refused,
            "pool": self.pool.stats(hosts=hosts),
        }


def _looks_like_timeout(detail: str) -> bool:
    """Whether a failed attempt failed by our clock rather than by the route's own answer.

    The transport reports what it saw, and the difference matters to the pool: a timeout says the
    address was too slow for the budget we chose, a refusal says the address is not a route for this
    host. Only the second is a verdict about the route (§9.2b.2). The markers cover the standard
    library's own wording and the socket layer's under it, because both surface here.
    """
    lowered = detail.lower()
    return any(
        marker in lowered
        for marker in ("timed out", "timeout", "timed-out", "read operation", "operation timed")
    )


def _left_for(started: float, budget: float, default: int) -> int:
    """The timeout one attempt may use: its own default, capped by what is left of the budget.

    A caller asks for an answer within ``budget`` seconds; without this, one route's own timeout
    could outlast the whole request and a click on a dead host would take minutes (§9.2b.6).
    """
    left = budget - (time.monotonic() - started)
    return max(1, math.ceil(min(default, left)))


def _origin_outage(body: bytes) -> str | None:
    """The media edge's own statement that its domain is switched off, when it makes one.

    A CDN whose pull zone is suspended for one region answers the request with a small landing page
    saying so. Recognising it names what the edge said instead of reading like a pool that found
    nothing — but it is never a verdict on its own: only an exhausted ladder may call a host blocked,
    because the same page does not have to be served everywhere (§9.2b.9, §18). The marker is the
    page's own wording, and a body without it changes nothing.
    """
    if not body:
        return None
    text = body[:4096].decode("utf-8", "replace").lower()
    if "domain suspended or not configured" in text:
        return "its domain is suspended or not configured"
    return None


def _is_solo(route: Route) -> bool:
    """Whether a route is tried on its own, before the pool is hedged.

    The direct fetch is cheap and its refusal is instructive; the sticky route and the operator's
    proxy are the ones already chosen for this host, so a healthy media session pays one handshake,
    not three. Everything after them is pool traffic, where dead routes are common.
    """
    return route.address is None or route.label in ("sticky", "static")


def _route_of(proxy_url: str, label: str) -> Route:
    """A configured proxy URL as a route. The operator's setting speaks HTTP, so the route does."""
    parts = urlsplit(proxy_url)
    return Route(label, (parts.netloc or parts.path).rstrip("/"))


def _route_from_url(value: str, label: str = "pool") -> Route | None:
    """A candidate as the lists publish it — ``scheme://address`` or a bare ``address``."""
    text = value.strip()
    if not text:
        return None
    scheme, separator, rest = text.partition("://")
    if not separator:
        scheme, rest = "http", text
    scheme = scheme.lower()
    address = rest.strip().rstrip("/")
    if not address:
        return None
    return Route(label, address, "http" if scheme == "https" else scheme)


def _iso(moment: datetime) -> str:
    from datetime import UTC

    return moment.astimezone(UTC).replace(microsecond=0).isoformat()
