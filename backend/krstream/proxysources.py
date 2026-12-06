"""Where candidate proxies come from, and how one is checked before the router trusts it.

The pool is filled by a scheduled cycle, not by a hand-written list. Five public, keyless endpoints
are the shipped defaults (see :data:`krstream.config.DEFAULT_PROXY_LISTS`); each is one ``GET`` per
cycle, and an operator can replace the whole set. They speak two shapes:

* **plain text**, one ``ip:port`` (or ``http://ip:port``) per line — the common case;
* **JSON rows** with ``ip``, ``port``, ``country`` and ``protocols`` — the geonode list, which is
  also the only default that says where a proxy sits before it is ever asked.

Discovery is deliberately not trusting: an address is only a candidate once it is a routable IPv4
address and port. Nothing that points inside this network — private, loopback, link-local, shared
address space — is ever taken from a public list, so a poisoned or careless list cannot turn the
media proxy into a way into the LAN.

Verification is what turns a candidate into something the router may use, and it is two checks, not
one. The first is cheap and about the proxy itself: one request through it to a neutral endpoint
that answers with the caller's exit country, which is the fact that decides whether a media edge
will serve the request at all. The second is the one that counts: a real range request for OUR
content, through the candidate, against an address one of the enabled sources minted. A proxy that
answers the neutral endpoint but not our media is not a working route — it is the pool's worst
failure mode, because it looks healthy in every counter and still costs the user a click. Only a
candidate that carries our content is recorded as working for that host, and that record is what
makes the next click instant.
"""

from __future__ import annotations

import ipaddress
import itertools
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from krstream.proxypool import ProxyCandidate, ProxyEntry, ProxyPool

# ``ip:port`` anywhere in a body, with or without the scheme in front.
_ADDRESS = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})(?![\d])")
# A line that names one proxy and its protocol: ``socks5://1.2.3.4:1080``, ``http://…``.
_SCHEMED_LINE = re.compile(
    r"^(?:(socks5h?|socks4a?|https?|http)://)?"
    r"((?:\d{1,3}\.){3}\d{1,3}):(\d{2,5})(?![\d])",
    re.IGNORECASE,
)
_COUNTRY = re.compile(r"\bloc=([A-Za-z]{2})\b")
# How each protocol is called in the lists people publish, mapped to the scheme we dial.
_PROTOCOLS = {"socks5": "socks5", "socks4": "socks4", "http": "http", "https": "http"}

# Never taken from a public list, whatever it says.
_BLOCKED = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",  # secret-check: allow (the guard's own range, never an address we store)
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",  # secret-check: allow (the guard's own range, never an address we store)
        "192.0.0.0/24",
        "192.168.0.0/16",  # secret-check: allow (the guard's own range, never an address we store)
        "198.18.0.0/15",
        "224.0.0.0/4",
        "240.0.0.0/4",
    )
)

# One list never fills the pool on its own: the biggest list is worth a few thousand addresses and
# the pool is worth a few hundred.
MAX_PER_SOURCE = 800

# Checks run side by side: a batch of a hundred proxies, one at a time, would take longer than the
# cycle itself is worth. Eight at once keeps the cycle under a minute on a small box.
VERIFY_WORKERS = 8


# What a media proof asks for: enough of the stream to prove the route carries it, small enough to
# stay inside the probe budget. A proxy that answers the first bytes and then stalls is filtered out
# by the read completing, which is the "works at first, dies after a while" failure this guards.
MEDIA_PROOF_BYTES = 64 * 1024
MEDIA_PROOF_RANGE = f"bytes=0-{MEDIA_PROOF_BYTES - 1}"


@dataclass(frozen=True, slots=True)
class Verification:
    """What one check of a proxy taught: did it answer, how fast, from where, for which host, and
    at what rate it carried our content."""

    ok: bool
    latency_ms: int | None = None
    country: str | None = None
    # The media host this proxy actually carried, when the check proved our content through it.
    host: str | None = None
    # The sustained rate the proof measured through this proxy, in bytes per second: the throughput
    # of that real range request, or nothing when the check never carried our content.
    rate_bps: float | None = None


def usable_address(address: str) -> bool:
    """A proxy address this service may dial: a routable IPv4 address and a real port."""
    host, _, port = address.partition(":")
    if not host or not port.isdigit():
        return False
    number = int(port)
    if not 1 <= number <= 65535:
        return False
    try:
        parsed = ipaddress.ip_address(host)
    except ValueError:
        return False
    if parsed.version != 4:
        return False
    return not any(parsed in network for network in _BLOCKED)


def parse_list(body: str, source: str) -> list[ProxyCandidate]:
    """Read one list body, whatever shape it arrived in."""
    text = body.lstrip()
    if text.startswith(("{", "[")):
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            payload = None
        if payload is not None:
            return parse_json(payload, source)
    return parse_plain(body, source)


def parse_plain(body: str, source: str) -> list[ProxyCandidate]:
    """One ``ip:port`` per line, or the same wrapped in a URL or a table.

    The scheme in front of an address is part of the candidate: a list that says
    ``socks5://1.2.3.4:1080`` names a proxy that speaks SOCKS only, and dialling it as an HTTP
    proxy is a guaranteed failure. A bare address keeps the historical HTTP assumption.
    """
    found: dict[str, ProxyCandidate] = {}
    for line in body.splitlines():
        match = _SCHEMED_LINE.match(line.strip())
        if match is not None:
            scheme = (match.group(1) or "http").lower()
            address = f"{match.group(2)}:{match.group(3)}"
            if address not in found and usable_address(address):
                found[address] = ProxyCandidate(address=address, source=source, scheme=scheme)
            if len(found) >= MAX_PER_SOURCE:
                break
            continue
        for match in _ADDRESS.finditer(line):
            address = f"{match.group(1)}:{match.group(2)}"
            if address in found or not usable_address(address):
                continue
            found[address] = ProxyCandidate(address=address, source=source)
            if len(found) >= MAX_PER_SOURCE:
                break
        if len(found) >= MAX_PER_SOURCE:
            break
    return list(found.values())


def parse_json(payload: object, source: str) -> list[ProxyCandidate]:
    """The JSON shape: rows carrying their own country, which the plain lists do not."""
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    found: dict[str, ProxyCandidate] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        address = f"{row.get('ip', '')}:{row.get('port', '')}".strip()
        if address in found or not usable_address(address):
            continue
        protocols = row.get("protocols")
        # A row's protocols say how it must be dialled: HTTP CONNECT, SOCKS4 or SOCKS5. A row that
        # names none of the three is not something this service can speak to.
        scheme = None
        if isinstance(protocols, list):
            for protocol in protocols:
                scheme = _PROTOCOLS.get(str(protocol).lower())
                if scheme:
                    break
            if scheme is None:
                continue
        country = row.get("country") or row.get("countryCode")
        found[address] = ProxyCandidate(
            address=address,
            source=source,
            country=str(country).upper() if country else None,
            scheme=scheme or "http",
        )
        if len(found) >= MAX_PER_SOURCE:
            break
    return list(found.values())


def parse_country(body: str) -> str | None:
    match = _COUNTRY.search(body)
    return match.group(1).upper() if match else None


class ProxyDiscovery:
    """One scheduled cycle: read the lists, admit what is new, check a batch of candidates.

    Nothing here raises at the caller: a list that is down, or a probe that times out, lowers what
    this cycle achieved and is reported — it does not stop the poll loop or the API.
    """

    def __init__(
        self,
        pool: ProxyPool,
        *,
        lists: Iterable[str],
        probe_url: str,
        probe_timeout_seconds: int = 6,
        verify_batch: int = 48,
        fetch: Callable[[str], str],
        probe: Callable[[str, str, int], tuple[int, str]],
        store: object | None = None,
        clock: Callable[[], object] | None = None,
        targets: Callable[[], Sequence[tuple[str, str, Mapping[str, str]]]] | None = None,
        media_probe: Callable[[str, str, Mapping[str, str], int], tuple[int, int]] | None = None,
        timing: Callable[[], float] = time.monotonic,
    ) -> None:
        self.pool = pool
        self.lists = tuple(lists)
        self.probe_url = probe_url
        self.probe_timeout_seconds = probe_timeout_seconds
        self.verify_batch = verify_batch
        self._fetch = fetch
        self._probe = probe
        self._store = store
        self._clock = clock
        # What a candidate has to carry to count as working: one live address per enabled source.
        self._targets = targets
        self._media_probe = media_probe
        # The moment a media proof started and ended, in monotonic seconds, not the UTC clock:
        # throughput is bytes over wall time, and a test pins it here so the measured rate is exact.
        self._timing = timing
        self._turn = itertools.count()

    def run(self) -> dict:
        """Do one cycle and return what it did, for the log line and for ``/v1/stats``."""
        found = 0
        added_entries: list[ProxyEntry] = []
        errors: list[str] = []
        for url in self.lists:
            try:
                body = self._fetch(url)
            except Exception as error:  # noqa: BLE001 - a list being down is not an outage
                errors.append(f"{_host_of(url)}: {type(error).__name__}")
                continue
            candidates = parse_list(body, _host_of(url))
            found += len(candidates)
            added_entries.extend(self.pool.admit(candidates))
        added = len(added_entries)

        # The candidates this cycle admitted are judged first: a candidate left unchecked until a
        # later cycle may be evicted before it is ever asked, and the working routes in a list are
        # what the pool exists to find, not the newest addresses in it.
        checked, working = self._verify_batch([entry.address for entry in added_entries])
        pruned = self.pool.prune()

        from datetime import UTC, datetime  # local import keeps the module free of clock magic

        now = datetime.now(UTC)
        self.pool.last_discovery_at = now
        self.pool.last_discovery_error = "; ".join(errors) or None
        self.pool.last_discovery_counts = {
            "found": found,
            "added": added,
            "checked": checked,
            "working": working,
            "retired": pruned["retired"],
            "deleted": pruned["deleted"],
            "released": pruned["released"],
        }
        if self._store is not None:
            self._store.record_discovery(
                found=found,
                added=added,
                ok=bool(working),
                error="; ".join(errors) or None,
                at=now,
            )
        return dict(self.pool.last_discovery_counts)

    def _verify_batch(self, preferred: Sequence[str] = ()) -> tuple[int, int]:
        """Check the candidates that need it most: this cycle's admissions, then the backlog."""
        batch = self.pool.unverified(self.verify_batch, preferred)
        if not batch:
            return 0, 0
        working = 0
        with ThreadPoolExecutor(max_workers=VERIFY_WORKERS) as workers:
            futures = {
                workers.submit(self.check, entry.address, entry.scheme): entry for entry in batch
            }
            for future in as_completed(futures):
                entry = futures[future]
                verification = future.result()
                self.pool.note_verification(
                    entry.address,
                    ok=verification.ok,
                    latency_ms=verification.latency_ms,
                    country=verification.country,
                )
                if verification.ok and verification.host:
                    # The proof is per host: the pool remembers which media edge this address
                    # actually carried, so the next click starts there — and the rate it carried
                    # our content at travels with it, so the ranking keeps the last honest number.
                    self.pool.note_success(
                        entry.address,
                        verification.host,
                        verification.latency_ms,
                        capacity_bps=verification.rate_bps,
                    )
                if verification.ok:
                    working += 1
        return len(batch), working

    def check(self, address: str, scheme: str = "http") -> Verification:
        """Ask one proxy to fetch the neutral endpoint, then to carry our content. Never raises.

        The neutral answer says where the proxy exits; the media answer says whether that exit is
        one our media edge serves. Only the second one makes the candidate usable, and only when a
        source has minted an address to prove against — with an empty catalogue there is nothing to
        carry yet, so the cheap check is all a cycle can do.

        The neutral endpoint is HTTPS, which a CONNECT proxy carries and a SOCKS proxy carries
        through its own tunnel, but many working exits refuse it while carrying plain HTTP media
        perfectly well. A probe that only reaches the origin's TLS is therefore a hint about the
        exit country, never a gate: what decides is whether our content came through.
        """
        proxy = f"{scheme}://{address}"
        country = None
        neutral_ok = False
        try:
            status, body = self._probe(proxy, self.probe_url, self.probe_timeout_seconds)
        except Exception:  # noqa: BLE001 - a proxy that fails is a result, not an error
            status, body = 0, ""
        if status == 200:
            neutral_ok = True
            country = parse_country(body)
        targets = self._media_targets()
        if not targets:
            return Verification(ok=neutral_ok, country=country)
        for host, url, headers in targets:
            started = self._timing()
            try:
                status, read = self._media_probe(proxy, url, headers, self.probe_timeout_seconds)
            except Exception:  # noqa: BLE001 - a failed media fetch is a verdict, not an error
                continue
            if status < 400 and read:
                # The proof read `read` bytes over `elapsed` seconds: its sustained rate is what the
                # pool keeps for the ranking, so the measured throughput is not thrown away.
                elapsed = self._timing() - started
                rate_bps = read / max(elapsed, 0.001)
                return Verification(
                    ok=True,
                    latency_ms=int(elapsed * 1000),
                    country=country,
                    host=host,
                    rate_bps=rate_bps,
                )
        # A proxy that answers a status page and not our media is not a route: reporting it as
        # working is exactly what makes a click wait through eight dead addresses.
        return Verification(ok=False, country=country)

    def fresh_candidates(self, limit: int = 240) -> list[str]:
        """Read the lists right now and return the candidates in them, newest first.

        Each one comes back scheme-qualified (``http://``/``socks5://``): the protocol is half of
        what a route is, and the router dials it in-container (§9.2b.3).

        The router asks this when a click cannot be carried by anything the pool remembers: the
        pool is a cache, and a cache that is empty for a host must not be the end of the question.
        What comes back is admitted to the pool as well, so the candidates that fail are counted
        against it and the ones that work are remembered for the next click.
        """
        found: list[str] = []
        for url in self.lists:
            try:
                body = self._fetch(url)
            except Exception:  # noqa: BLE001 - a list being down is not a failed click
                continue
            candidates = parse_list(body, _host_of(url))
            self.pool.add_many(candidates)
            found.extend(candidate.url for candidate in candidates)
            if len(found) >= limit:
                break
        return found[:limit]

    def _media_targets(self) -> list[tuple[str, str, Mapping[str, str]]]:
        """One live address per enabled source, asked once per cycle and rotated between checks."""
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
    from urllib.parse import urlsplit

    return urlsplit(url).netloc or "list"
