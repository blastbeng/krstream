"""Discovery: what the lists say, what is taken from them, and what a check teaches.

Every address here is from a documentation range (``203.0.113.0/24``), so nothing in this file is a
real proxy: the parsing rules and the pool's reactions are what is under test, offline.
"""

from __future__ import annotations

import time

from krstream.proxypool import ProxyPool
from krstream.proxysources import (
    ProxyDiscovery,
    parse_country,
    parse_json,
    parse_list,
    parse_plain,
    usable_address,
)

LIST_A = """# a plain list
203.0.113.7:8080
http://203.0.113.8:3128
203.0.113.7:8080
203.0.113.9:99999
10.1.2.3:8080  # secret-check: allow
127.0.0.1:9999
169.254.10.10:8080
not an address
"""

GEONODE = {
    "data": [
        {"ip": "203.0.113.20", "port": "3000", "country": "US", "protocols": ["http"]},
        {"ip": "203.0.113.21", "port": "3128", "country": "fr", "protocols": ["https"]},
        {"ip": "203.0.113.22", "port": "8080", "country": "US", "protocols": ["socks5"]},
        {
            "ip": "192.168.1.5",  # secret-check: allow
            "port": "8080",
            "country": "US",
            "protocols": ["http"],
        },
        {"ip": "203.0.113.20", "port": "3000", "country": "US", "protocols": ["http"]},
    ]
}


def test_a_plain_list_yields_the_addresses_and_nothing_that_points_inside_this_network() -> None:
    found = parse_plain(LIST_A, "list")
    assert [candidate.address for candidate in found] == ["203.0.113.7:8080", "203.0.113.8:3128"]
    assert {candidate.source for candidate in found} == {"list"}


def test_an_address_is_only_usable_when_it_is_a_routable_ipv4_and_a_real_port() -> None:
    assert usable_address("203.0.113.7:8080")
    for address in (
        "10.0.0.1:80",  # secret-check: allow
        "172.16.5.4:3128",  # secret-check: allow
        "192.168.0.10:8080",  # secret-check: allow
        "127.0.0.1:8080",
        "169.254.169.254:80",
        "100.64.0.1:8080",
        "203.0.113.7:0",
        "203.0.113.7:70000",
        "example.invalid:80",
        "203.0.113.7",
    ):
        assert not usable_address(address), address


def test_the_json_shape_keeps_the_country_and_every_protocol_we_can_speak() -> None:
    found = {candidate.address: candidate for candidate in parse_json(GEONODE, "geonode")}
    assert found["203.0.113.20:3000"].country == "US"
    assert found["203.0.113.21:3128"].country == "FR"
    # A socks row is kept with the scheme it must be dialled with, not thrown away as unusable.
    assert found["203.0.113.22:8080"].scheme == "socks5"
    assert "192.168.1.5:8080" not in found  # secret-check: allow (inside this network)
    assert len(found) == 3


def test_a_body_is_sniffed_so_one_parser_serves_every_list() -> None:
    assert len(parse_list(LIST_A, "a")) == 2
    assert len(parse_list('{"data": [{"ip": "203.0.113.30", "port": 81}]}', "b")) == 1
    # a JSON body that is broken is not a reason to lose the addresses inside it
    assert len(parse_list('{"data": [ broken ] 203.0.113.31:82', "c")) == 1


def test_the_exit_country_is_read_from_the_probe_answer() -> None:
    body = "fl=abc\nh=www.cloudflare.com\nip=203.0.113.1\nts=1\nloc=US\ntls=TLSv1.3\n"
    assert parse_country(body) == "US"
    assert parse_country("no country here") is None


# -- one discovery cycle ----------------------------------------------------


class FakeStore:
    def __init__(self) -> None:
        self.discoveries: list[dict] = []

    def record_discovery(self, **kwargs) -> None:
        self.discoveries.append(kwargs)


def discovery(pool: ProxyPool, *, bodies: dict[str, object], probes: dict[str, object]):
    store = FakeStore()

    def fetch(url: str) -> str:
        answer = bodies[url]
        if isinstance(answer, Exception):
            raise answer
        return str(answer)

    def probe(proxy: str, url: str, timeout: int) -> tuple[int, str]:
        answer = probes.get(proxy, (0, ""))
        if isinstance(answer, Exception):
            raise answer
        return answer

    instance = ProxyDiscovery(
        pool,
        lists=tuple(bodies),
        probe_url="https://probe.invalid/trace",
        verify_batch=20,
        fetch=fetch,
        probe=probe,
        store=store,
    )
    return instance, store


def test_a_cycle_admits_what_is_new_and_checks_what_it_admitted() -> None:
    pool = ProxyPool(limit=50)
    instance, store = discovery(
        pool,
        bodies={"https://list-a.invalid/plain": LIST_A},
        probes={"http://203.0.113.7:8080": (200, "loc=US\n"), "http://203.0.113.8:3128": (0, "")},
    )
    summary = instance.run()
    assert summary["found"] == 2
    assert summary["added"] == 2
    assert summary["checked"] == 2
    assert summary["working"] == 1

    good = pool.get("203.0.113.7:8080")
    bad = pool.get("203.0.113.8:3128")
    assert good is not None and good.country == "US" and good.successes == 1
    assert bad is not None and bad.successes == 0 and bad.failures == 1
    assert pool.last_discovery_at is not None
    assert store.discoveries and store.discoveries[0]["ok"] is True


def test_a_list_that_is_down_does_not_stop_the_others() -> None:
    pool = ProxyPool(limit=50)
    instance, _ = discovery(
        pool,
        bodies={
            "https://down.invalid/x": OSError("connection refused"),
            "https://list-a.invalid/plain": "203.0.113.40:8080",
        },
        probes={"http://203.0.113.40:8080": (200, "loc=CA")},
    )
    summary = instance.run()
    assert summary["added"] == 1
    assert pool.last_discovery_error is not None and "down.invalid" in pool.last_discovery_error


def test_a_proxy_that_keeps_failing_is_banned_and_then_retired() -> None:
    pool = ProxyPool(limit=50, ban_failures=2)
    instance, _ = discovery(
        pool,
        bodies={"https://list-a.invalid/plain": "203.0.113.50:8080"},
        probes={"http://203.0.113.50:8080": (0, "")},
    )
    instance.run()  # check 1
    pool.unverified(10)  # still a candidate: banned after the second failure
    instance._verify_batch()
    entry = pool.get("203.0.113.50:8080")
    assert entry is not None and entry.banned_until is not None
    assert pool.candidates("e8.source.invalid", limit=5) == []


def test_a_proxy_that_never_answered_once_is_retired_and_deleted() -> None:
    pool = ProxyPool(limit=50)
    pool.add_many(parse_plain("203.0.113.60:8080", "list"))
    for _ in range(3):
        pool.note_verification("203.0.113.60:8080", ok=False)
    pruned = pool.prune()
    assert pruned["retired"] == 1
    assert pool.get("203.0.113.60:8080").retired is True
    # the deletion waits for the retention window: a retired entry is not a candidate, not a corpse
    assert pruned["deleted"] == 0


# -- proof of our content ---------------------------------------------------


def discovery_with_targets(pool: ProxyPool, *, probes, media, timing=time.monotonic):
    """A cycle whose candidates must also carry a live media address to count as working.

    ``timing`` is the proof's own clock: the bytes it read over the seconds it took, so a test can
    pin the measured rate instead of racing the wall clock.
    """

    def fetch(url: str) -> str:
        return LIST_A

    def probe(proxy: str, url: str, timeout: int) -> tuple[int, str]:
        answer = probes.get(proxy, (0, ""))
        if isinstance(answer, Exception):
            raise answer
        return answer

    def media_probe(proxy: str, url: str, headers, timeout: int) -> tuple[int, int]:
        answer = media.get(proxy, (0, 0))
        if isinstance(answer, Exception):
            raise answer
        return answer

    instance = ProxyDiscovery(
        pool,
        lists=("https://list-a.invalid/plain",),
        probe_url="https://probe.invalid/trace",
        verify_batch=20,
        fetch=fetch,
        probe=probe,
        targets=lambda: [("media.example", "https://media.example/a.m3u8", {"Referer": "x"})],
        media_probe=media_probe,
        timing=timing,
    )
    return instance


def test_a_proxy_that_answers_a_status_page_but_not_our_media_is_not_working() -> None:
    """The pool's worst failure mode: healthy in every counter, useless on a click."""
    pool = ProxyPool(limit=50)
    instance = discovery_with_targets(
        pool,
        probes={"http://203.0.113.7:8080": (200, "loc=US\n")},
        media={"http://203.0.113.7:8080": (403, 0)},
    )
    instance.run()

    entry = pool.get("203.0.113.7:8080")
    assert entry is not None
    assert entry.successes == 0  # it never carried our content
    assert entry.failures == 1


def test_a_proxy_that_carries_our_content_is_recorded_for_that_host() -> None:
    pool = ProxyPool(limit=50)
    instance = discovery_with_targets(
        pool,
        probes={"http://203.0.113.7:8080": (200, "loc=US\n")},
        media={"http://203.0.113.7:8080": (206, 4096)},
    )
    instance.run()

    entry = pool.get("203.0.113.7:8080")
    assert entry is not None and entry.successes >= 1
    memory = pool.host_memory("203.0.113.7:8080", "media.example")
    assert memory is not None and memory.successes == 1


def test_a_discovery_proof_records_the_throughput_it_measured() -> None:
    """The proof carries the bytes it read over the seconds they took: the entry's capacity is that rate."""
    pool = ProxyPool(limit=50)
    started = {"t": 0.0}

    def timing() -> float:
        started["t"] += 0.1
        return started["t"]

    instance = discovery_with_targets(
        pool,
        probes={"http://203.0.113.7:8080": (200, "loc=US\n")},
        media={"http://203.0.113.7:8080": (206, 65_536)},
        timing=timing,
    )
    instance.run()

    entry = pool.get("203.0.113.7:8080")
    assert entry is not None
    assert entry.capacity_bps == 655_360.0  # 65536 bytes read in 0.1 s
    memory = pool.host_memory("203.0.113.7:8080", "media.example")
    assert memory is not None and memory.successes == 1  # the proof is per host
