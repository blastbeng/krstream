"""The dramacool lane, tested offline on the committed captures.

No test here touches the network: the parsers are handed a captured body, and the live paths are
exercised through an injected fetch that records the request the adapter would make.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from conftest import FixedHosts
from fastapi.testclient import TestClient

from krstream.adapters import build_adapters
from krstream.adapters import dramacool as lane
from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceGone
from krstream.adapters.dramacool import DramacoolAdapter
from krstream.api import create_app
from krstream.config import Settings
from krstream.httpclient import HttpClient
from krstream.models import Category, ContentItem
from krstream.poller import Poller
from krstream.storage import Storage

BASE_URL = "https://source.invalid"
TOKEN = "x" * 24
AUTH = {"Authorization": "Basic " + base64.b64encode(b"admin:admin").decode("ascii")}


@pytest.fixture()
def adapter() -> DramacoolAdapter:
    return DramacoolAdapter(BASE_URL)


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


# -- addressing -------------------------------------------------------------


def _lane(adapter: DramacoolAdapter, key: str) -> Category:
    for category in adapter.lanes():
        if category.key == key:
            return category
    raise AssertionError(f"no lane {key!r}")


def test_categories_and_their_paths(adapter: DramacoolAdapter) -> None:
    assert [category.key for category in adapter.lanes()] == ["korean-drama", "latest"]
    assert adapter.listing_path(_lane(adapter, "korean-drama")) == "/genres/korean-drama/"
    assert adapter.listing_path(_lane(adapter, "latest")) == (
        "/wp-json/wp/v2/posts?orderby=date&order=desc&per_page=40"
        "&_fields=id,slug,link,date_gmt,modified_gmt,categories,title"
    )


def test_an_unknown_lane_fails_loudly(adapter: DramacoolAdapter) -> None:
    with pytest.raises(AdapterError):
        adapter.listing_path(Category(key="hollywood", title="hollywood"))


def test_a_query_is_encoded_before_it_is_sent(adapter: DramacoolAdapter) -> None:
    assert (
        unquote(adapter.search_path("테이블")) == "/wp-json/wp/v2/search?search=테이블&per_page=20"
    )


def test_the_taxonomy_is_asked_for_the_terms_a_response_points_at(
    adapter: DramacoolAdapter,
) -> None:
    assert adapter.taxonomy_path([5945, 5964]) == (
        "/wp-json/wp/v2/categories?include=5945,5964&per_page=2&_fields=id,name,slug"
    )


# -- the browse grid: what the source shows a browser -----------------------


def test_the_grid_parses_into_one_row_per_series(
    adapter: DramacoolAdapter, dramacool_grid: str
) -> None:
    items = adapter.parse_listing(dramacool_grid, "korean-drama")
    assert len(items) == 25
    first = items[0]
    assert first.source_id == "a-hundred-memories-2025"
    assert first.title == first.series_title == "A Hundred Memories (2025)"
    assert first.page_path == "/series/a-hundred-memories-2025/"
    assert first.thumb_url and first.thumb_url.startswith("https://cdn.invalid/")
    assert all(item.category == "korean-drama" for item in items)


def test_the_grid_carries_no_date_so_its_rows_do_not_invent_one(
    adapter: DramacoolAdapter, dramacool_grid: str
) -> None:
    assert all(
        item.published_at is None for item in adapter.parse_listing(dramacool_grid, "korean-drama")
    )


# -- the JSON feed: the only response on this source that dates itself ------


def test_the_feed_rows_keep_the_absolute_stamps(
    adapter: DramacoolAdapter, dramacool_latest: str
) -> None:
    items = adapter.parse_listing(dramacool_latest, "latest")
    assert len(items) == 6
    assert items[0].source_id == "if-wishes-could-kill-2026-watch-full-episodes-eng-sub"
    assert items[0].published_at == datetime(2026, 11, 13, 17, 10, 20, tzinfo=UTC)
    assert items[1].published_at == datetime(2026, 11, 13, 17, 9, 56, tzinfo=UTC)
    assert all(item.page_path.startswith("/") for item in items)


def test_a_series_name_comes_from_the_source_s_own_terms(
    adapter: DramacoolAdapter, dramacool_latest: str, dramacool_taxonomy: str
) -> None:
    assert lane.parse_taxonomy(dramacool_taxonomy)[5945] == "Filing for Love (2026)"
    without = adapter.parse_listing(dramacool_latest, "latest")
    named = lane.parse_rows(
        dramacool_latest, "latest", series_names=lane.parse_taxonomy(dramacool_taxonomy)
    )
    by_id = {item.source_id: item for item in without}
    for item in named:
        # without the lookup a row is grouped under its own page title, which is deterministic;
        # with it, the grouping key is the source's own name for the series.
        assert item.title == by_id[item.source_id].title
    assert {item.series_title for item in named} == {
        "If Wishes Could Kill (2026)",
        "Filing for Love (2026)",
        "Sold Out on You (2026)",
        "Shades (2026)",
        "Lady Liberty (2026)",
        "A Secret in Prague (2026)",
    }


# -- the episode block the source caches on a series page -------------------


def test_the_episode_block_names_and_dates_the_episode(
    adapter: DramacoolAdapter, dramacool_series_page: str
) -> None:
    items = adapter.parse_episodes(dramacool_series_page, "korean-drama")
    assert len(items) == 1
    episode = items[0]
    assert episode.source_id == "filing-for-love-2026-watch-full-episodes-eng-sub"
    assert episode.series_title == "Filing for Love (2026)"
    assert episode.episode_no == 12 and episode.episode_label == "Ep 12"
    assert episode.date_label == "November 13, 2026"
    assert episode.published_at == datetime(2026, 11, 13, tzinfo=UTC)


def test_a_feed_row_and_its_episode_block_row_are_the_same_row(
    adapter: DramacoolAdapter, dramacool_latest: str, dramacool_series_page: str
) -> None:
    feed = {item.source_id: item for item in adapter.parse_listing(dramacool_latest, "latest")}
    episode = adapter.parse_episodes(dramacool_series_page, "korean-drama")[0]
    assert episode.source_id in feed  # one identity, so the poll cannot store it twice


# -- search -----------------------------------------------------------------


def test_a_latin_query_is_answered_by_the_source_s_own_search(
    dramacool_search_latin: str,
) -> None:
    calls, fetch = _fetcher({"search?search=love": dramacool_search_latin})
    adapter = DramacoolAdapter(BASE_URL, fetch)
    items = adapter.search("love")
    assert len(items) == 6
    assert items[0].title == "Filing for Love (2026)"
    assert items[0].page_path == "/series/filing-for-love-2026/"
    assert all(item.published_at is None for item in items)  # a search hit carries no date
    assert parse_qs(urlsplit(calls[0]).query)["search"] == ["love"]


def test_korean_input_answers_as_an_empty_list_on_this_source(
    dramacool_search_korean: str,
) -> None:
    calls, fetch = _fetcher({"search?search=%ED%85%8C": dramacool_search_korean})
    adapter = DramacoolAdapter(BASE_URL, fetch)
    assert adapter.search("테이블") == []
    assert calls, "the adapter still asked the source, and the source answered honestly"


def test_an_empty_query_is_refused_before_the_request(adapter: DramacoolAdapter) -> None:
    with pytest.raises(AdapterError):
        adapter.search("   ")


def test_the_episode_list_of_a_series_is_read_live_from_its_page(
    dramacool_series_page: str,
) -> None:
    calls, fetch = _fetcher({"/series/filing-for-love-2026/": dramacool_series_page})
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="filing-for-love-2026",
        title="Filing for Love (2026)",
        series_title="Filing for Love (2026)",
        category="korean-drama",
        page_path="/series/filing-for-love-2026/",
    )
    episodes = adapter.fetch_episodes(item)
    assert [episode.episode_no for episode in episodes] == [12]
    assert calls == [f"{BASE_URL}/series/filing-for-love-2026/"]


# -- playback is not this lane's job ----------------------------------------


def test_playback_is_refused_loudly(adapter: DramacoolAdapter, dramacool_watch_page: str) -> None:
    item = ContentItem(
        source=lane.SOURCE,
        source_id="if-wishes-could-kill-2026-watch-full-episodes-eng-sub",
        title="If Wishes Could Kill (2026)",
        series_title="If Wishes Could Kill (2026)",
        category="latest",
        page_path="/if-wishes-could-kill-2026-watch-full-episodes-eng-sub/",
    )
    for call in (
        lambda: adapter.play_path(item),
        lambda: adapter.parse_play_page(dramacool_watch_page),
    ):
        with pytest.raises(AdapterUnsupported, match="obfuscated"):
            call()
    assert 'id="cs-player"' in dramacool_watch_page  # the evidence: an empty player container


# -- a source that changes must fail loudly ---------------------------------


def test_a_page_that_changed_shape_fails_loudly(adapter: DramacoolAdapter) -> None:
    for body in (
        "<html><body>Not found</body></html>",
        "",
        "<article><p>a card with no link</p></article>",
    ):
        with pytest.raises(SourceGone):
            adapter.parse_listing(body, "korean-drama")


def test_a_response_that_changed_shape_fails_loudly(adapter: DramacoolAdapter) -> None:
    for body in (
        "[]",
        '<html><body><p class="epl-num">1</p></body></html>',
        '{"code": "rest_no_route", "message": "No route was found", "data": {"status": 404}}',
        '[{"id": 1, "slug": "a-post", "title": {"rendered": ""}}]',
    ):
        with pytest.raises(SourceGone):
            adapter.parse_listing(body, "latest")


# -- the live path, exercised through an injected fetch ---------------------


def test_the_grid_lane_asks_once(adapter: DramacoolAdapter, dramacool_grid: str) -> None:
    calls, fetch = _fetcher({"/genres/korean-drama/": dramacool_grid})
    adapter = DramacoolAdapter(BASE_URL, fetch)
    assert len(adapter.fetch_listing(_lane(adapter, "korean-drama"))) == 25
    assert calls == [f"{BASE_URL}/genres/korean-drama/"]


def test_the_feed_lane_looks_up_the_names_it_needs(
    dramacool_latest: str, dramacool_taxonomy: str
) -> None:
    calls, fetch = _fetcher(
        {"wp/v2/posts": dramacool_latest, "wp/v2/categories": dramacool_taxonomy}
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    items = adapter.fetch_listing(_lane(adapter, "latest"))
    assert len(items) == 6
    assert {item.series_title for item in items} >= {"Filing for Love (2026)"}
    assert len(calls) == 2, "one feed request, one taxonomy lookup, no more"
    assert "include=" in calls[1]


# -- the lane as the product sees it ----------------------------------------


def test_the_poll_loop_can_drive_this_lane(
    dramacool_grid: str, dramacool_latest: str, dramacool_taxonomy: str
) -> None:
    calls, fetch = _fetcher(
        {
            "/genres/korean-drama/": dramacool_grid,
            "wp/v2/posts": dramacool_latest,
            "wp/v2/categories": dramacool_taxonomy,
        }
    )
    adapter = build_adapters(enabled=[lane.SOURCE], fetch=fetch, hosts=FixedHosts(BASE_URL))[
        lane.SOURCE
    ]
    storage = Storage(":memory:")
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first = poller.poll(adapter.name)
    assert first.ok is True
    assert first.categories_ok == 2
    assert first.new == first.seen == 31  # 25 grid rows + 6 feed rows, one identity each
    assert storage.stats()["items"] == 31
    assert len(calls) == 3, "two lanes and one taxonomy lookup"

    second = poller.poll(adapter.name)
    assert second.new == 0
    assert second.updated == 0
    assert storage.stats()["items"] == 31


def test_the_api_answers_for_this_lane_end_to_end(
    dramacool_grid: str, dramacool_latest: str, dramacool_taxonomy: str, dramacool_search_latin: str
) -> None:
    calls, fetch = _fetcher(
        {
            "/genres/korean-drama/": dramacool_grid,
            "wp/v2/posts": dramacool_latest,
            "wp/v2/categories": dramacool_taxonomy,
            "search?search=love": dramacool_search_latin,
        }
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    storage = Storage(":memory:")
    storage.ensure_adapter(adapter.name)
    storage.replace_categories(adapter.name, list(adapter.lanes()))
    for key in ("korean-drama", "latest"):
        storage.upsert_items(adapter.fetch_listing(_lane(adapter, key)))
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    settings = Settings(adapters=(adapter.name,))
    client = TestClient(create_app(settings, storage, {adapter.name: adapter}, http, poller))

    assert client.get("/v1/health", headers=AUTH).json()["status"] == "ok"
    keys = client.get("/v1/categories", headers=AUTH).json()["sources"][0]["categories"]
    assert [entry["key"] for entry in keys] == ["korean-drama", "latest"]

    new = client.get("/v1/new", params={"since": "2026-11-13T00:00:00+00:00"}, headers=AUTH).json()
    assert new["count"] == 6  # only the feed dates itself, and it dates itself absolutely
    assert all(entry["source"] == lane.SOURCE for entry in new["items"])

    search = client.get("/v1/search", params={"q": "love"}, headers=AUTH).json()
    assert [entry["source"] for entry in search["live"]] == [lane.SOURCE] * 6

    resolve = client.post(
        "/v1/resolve",
        json={"source": lane.SOURCE, "id": "if-wishes-could-kill-2026-watch-full-episodes-eng-sub"},
        headers=AUTH,
    )
    assert resolve.status_code == 501
    assert "obfuscated" in resolve.json()["detail"]
