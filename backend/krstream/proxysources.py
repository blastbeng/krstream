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

Verification is what turns a candidate into something the router may use, and it is a check of the
proxy itself: one request through it to a neutral endpoint that answers with the caller's exit
country. That answer is stored, because the exit country is the single fact that decides whether a
media edge will serve the request at all. Latency is measured the same way and used for ranking.
"""

from __future__ import annotations

import ipaddress
import json
import re
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from krstream.proxypool import ProxyCandidate, ProxyPool

# ``ip:port`` anywhere in a body, with or without the scheme in front.
_ADDRESS = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})(?![\d])")
_COUNTRY = re.compile(r"\bloc=([A-Za-z]{2})\b")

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


@dataclass(frozen=True, slots=True)
class Verification:
    """What one check of a proxy taught: did it answer, how fast, and from where."""

    ok: bool
    latency_ms: int | None = None
    country: str | None = None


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
    """One ``ip:port`` per line, or the same wrapped in a URL or a table."""
    found: dict[str, ProxyCandidate] = {}
    for match in _ADDRESS.finditer(body):
        address = f"{match.group(1)}:{match.group(2)}"
        if address in found or not usable_address(address):
            continue
        found[address] = ProxyCandidate(address=address, source=source)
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
        # "https" here means the proxy carries CONNECT for https targets, which is what a media
        # edge needs; only a row that speaks neither is useless to us.
        if isinstance(protocols, list) and protocols and not {"http", "https"} & set(protocols):
            continue
        country = row.get("country") or row.get("countryCode")
        found[address] = ProxyCandidate(
            address=address,
            source=source,
            country=str(country).upper() if country else None,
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

    def run(self) -> dict:
        """Do one cycle and return what it did, for the log line and for ``/v1/stats``."""
        found = 0
        added = 0
        errors: list[str] = []
        for url in self.lists:
            try:
                body = self._fetch(url)
            except Exception as error:  # noqa: BLE001 - a list being down is not an outage
                errors.append(f"{_host_of(url)}: {type(error).__name__}")
                continue
            candidates = parse_list(body, _host_of(url))
            found += len(candidates)
            added += self.pool.add_many(candidates)

        checked, working = self._verify_batch()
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

    def _verify_batch(self) -> tuple[int, int]:
        """Check the candidates that need it most: never checked first, then worst reputation."""
        batch = self.pool.unverified(self.verify_batch)
        if not batch:
            return 0, 0
        working = 0
        with ThreadPoolExecutor(max_workers=VERIFY_WORKERS) as workers:
            futures = {workers.submit(self.check, entry.address): entry for entry in batch}
            for future in as_completed(futures):
                entry = futures[future]
                verification = future.result()
                self.pool.note_verification(
                    entry.address,
                    ok=verification.ok,
                    latency_ms=verification.latency_ms,
                    country=verification.country,
                )
                if verification.ok:
                    working += 1
        return len(batch), working

    def check(self, address: str) -> Verification:
        """Ask one proxy to fetch the neutral endpoint. Never raises."""
        started = time.monotonic()
        try:
            status, body = self._probe(
                f"http://{address}", self.probe_url, self.probe_timeout_seconds
            )
        except Exception:  # noqa: BLE001 - a proxy that fails is a result, not an error
            return Verification(ok=False)
        latency_ms = int((time.monotonic() - started) * 1000)
        if status != 200:
            return Verification(ok=False, latency_ms=latency_ms)
        return Verification(ok=True, latency_ms=latency_ms, country=parse_country(body))


def _host_of(url: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(url).netloc or "list"
