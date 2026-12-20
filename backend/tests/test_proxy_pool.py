"""The pool: ranking, the two kinds of removal, and what survives a restart.

Addresses are documentation addresses (``203.0.113.0/24``): these tests are about the rules, not
about anybody's proxy.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from krstream.proxypool import ProxyCandidate, ProxyPool, _entry_row

BASE = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
HOST = "e8.source.invalid"


class Clock:
    def __init__(self) -> None:
        self.now = BASE

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


def pool(**kwargs) -> tuple[ProxyPool, Clock]:
    clock = Clock()
    options = {"limit": 50, "ban_failures": 3, "ban_minutes": 60, "clock": clock}
    options.update(kwargs)
    return ProxyPool(**options), clock


def seed(instance: ProxyPool, *addresses: str) -> None:
    instance.add_many(ProxyCandidate(address=address, source="list") for address in addresses)


def test_a_candidate_is_admitted_once_and_its_last_seen_moves() -> None:
    instance, clock = pool()
    seed(instance, "203.0.113.1:8080")
    clock.advance(minutes=5)
    assert instance.add_many([ProxyCandidate("203.0.113.1:8080", "other")]) == 0
    entry = instance.get("203.0.113.1:8080")
    assert entry is not None
    assert entry.last_seen_at == clock.now
    assert entry.source == "list"


def test_the_pool_caps_itself_and_drops_a_judged_failure_but_never_an_unasked_candidate() -> None:
    instance, _ = pool(limit=20)
    seed(instance, *[f"203.0.113.{index}:8080" for index in range(1, 21)])
    instance.note_success("203.0.113.1:8080", HOST, 120)
    # Every other row is still waiting for its first check: the pool is full of things it has not
    # judged, and a new address waits instead of pushing one of them out unseen.
    seed(instance, "203.0.113.99:8080")
    assert instance.stats()["pool"] == 20
    assert instance.get("203.0.113.99:8080") is None
    # Once a candidate has been asked and carries nothing, its slot is the one a new address takes.
    assert instance.add_many([ProxyCandidate("203.0.113.98:8080", "list")]) == 0
    instance.note_verification("203.0.113.2:8080", ok=False)
    seed(instance, "203.0.113.98:8080")
    assert instance.stats()["pool"] == 20
    assert instance.get("203.0.113.1:8080") is not None  # the one that works stays
    assert instance.get("203.0.113.98:8080") is not None
    assert instance.get("203.0.113.2:8080") is None


def test_a_proxy_that_worked_for_this_host_is_asked_first() -> None:
    instance, _ = pool(country_hints=("US",))
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080", "203.0.113.3:8080")
    instance.note_verification("203.0.113.3:8080", ok=True, latency_ms=90, country="US")
    instance.note_success("203.0.113.2:8080", HOST, 500)
    ordered = [entry.address for entry in instance.candidates(HOST, limit=3)]
    assert ordered[0] == "203.0.113.2:8080"


def test_a_proxy_in_an_answering_region_outranks_a_verified_one_elsewhere() -> None:
    instance, _ = pool(country_hints=("US",))
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080")
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=80, country="FR")
    instance.note_verification("203.0.113.2:8080", ok=True, latency_ms=200, country="US")
    ordered = [entry.address for entry in instance.candidates(HOST, limit=2)]
    assert ordered == ["203.0.113.2:8080", "203.0.113.1:8080"]


def test_a_proxy_that_measured_a_real_rate_outranks_a_faster_answer() -> None:
    """Latency is how fast a proxy answers; throughput is whether it can feed a player.

    Both candidates have answered here, so this is the tier the ranking decides on its own, and the
    number that decides it is the rate the proof measured through each of them.
    """
    instance, _ = pool()
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080")
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=90)
    instance.note_verification("203.0.113.2:8080", ok=True, latency_ms=2_400)
    instance.note_success(
        "203.0.113.1:8080", HOST, 95, capacity_bps=18_000.0
    )  # burst, then trickle
    instance.note_success("203.0.113.2:8080", HOST, 2_300, capacity_bps=210_000.0)
    ordered = [entry.address for entry in instance.candidates(HOST, limit=2)]
    assert ordered == ["203.0.113.2:8080", "203.0.113.1:8080"]


def test_a_recorded_rate_is_the_last_one_measured_not_the_best() -> None:
    """A proxy that has begun to trickle has to fall back on its own next proof."""
    instance, _ = pool()
    seed(instance, "203.0.113.1:8080")
    instance.note_success("203.0.113.1:8080", HOST, 100, capacity_bps=220_000.0)
    instance.note_success("203.0.113.1:8080", HOST, 110, capacity_bps=40_000.0)
    entry = instance.get("203.0.113.1:8080")
    assert entry is not None and entry.capacity_bps == 40_000.0


def test_failures_in_a_row_ban_a_proxy_until_the_ban_expires() -> None:
    instance, clock = pool(ban_failures=3, ban_minutes=60)
    seed(instance, "203.0.113.1:8080")
    for _ in range(3):
        instance.note_failure("203.0.113.1:8080", HOST)
    assert instance.candidates(HOST, limit=5) == []
    clock.advance(minutes=61)
    assert [entry.address for entry in instance.candidates(HOST, limit=5)] == ["203.0.113.1:8080"]
    assert instance.stats()["banned"] == 0


def test_a_success_clears_the_ban_and_the_counters() -> None:
    instance, _ = pool(ban_failures=2)
    seed(instance, "203.0.113.1:8080")
    instance.note_failure("203.0.113.1:8080", HOST)
    instance.note_failure("203.0.113.1:8080", HOST)
    instance.note_success("203.0.113.1:8080", HOST, 150)
    entry = instance.get("203.0.113.1:8080")
    assert entry is not None
    assert entry.banned_until is None
    assert entry.consecutive_failures == 0
    assert entry.last_ok_at is not None


def test_a_proxy_that_fails_for_one_host_is_skipped_for_that_host_only() -> None:
    instance, _ = pool()
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080")
    instance.note_failure("203.0.113.1:8080", HOST)
    instance.note_failure("203.0.113.1:8080", HOST)
    assert "203.0.113.1:8080" not in [e.address for e in instance.candidates(HOST, limit=5)]
    assert "203.0.113.1:8080" in [e.address for e in instance.candidates("other.invalid", limit=5)]


def test_an_attempt_that_only_ran_out_of_time_never_bans_the_route() -> None:
    """§9.2b.2, §18: our clock is not the route's answer.

    A free proxy that carries our media takes eight to ten seconds to the first byte. Counting the
    time we chose as a strike banned the one address with proof for a host and handed the next click
    addresses nobody had checked. An inconclusive attempt stays in the arithmetic and never bans; a
    conclusive refusal still does.
    """
    instance, _ = pool(ban_failures=2)
    seed(instance, "203.0.113.1:8080")
    instance.note_success("203.0.113.1:8080", HOST, 100)

    for _ in range(4):
        instance.note_failure("203.0.113.1:8080", HOST, conclusive=False)

    entry = instance.get("203.0.113.1:8080")
    assert entry is not None
    assert entry.consecutive_failures == 0  # counted as an attempt, not as a verdict
    assert entry.banned_until is None
    memory = instance.host_memory("203.0.113.1:8080", HOST)
    assert memory is not None and memory.banned_until is None
    # the proof for this host was not disproven: the route is still the one handed first
    sticky = instance.sticky(HOST)
    assert sticky is not None and sticky.address == "203.0.113.1:8080"

    instance.note_failure("203.0.113.1:8080", HOST, conclusive=True)
    instance.note_failure("203.0.113.1:8080", HOST, conclusive=True)
    entry = instance.get("203.0.113.1:8080")
    assert entry is not None and entry.banned_until is not None
    assert instance.candidates(HOST, limit=5) == []


def test_the_sticky_route_is_the_proxy_that_last_worked_for_the_host() -> None:
    instance, clock = pool()
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080")
    instance.note_success("203.0.113.1:8080", HOST, 100)
    clock.advance(seconds=10)
    instance.note_success("203.0.113.2:8080", HOST, 100)
    sticky = instance.sticky(HOST)
    assert sticky is not None and sticky.address == "203.0.113.2:8080"
    assert instance.sticky("other.invalid") is None


def test_a_sticky_proxy_older_than_the_asked_window_is_not_reported() -> None:
    instance = ProxyPool(limit=10, clock=Clock())
    instance.add_many([ProxyCandidate(address="203.0.113.2:8080", source="list")])
    instance.note_success("203.0.113.2:8080", HOST)

    assert instance.sticky(HOST, max_age_seconds=60) is not None
    instance._clock.now += timedelta(seconds=61)
    assert instance.sticky(HOST, max_age_seconds=60) is None
    assert instance.sticky(HOST) is not None  # unbounded callers keep the whole memory


def test_a_sticky_proxy_that_is_banned_is_no_longer_sticky() -> None:
    instance, _ = pool(ban_failures=2)
    seed(instance, "203.0.113.1:8080")
    instance.note_success("203.0.113.1:8080", HOST, 100)
    instance.note_failure("203.0.113.1:8080", None)
    instance.note_failure("203.0.113.1:8080", None)
    assert instance.sticky(HOST) is None


def test_a_route_that_failed_last_is_a_candidate_but_not_the_sticky_one() -> None:
    """§9.2b.2: proven for this host means proven *and not since disproven*.

    A proxy that carried a stream and then answered 502 mid-stream is still a candidate the pool
    may rank in — it is not handed back first, because the one verdict that costs nothing to trust
    is our own failed fetch. One success puts it back in the sticky slot.
    """
    instance, _ = pool()
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080")
    instance.note_success("203.0.113.1:8080", HOST, 100)
    assert instance.sticky(HOST) is not None

    instance.note_failure("203.0.113.1:8080", HOST)
    assert instance.sticky(HOST) is None
    assert "203.0.113.1:8080" in [e.address for e in instance.candidates(HOST, limit=5)]

    instance.note_success("203.0.113.1:8080", HOST, 100)
    sticky = instance.sticky(HOST)
    assert sticky is not None and sticky.address == "203.0.113.1:8080"


def test_the_batch_of_checks_starts_with_what_was_never_checked() -> None:
    instance, clock = pool()
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080", "203.0.113.3:8080")
    instance.note_verification("203.0.113.1:8080", ok=False)
    clock.advance(minutes=1)
    batch = [entry.address for entry in instance.unverified(2)]
    assert batch == ["203.0.113.2:8080", "203.0.113.3:8080"]


def test_a_fresh_proof_is_not_asked_again_and_a_stale_one_is() -> None:
    instance, clock = pool()
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080")
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=120)
    instance.note_verification("203.0.113.2:8080", ok=True, latency_ms=140)
    # Both answered this cycle: there is nothing left to judge, which is what a quiet pool looks
    # like — not a pool that has forgotten it may be wrong.
    assert instance.unverified(5) == []
    clock.advance(hours=7)
    batch = [entry.address for entry in instance.unverified(5)]
    assert batch == ["203.0.113.1:8080", "203.0.113.2:8080"]


def test_a_proven_route_that_died_is_re_verified_and_then_banned() -> None:
    instance, clock = pool(ban_failures=3, ban_minutes=60)
    seed(instance, "203.0.113.1:8080")
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=90)
    instance.note_success("203.0.113.1:8080", HOST, 90)
    clock.advance(hours=7)
    # Yesterday's success buys it a re-check, never a free pass: three failures in the batch ban it.
    for _ in range(3):
        assert "203.0.113.1:8080" in [entry.address for entry in instance.unverified(5)]
        instance.note_verification("203.0.113.1:8080", ok=False)
    assert instance.get("203.0.113.1:8080").banned(clock.now)  # type: ignore[union-attr]
    assert instance.candidates(HOST, limit=5) == []


def test_a_media_fetch_counts_as_fresh_evidence() -> None:
    instance, clock = pool()
    seed(instance, "203.0.113.1:8080")
    instance.note_success("203.0.113.1:8080", HOST, 80)
    # It answered for our content a minute ago, so the standing check can wait its window.
    clock.advance(minutes=1)
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=80)
    clock.advance(hours=5)
    assert instance.unverified(5) == []


def test_retirement_blacklists_and_deletion_waits_for_more_evidence() -> None:
    instance, clock = pool(ban_minutes=60)
    seed(instance, "203.0.113.1:8080")
    for _ in range(3):
        instance.note_verification("203.0.113.1:8080", ok=False)
    clock.advance(minutes=61)  # the ban expires, retirement does not
    assert instance.prune()["retired"] == 1
    assert instance.candidates(HOST, limit=5) == []
    # Retired, not dead: the entry has to be old enough to have been seen in more than one cycle.
    assert instance.prune()["deleted"] == 0
    assert instance.stats()["blacklisted"] == 1
    clock.advance(days=1)
    assert instance.prune()["deleted"] == 1
    assert instance.get("203.0.113.1:8080") is None


def test_a_blacklisted_address_is_not_admitted_until_its_ttl_lapses() -> None:
    instance, clock = pool(blacklist_minutes=30)
    seed(instance, "203.0.113.1:8080")
    for _ in range(3):
        instance.note_verification("203.0.113.1:8080", ok=False)
    clock.advance(minutes=61)
    instance.prune()
    clock.advance(hours=7)  # old enough to be called dead and deleted from the pool
    pruned = instance.prune()
    assert pruned["deleted"] == 1
    # The same list republishes the address on the next cycle: it is not admitted again.
    assert instance.add_many([ProxyCandidate("203.0.113.1:8080", "list")]) == 0
    clock.advance(minutes=31)  # the TTL lapses
    released = instance.prune()
    assert released["released"] == 1
    assert instance.add_many([ProxyCandidate("203.0.113.1:8080", "list")]) == 1


def test_an_operator_blacklist_pattern_covers_every_port_and_does_not_lapse() -> None:
    instance, clock = pool(blacklist=("203.0.113.7",), blacklist_minutes=30)
    assert (
        instance.add_many(
            [
                ProxyCandidate("203.0.113.7:8080", "list"),
                ProxyCandidate("203.0.113.7:3128", "list"),
                ProxyCandidate("203.0.113.8:8080", "list"),
            ]
        )
        == 1
    )
    assert [e.address for e in instance.candidates(HOST, limit=5)] == ["203.0.113.8:8080"]
    clock.advance(days=30)
    instance.prune()
    assert instance.is_blacklisted("203.0.113.7:9999") is True
    assert instance.stats()["operator_blacklist"] == 1


def test_a_proxy_that_worked_recently_is_banned_not_deleted() -> None:
    """One success and a long bad streak is a bad day, not a corpse."""
    instance, clock = pool(ban_failures=2, ban_minutes=30)
    seed(instance, "203.0.113.1:8080")
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=90, country="US")
    instance.note_success("203.0.113.1:8080", HOST, 90)
    for _ in range(18):
        instance.note_failure("203.0.113.1:8080", HOST)
    clock.advance(hours=2)
    assert instance.prune()["deleted"] == 0
    assert instance.get("203.0.113.1:8080") is not None
    clock.advance(days=3)  # now nothing has worked for days and the rate is negligible
    assert instance.prune()["deleted"] == 1
    assert instance.get("203.0.113.1:8080") is None
    assert instance.is_blacklisted("203.0.113.1:8080") is True


def test_the_state_round_trips_through_the_store() -> None:
    saved: dict[str, dict] = {}
    hosts: dict[tuple[str, str], dict] = {}

    class Store:
        def __init__(self) -> None:
            self.blacklist: dict[str, dict] = {}

        def list_proxies(self):
            return list(saved.values())

        def list_proxy_hosts(self):
            return [dict(row, address=a, host=h) for (a, h), row in hosts.items()]

        def save_proxies(self, rows):
            for row in rows:
                saved[row["address"]] = dict(row)

        def save_proxy_host(self, row):
            hosts[(row["address"], row["host"])] = dict(row)

        def delete_proxies(self, addresses):
            for address in addresses:
                saved.pop(address, None)

        def list_blacklist(self):
            return list(self.blacklist.values())

        def save_blacklist(self, rows):
            for row in rows:
                self.blacklist[row["address"]] = dict(row)

        def delete_blacklist(self, addresses):
            for address in addresses:
                self.blacklist.pop(address, None)

    instance, _ = pool(store=Store())
    seed(instance, "203.0.113.1:8080")
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=120, country="US")
    instance.note_success("203.0.113.1:8080", HOST, 120)

    reloaded, _ = pool(store=Store())
    assert reloaded.load() == 1
    entry = reloaded.get("203.0.113.1:8080")
    assert entry is not None and entry.country == "US" and entry.successes == 2
    assert reloaded.sticky(HOST) is not None


def test_the_rate_a_proof_measured_survives_a_restart() -> None:
    """The ranking's throughput tier is pool state, so it has to be written down like the rest."""
    saved: dict[str, dict] = {}

    class Store:
        def __init__(self) -> None:
            self.blacklist: dict[str, dict] = {}

        def list_proxies(self):
            return list(saved.values())

        def list_proxy_hosts(self):
            return []

        def save_proxies(self, rows):
            for row in rows:
                saved[row["address"]] = dict(row)

        def save_proxy_host(self, row):
            pass

        def delete_proxies(self, addresses):
            for address in addresses:
                saved.pop(address, None)

        def list_blacklist(self):
            return list(self.blacklist.values())

    instance, _ = pool(store=Store())
    seed(instance, "203.0.113.1:8080")
    instance.note_success("203.0.113.1:8080", HOST, 120, capacity_bps=205_000.0)

    reloaded, _ = pool(store=Store())
    assert reloaded.load() == 1
    entry = reloaded.get("203.0.113.1:8080")
    assert entry is not None
    assert entry.capacity_bps == 205_000.0  # the same rate, so the same place in the ranking


def test_the_row_written_down_carries_every_column_the_schema_has() -> None:
    instance, _ = pool()
    seed(instance, "203.0.113.1:8080")
    entry = instance.get("203.0.113.1:8080")
    row = _entry_row(entry)
    assert row["address"] == "203.0.113.1:8080"
    assert row["retired"] == 0
    assert row["first_seen_at"].endswith("+00:00")


def test_the_cap_holds_across_batches_and_a_reload() -> None:
    """The bug this covers: evicted entries were written back at the end of a discovery batch."""
    saved: dict[str, dict] = {}

    class Store:
        def list_proxies(self):
            return list(saved.values())

        def list_proxy_hosts(self):
            return []

        def save_proxies(self, rows):
            for row in rows:
                saved[row["address"]] = dict(row)

        def save_proxy_host(self, row):
            return None

        def delete_proxies(self, addresses):
            for address in addresses:
                saved.pop(address, None)

        def list_blacklist(self):
            return []

        def save_blacklist(self, rows):
            return None

        def delete_blacklist(self, addresses):
            return None

    instance, _ = pool(limit=20, store=Store())
    seed(instance, *[f"203.0.113.{n}:8080" for n in range(1, 41)])
    assert len(saved) == 20
    assert instance.stats()["pool"] == 20

    reloaded, _ = pool(limit=20, store=Store())
    assert reloaded.load() == 20
    assert reloaded.stats()["pool"] == 20


def test_admission_evicts_a_tracer_only_entry_at_the_cap_but_keeps_one_that_carried_our_content() -> (
    None
):
    """A proxy that only ever answered the neutral tracer has no per-host proof, so at the cap its
    slot is the one a fresh candidate takes; a proxy that carried OUR content keeps its route.

    The pool's smallest cap is 20, so it is filled to the cap with one route that carried our content
    and one that only answered the tracer: the tracer-only row is the only thing admission can drop,
    and it is the one it drops.
    """
    instance, _ = pool(limit=20)
    seed(instance, *[f"203.0.113.{n}:8080" for n in range(1, 21)])
    # 203.0.113.2 carried our content for a host: it has a per-host proof, so it is not disposable.
    instance.note_success("203.0.113.2:8080", HOST, 100)
    # 203.0.113.1 only ever answered the neutral tracer: no per-host proof, so it is disposable.
    instance.note_verification("203.0.113.1:8080", ok=True, latency_ms=90, country="US")
    # The pool is full of one route that works and one that only answered a tracer; a new address
    # must be admitted, which means the tracer-only row is the one that goes.
    assert instance.add_many([ProxyCandidate("203.0.113.21:8080", "list")]) == 1
    assert instance.get("203.0.113.21:8080") is not None  # the fresh candidate is in
    assert instance.get("203.0.113.2:8080") is not None  # the one that carried our content stays
    assert instance.get("203.0.113.1:8080") is None  # the tracer-only row was the one dropped


def test_a_host_row_written_only_by_failures_does_not_protect_its_entry_from_eviction() -> None:
    """A proxy that has a per-host record but never carried OUR content is still a tracer-only row.

    The pool's own retirement rule is that what never carried us goes; a full pool of such entries
    has to be able to admit a fresh candidate, or a pool fed by lists much larger than itself is
    frozen by the very memory it wrote. The entry that actually carried our content keeps its slot.
    """
    instance, _ = pool(limit=20)
    seed(instance, *[f"203.0.113.{n}:8080" for n in range(1, 21)])
    instance.note_success("203.0.113.2:8080", HOST, 100)  # proof: it carried our content
    instance.note_failure("203.0.113.1:8080", HOST)  # a host row, and a failure is not a proof
    assert instance.host_memory("203.0.113.1:8080", HOST) is not None
    assert instance.add_many([ProxyCandidate("203.0.113.21:8080", "list")]) == 1
    assert instance.get("203.0.113.21:8080") is not None  # the fresh candidate is in
    assert instance.get("203.0.113.2:8080") is not None  # the one that carried our content stays
    assert instance.get("203.0.113.1:8080") is None  # the never-carried row was the one dropped


def test_proven_names_only_recent_successes_for_this_host_newest_first() -> None:
    """A handed route must carry a recent proof for the exact host, never a ranked guess."""
    instance, clock = pool()
    seed(instance, "203.0.113.1:8080", "203.0.113.2:8080", "203.0.113.3:8080")
    instance.note_success("203.0.113.1:8080", HOST, 100)
    clock.advance(minutes=1)
    instance.note_success("203.0.113.2:8080", HOST, 100)
    instance.note_failure("203.0.113.1:8080", HOST)
    assert [entry.address for entry in instance.proven(HOST, max_age_seconds=900)] == [
        "203.0.113.2:8080"
    ]
    clock.advance(minutes=20)
    assert instance.proven(HOST, max_age_seconds=900) == []
