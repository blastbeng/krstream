"""The pool of candidate proxies, and the memory that turns candidates into choices.

A public proxy list is a rumour: the addresses are published by the thousand, some answer for a
minute and some are dead on arrival. What makes a pool useful is not its size but what the service
remembers about it:

* **per proxy** — whether it has ever answered, its exit country (which is what decides whether a
  media edge will serve it), its latency, the sustained rate last measured through it, how many
  failures in a row it has collected;
* **per (proxy, host)** — a proxy can be perfectly good for one media edge and refused by another,
  so success and failure are kept per host, and the router prefers the proxy that already worked for
  the host it is about to ask.

Four kinds of removal live here, in increasing order of evidence:

* a **ban** is short and local: ``banned_until`` stops a failing proxy from being asked again for a
  while (globally after :attr:`ProxyPool.ban_failures` failures in a row, per host after two), and
  it expires on its own so a proxy that had a bad afternoon gets another chance;
* a **retirement** is for the address that never answered once in several checks: it leaves the
  candidates, keeps its history in the pool, and is blacklisted;
* the **blacklist** keeps an address out of discovery and routing *for a while*
  (:attr:`ProxyPool.blacklist_for`, 24 hours by default) — after the TTL the address is a candidate
  again, because dead today is not dead forever;
* **deletion** is the only irreversible step, and it needs evidence, not a bad day: a retired entry
  old enough to have been seen by more than one cycle, or an entry with enough checks, a negligible
  success rate and no answer for days. Only then is the ``proxies`` row dropped; the blacklist row
  stays until its TTL expires.

The operator can name addresses in ``KRSTREAM_PROXY_BLACKLIST`` as well. Those are configuration,
not evidence, so they apply for as long as they are configured (a bare ``ip`` covers every port on
that host).

The pool is the only writer of its own state: the router asks for candidates and reports outcomes,
it never edits an entry. That keeps one place where the ranking rules are written down.
"""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

DEFAULT_COUNTRY_HINTS = ("US", "CA", "BR", "IN")

# How long a per-host ban lasts: long enough that the router stops paying for a proxy the host
# refuses on every segment, short enough that a recovered proxy comes back within a session.
HOST_BAN_MINUTES = 20
HOST_BAN_FAILURES = 2

# A proxy that never answers is retired after this many checks.
RETIRE_AFTER_CHECKS = 3

# Deletion is not "a failure": an entry is dead when it has been checked enough times, its success
# rate is negligible, and it has not answered for a while. A proxy that failed twice this morning
# is banned, not dead.
DEAD_MIN_CHECKS = 6
DEAD_MAX_SUCCESS_RATE = 0.1
DEAD_STALE_DAYS = 2
# A retired entry never gains another check (nothing asks it again), so it is deleted once it has
# been in the pool long enough to have been seen by more than one discovery cycle.
DEAD_RETIRED_HOURS = 6

# The share of the latency tier given to measured throughput, and the rate that earns all of it. The
# ranking's order is written down as: the candidate proven for this host, then one in a country the
# host answers, then fastest and least loaded — so throughput sits below the per-host proof and the
# country hint and can only ever decide between candidates those two could not separate. A proof
# window is short, so this is the best rate we have measured through the candidate, not a promise:
# it earns a place in the ranking, never the ranking itself.
CAPACITY_CEILING_KBPS = 128.0
CAPACITY_WEIGHT = 3.0

# A success is a proof, not a promise: a free address dies without ever failing for us, and the
# ranking rewards what it remembers as proven. A proof older than this window is therefore re-checked
# — stalest first, inside the same bounded batch — so a candidate that carried a stream last night
# cannot keep its place in front of one that answers now.
REVERIFY_HOURS = 6

# The blacklist is not forever either: a dead address gets another chance after this long. Long
# enough that a 60-minute discovery cycle does not pay for the same corpse every hour, short enough
# that a proxy fixed overnight is back tomorrow.
DEFAULT_BLACKLIST_MINUTES = 24 * 60
MIN_BLACKLIST_MINUTES = 30

RETIRED_REASON = "never answered"
DEAD_REASON = "no success in a window"
OPERATOR_REASON = "operator"


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class ProxyCandidate:
    """One address as it was found: the proxy itself, its protocol, and where it was found.

    ``scheme`` is how the proxy must be dialled — ``http`` for a CONNECT proxy, ``socks5``/``socks4``
    for one that only speaks SOCKS. It is remembered per address because most of the free pool in
    the regions a media edge answers for speaks SOCKS, and dialling those as HTTP proxies is what
    made a large pool look empty.
    """

    address: str
    source: str
    country: str | None = None
    scheme: str = "http"

    @property
    def url(self) -> str:
        return f"{self.scheme}://{self.address}"


@dataclass(slots=True)
class HostMemory:
    """What one proxy has done for one media host."""

    successes: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    latency_ms: int | None = None
    last_ok_at: datetime | None = None
    banned_until: datetime | None = None


@dataclass(slots=True)
class ProxyEntry:
    """One candidate and everything known about it."""

    address: str
    source: str
    country: str | None = None
    scheme: str = "http"
    first_seen_at: datetime = field(default_factory=utcnow)
    last_seen_at: datetime = field(default_factory=utcnow)
    last_checked_at: datetime | None = None
    last_ok_at: datetime | None = None
    checks: int = 0
    successes: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    latency_ms: int | None = None
    banned_until: datetime | None = None
    retired: bool = False
    # The last sustained rate measured through this candidate, in bytes per second. Latency says how
    # fast a proxy answers; this says whether it can keep a player fed, and the ranking keeps them in
    # separate tiers for that reason.
    capacity_bps: float | None = None

    @property
    def url(self) -> str:
        return f"{self.scheme}://{self.address}"

    def banned(self, now: datetime) -> bool:
        return self.banned_until is not None and self.banned_until > now


class _Proofed(Protocol):
    """What a pool needs to know to decide whether a candidate's evidence is still current.

    Both pools keep this: a media proxy and a VPN endpoint answer the same two questions — has it
    ever answered, and when — so one rule for the re-verification window is written once.
    """

    successes: int
    last_ok_at: datetime | None
    last_checked_at: datetime | None


class ProxyPool:
    """Candidates, their reputation, and the two ways to get rid of a bad one."""

    def __init__(
        self,
        *,
        limit: int = 240,
        ban_failures: int = 4,
        ban_minutes: int = 180,
        country_hints: Iterable[str] = DEFAULT_COUNTRY_HINTS,
        blacklist: Iterable[str] = (),
        blacklist_minutes: int = DEFAULT_BLACKLIST_MINUTES,
        reverify_hours: int = REVERIFY_HOURS,
        store: object | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.limit = max(20, limit)
        self.ban_failures = max(2, ban_failures)
        self.ban = timedelta(minutes=max(5, ban_minutes))
        self.country_hints = tuple(code.upper() for code in country_hints)
        self._store = store
        self._clock = clock
        self._entries: dict[str, ProxyEntry] = {}
        self._hosts: dict[tuple[str, str], HostMemory] = {}
        # The operator's patterns (`ip:port` or a bare `ip` for every port on that host) are kept
        # in memory only: they are configuration, and removing one from the environment must stop
        # it applying at the next boot, not leave a stale row behind.
        self._operator = frozenset(
            str(pattern).strip() for pattern in blacklist if str(pattern).strip()
        )
        # Addresses the pool blacklisted itself, with the moment their blacklist expires.
        self.blacklist_for = timedelta(minutes=max(MIN_BLACKLIST_MINUTES, blacklist_minutes))
        # How long a proof is trusted before the candidate has to prove itself again.
        self.reverify_for = timedelta(hours=max(1, reverify_hours))
        self._blacklisted: dict[str, datetime] = {}
        self._lock = threading.RLock()
        self.last_discovery_at: datetime | None = None
        self.last_discovery_error: str | None = None
        self.last_discovery_counts: dict[str, int] = {}

    # -- loading and persisting --------------------------------------------

    def load(self) -> int:
        """Read what the last runs learned. A missing store is a pool that lives one boot long."""
        if self._store is None:
            return 0
        with self._lock:
            for row in self._store.list_blacklist():
                expires_at = _parse(row.get("expires_at"))
                # An expired row is not a blacklist: the address may be discovered again. The row
                # itself is lifted by the next prune, not here.
                if expires_at is None or expires_at > self._clock():
                    self._blacklisted[str(row["address"])] = expires_at or datetime.max.replace(
                        tzinfo=UTC
                    )
            for row in self._store.list_proxies():
                entry = _entry_from_row(row)
                # A row written before it was blacklisted must not come back through a reload.
                if self.is_blacklisted(entry.address):
                    continue
                self._entries[entry.address] = entry
            for row in self._store.list_proxy_hosts():
                self._hosts[(str(row["address"]), str(row["host"]))] = _memory_from_row(row)
            # The cap is a rule, not a fresh-start-only one: a pool that grew under an older limit
            # is trimmed here, by the same ranking that would have kept those entries anyway.
            while len(self._entries) > self.limit and self._evict_one():
                pass
            return len(self._entries)

    def _save(self, entries: Iterable[ProxyEntry]) -> None:
        if self._store is None:
            return
        self._store.save_proxies([_entry_row(entry) for entry in entries])

    def _save_host(self, address: str, host: str, memory: HostMemory) -> None:
        if self._store is None:
            return
        self._store.save_proxy_host(_memory_row(address, host, memory))

    # -- discovery ----------------------------------------------------------

    def add_many(self, candidates: Iterable[ProxyCandidate]) -> int:
        """Add what a discovery cycle found. Known addresses only move ``last_seen_at``."""
        return len(self.admit(candidates))

    def admit(self, candidates: Iterable[ProxyCandidate]) -> list[ProxyEntry]:
        """Add candidates and hand back the entries actually admitted, in the order they came.

        A discovery cycle checks what it just admitted before it drains the backlog, so it needs
        the entries, not just how many there were.
        """
        added: list[ProxyEntry] = []
        with self._lock:
            for candidate in candidates:
                if self.is_blacklisted(candidate.address):
                    continue
                entry = self._entries.get(candidate.address)
                if entry is not None:
                    entry.last_seen_at = self._clock()
                    if entry.country is None and candidate.country:
                        entry.country = candidate.country
                    if candidate.scheme != "http" and entry.scheme == "http":
                        # The list knows how its own address is dialled; a row admitted before the
                        # scheme was kept was guessed as HTTP and may be a SOCKS proxy.
                        entry.scheme = candidate.scheme
                    continue
                if len(self._entries) >= self.limit and not self._evict_one(disposable_only=True):
                    continue
                seen = self._clock()
                entry = ProxyEntry(
                    address=candidate.address,
                    source=candidate.source,
                    country=candidate.country,
                    scheme=candidate.scheme,
                    first_seen_at=seen,
                    last_seen_at=seen,
                )
                self._entries[entry.address] = entry
                added.append(entry)
            # Only what is still in the pool is written down: an entry evicted to make room for a
            # later one in this same batch must not reappear in the database at the end of it.
            self._save([entry for entry in added if self._entries.get(entry.address) is entry])
        return added

    def _evict_one(self, *, disposable_only: bool = False) -> bool:
        """Make room for a new candidate by dropping the least useful entry.

        ``disposable_only`` restricts the victim to an entry that has been judged and carries
        nothing of our own: one that answered the neutral tracer but never carried OUR content for
        any host, so it has no proof in the host memory and a pool at its cap can drop it for a
        fresh candidate instead of deadlocking. An entry that has carried OUR content is not
        disposable — its per-host proof is the route the pool learned, and throwing it away for
        a rumour is exactly what made the full pool useless. A host row written only by failures
        proves nothing, so it does not protect its entry either: the pool retires what never
        carried us, and a full pool of them must still be able to admit a candidate. When nothing
        has been judged yet the new candidate waits for a later cycle instead.
        """
        # Addresses that have carried OUR content for at least one host: a host row with a success
        # is proof a proxy served our media, and those are the routes worth keeping.
        carried = (
            {address for (address, _host), memory in self._hosts.items() if memory.successes > 0}
            if disposable_only
            else set()
        )
        pool = [
            entry
            for entry in self._entries.values()
            if not disposable_only or (entry.checks > 0 and entry.address not in carried)
        ]
        if not pool:
            return False
        now = self._clock()

        def worth(entry: ProxyEntry) -> float:
            if entry.retired:
                return -1000.0
            score = 10.0 * _rate(entry.successes, entry.checks)
            if entry.banned(now):
                score -= 5.0
            if entry.last_ok_at is not None:
                score += 1.0
            return score

        victim = min(pool, key=worth)
        del self._entries[victim.address]
        for key in [key for key in self._hosts if key[0] == victim.address]:
            del self._hosts[key]
        if self._store is not None:
            self._store.delete_proxies([victim.address])
        return True

    # -- the blacklist ------------------------------------------------------

    def is_blacklisted(self, address: str) -> bool:
        """Whether this address is out of use right now.

        Automatic entries carry an expiry: while it lasts the address cannot be admitted, probed,
        ranked or chosen, and after it the address is a candidate again. The operator's patterns
        are configuration, so they apply for as long as they are configured; one is either an exact
        address or a bare host, and a bare host covers every port on it — that is how a whole
        misbehaving provider is dropped with one line instead of a range.
        """
        host = address.partition(":")[0]
        if address in self._operator or host in self._operator:
            return True
        expiry = self._blacklisted.get(address)
        return expiry is not None and expiry > self._clock()

    def blacklist(self, address: str, reason: str = OPERATOR_REASON) -> bool:
        """Blacklist one address for the blacklist TTL. Returns whether anything changed.

        Retirement and the operator's environment are the normal ways in; this is the same
        operation, for an address that turns out to be dead or for an operator decision taken at
        runtime. The row is written down, so a restart does not lose the TTL either.
        """
        with self._lock:
            if not self._remember_blacklist([address], reason):
                return False
            self._drop(address)
            return True

    def _remember_blacklist(self, addresses: Iterable[str], reason: str) -> list[str]:
        """Add or extend blacklist entries. Caller holds the lock."""
        now = self._clock()
        expiry = now + self.blacklist_for
        fresh: list[str] = []
        rows: list[dict] = []
        for address in addresses:
            current = self._blacklisted.get(address)
            # A live entry is only extended when it is about to lapse; re-writing every row on
            # every cycle would be a write per known-dead address per hour for no gain.
            if current is not None and current > now + timedelta(minutes=1):
                continue
            self._blacklisted[address] = expiry
            fresh.append(address)
            rows.append(
                {
                    "address": address,
                    "reason": reason,
                    "created_at": _iso(now),
                    "expires_at": _iso(expiry),
                }
            )
        if rows and self._store is not None:
            self._store.save_blacklist(rows)
        return fresh

    def _drop(self, address: str) -> None:
        """Remove an address from the pool and the host memory, keeping the blacklist row."""
        self._entries.pop(address, None)
        for key in [key for key in self._hosts if key[0] == address]:
            del self._hosts[key]
        if self._store is not None:
            self._store.delete_proxies([address])

    # -- choosing -----------------------------------------------------------

    def candidates(self, host: str, *, limit: int = 6) -> list[ProxyEntry]:
        """The proxies worth asking for this host, best first."""
        now = self._clock()

        def rank(entry: ProxyEntry) -> tuple[float, float]:
            memory = self._hosts.get((entry.address, host))
            score = 0.0
            if memory is not None:
                if memory.banned_until is not None and memory.banned_until > now:
                    return (-1000.0, 0.0)
                if memory.successes:
                    score += 6.0
                    if memory.consecutive_failures:
                        score -= 2.0 * memory.consecutive_failures
                elif memory.consecutive_failures:
                    score -= 1.5 * memory.consecutive_failures
            if entry.country and entry.country.upper() in self.country_hints:
                score += 4.0
            # A proxy that has carried a request is worth more than one nobody has asked: the
            # reward for a known-good route is what keeps the first attempt likely to succeed.
            if entry.successes:
                score += 2.0
            score += 6.0 * _rate(entry.successes, entry.checks)
            score -= min(entry.consecutive_failures, 5) * 0.5
            # Measured throughput, in the latency tier: a route that answered a probe fast and then
            # trickled the media is exactly the route that hands the user a frozen picture a minute
            # later, so the rate we actually measured through a candidate outranks the time it takes
            # it to answer, and a candidate that never carried a chunk simply scores nothing here.
            if entry.capacity_bps is not None:
                score += (
                    CAPACITY_WEIGHT
                    * min(entry.capacity_bps / 1024.0, CAPACITY_CEILING_KBPS)
                    / CAPACITY_CEILING_KBPS
                )
            latency = entry.latency_ms if entry.latency_ms is not None else 3000
            score -= min(latency, 8000) / 8000
            return (score, -(entry.latency_ms or 8000))

        with self._lock:
            usable = [
                entry
                for entry in self._entries.values()
                if not entry.retired
                and not entry.banned(now)
                and not self.is_blacklisted(entry.address)
            ]
            usable.sort(key=rank, reverse=True)
            out: list[ProxyEntry] = []
            for entry in usable:
                memory = self._hosts.get((entry.address, host))
                if memory is not None and memory.banned_until and memory.banned_until > now:
                    continue
                out.append(entry)
                if len(out) >= limit:
                    break
            return out

    def sticky(self, host: str, *, max_age_seconds: int | None = None) -> ProxyEntry | None:
        """The proxy that last worked for this host, if it is still usable.

        A media session (an HLS manifest and the segments it names) is usually bound to the exit
        address that fetched it, so the same route is kept for a host while it works.

        ``max_age_seconds`` bounds how old that memory may be: a free proxy can die without ever
        failing here, so a proof from long ago is a guess, and the caller that hands an address to a
        client asks only for a recent one (:data:`krstream.proxyrouter.HANDOFF_SECONDS`).

        A route whose *latest* outcome for this host was a failure is not sticky: the proof has been
        disproven by our own fetch, which is the one verdict that costs nothing to trust. It stays a
        candidate — the pool still ranks it in — it simply is not handed back first, so a proxy that
        died mid-stream does not cost the next click its opening seconds (§9.2b.2).
        """
        now = self._clock()
        if max_age_seconds is not None:
            oldest = now - timedelta(seconds=max_age_seconds)
            if oldest > now:  # a negative window: no memory is fresh enough
                return None
        else:
            oldest = None
        best: tuple[datetime, ProxyEntry] | None = None
        with self._lock:
            for (address, memory_host), memory in self._hosts.items():
                if memory_host != host or memory.last_ok_at is None or memory.successes == 0:
                    continue
                if oldest is not None and memory.last_ok_at < oldest:
                    continue
                if memory.consecutive_failures:
                    # The last thing this route did for this host was fail, and it was our own
                    # fetch that said so: the proof is disproven until a success replaces it.
                    continue
                if memory.banned_until is not None and memory.banned_until > now:
                    continue
                entry = self._entries.get(address)
                if (
                    entry is None
                    or entry.retired
                    or entry.banned(now)
                    or self.is_blacklisted(entry.address)
                ):
                    continue
                if best is None or memory.last_ok_at > best[0]:
                    best = (memory.last_ok_at, entry)
        return best[1] if best else None

    def proven(
        self,
        host: str,
        *,
        max_age_seconds: int | None = None,
        limit: int = 12,
    ) -> list[ProxyEntry]:
        """Every entry with a recent success for this exact host, most recent first (§9.2b.1).

        A handed route must be proved for the host it is about to serve: a ranked candidate that
        has never answered (or whose last outcome was a failure) is only a guess and must not cost
        the player its opening seconds. The order is deterministic — the newest proof first, then
        success count and address — so escalation is repeatable across clicks.
        """
        now = self._clock()
        oldest = None if max_age_seconds is None else now - timedelta(seconds=max_age_seconds)
        found: list[tuple[datetime, int, str, ProxyEntry]] = []
        with self._lock:
            for (address, memory_host), memory in self._hosts.items():
                if memory_host != host or memory.last_ok_at is None or memory.successes == 0:
                    continue
                if oldest is not None and memory.last_ok_at < oldest:
                    continue
                if memory.consecutive_failures:
                    continue
                if memory.banned_until is not None and memory.banned_until > now:
                    continue
                entry = self._entries.get(address)
                if (
                    entry is None
                    or entry.retired
                    or entry.banned(now)
                    or self.is_blacklisted(entry.address)
                ):
                    continue
                found.append((memory.last_ok_at, memory.successes, address, entry))
        found.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        return [item[3] for item in found[: max(0, limit)]]

    def unverified(self, limit: int, preferred: Iterable[str] = ()) -> list[ProxyEntry]:
        """Candidates that most need a check: the unproven first, then the stalest proof.

        Addresses named in ``preferred`` are checked before the backlog, because a discovery cycle
        that just admitted new candidates should judge them in the same cycle instead of leaving
        them to chance.

        A candidate that once answered is not finished: a free proxy dies without ever telling us,
        so a proof older than :attr:`reverify_for` makes it a candidate again — a success from this
        morning is trusted, one from yesterday is re-tested. Bounded by the caller's batch size, so
        re-verification costs what the cycle already agreed to pay, never more.
        """
        wanted = frozenset(preferred)
        now = self._clock()
        stale = now - self.reverify_for
        with self._lock:
            pool = [
                entry
                for entry in self._entries.values()
                if not entry.retired
                and not entry.banned(now)
                and not self.is_blacklisted(entry.address)
                and (entry.successes == 0 or entry.last_ok_at is None or entry.last_ok_at <= stale)
            ]
        pool.sort(
            key=lambda entry: (
                0 if entry.address in wanted else 1,
                0 if entry.successes == 0 else 1,
                _proof(entry),
            )
        )
        return pool[: max(0, limit)]

    def get(self, address: str) -> ProxyEntry | None:
        with self._lock:
            return self._entries.get(address)

    def known_hosts(self) -> set[str]:
        with self._lock:
            return {host for _, host in self._hosts}

    def host_memory(self, address: str, host: str) -> HostMemory | None:
        with self._lock:
            memory = self._hosts.get((address, host))
            if memory is None:
                return None
            return HostMemory(
                successes=memory.successes,
                failures=memory.failures,
                consecutive_failures=memory.consecutive_failures,
                latency_ms=memory.latency_ms,
                last_ok_at=memory.last_ok_at,
                banned_until=memory.banned_until,
            )

    # -- outcomes -----------------------------------------------------------

    def note_success(
        self,
        address: str,
        host: str,
        latency_ms: int | None = None,
        capacity_bps: float | None = None,
    ) -> None:
        """What one route just did for this host.

        ``capacity_bps`` is the sustained rate the caller measured on the way in — the bytes of real
        media it read over the seconds they took. It is kept as the last measurement, not the best:
        a proxy that has begun to trickle has to fall back in the ranking on its own next proof,
        not be remembered for the run it had last week.
        """
        now = self._clock()
        with self._lock:
            entry = self._entries.get(address)
            if entry is None:
                return
            entry.successes += 1
            entry.checks += 1
            entry.consecutive_failures = 0
            entry.last_ok_at = now
            entry.banned_until = None
            if latency_ms is not None:
                entry.latency_ms = latency_ms
            if capacity_bps is not None:
                entry.capacity_bps = float(capacity_bps)
            memory = self._hosts.setdefault((address, host), HostMemory())
            memory.successes += 1
            memory.consecutive_failures = 0
            memory.last_ok_at = now
            memory.banned_until = None
            if latency_ms is not None:
                memory.latency_ms = latency_ms
            self._save([entry])
            self._save_host(address, host, memory)

    def note_failure(
        self, address: str, host: str | None = None, *, conclusive: bool = True
    ) -> None:
        """What one route just did for this host, when the answer was no.

        ``conclusive`` separates two verdicts that used to share one path. The route said no — a
        refusal, a reset, a name that does not resolve — is evidence about the route. The route said
        nothing inside the time it was given is not: a free proxy in this pool answers a manifest in
        eight to ten seconds, and counting that as a strike took the one address that carried a host
        out of its ladder for twenty minutes (measured on the box: the only route with 32 successes
        against ``e6.dotoritv.com`` was host-banned by our own probe twice, and the click was then
        handed eight addresses that had never been checked — §9.2b.2, §18). An inconclusive attempt
        still counts in ``checks`` and ``failures``, so the ratio and the dead-entry arithmetic stay
        honest; it simply never bans.
        """
        now = self._clock()
        with self._lock:
            entry = self._entries.get(address)
            if entry is None:
                return
            entry.failures += 1
            entry.checks += 1
            if conclusive:
                entry.consecutive_failures += 1
                if entry.consecutive_failures >= self.ban_failures:
                    entry.banned_until = now + self.ban
            self._save([entry])
            if host is None:
                return
            memory = self._hosts.setdefault((address, host), HostMemory())
            memory.failures += 1
            if conclusive:
                memory.consecutive_failures += 1
                if memory.consecutive_failures >= HOST_BAN_FAILURES:
                    memory.banned_until = now + timedelta(minutes=HOST_BAN_MINUTES)
            self._save_host(address, host, memory)

    def note_verification(
        self,
        address: str,
        *,
        ok: bool,
        latency_ms: int | None = None,
        country: str | None = None,
    ) -> None:
        """The outcome of a standalone check of the proxy itself (no host involved)."""
        now = self._clock()
        with self._lock:
            entry = self._entries.get(address)
            if entry is None:
                return
            entry.last_checked_at = now
            entry.checks += 1
            if country:
                entry.country = country.upper()
            if ok:
                entry.successes += 1
                entry.consecutive_failures = 0
                entry.last_ok_at = now
                entry.banned_until = None
                if latency_ms is not None:
                    entry.latency_ms = latency_ms
            else:
                entry.failures += 1
                entry.consecutive_failures += 1
                if entry.consecutive_failures >= self.ban_failures:
                    entry.banned_until = now + self.ban
            self._save([entry])

    # -- removal ------------------------------------------------------------

    def prune(self) -> dict[str, int]:
        """Retire what never answered, delete what is relatively dead, release expired entries.

        * **retire** — checked several times, never answered once. It leaves the candidates and is
          blacklisted for :attr:`blacklist_for`; it stays in the pool, because its history is what
          proves the next conclusion.
        * **delete** — evidence, not a bad day: enough checks, a negligible success rate and no
          answer for :data:`DEAD_STALE_DAYS` (or a retired entry old enough to have been seen by
          more than one cycle). The row and its host memory are removed and the address is
          blacklisted, so a list that keeps publishing it does not make us probe it again before
          the TTL.
        * **release** — blacklist entries whose expiry has passed. They are deleted from the store
          and the address becomes a candidate again, which is the whole point of a TTL.
        """
        now = self._clock()
        retired: list[str] = []
        dead: list[str] = []
        with self._lock:
            for entry in list(self._entries.values()):
                if (
                    not entry.retired
                    and entry.successes == 0
                    and entry.checks >= RETIRE_AFTER_CHECKS
                ):
                    entry.retired = True
                    retired.append(entry.address)
                    self._save([entry])
                if _dead(entry, now):
                    dead.append(entry.address)
            for address in retired:
                self._remember_blacklist([address], RETIRED_REASON)
            for address in dead:
                self._remember_blacklist([address], DEAD_REASON)
                self._drop(address)
            released = [address for address, expiry in self._blacklisted.items() if expiry <= now]
            for address in released:
                del self._blacklisted[address]
            if released and self._store is not None:
                self._store.delete_blacklist(released)
        return {"retired": len(retired), "deleted": len(dead), "released": len(released)}

    # -- reporting ----------------------------------------------------------

    def stats(self, *, hosts: Iterable[str] = ()) -> dict:
        now = self._clock()
        with self._lock:
            entries = list(self._entries.values())
            usable = [
                e
                for e in entries
                if not e.retired and not e.banned(now) and not self.is_blacklisted(e.address)
            ]
            banned = [e for e in entries if e.banned(now)]
            retired = [e for e in entries if e.retired]
            countries = Counter(e.country.upper() for e in usable if e.country)
            routes = {}
            for host in hosts:
                entry = self.sticky(host)
                routes[host] = entry.address if entry else None
            return {
                "pool": len(entries),
                "usable": len(usable),
                "banned": len(banned),
                "retired": len(retired),
                "blacklisted": sum(1 for expiry in self._blacklisted.values() if expiry > now),
                "operator_blacklist": len(self._operator),
                "countries": dict(countries.most_common(8)),
                "hosts_learned": len({host for _, host in self._hosts}),
                "routes": routes,
                "last_discovery_at": _iso(self.last_discovery_at),
                "last_discovery_error": self.last_discovery_error,
                "last_discovery": self.last_discovery_counts,
            }


def _rate(successes: int, checks: int) -> float:
    """A smoothed success ratio: one good answer out of one is not the same as 100 out of 100."""
    return (successes + 1) / (checks + 2)


def _proof(entry: ProxyEntry | _Proofed) -> datetime:
    """When this candidate last proved itself — or, for one that never did, when it was last asked.

    Only a success is a proof. A failure says the address is due to be asked again, not that it has
    earned the re-verification window: a proxy that carried a stream yesterday and refuses today is
    the exact corpse the ranking must stop rewarding, so it stays in the batch until it is banned or
    deleted rather than waiting out the window like a working route.
    """
    if entry.successes and entry.last_ok_at is not None:
        return entry.last_ok_at
    return entry.last_checked_at or datetime.min.replace(tzinfo=UTC)


def _dead(entry: ProxyEntry, now: datetime) -> bool:
    """Whether an entry has earned deletion, as opposed to a ban.

    The test is deliberately conservative. A retired proxy has never answered once in
    :data:`RETIRE_AFTER_CHECKS` probes and is deleted after :data:`DEAD_RETIRED_HOURS`, long enough
    that the pool has seen it in more than one cycle. Any other proxy must show both a negligible
    success rate over enough checks and a real gap since it last worked; a proxy that carried one
    stream three days ago and fails today is banned, not dead.
    """
    if entry.retired:
        return entry.first_seen_at <= now - timedelta(hours=DEAD_RETIRED_HOURS)
    if entry.checks < DEAD_MIN_CHECKS:
        return False
    if entry.successes / entry.checks > DEAD_MAX_SUCCESS_RATE:
        return False
    return entry.last_ok_at is None or entry.last_ok_at <= now - timedelta(days=DEAD_STALE_DAYS)


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat() if moment else None


def _parse(value: object) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _entry_from_row(row: Mapping[str, object]) -> ProxyEntry:
    return ProxyEntry(
        address=str(row["address"]),
        source=str(row["source"]),
        country=str(row["country"]) if row.get("country") else None,
        scheme=str(row.get("scheme") or "http"),
        first_seen_at=_parse(row.get("first_seen_at")) or utcnow(),
        last_seen_at=_parse(row.get("last_seen_at")) or utcnow(),
        last_checked_at=_parse(row.get("last_checked_at")),
        last_ok_at=_parse(row.get("last_ok_at")),
        checks=int(row.get("checks") or 0),
        successes=int(row.get("successes") or 0),
        failures=int(row.get("failures") or 0),
        consecutive_failures=int(row.get("consecutive_failures") or 0),
        latency_ms=int(row["latency_ms"]) if row.get("latency_ms") is not None else None,
        banned_until=_parse(row.get("banned_until")),
        retired=bool(row.get("retired") or 0),
        capacity_bps=float(row["capacity_bps"]) if row.get("capacity_bps") is not None else None,
    )


def _entry_row(entry: ProxyEntry) -> dict:
    return {
        "address": entry.address,
        "source": entry.source,
        "country": entry.country,
        "scheme": entry.scheme,
        "first_seen_at": _iso(entry.first_seen_at),
        "last_seen_at": _iso(entry.last_seen_at),
        "last_checked_at": _iso(entry.last_checked_at),
        "last_ok_at": _iso(entry.last_ok_at),
        "checks": entry.checks,
        "successes": entry.successes,
        "failures": entry.failures,
        "consecutive_failures": entry.consecutive_failures,
        "latency_ms": entry.latency_ms,
        "banned_until": _iso(entry.banned_until),
        "retired": 1 if entry.retired else 0,
        "capacity_bps": entry.capacity_bps,
    }


def _memory_from_row(row: Mapping[str, object]) -> HostMemory:
    return HostMemory(
        successes=int(row.get("successes") or 0),
        failures=int(row.get("failures") or 0),
        consecutive_failures=int(row.get("consecutive_failures") or 0),
        latency_ms=int(row["latency_ms"]) if row.get("latency_ms") is not None else None,
        last_ok_at=_parse(row.get("last_ok_at")),
        banned_until=_parse(row.get("banned_until")),
    )


def _memory_row(address: str, host: str, memory: HostMemory) -> dict:
    return {
        "address": address,
        "host": host,
        "successes": memory.successes,
        "failures": memory.failures,
        "consecutive_failures": memory.consecutive_failures,
        "latency_ms": memory.latency_ms,
        "last_ok_at": _iso(memory.last_ok_at),
        "banned_until": _iso(memory.banned_until),
    }
