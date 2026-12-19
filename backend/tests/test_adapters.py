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
from krstream.httpclient import FetchError
from krstream.models import Category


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


def test_the_default_build_is_the_delivered_set() -> None:
    """Registry membership is the interface; the default build is what ships enabled.

    All five delivered sources are built with no host edit: the two primaries first, then the
    secondaries in §0B order. Viki browses and searches live with its public client identifier
    acquired at runtime; kiwidisk indexes the live catalogue while playback stays gated by the
    source's signed-in paid tier (§0B.4); dramacool polls its live WordPress front and resolves
    through its player chain (step 15).
    """
    built = build_adapters(fetch=_fetch, hosts=StubHosts())
    assert set(built) == {"dotoritv", "nunoo", "dramacool", "viki", "kiwidisk"}
    assert all(adapter.enabled for adapter in built.values())

    named = build_adapters(enabled=["dramacool", "viki"], fetch=_fetch, hosts=StubHosts())
    assert named["dramacool"].enabled is True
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


def test_a_plain_client_error_does_not_send_the_finder_looking_for_a_new_front() -> None:
    def page_400(url: str) -> str:
        raise FetchError("HTTP 400", status=400)

    hosts = StubHosts({"dramacool": "https://front.invalid"})
    adapter = build_adapters(enabled=["dramacool"], fetch=page_400, hosts=hosts)["dramacool"]
    with pytest.raises(AdapterError):
        adapter.get("/wp-json/wp/v2/posts?page=99")
    assert hosts.forgotten == []

    def page_503(url: str) -> str:
        raise FetchError("HTTP 503", status=503)

    failing = build_adapters(enabled=["dramacool"], fetch=page_503, hosts=hosts)["dramacool"]
    with pytest.raises(AdapterError):
        failing.get("/wp-json/wp/v2/posts?page=1")
    assert hosts.forgotten and hosts.forgotten[0][0] == "dramacool"


def test_a_shell_front_is_counted_by_the_poll_not_retired_by_one_listing() -> None:
    """A listing that answers without cards is counted by the poll, not a verdict on the front.

    The parse failure is a section that currently publishes nothing, so one empty page does not
    forget the address; the poller retires a front only when every lane comes back without cards.
    """
    hosts = StubHosts({"dramacool": "https://shell.invalid"})
    adapter = build_adapters(enabled=["dramacool"], fetch=lambda url: "[]", hosts=hosts)[
        "dramacool"
    ]
    category = Category(
        key="korean-drama",
        title="Korean Drama",
        path="/wp-json/wp/v2/posts?categories=11&per_page=40",
    )
    with pytest.raises(AdapterError, match="empty list"):
        adapter.fetch_listing(category)
    assert hosts.forgotten == []


def test_a_listing_that_serves_the_lane_keeps_the_front() -> None:
    hosts = StubHosts({"dramacool": "https://front.invalid"})
    adapter = build_adapters(
        enabled=["dramacool"], fetch=lambda url: pages.dramacool_posts(6), hosts=hosts
    )["dramacool"]
    category = Category(
        key="korean-drama",
        title="Korean Drama",
        path="/wp-json/wp/v2/posts?categories=11&per_page=40",
    )
    assert adapter.fetch_listing(category)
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
