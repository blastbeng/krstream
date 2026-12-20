"""Where candidate VPN endpoints come from, and how one is proved before the ladder trusts it.

The twin of :mod:`krstream.proxysources`, and the same discipline (§9.2b.2, §9.2b.3): a catalogue row
is a rumour, an endpoint is *working* only after a real request for OUR content has gone through it,
recorded per host, and a failure blacklists with a TTL. What differs is the cost of a check. A proxy
is a socket, so the proxy pool judges a batch at once; a VPN is a tunnel, so this pool dials one
endpoint at a time, on the container's own interface, and the batch is small enough to stay inside
the poll budget (§15.5).

The shipped default is a public catalogue of free endpoints (see
:data:`krstream.config.DEFAULT_VPN_CATALOGUES`): public, keyless, one GET each per cycle, replaceable
wholesale. A row yields the client profile its own publisher serves to a browser, decoded verbatim —
which is why a profile may be stored in the database and nowhere in the tree (§13, §13.2b). A row
whose profile asks for an account is left alone: that credential is the operator's lane.

Nothing here is configuration. The endpoints, their countries, their profiles and what the service
proved about each of them are runtime data with provenance and a last-verified timestamp, exactly like
a discovered hostname (§9.2). The ranking is the pool's one rule — proven for this host first, then a
country the host answers, then fastest and least loaded — so its numbers are imported from
:mod:`krstream.proxypool` rather than written down twice.
"""

from __future__ import annotations

import base64
import itertools
import json
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from krstream.proxypool import (
    CAPACITY_CEILING_KBPS,
    CAPACITY_WEIGHT,
    DEFAULT_BLACKLIST_MINUTES,
    HOST_BAN_FAILURES,
    HOST_BAN_MINUTES,
    MIN_BLACKLIST_MINUTES,
    RETIRE_AFTER_CHECKS,
    REVERIFY_HOURS,
    HostMemory,
    _dead,
    _parse,
    _proof,
    _rate,
    utcnow,
)
from krstream.proxysources import Verification, usable_address

# One catalogue never fills the pool: it is a shelf of candidates, most of which will never answer.
MAX_PER_CATALOGUE = 200

# The shapes a public catalogue arrives in. The shipped one is a CSV whose second line is a
# ``#``-prefixed header naming the columns, one server per line after it; a JSON catalogue — what an
# operator adds — is an object (or an ``[object, count]`` pair) with the rows under ``servers``. Both
# are read by the name of the column that carries the profile, which is the only field this service
# cannot do without.
CSV_HEADER = re.compile(r"^#(?P<header>HostName,.*)$", re.IGNORECASE)
PROFILE_FIELD = re.compile(r"^#?openvpn_configdata_base64$", re.IGNORECASE)
SERVERS_KEY = "servers"
COUNTRY_KEYS = ("countryshort", "country")

# What a profile must carry to be dialled without an account: a remote host and port, and no active
# ``auth-user-pass``. A commented one is the publisher's own note that no login is needed.
REMOTE_LINE = re.compile(r"^remote\s+(?P<host>[^\s]+)\s+(?P<port>\d+)\b", re.MULTILINE)
AUTH_LINE = re.compile(r"^\s*auth-user-pass\b", re.MULTILINE)

# The client this container ships for these profiles (§9.2b.4).
CLIENT_KIND = "openvpn"

RETIRED_REASON = "never answered"
DEAD_REASON = "no success in a window"
# A failed click is fresh evidence about an endpoint, not a rounding error against an old success:
# for this long the ranking puts it behind endpoints that are not known to be failing right now.
RECENT_FAILURE_MINUTES = 30


@dataclass(slots=True)
class VpnProfile:
    """One endpoint, its profile, and everything the pool has proved about it.

    ``config`` is the client profile exactly as its publisher served it: the one place a key may live
    outside the secrets directory, because it is public data the catalogue publishes for anybody
    (§13). It is runtime data in the database, never a value in the tree, and it is never logged.
    """

    address: str
    kind: str
    config: str
    source: str
    country: str | None = None
    public_key: str | None = None
    first_seen_at: datetime = field(default_factory=utcnow)
    last_seen_at: datetime = field(default_factory=utcnow)
    last_checked_at: datetime | None = None
    last_ok_at: datetime | None = None
    checks: int = 0
    successes: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    latency_ms: int | None = None
    capacity_bps: float | None = None
    banned_until: datetime | None = None
    retired: bool = False

    def banned(self, now: datetime) -> bool:
        return self.banned_until is not None and self.banned_until > now


def parse_catalogue(body: str, source: str) -> list[VpnProfile]:
    """Read one catalogue body, whatever shape it arrived in, and keep what can be dialled."""
    text = body.lstrip()
    if text.startswith(("{", "[")):
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            payload = None
        if payload is not None:
            return _from_rows(payload, source)
    return _from_csv(body, source)


def _from_csv(body: str, source: str) -> list[VpnProfile]:
    lines = body.splitlines()
    header: list[str] | None = None
    for line in lines[:4]:
        match = CSV_HEADER.match(line.strip())
        if match is not None:
            header = [name.strip().lstrip("#") for name in match.group("header").split(",")]
            break
    if header is None:
        return []
    columns = {name.lower(): index for index, name in enumerate(header)}
    field_at = next((i for name, i in columns.items() if PROFILE_FIELD.match(name)), None)
    if field_at is None:
        return []
    country_at = next((columns[key] for key in ("countryshort", "country") if key in columns), None)
    found: dict[str, VpnProfile] = {}
    for line in lines:
        parts = line.split(",")
        if len(parts) <= field_at:
            continue
        raw = parts[field_at].strip()
        if not raw:
            continue
        country = parts[country_at].strip().upper() if country_at is not None else None
        profile = profile_from_config(_decode(raw), source, country)
        if profile is not None and profile.address not in found:
            found[profile.address] = profile
            if len(found) >= MAX_PER_CATALOGUE:
                break
    return list(found.values())


def _from_rows(payload: object, source: str) -> list[VpnProfile]:
    rows: object = payload
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        rows = rows[0]
    if isinstance(rows, dict):
        rows = rows.get(SERVERS_KEY)
    if not isinstance(rows, list):
        return []
    found: dict[str, VpnProfile] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw = None
        for key, value in row.items():
            if PROFILE_FIELD.match(str(key).strip().lstrip("#")) and isinstance(value, str):
                raw = value.strip()
                break
        if not raw:
            continue
        # The country is what the ranking uses, so it is read whatever case a catalogue writes its
        # column in: the CSV header names it the same way, and a lost country would only be a guess.
        lowered = {str(key).strip().lower(): value for key, value in row.items()}
        country = next((lowered[key] for key in COUNTRY_KEYS if lowered.get(key)), None)
        profile = profile_from_config(
            _decode(raw), source, str(country).upper() if country else None
        )
        if profile is not None and profile.address not in found:
            found[profile.address] = profile
            if len(found) >= MAX_PER_CATALOGUE:
                break
    return list(found.values())


def _decode(raw: str) -> str:
    try:
        return base64.b64decode(raw, validate=False).decode("utf-8", "replace")
    except (ValueError, TypeError):
        return ""


def profile_from_config(config: str, source: str, country: str | None) -> VpnProfile | None:
    """A profile this service can dial on its own: a routable remote, and no account asked for.

    A row that asks for a login is skipped rather than half-tried: that credential is the operator's
    lane (§13), and a tunnel that cannot authenticate is a tunnel that will not carry a click. The
    address is taken from the profile's own ``remote`` line, because that is what gets dialled.
    """
    if not config:
        return None
    if AUTH_LINE.search(config):
        return None
    match = REMOTE_LINE.search(config)
    if match is None:
        return None
    address = f"{match.group('host')}:{match.group('port')}".lower()
    if not usable_address(address):
        return None
    return VpnProfile(
        address=address, kind=CLIENT_KIND, config=config, source=source, country=country
    )


class VpnPool:
    """Endpoints, their profiles, and the memory that turns endpoints into choices.

    The rules are the proxy pool's, imported rather than restated (§9.2b.2, §9.2b.3): a candidate is
    judged per host, a ban is short and expires, retirement needs several checks, deletion needs
    evidence, and the blacklist is a TTL and not a verdict. What is specific here is only the size: a
    tunnel is one resource, so the pool is small and a cycle dials a few candidates, one at a time.

    The pool is the only writer of its own state, and the only place its ranking rules are written.
    """

    def __init__(
        self,
        *,
        limit: int = 24,
        ban_failures: int = 3,
        ban_minutes: int = 180,
        country_hints: Iterable[str] = (),
        blacklist_minutes: int = DEFAULT_BLACKLIST_MINUTES,
        reverify_hours: int = REVERIFY_HOURS,
        store: object | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.limit = max(1, limit)
        self.ban_failures = max(2, ban_failures)
        self.ban = timedelta(minutes=max(5, ban_minutes))
        self.country_hints = tuple(code.upper() for code in country_hints)
        self.blacklist_for = timedelta(minutes=max(MIN_BLACKLIST_MINUTES, blacklist_minutes))
        self.reverify_for = timedelta(hours=max(1, reverify_hours))
        self._store = store
        self._clock = clock
        self._profiles: dict[str, VpnProfile] = {}
        self._hosts: dict[tuple[str, str], HostMemory] = {}
        self._blacklisted: dict[str, datetime] = {}
        self._lock = threading.RLock()
        self.last_run_at: datetime | None = None
        self.last_run_error: str | None = None
        self.last_run_counts: dict[str, int] = {}

    # -- loading and persisting --------------------------------------------

    def load(self) -> int:
        """Read what the last cycles learned. A missing store is a pool that lives one boot long."""
        if self._store is None:
            return 0
        with self._lock:
            for row in self._store.list_vpn_endpoints():
                profile = _profile_from_row(row)
                self._profiles[profile.address] = profile
            for row in self._store.list_vpn_hosts():
                key = (str(row["endpoint_id"]), str(row["host"]))
                self._hosts[key] = _memory_from_row(row)
            while len(self._profiles) > self.limit and self._evict_one():
                pass
            return len(self._profiles)

    def _save(self, profiles: Iterable[VpnProfile]) -> None:
        if self._store is None:
            return
        rows = [_profile_row(profile) for profile in profiles]
        if rows:
            self._store.save_vpn_endpoints(rows)

    def _save_host(self, address: str, host: str, memory: HostMemory) -> None:
        if self._store is None:
            return
        self._store.save_vpn_host(_memory_row(address, host, memory))

    # -- admission ----------------------------------------------------------

    def admit(self, profiles: Iterable[VpnProfile]) -> list[VpnProfile]:
        """Add what a catalogue yielded. Known addresses only move ``last_seen_at``."""
        added: list[VpnProfile] = []
        with self._lock:
            seen = self._clock()
            for profile in profiles:
                current = self._profiles.get(profile.address)
                if current is None:
                    if self.is_blacklisted(profile.address):
                        continue
                    if len(self._profiles) >= self.limit and not self._evict_one(
                        disposable_only=True
                    ):
                        # A full pool is not a closed pool: when it holds only the countries the
                        # catalogue listed first, a host that refuses those countries has no rung
                        # at all. One endpoint per country comes before a second one, so a new
                        # candidate from an absent country displaces the worst of the most
                        # represented one (§9.2b.2).
                        victim = self._diversity_victim(profile.country)
                        if victim is None:
                            continue  # a candidate nobody has judged yet is not disposable
                        self._forget(victim.address)
                    profile.last_seen_at = seen
                    self._profiles[profile.address] = profile
                    added.append(profile)
                else:
                    current.last_seen_at = seen
            if added:
                self._save(added)
        return added

    def get(self, address: str) -> VpnProfile | None:
        with self._lock:
            return self._profiles.get(address)

    def unverified(self, limit: int, preferred: Iterable[str] = ()) -> list[VpnProfile]:
        """Endpoints that most need a dial: the undialled first, then the stalest proof.

        An endpoint with no stored profile is not offered: there is nothing to dial it with, and a
        cycle that cannot dial is a cycle that must not pretend it checked.

        A tunnel that worked this morning says nothing about tonight, and a free endpoint stops
        answering without ever being told: a proof older than :attr:`reverify_for` puts the endpoint
        back in the batch, so a pool full of yesterday's successes cannot turn into a VPN lane that
        never dials again. Only a success buys the window; an endpoint that failed is due again.
        """
        wanted = frozenset(preferred)
        now = self._clock()
        stale = now - self.reverify_for
        with self._lock:
            batch = [
                profile
                for profile in self._profiles.values()
                if not profile.retired
                and not profile.banned(now)
                and not self.is_blacklisted(profile.address)
                and profile.config
                and (
                    profile.successes == 0
                    or profile.last_ok_at is None
                    or profile.last_ok_at <= stale
                )
            ]
        batch.sort(
            key=lambda profile: (
                0 if profile.address in wanted else 1,
                0 if profile.successes == 0 else 1,
                _proof(profile),
            )
        )
        return batch[: max(0, limit)]

    # -- the blacklist and removal -----------------------------------------

    def is_blacklisted(self, address: str) -> bool:
        """Whether this endpoint is out of use right now. The blacklist is a TTL, not a verdict."""
        expiry = self._blacklisted.get(address)
        return expiry is not None and expiry > self._clock()

    def _remember_blacklist(self, addresses: Iterable[str], reason: str) -> list[str]:
        """Blacklist with an expiry, in memory: the endpoint row itself carries its own TTL.

        A separate blacklist table would be the proxy pool's book; here the ban and the retirement are
        columns of the row, so a restart does not lose them and no row is written for the record.
        """
        now = self._clock()
        expiry = now + self.blacklist_for
        fresh: list[str] = []
        with self._lock:
            for address in addresses:
                current = self._blacklisted.get(address)
                if current is not None and current > now + timedelta(minutes=1):
                    continue
                self._blacklisted[address] = expiry
                fresh.append(address)
        return fresh

    def _diversity_victim(self, country: str | None) -> VpnProfile | None:
        """Make room for a country the pool does not carry yet (§9.2b.2).

        A pool capped by distance becomes a pool of the nearest countries — Japan and Korea for a
        European exit — and a media host that refuses those regions then has no tunnel to offer at
        all, although the catalogue listed exits in the regions it does serve. Ranking by country is
        only possible if the pool holds more than one, so when the pool is full and the newcomer's
        country is under-represented, the worst endpoint of the most represented country goes.

        Never the victim: an endpoint the pool proved for one of our hosts, a retired row, or one
        already banned. Caller holds the lock.
        """
        if not country:
            return None
        counts: dict[str, int] = {}
        for profile in self._profiles.values():
            key = profile.country or "??"
            counts[key] = counts.get(key, 0) + 1
        known = [key for key in counts if key != "??"]
        if not known:
            return None
        richest = max(known, key=lambda key: counts[key])
        if counts[richest] <= counts.get(country, 0) + 1:
            return None
        carried = {
            address for (address, _host), memory in self._hosts.items() if memory.successes > 0
        }
        now = self._clock()
        pool = [
            profile
            for profile in self._profiles.values()
            if (profile.country or "??") == richest
            and not profile.retired
            and not profile.banned(now)
            and profile.address not in carried
        ]
        if not pool:
            return None

        def worth(profile: VpnProfile) -> float:
            score = 10.0 * _rate(profile.successes, profile.checks)
            if profile.last_ok_at is not None:
                score += 1.0
            return score

        return min(pool, key=worth)

    def _forget(self, address: str) -> None:
        """Drop an endpoint and everything the pool remembered about it. Caller holds the lock."""
        self._profiles.pop(address, None)
        for key in [key for key in self._hosts if key[0] == address]:
            del self._hosts[key]
        if self._store is not None:
            self._store.delete_vpn_endpoints([address])

    def _evict_one(self, *, disposable_only: bool = False) -> bool:
        """Make room for a new candidate by dropping the least useful endpoint.

        The rule is the pool's: an endpoint that has carried OUR content for some host has proof
        worth keeping, and is not the victim. Caller holds the lock.
        """
        carried = {
            address for (address, _host), memory in self._hosts.items() if memory.successes > 0
        }
        pool = [
            profile
            for profile in self._profiles.values()
            if not disposable_only or (profile.checks > 0 and profile.address not in carried)
        ]
        if not pool:
            return False

        def worth(profile: VpnProfile) -> float:
            if profile.retired:
                return -1000.0
            score = 10.0 * _rate(profile.successes, profile.checks)
            if profile.banned(self._clock()):
                score -= 5.0
            if profile.last_ok_at is not None:
                score += 1.0
            return score

        victim = min(pool, key=worth)
        self._forget(victim.address)
        return True

    def _drop(self, address: str) -> None:
        with self._lock:
            self._profiles.pop(address, None)
            for key in [key for key in self._hosts if key[0] == address]:
                del self._hosts[key]
            if self._store is not None:
                self._store.delete_vpn_endpoints([address])

    def prune(self) -> dict[str, int]:
        """Retire what never answered, delete what is relatively dead, release expired blacklists.

        The three steps and their evidence are the pool's (§9.2b.3); only the accounting is local.
        """
        now = self._clock()
        retired: list[str] = []
        dead: list[str] = []
        with self._lock:
            for profile in list(self._profiles.values()):
                if (
                    not profile.retired
                    and profile.successes == 0
                    and profile.checks >= RETIRE_AFTER_CHECKS
                ):
                    profile.retired = True
                    retired.append(profile.address)
                    self._save([profile])
                if _dead(profile, now):
                    dead.append(profile.address)
            for address in retired:
                self._remember_blacklist([address], RETIRED_REASON)
            for address in dead:
                self._remember_blacklist([address], DEAD_REASON)
                self._drop(address)
            released = [a for a, expiry in self._blacklisted.items() if expiry <= now]
            for address in released:
                del self._blacklisted[address]
        return {"retired": len(retired), "deleted": len(dead), "released": len(released)}

    # -- choosing -----------------------------------------------------------

    def candidates(self, host: str | None = None, *, limit: int = 6) -> list[VpnProfile]:
        """The endpoints worth dialling, best first, by the one ranking rule (§9.2b.2).

        With a host, what each endpoint carried for *that* host decides first; the country hint the
        host answers decides next; latency and the last measured rate only separate what those two
        could not. Without a host there is no per-host memory to consult, so the general counters
        decide — which is what a cycle dials against.
        """
        now = self._clock()

        def rank(profile: VpnProfile) -> tuple[float, float]:
            memory = self._hosts.get((profile.address, host)) if host else None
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
            if profile.country and profile.country.upper() in self.country_hints:
                score += 4.0
            if profile.successes:
                score += 2.0
            score += 6.0 * _rate(profile.successes, profile.checks)
            score -= min(profile.consecutive_failures, 5) * 0.5
            # A click that just failed on this endpoint is a fresh verdict: yesterday's count is
            # history, not a reason to hand the player the same dead exit again.
            if (
                profile.consecutive_failures
                and profile.last_checked_at is not None
                and now - profile.last_checked_at < timedelta(minutes=RECENT_FAILURE_MINUTES)
            ):
                score -= 4.0
            if profile.capacity_bps is not None:
                score += (
                    CAPACITY_WEIGHT
                    * min(profile.capacity_bps / 1024.0, CAPACITY_CEILING_KBPS)
                    / CAPACITY_CEILING_KBPS
                )
            latency = profile.latency_ms if profile.latency_ms is not None else 3000
            score -= min(latency, 8000) / 8000
            return (score, -(profile.latency_ms or 8000))

        with self._lock:
            usable = [
                profile
                for profile in self._profiles.values()
                if not profile.retired
                and not profile.banned(now)
                and not self.is_blacklisted(profile.address)
                and profile.config
            ]
            usable.sort(key=rank, reverse=True)
            out: list[VpnProfile] = []
            for profile in usable:
                memory = self._hosts.get((profile.address, host)) if host else None
                if memory is not None and memory.banned_until and memory.banned_until > now:
                    continue
                out.append(profile)
                if len(out) >= limit:
                    break
            return out

    def sticky(self, host: str, *, max_age_seconds: int | None = None) -> VpnProfile | None:
        """The endpoint that last worked for this host, if it is still usable (§9.2b.2)."""
        now = self._clock()
        oldest = None if max_age_seconds is None else now - timedelta(seconds=max_age_seconds)
        best: tuple[datetime, VpnProfile] | None = None
        with self._lock:
            for (address, memory_host), memory in self._hosts.items():
                if memory_host != host or memory.last_ok_at is None or memory.successes == 0:
                    continue
                if oldest is not None and memory.last_ok_at < oldest:
                    continue
                if memory.banned_until is not None and memory.banned_until > now:
                    continue
                profile = self._profiles.get(address)
                if (
                    profile is None
                    or profile.retired
                    or profile.banned(now)
                    or self.is_blacklisted(address)
                    or not profile.config
                ):
                    continue
                if best is None or memory.last_ok_at > best[0]:
                    best = (memory.last_ok_at, profile)
        return best[1] if best else None

    # -- what a dial taught -------------------------------------------------

    def note_verification(
        self,
        address: str,
        *,
        ok: bool,
        latency_ms: int | None = None,
        country: str | None = None,
    ) -> None:
        """The outcome of the dial itself: the tunnel came up (or did not), from where."""
        now = self._clock()
        with self._lock:
            profile = self._profiles.get(address)
            if profile is None:
                return
            profile.last_checked_at = now
            profile.checks += 1
            if country:
                profile.country = country.upper()
            if ok:
                profile.successes += 1
                profile.consecutive_failures = 0
                profile.last_ok_at = now
                profile.banned_until = None
                if latency_ms is not None:
                    profile.latency_ms = latency_ms
            else:
                profile.failures += 1
                profile.consecutive_failures += 1
                if profile.consecutive_failures >= self.ban_failures:
                    profile.banned_until = now + self.ban
            self._save([profile])

    def note_success(
        self,
        address: str,
        host: str,
        latency_ms: int | None = None,
        capacity_bps: float | None = None,
    ) -> None:
        """OUR content came through this endpoint, for this host — the proof per host (§9.2b.3)."""
        now = self._clock()
        with self._lock:
            profile = self._profiles.get(address)
            if profile is None:
                return
            profile.successes += 1
            profile.checks += 1
            profile.consecutive_failures = 0
            profile.last_ok_at = now
            profile.last_checked_at = now
            profile.banned_until = None
            if latency_ms is not None:
                profile.latency_ms = latency_ms
            if capacity_bps is not None:
                profile.capacity_bps = float(capacity_bps)
            memory = self._hosts.setdefault((address, host), HostMemory())
            memory.successes += 1
            memory.consecutive_failures = 0
            memory.last_ok_at = now
            memory.banned_until = None
            if latency_ms is not None:
                memory.latency_ms = latency_ms
            self._save([profile])
            self._save_host(address, host, memory)

    def note_failure(self, address: str, host: str | None = None) -> None:
        now = self._clock()
        with self._lock:
            profile = self._profiles.get(address)
            if profile is None:
                return
            profile.failures += 1
            profile.checks += 1
            profile.last_checked_at = now
            # A media host refusing one exit is a fact about (endpoint, host), not a verdict on
            # the endpoint for every other source: only a dial/verification failure (host=None)
            # advances the endpoint's global failure streak and ban. Otherwise one source that
            # blocks a country would remove a working exit from every other source's ladder.
            if host is None:
                profile.consecutive_failures += 1
                if profile.consecutive_failures >= self.ban_failures:
                    profile.banned_until = now + self.ban
            self._save([profile])
            if host is None:
                return
            memory = self._hosts.setdefault((address, host), HostMemory())
            memory.failures += 1
            memory.consecutive_failures += 1
            if memory.consecutive_failures >= HOST_BAN_FAILURES:
                memory.banned_until = now + timedelta(minutes=HOST_BAN_MINUTES)
            self._save_host(address, host, memory)

    # -- reporting ----------------------------------------------------------

    def stats(self) -> dict:
        """Counters only — never an endpoint address, never a profile, never a key (§9.2b.8)."""
        now = self._clock()
        with self._lock:
            profiles = list(self._profiles.values())
            usable = [
                p
                for p in profiles
                if not p.retired and not p.banned(now) and not self.is_blacklisted(p.address)
            ]
            countries: dict[str, int] = {}
            for profile in usable:
                key = (profile.country or "?").upper()
                countries[key] = countries.get(key, 0) + 1
            proven = len({a for (a, _host), m in self._hosts.items() if m.successes > 0})
            return {
                "pool": len(profiles),
                "usable": len(usable),
                "banned": sum(1 for p in profiles if p.banned(now)),
                "retired": sum(1 for p in profiles if p.retired),
                "blacklisted": sum(1 for expiry in self._blacklisted.values() if expiry > now),
                "countries": dict(sorted(countries.items(), key=lambda item: -item[1])),
                # A host is "proven" only where some endpoint actually carried our content; a row
                # written by failures alone proves nothing and is not counted (§9.2b.3).
                "hosts_proven": len(
                    {host for (_a, host), memory in self._hosts.items() if memory.successes > 0}
                ),
                "endpoints_proven": proven,
                "profiles": sum(1 for p in profiles if p.config),
                "last_run_at": _iso(self.last_run_at),
                "last_run_error": self.last_run_error,
                "last_run": self.last_run_counts,
            }


class VpnDiscovery:
    """One scheduled cycle: read the catalogues, admit what is new, dial a few of them.

    Serial, because a tunnel is one resource (§9.2b.4), and small, because the whole poll loop lives
    in one budget (§15.5). Nothing here raises at the caller: a catalogue that is down, or an endpoint
    that will not dial, lowers what this cycle achieved and is reported.
    """

    def __init__(
        self,
        pool: VpnPool,
        *,
        catalogues: Iterable[str],
        fetch: Callable[[str], str],
        start: Callable[[VpnProfile], bool],
        settle: Callable[[], None],
        probe: Callable[[VpnProfile, str, Mapping[str, str], int], tuple[int, int]],
        verify_batch: int = 3,
        verify_timeout_seconds: int = 15,
        targets: Callable[[], Sequence[tuple[str, str, Mapping[str, str]]]] | None = None,
        timing: Callable[[], float] = time.monotonic,
        busy: Callable[[], bool] | None = None,
    ) -> None:
        self.pool = pool
        self.catalogues = tuple(catalogues)
        self.verify_batch = max(1, verify_batch)
        self.verify_timeout_seconds = verify_timeout_seconds
        self._fetch = fetch
        self._start = start
        self._settle = settle
        self._probe = probe
        self._targets = targets
        # The moment a proof started and ended, in monotonic seconds: the rate the pool ranks on is
        # bytes over wall time, and a test pins the clock so the measured rate is exact.
        self._timing = timing
        # Whether a click is using the tunnel right now. A probe dials one endpoint and tears it down
        # again, so a cycle that ran during a stream would take the tunnel out from under the player;
        # a click outranks a probe, and the backlog keeps for the next cycle (§9.2b.6).
        self._busy = busy
        self._turn = itertools.count()

    def run(self) -> dict:
        """Do one cycle and return what it did, for the log line and for ``/v1/stats``."""
        found = 0
        admitted: list[str] = []
        errors: list[str] = []
        for url in self.catalogues:
            try:
                body = self._fetch(url)
            except Exception as error:  # noqa: BLE001 - a catalogue being down is not an outage
                errors.append(f"{_host_of(url)}: {type(error).__name__}")
                continue
            profiles = parse_catalogue(body, _host_of(url))
            found += len(profiles)
            admitted.extend(p.address for p in self.pool.admit(profiles))

        checked, working = self._dial_batch(admitted)
        pruned = self.pool.prune()

        self.pool.last_run_at = utcnow()
        self.pool.last_run_error = "; ".join(errors) or None
        self.pool.last_run_counts = {
            "found": found,
            "added": len(admitted),
            "checked": checked,
            "working": working,
            "retired": pruned["retired"],
            "deleted": pruned["deleted"],
            "released": pruned["released"],
        }
        return dict(self.pool.last_run_counts)

    def _dial_batch(self, preferred: Sequence[str]) -> tuple[int, int]:
        """Dial the endpoints that need it most: this cycle's admissions, then the backlog."""
        batch = self.pool.unverified(self.verify_batch, preferred)
        if not batch:
            return 0, 0
        if not self._media_targets():
            # The proof is OUR content, not a status page: with no live address to carry there is
            # nothing yet that a dial could prove, so the cycle reports it and does not guess.
            return 0, 0
        working = 0
        checked = 0
        for profile in batch:
            if self._busy is not None and self._busy():
                # A stream is riding the tunnel: its click outranks this probe, and the endpoint
                # stays unjudged for the next cycle rather than the player losing its egress.
                break
            verification = self.dial(profile)
            checked += 1
            self.pool.note_verification(
                profile.address,
                ok=verification.ok,
                latency_ms=verification.latency_ms,
                country=verification.country,
            )
            if verification.ok and verification.host:
                # Per host, exactly as the proxy pool does it: the ladder starts from what this
                # endpoint already carried, and the rate it carried it at travels with it.
                self.pool.note_success(
                    profile.address,
                    verification.host,
                    verification.latency_ms,
                    capacity_bps=verification.rate_bps,
                )
            if verification.ok:
                working += 1
        return checked, working

    def dial(self, profile: VpnProfile) -> Verification:
        """Dial one endpoint and prove OUR content through it. Never raises.

        One at a time, because a tunnel is one resource, and the tunnel is torn down again before this
        returns: a discovery cycle that left one up would be an egress the operator never asked for
        (§9.2b.4). The proof is the same small range request the proxy cycle uses, so both pools are
        judged by one yardstick, and the rate measured here is the number the ranking keeps.
        """
        targets = self._media_targets()
        if not targets:
            return Verification(ok=False, country=profile.country)
        if not self._start(profile):
            return Verification(ok=False, country=profile.country)
        try:
            for host, url, headers in targets:
                started = self._timing()
                try:
                    status, read = self._probe(profile, url, headers, self.verify_timeout_seconds)
                except Exception:  # noqa: BLE001 - a failed media fetch is a verdict, not an error
                    continue
                elapsed = self._timing() - started
                if status < 400 and read:
                    return Verification(
                        ok=True,
                        latency_ms=int(elapsed * 1000),
                        country=profile.country,
                        host=host,
                        rate_bps=read / max(elapsed, 0.001),
                    )
            return Verification(ok=False, country=profile.country)
        finally:
            self._settle()

    def _media_targets(self) -> list[tuple[str, str, Mapping[str, str]]]:
        """One live address per enabled source, rotated between dials as the proxy twin rotates."""
        if self._targets is None:
            return []
        try:
            targets = list(self._targets())
        except Exception:  # noqa: BLE001 - a source that cannot be resolved this cycle is skipped
            return []
        if not targets:
            return []
        start = next(self._turn) % len(targets)
        return targets[start:] + targets[:start]


def _host_of(url: str) -> str:
    return urlsplit(url).netloc or "catalogue"


def _profile_from_row(row: Mapping[str, object]) -> VpnProfile:
    return VpnProfile(
        address=str(row["endpoint"]).lower(),
        kind=str(row["kind"]),
        config=str(row.get("config") or ""),
        source=str(row["source"]),
        country=str(row["country"]).upper() if row.get("country") else None,
        public_key=str(row["public_key"]) if row.get("public_key") else None,
        first_seen_at=_parse(row.get("first_seen_at")) or utcnow(),
        last_seen_at=_parse(row.get("last_seen_at")) or utcnow(),
        last_checked_at=_parse(row.get("last_checked_at")),
        last_ok_at=_parse(row.get("last_ok_at")),
        checks=int(row.get("checks") or 0),
        successes=int(row.get("successes") or 0),
        failures=int(row.get("failures") or 0),
        consecutive_failures=int(row.get("consecutive_failures") or 0),
        latency_ms=int(row["latency_ms"]) if row.get("latency_ms") is not None else None,
        capacity_bps=float(row["capacity_bps"]) if row.get("capacity_bps") is not None else None,
        banned_until=_parse(row.get("banned_until")),
        retired=bool(row.get("retired") or 0),
    )


def _profile_row(profile: VpnProfile) -> dict:
    return {
        "id": profile.address,
        "kind": profile.kind,
        "endpoint": profile.address,
        "country": profile.country,
        "public_key": profile.public_key,
        "config": profile.config,
        "source": profile.source,
        "first_seen_at": _iso(profile.first_seen_at),
        "last_seen_at": _iso(profile.last_seen_at),
        "last_checked_at": _iso(profile.last_checked_at),
        "last_ok_at": _iso(profile.last_ok_at),
        "checks": profile.checks,
        "successes": profile.successes,
        "failures": profile.failures,
        "consecutive_failures": profile.consecutive_failures,
        "latency_ms": profile.latency_ms,
        "capacity_bps": profile.capacity_bps,
        "banned_until": _iso(profile.banned_until),
        "retired": 1 if profile.retired else 0,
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
        "endpoint_id": address,
        "host": host,
        "successes": memory.successes,
        "failures": memory.failures,
        "consecutive_failures": memory.consecutive_failures,
        "latency_ms": memory.latency_ms,
        "last_ok_at": _iso(memory.last_ok_at),
        "banned_until": _iso(memory.banned_until),
    }


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat() if moment else None


__all__ = [
    "CLIENT_KIND",
    "MAX_PER_CATALOGUE",
    "VpnDiscovery",
    "VpnPool",
    "VpnProfile",
    "parse_catalogue",
    "profile_from_config",
]
