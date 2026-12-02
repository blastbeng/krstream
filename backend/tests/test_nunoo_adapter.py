"""The second dotoritv lane, tested offline on the committed captures.

No test here touches the network: the parsers are handed captured bodies, and the live paths are
exercised through an injected fetch that records the requests the adapter would make. The numbers
asserted below are the counts and shapes of the captures themselves, taken from the network the
service runs on — the report in ``docs/en/spike-nunoo.md`` is their evidence.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from conftest import FixedHosts

from krstream.adapters import build_adapters
from krstream.adapters.base import AdapterError, SourceGone
from krstream.adapters.nunoo import NunooAdapter
from krstream.config import Settings
from krstream.models import KIND_MOVIE, Category, ContentItem

BASE_URL = "https://source.invalid"


@pytest.fixture()
def adapter() -> NunooAdapter:
    return NunooAdapter(BASE_URL)


def _fetcher(bodies: dict[str, str]) -> tuple[list[str], object]:
    """A fetch that records the URL and answers with the body registered for it."""
    calls: list[str] = []

    def fetch(url: str) -> str:
        calls.append(url)
        for marker, body in bodies.items():
            if marker in url:
                return body
        raise AssertionError(f"unexpected request: {url}")

    return calls, fetch


def _item(adapter: NunooAdapter, **kwargs: str) -> ContentItem:
    base = {
        "source": "nunoo",
        "source_id": "2752",
        "title": "신빨토크쇼 귀묘한 이야기 2 (2026)",
        "series_title": "신빨토크쇼 귀묘한 이야기 2",
        "category": "latest",
        "page_path": "/all/program_view.php?id=2752",
    }
    base.update(kwargs)
    return ContentItem(**base)


# -- addressing -------------------------------------------------------------


def test_the_live_navigation_is_the_category_list(adapter: NunooAdapter, nunoo_nav: str) -> None:
    categories = adapter.parse_categories(nunoo_nav)
    assert [category.key for category in categories] == [
        "all",
        "kr_movie",
        "drama",
        "entertainment",
        "documentary",
    ]
    assert categories[0].title == "전체보기"
    assert categories[0].path == "/all/program_list.php"
    assert categories[1].path == "/all/program_list.php?section=kr_movie"
    assert categories[1].kind == KIND_MOVIE
    # Sort controls and pagination share the page and are not categories.
    assert {category.title for category in categories}.isdisjoint({"인기순", "2"})


def test_a_lane_without_a_path_fails_loudly(adapter: NunooAdapter) -> None:
    with pytest.raises(AdapterError):
        adapter.listing_path(Category(key="hollywood", title="hollywood"))


def test_a_front_page_without_navigation_fails_loudly(adapter: NunooAdapter) -> None:
    with pytest.raises(SourceGone):
        adapter.parse_categories("<html><body><p>nothing here</p></body></html>")


def test_a_korean_query_is_encoded_before_it_is_sent(adapter: NunooAdapter) -> None:
    assert adapter.search_path("테이블") == "/nnnn/search.php?stx=%ED%85%8C%EC%9D%B4%EB%B8%94"


# -- the browse grid: the source's own server-rendered HTML -----------------


def test_the_grid_parses_every_card(adapter: NunooAdapter, nunoo_listing: str) -> None:
    items = adapter.parse_listing(nunoo_listing, "latest")
    assert len(items) == 30
    first = items[0]
    assert first.source_id == "2752"
    assert first.title == first.series_title == "신빨토크쇼 귀묘한 이야기 2 (2026)"
    assert first.page_path == "/all/program_view.php?id=2752"
    assert first.thumb_url and first.thumb_url.startswith("https://backend.invalid/")
    assert all(item.category == "latest" for item in items)


def test_the_grid_dates_nothing_so_parse_invents_nothing(
    adapter: NunooAdapter, nunoo_listing: str
) -> None:
    items = adapter.parse_listing(nunoo_listing, "latest")
    assert all(item.published_at is None for item in items)
    assert all(item.data_target == "new" for item in items)  # what the lookup walks on


# -- the program page: where the source itself prints dates -----------------


def test_the_episode_list_keeps_the_source_s_own_stamps(
    adapter: NunooAdapter, nunoo_program_page: str
) -> None:
    items = adapter.parse_episodes(nunoo_program_page)
    assert len(items) == 25
    first = items[0]
    assert first.source_id == "68419"
    assert first.published_at == datetime(2026, 11, 30, tzinfo=UTC)
    assert first.series_title == "신빨토크쇼 귀묘한 이야기 2"
    assert first.title == "신빨토크쇼 귀묘한 이야기 2 2026-11-30"
    assert items[1].source_id == "68054"
    assert items[1].published_at == datetime(2026, 11, 23, tzinfo=UTC)
    assert all(item.published_at is not None for item in items)


# -- search: this lane answers Korean natively ------------------------------


def test_a_korean_query_parses_the_source_s_own_results(
    adapter: NunooAdapter, nunoo_search_korean: str
) -> None:
    items = adapter.parse_search(nunoo_search_korean)
    assert len(items) == 3
    assert items[1].source_id == "8685"
    assert items[1].title == "파이널 테이블"
    assert all(item.category == "search" for item in items)
    assert all(item.published_at is None for item in items)  # search blocks carry no date


# -- the embed page: server-rendered media, no browser anywhere -------------


def test_the_embed_page_carries_the_media_address(
    adapter: NunooAdapter, nunoo_embed_page: str
) -> None:
    stream = adapter.parse_play_page(nunoo_embed_page)
    assert stream.url == (
        "https://cdn.invalid/260107/"
        "0bd02506048cc39180b32a45ab3b422c90dd57af765c9f62f6e3bc1a9be1be7b.mp4"
    )
    assert stream.is_direct and not stream.headers and stream.drm is None
    assert stream.expires_at is None


def test_an_embed_page_without_a_media_url_says_so(adapter: NunooAdapter) -> None:
    with pytest.raises(SourceGone):
        adapter.parse_play_page("<html><body><p>the player moved</p></body></html>")


# -- live work through the injected fetch ------------------------------------


def test_a_poll_walks_the_grid_and_stamps_what_the_source_marked(
    adapter: NunooAdapter, nunoo_listing: str, nunoo_program_page: str
) -> None:
    listing = nunoo_listing
    program = nunoo_program_page
    calls, fetch = _fetcher({"program_list.php": listing, "program_view.php": program})
    adapter._fetch = fetch  # the poll loop injects the real client the same way
    items = adapter.fetch_listing(
        Category(key="all", title="전체보기", path="/all/program_list.php")
    )
    # one grid, then one program page per new card within the budget — the budget is three.
    assert len(calls) == 1 + 3
    assert sum(1 for item in items if item.published_at is not None) == 3 + 3 * 25
    first_card = next(item for item in items if item.source_id == "2752")
    assert first_card.published_at == datetime(2026, 11, 30, tzinfo=UTC)
    assert len(items) == 30 + 3 * 25


def test_search_and_resolve_are_two_hops_and_live(
    adapter: NunooAdapter,
    nunoo_program_page: str,
    nunoo_embed_page: str,
    nunoo_search_korean: str,
) -> None:
    program = nunoo_program_page
    embed = nunoo_embed_page
    search = nunoo_search_korean
    calls, fetch = _fetcher({"search.php": search, "id=2752": program, "getPlayer": embed})
    adapter._fetch = fetch
    found = adapter.search("테이블")
    assert found[1].title == "파이널 테이블"
    stream = adapter.resolve(_item(adapter))
    assert stream.url.startswith("https://cdn.invalid/")
    assert calls == [
        "https://source.invalid/nnnn/search.php?stx=%ED%85%8C%EC%9D%B4%EB%B8%94",
        "https://source.invalid/all/program_view.php?id=2752",
        # the embed host is whatever the page itself names — this is the capture's placeholder,
        # learned at request time, never a constant in the adapter:
        "https://backend.invalid/stream/getPlayer/92943",
    ]


def test_a_page_without_an_embed_says_so(adapter: NunooAdapter) -> None:
    calls, fetch = _fetcher({"id=2752": "<html><body>no player today</body></html>"})
    adapter._fetch = fetch
    with pytest.raises(SourceGone):
        adapter.resolve(_item(adapter))


# -- the registry and the operator's word ------------------------------------


def test_the_lane_is_registered_and_configurable() -> None:
    built = build_adapters(enabled=["nunoo"], fetch=lambda url: "", hosts=FixedHosts(BASE_URL))
    assert "nunoo" in built
    settings = Settings.from_env({"KRSTREAM_API_TOKEN": "x" * 24, "KRSTREAM_ADAPTERS": "nunoo"})
    assert settings.adapters == ("nunoo",)
