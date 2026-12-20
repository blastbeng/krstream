"""The VPN pool: what a catalogue yields, what a dial proves, and what the ranking prefers.

Every endpoint here is a documentation address (``203.0.113.0/24``, ``198.51.100.0/24``) and every
profile is a hand-written literal: these tests are about the rules, never about anybody's endpoint.
The time is injected, so a ban that expires and an endpoint that is retired then deleted are facts of
this file, not of the machine that runs it.
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta

from krstream.vpnsources import (
    CLIENT_KIND,
    VpnDiscovery,
    VpnPool,
    VpnProfile,
    parse_catalogue,
    profile_from_config,
)

BASE = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
HOST = "e8.source.invalid"

# A stand-in key, written the way the repository writes one: the pool must never print it.
MARKER = "<redacted-key>"

PROFILE = f"""client
dev tun
proto tcp
remote 203.0.113.1 443
nobind
<ca>
{MARKER}
</ca>
"""


def encoded(config: str) -> str:
    """The profile as a catalogue publishes it: base64, in one field, without commas."""
    return base64.b64encode(config.encode("utf-8")).decode("ascii")


def profile(
    address: str,
    *,
    country: str | None = "US",
    config: str = PROFILE,
) -> VpnProfile:
    return VpnProfile(
        address=address,
        kind=CLIENT_KIND,
        config=config,
        source="catalogue.example",
        country=country,
        first_seen_at=BASE,
        last_seen_at=BASE,
    )


class Clock:
    def __init__(self) -> None:
        self.now = BASE

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


class Steps:
    """A monotonic clock read in order: one value per read, then the last one sticks."""

    def __init__(self, *values: float) -> None:
        self.values = list(values)

    def __call__(self) -> float:
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


class Store:
    """The storage facade, in memory: the pool is the only writer, so rows are only added here."""

    def __init__(self) -> None:
        self.endpoints: dict[str, dict] = {}
        self.hosts: dict[tuple[str, str], dict] = {}

    def list_vpn_endpoints(self) -> list[dict]:
        return [dict(row) for row in self.endpoints.values()]

    def list_vpn_hosts(self) -> list[dict]:
        return [dict(row) for row in self.hosts.values()]

    def save_vpn_endpoints(self, rows) -> None:  # noqa: ANN001 - the facade's own shape
        for row in rows:
            self.endpoints[str(row["id"])] = dict(row)

    def save_vpn_host(self, row) -> None:  # noqa: ANN001 - the facade's own shape
        self.hosts[(str(row["endpoint_id"]), str(row["host"]))] = dict(row)

    def delete_vpn_endpoints(self, ids) -> None:  # noqa: ANN001 - the facade's own shape
        for identity in ids:
            self.endpoints.pop(identity, None)
            for key in [key for key in self.hosts if key[0] == identity]:
                del self.hosts[key]


def pool(**kwargs) -> tuple[VpnPool, Clock]:
    clock = Clock()
    options = {"clock": clock, "store": Store()}
    options.update(kwargs)
    instance = VpnPool(**options)
    return instance, clock


# -- reading a catalogue ----------------------------------------------------


def test_a_csv_catalogue_is_read_by_its_own_header_and_only_dialable_rows_are_kept() -> None:
    body = (
        "*vpn_servers\n"
        "#HostName,IP,CountryShort,OpenVPN_ConfigData_Base64\n"
        f"203.0.113.1,203.0.113.1,JP,{encoded(PROFILE)}\n"
        f"203.0.113.2,203.0.113.2,KR,{encoded('client\nremote 10.0.0.9 1194\n')}\n"  # secret-check: allow
        f"203.0.113.3,203.0.113.3,US,{encoded('client\ndev tun\n')}\n"
    )
    found = parse_catalogue(body, "catalogue.example")
    # The second row's remote is not a public address and the third has no remote at all: a
    # catalogue is a shelf of rumours, and only what can be dialled on our own is admitted.
    assert [entry.address for entry in found] == ["203.0.113.1:443"]
    assert found[0].country == "JP"
    assert found[0].source == "catalogue.example"
    assert found[0].kind == CLIENT_KIND


def test_a_json_catalogue_is_read_under_servers_including_the_pair_shape() -> None:
    row = {"OpenVPN_ConfigData_Base64": encoded(PROFILE), "CountryShort": "kr"}
    single = json.dumps({"servers": [row]})
    pair = json.dumps([{"servers": [row]}, 1])
    assert [entry.address for entry in parse_catalogue(single, "a.example")] == ["203.0.113.1:443"]
    found = parse_catalogue(pair, "b.example")
    assert [entry.address for entry in found] == ["203.0.113.1:443"]
    # The country is the dimension the ranking uses, so it is read whatever case a catalogue
    # writes its column in — the CSV header and the JSON key name the same fact.
    assert found[0].country == "KR"


# -- what may be dialled ----------------------------------------------------


def test_a_row_that_asks_for_an_account_is_not_a_free_candidate_but_a_commented_one_is() -> None:
    assert profile_from_config(PROFILE + "auth-user-pass\n", "c.example", None) is None
    found = profile_from_config(PROFILE + "#auth-user-pass\n", "c.example", None)
    assert found is not None
    assert found.address == "203.0.113.1:443"


def test_a_remote_that_is_not_a_public_address_is_refused() -> None:
    # The guard's own ranges, named as ranges and never as an address this service would store.
    for remote in (
        "10.0.0.9 1194",  # secret-check: allow
        "127.0.0.9 1194",  # secret-check: allow
        "e8.source.invalid 443",
    ):
        config = f"client\ndev tun\nremote {remote}\n"
        assert profile_from_config(config, "c.example", None) is None
    found = profile_from_config("client\ndev tun\nremote 198.51.100.7 1194\n", "c.example", None)
    assert found is not None
    assert found.address == "198.51.100.7:1194"


# -- what a dial proves -----------------------------------------------------


def test_a_proof_records_the_rate_on_the_endpoint_and_the_host_it_carried() -> None:
    store = Store()
    instance, _ = pool(store=store)
    instance.admit([profile("203.0.113.1:443")])
    discovery = VpnDiscovery(
        instance,
        catalogues=(),
        fetch=lambda url: "",
        start=lambda entry: True,
        settle=lambda: None,
        probe=lambda entry, url, headers, timeout: (206, 65536),
        targets=lambda: [(HOST, "https://e8.source.invalid/a.ts", {})],
        # Two reads, one second apart, around a 64 KiB range request: the rate is exact.
        timing=Steps(0.0, 1.0),
    )
    counts = discovery.run()
    assert counts["checked"] == 1
    assert counts["working"] == 1
    # The throughput the ranking keeps lives on the endpoint; the proof that it carried OUR content
    # lives against the host, which is the record the next click starts from (§9.2b.2, §9.2b.3).
    assert instance.get("203.0.113.1:443").capacity_bps == 65536.0
    row = store.hosts[("203.0.113.1:443", HOST)]
    assert row["successes"] == 1
    assert row["latency_ms"] == 1000
    assert instance.sticky(HOST) is not None


def test_a_proof_that_has_gone_stale_puts_the_endpoint_back_in_the_batch() -> None:
    instance, clock = pool()
    instance.admit([profile("203.0.113.1:443")])
    instance.note_verification("203.0.113.1:443", ok=True, latency_ms=90)
    # Dialled and proven this cycle: nothing to do, which is what a quiet pool looks like.
    assert instance.unverified(5) == []
    clock.advance(hours=7)
    # Yesterday's tunnel is not tonight's: the endpoint is dialled again instead of the lane going
    # quiet with a pool full of successes nobody has seen answer since (§9.2b.2).
    assert [entry.address for entry in instance.unverified(5)] == ["203.0.113.1:443"]
    instance.note_verification("203.0.113.1:443", ok=False)
    assert [entry.address for entry in instance.unverified(5)] == ["203.0.113.1:443"]


def test_a_ban_expires_and_an_endpoint_that_never_answered_is_retired_then_deleted() -> None:
    instance, clock = pool(ban_failures=2, ban_minutes=30)
    instance.admit([profile("203.0.113.1:443")])
    instance.note_failure("203.0.113.1:443")
    instance.note_failure("203.0.113.1:443")
    # A ban is a pause, not a verdict: the endpoint is offered again when its own TTL is up.
    assert instance.candidates(limit=1) == []
    clock.advance(minutes=31)
    assert [entry.address for entry in instance.candidates(limit=1)] == ["203.0.113.1:443"]

    instance.note_verification("203.0.113.1:443", ok=False)
    first = instance.prune()
    assert first["retired"] == 1
    assert first["deleted"] == 0
    assert instance.get("203.0.113.1:443").retired is True

    # A retired endpoint never gains another check, so it leaves the pool once the pool has had it
    # long enough to have seen it in more than one cycle.
    clock.advance(hours=7)
    second = instance.prune()
    assert second["deleted"] == 1
    assert instance.get("203.0.113.1:443") is None


# -- choosing ---------------------------------------------------------------


def test_what_carried_this_host_is_tried_before_what_merely_answers_and_a_country_hint_comes_next() -> (
    None
):
    instance, _ = pool(country_hints=("US",))
    instance.admit(
        [
            profile("203.0.113.1:443", country="FR"),
            profile("203.0.113.2:443", country="US"),
            profile("203.0.113.3:443", country="JP"),
        ]
    )
    instance.note_success("203.0.113.1:443", HOST, 400)
    assert [entry.address for entry in instance.candidates(HOST, limit=3)] == [
        "203.0.113.1:443",  # it carried our content for this very host
        "203.0.113.2:443",  # a country the host answers, ahead of nothing in particular
        "203.0.113.3:443",
    ]


def test_a_full_pool_makes_room_for_a_country_it_does_not_carry() -> None:
    """A pool capped by distance is a pool of the nearest countries, and no rung for the rest."""
    store = Store()
    instance, _ = pool(limit=3, store=store)
    instance.admit(
        [
            profile("203.0.113.1:443", country="JP"),
            profile("203.0.113.2:443", country="JP"),
            profile("203.0.113.3:443", country="JP"),
        ]
    )
    landed = instance.admit([profile("203.0.113.9:443", country="IN")])
    assert [entry.address for entry in landed] == ["203.0.113.9:443"]
    countries = sorted(entry.country or "??" for entry in instance.candidates(None, limit=10))
    assert countries == ["IN", "JP", "JP"]
    assert "203.0.113.9:443" in store.endpoints


def test_a_country_already_two_ahead_does_not_displace_a_third_of_the_richest() -> None:
    instance, _ = pool(limit=4)
    instance.admit(
        [
            profile("203.0.113.1:443", country="JP"),
            profile("203.0.113.2:443", country="JP"),
            profile("203.0.113.3:443", country="US"),
            profile("203.0.113.4:443", country="US"),
        ]
    )
    assert instance.admit([profile("203.0.113.9:443", country="JP")]) == []
    assert len(instance.candidates(None, limit=10)) == 4


def test_an_endpoint_that_carried_a_host_is_never_the_diversity_victim() -> None:
    instance, _ = pool(limit=2)
    instance.admit(
        [profile("203.0.113.1:443", country="JP"), profile("203.0.113.2:443", country="JP")]
    )
    instance.note_success("203.0.113.1:443", HOST, 400)
    landed = instance.admit([profile("203.0.113.9:443", country="IN")])
    assert [entry.address for entry in landed] == ["203.0.113.9:443"]
    kept = {entry.address for entry in instance.candidates(None, limit=10)}
    assert kept == {"203.0.113.1:443", "203.0.113.9:443"}


# -- the cycle --------------------------------------------------------------


def test_a_discovery_cycle_never_overlaps_dials_and_always_settles_the_tunnel() -> None:
    store = Store()
    instance, _ = pool(store=store)
    instance.admit([profile("203.0.113.1:443"), profile("203.0.113.2:443")])
    live = {"open": False}
    order: list[str] = []

    def start(entry: VpnProfile) -> bool:
        assert live["open"] is False, "a dial started while another tunnel was up"
        live["open"] = True
        order.append(entry.address)
        return True

    def settle() -> None:
        assert live["open"] is True, "a settle without a tunnel"
        live["open"] = False

    def probe(entry: VpnProfile, url: str, headers, timeout: int) -> tuple[int, int]:
        assert live["open"] is True, "a probe without a tunnel must never happen"
        if entry.address == "203.0.113.1:443":
            raise RuntimeError("the tunnel dropped")
        return (200, 512)

    discovery = VpnDiscovery(
        instance,
        catalogues=(),
        fetch=lambda url: "",
        start=start,
        settle=settle,
        probe=probe,
        targets=lambda: [(HOST, "https://e8.source.invalid/a.ts", {})],
        timing=lambda: 0.0,
    )
    counts = discovery.run()
    assert order == ["203.0.113.1:443", "203.0.113.2:443"]
    assert counts["checked"] == 2
    assert counts["working"] == 1
    # One tunnel at a time, and none left standing when the cycle ends (§9.2b.4).
    assert live["open"] is False
    assert store.endpoints["203.0.113.1:443"]["failures"] == 1
    # A dial that carried our content is written twice: the dial itself and the proof through it,
    # the same way the proxy pool books its two checks. What matters is where each land sits — the
    # endpoint keeps the counters, the host keeps the proof the next click starts from.
    assert store.endpoints["203.0.113.2:443"]["successes"] == 2
    assert list(store.hosts) == [("203.0.113.2:443", HOST)]
    assert store.hosts[("203.0.113.2:443", HOST)]["successes"] == 1


def test_a_cycle_never_dials_while_a_click_is_riding_the_tunnel() -> None:
    """A probe tears its tunnel down when it is done, so it must not run during a stream.

    A relayed playback holds a slot while its body arrives; the cycle has to leave the tunnel alone
    and keep the endpoints unjudged for the next pass instead of dropping the player's egress.
    """
    instance, _ = pool()
    instance.admit([profile("203.0.113.1:443"), profile("203.0.113.2:443")])
    dialled: list[str] = []

    def start(entry: VpnProfile) -> bool:
        dialled.append(entry.address)
        return True

    discovery = VpnDiscovery(
        instance,
        catalogues=(),
        fetch=lambda url: "",
        start=start,
        settle=lambda: None,
        probe=lambda entry, url, headers, timeout: (200, 512),
        targets=lambda: [(HOST, "https://e8.source.invalid/a.ts", {})],
        timing=lambda: 0.0,
        busy=lambda: True,
    )
    counts = discovery.run()
    assert dialled == []
    assert counts["checked"] == 0
    # Nothing was judged, so both endpoints stay in the backlog for the next cycle.
    assert {entry.address for entry in instance.unverified(10)} == {
        "203.0.113.1:443",
        "203.0.113.2:443",
    }


# -- reporting --------------------------------------------------------------


def test_stats_carries_counters_and_never_an_endpoint_a_profile_or_a_key() -> None:
    instance, _ = pool()
    instance.admit([profile("203.0.113.1:443", country="US")])
    instance.note_success("203.0.113.1:443", HOST, 120, 4096.0)
    stats = instance.stats()
    assert stats["pool"] == 1
    assert stats["usable"] == 1
    assert stats["countries"] == {"US": 1}
    assert stats["endpoints_proven"] == 1
    rendered = json.dumps(stats)
    assert "203.0.113.1" not in rendered
    assert MARKER not in rendered


def test_a_host_refusal_does_not_ban_the_endpoint_for_every_other_source() -> None:
    """A 403 from one media host sinks that exit for that host, never globally for all hosts."""
    instance, _ = pool(ban_failures=2)
    instance.admit([profile("203.0.113.1:443")])
    instance.note_failure("203.0.113.1:443", HOST)
    instance.note_failure("203.0.113.1:443", HOST)
    other = "other.source.invalid"
    assert [entry.address for entry in instance.candidates(other, limit=1)] == ["203.0.113.1:443"]
    assert instance._hosts[("203.0.113.1:443", HOST)].banned_until is not None
