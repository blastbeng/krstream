from __future__ import annotations

from pathlib import Path

import pages
import pytest

import krstream
from krstream.adapters import ADAPTERS, AdapterError, AdapterUnsupported, build_adapters
from krstream.adapters.dotoritv import DotoritvAdapter
from krstream.adapters.dramacool import DramacoolAdapter
from krstream.adapters.nunoo import NunooAdapter
from krstream.adapters.viki import VikiAdapter


class StubHosts:
    """The resolver, as the adapters see it: one address per source, and a way to forget it."""

    def __init__(self, addresses: dict[str, str] | None = None) -> None:
        self.addresses = dict(addresses or {})
        self.forgotten: list[tuple[str, str]] = []

    def host_for(self, name: str) -> str:
        return self.addresses.get(name, "https://source.invalid")

    def invalidate(self, name: str, reason: str = "") -> None:
        self.forgotten.append((name, reason))


REPO_ROOT = Path(__file__).resolve().parents[2]


def _fetch(url: str) -> str:  # pragma: no cover - never called in these tests
    return ""


def test_the_runtime_package_carries_no_stored_page() -> None:
    """The service reads the source live: neither a capture nor the test page builder reaches it."""
    package = Path(krstream.__file__).parent
    for module in package.rglob("*.py"):
        text = module.read_text(encoding="utf-8")
        assert "fixtures/" not in text, module
        assert "import pages" not in text and "from pages import" not in text, module


def test_registry_knows_the_shipped_adapters() -> None:
    assert set(ADAPTERS) == {"dotoritv", "nunoo", "viki", "dramacool", "kiwidisk"}


def test_the_default_build_is_the_two_primaries_and_the_viki_lane() -> None:
    """Registry membership is the interface; the default build is what ships enabled.

    The operator asked on 2026-12-03 for the secondaries to run beside the primaries. Viki joins the
    default build: it browses, searches and feeds the novelty feed live and needs no host secret. The
    other two cannot: dramacool's fronts answer as shells and no public search proves one for the
    finder, and kiwidisk is a paid stub with nothing behind it. Both are still in the registry, one
    env value away, and report themselves disabled when named — a menu never offers them (§18).
    """
    built = build_adapters(fetch=_fetch, hosts=StubHosts())
    assert set(built) == {"dotoritv", "nunoo", "viki"}
    assert all(adapter.enabled for adapter in built.values())

    for parked in ("kiwidisk", "dramacool"):
        named = build_adapters(enabled=[parked, "viki"], fetch=_fetch, hosts=StubHosts())
        assert named[parked].enabled is False
        assert named["viki"].enabled is True


def test_a_platform_with_its_own_address_needs_no_resolver() -> None:
    built = build_adapters(enabled=["viki"], fetch=_fetch)
    adapter = built["viki"]
    assert isinstance(adapter, VikiAdapter)
    assert adapter.base_url == "https://api.viki.io"
    assert adapter.enabled


def test_a_rotating_source_is_addressed_through_the_resolver() -> None:
    hosts = StubHosts({"nunoo": "https://source.invalid"})
    adapter = build_adapters(enabled=["nunoo"], fetch=_fetch, hosts=hosts)["nunoo"]
    assert isinstance(adapter, NunooAdapter)
    assert adapter.base_url == "https://source.invalid"
    assert adapter.absolute_url("/all/program_list.php") == (
        "https://source.invalid/all/program_list.php"
    )


def test_the_address_is_read_at_request_time_so_a_rotation_is_picked_up() -> None:
    hosts = StubHosts({"dotoritv": "https://first.invalid"})
    adapter = build_adapters(enabled=["dotoritv"], fetch=_fetch, hosts=hosts)["dotoritv"]
    assert adapter.base_url == "https://first.invalid"
    hosts.addresses["dotoritv"] = "https://second.invalid"
    assert adapter.base_url == "https://second.invalid"


def test_a_failed_fetch_forgets_the_front() -> None:
    def failing(url: str) -> str:
        raise AdapterError("network error: name does not resolve")

    hosts = StubHosts({"dotoritv": "https://first.invalid"})
    adapter = build_adapters(enabled=["dotoritv"], fetch=failing, hosts=hosts)["dotoritv"]
    with pytest.raises(AdapterError):
        adapter.get("/cat/drama")
    assert hosts.forgotten and hosts.forgotten[0][0] == "dotoritv"


def test_a_shell_front_is_counted_by_the_poll_not_retired_by_one_listing() -> None:
    """The shell front answers every path; what it never does is serve the lane's own cards.

    One empty listing is not a verdict on the address — a section the source publishes empty
    answers the same way — so the front is forgotten by the poll that finds every lane empty,
    never by a single page.
    """
    shell = pages.dramacool_lane_name_only()
    hosts = StubHosts({"dramacool": "https://shell.invalid"})
    adapter = build_adapters(enabled=["dramacool"], fetch=lambda url: shell, hosts=hosts)[
        "dramacool"
    ]
    with pytest.raises(AdapterError, match="no series cards"):
        adapter.fetch_listing(adapter.lanes()[0])
    assert hosts.forgotten == []


def test_a_listing_that_serves_the_lane_keeps_the_front() -> None:
    cards = pages.dramacool_lane_cards()
    hosts = StubHosts({"dramacool": "https://front.invalid"})
    adapter = build_adapters(enabled=["dramacool"], fetch=lambda url: cards, hosts=hosts)[
        "dramacool"
    ]
    assert adapter.fetch_listing(adapter.lanes()[0])
    assert hosts.forgotten == []


def test_building_a_rotating_source_without_a_resolver_fails_loudly() -> None:
    with pytest.raises(AdapterError, match="neither an address nor a discovery rule"):
        build_adapters(enabled=["dotoritv"], fetch=_fetch)


def test_unknown_adapter_name_fails_loudly() -> None:
    with pytest.raises(AdapterError):
        build_adapters(enabled=["nope"], fetch=_fetch, hosts=StubHosts())


def test_categories_are_read_from_the_front_the_source_prints() -> None:
    adapter = DotoritvAdapter("https://source.invalid", lambda url: pages.dotoritv_nav())
    entries = adapter.fetch_categories()
    assert [category.key for category in entries] == ["drama", "variety", "news", "movie", "golf"]
    # The Korean label wins over the English one for the same link, and the kind groups it.
    assert entries[0].title == "드라마"
    assert entries[0].path == "/cat/drama"
    assert entries[3].kind == "movie"
    assert adapter.listing_path(entries[3]) == "/cat/movie"


def test_search_is_unsupported_until_its_step() -> None:
    adapter = DotoritvAdapter("https://source.invalid")
    with pytest.raises(AdapterUnsupported):
        adapter.search("테이블")


def test_dramacool_is_built_from_the_same_contract() -> None:
    adapter = build_adapters(enabled=["dramacool"], fetch=_fetch, hosts=StubHosts())["dramacool"]
    assert isinstance(adapter, DramacoolAdapter)
    assert adapter.name == "dramacool"
