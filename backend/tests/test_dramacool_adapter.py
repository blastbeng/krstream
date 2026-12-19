"""The dramacool lane, tested offline on small hand-written responses.

No test here touches the network: the parsers read inline literals or the page builders, and the
live paths run through an injected fetch that records the requests and headers the adapter sends.
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from urllib.parse import parse_qs, unquote, urlsplit

import pages
import pytest
from fastapi.testclient import TestClient

from krstream.adapters import build_adapters
from krstream.adapters import dramacool as lane
from krstream.adapters.base import AdapterError, SourceGone
from krstream.adapters.dramacool import (
    DramacoolAdapter,
    PlayerError,
    media_referers,
    parse_categories,
    parse_embed_urls,
    parse_player_payload,
    parse_posts,
    parse_series_page,
    parse_source_response,
)
from krstream.api import create_app
from krstream.config import Settings
from krstream.httpclient import HttpClient
from krstream.models import ContentItem
from krstream.poller import Poller
from krstream.storage import Storage

BASE_URL = "https://source.invalid"
AUTH = {"Authorization": "Basic " + base64.b64encode(b"admin:admin").decode("ascii")}


class Fetch:
    """A scripted fetcher: records every call and answers by URL marker in order."""

    def __init__(self, answers: list[tuple[str, object]]) -> None:
        self.answers = [
            (marker, list(value) if isinstance(value, list) else value) for marker, value in answers
        ]
        self.calls: list[tuple[str, dict[str, str], bool]] = []

    def __call__(
        self,
        url: str,
        *,
        fresh: bool = False,
        headers: dict[str, str] | None = None,
    ) -> str:
        self.calls.append((url, dict(headers or {}), fresh))
        for marker, value in self.answers:
            if marker not in url:
                continue
            if isinstance(value, list):
                answer = value.pop(0) if len(value) > 1 else value[0]
            else:
                answer = value
            if isinstance(answer, Exception):
                raise answer
            assert isinstance(answer, str)
            return answer
        raise AssertionError(f"unexpected request: {url}")


@pytest.fixture()
def adapter() -> DramacoolAdapter:
    return DramacoolAdapter(BASE_URL)


# -- addressing -------------------------------------------------------------


def test_the_live_front_publishes_categories_through_its_rest_root(
    adapter: DramacoolAdapter,
) -> None:
    assert adapter.enabled is True
    assert adapter.fetches_categories is True
    assert adapter.categories_page == lane.CATEGORIES_PAGE
    assert adapter.paginates is True


def test_categories_exclude_uncategorized_children_and_empty_terms(
    adapter: DramacoolAdapter,
) -> None:
    categories = parse_categories(pages.dramacool_categories())
    assert [category.key for category in categories] == ["korean-drama", "korean-movies"]
    assert [category.title for category in categories] == ["Korean Drama", "Korean Movies"]
    assert [category.kind for category in categories] == ["tvshow", "movie"]
    assert "categories=11" in categories[0].path and "per_page=40" in categories[0].path
    assert all(category.path.startswith("/wp-json/wp/v2/posts?") for category in categories)


def test_a_category_response_that_is_not_a_live_list_fails_loudly() -> None:
    with pytest.raises(SourceGone, match="not JSON"):
        parse_categories("<html>no</html>")
    with pytest.raises(SourceGone, match="none usable"):
        parse_categories(json.dumps([{"id": 1, "slug": "uncategorized", "name": "x", "count": 4}]))


def test_search_path_encodes_korean_input(adapter: DramacoolAdapter) -> None:
    path = adapter.search_path("테이블")
    assert path.startswith("/wp-json/wp/v2/posts?search=")
    assert "테이블" not in path
    decoded = unquote(path)
    query = parse_qs(urlsplit(decoded).query)
    assert query["search"] == ["테이블"]
    assert query["per_page"] == [str(lane.SEARCH_PER_PAGE)]
    assert "description" not in query["_fields"][0]  # only the listing fields are requested


def test_detail_and_play_paths(adapter: DramacoolAdapter) -> None:
    assert (
        adapter.detail_path("family-matters-season-2") == "/drama-detail/family-matters-season-2/"
    )
    item = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="/family-matters-season-2-episode-2/",
    )
    assert adapter.play_path(item) == "/family-matters-season-2-episode-2/"
    fallback = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="",
    )
    assert adapter.play_path(fallback) == "/family-matters-season-2-episode-2/"


# -- posts feed -------------------------------------------------------------


def test_the_posts_feed_parses_episode_identity_and_dates(adapter: DramacoolAdapter) -> None:
    items = adapter.parse_listing(pages.dramacool_posts(6), "korean-drama")
    assert len(items) == 6
    first = items[0]
    assert first.source_id == "family-matters-season-2-episode-2"
    assert first.title == "Family Matters Season 2 \u2013 Episode 2"
    assert first.series_title == "Family Matters Season 2"
    assert first.episode_no == 2 and first.episode_label == "Ep 2"
    assert first.page_path == "/family-matters-season-2-episode-2/"
    assert first.published_at == datetime(2026, 12, 18, 12, 37, 8, tzinfo=UTC)
    assert first.rank == 0
    assert first.thumb_url is None and first.description == ""
    second = items[1]
    assert second.title == "Family Matters Season 2 \u2013 Episode 1"
    assert second.series_title == "Family Matters Season 2" and second.episode_no == 1
    movie = items[2]
    assert movie.series_title == movie.title == "Sample Movie 01 (2026)"
    assert movie.episode_no is None
    assert [item.rank for item in items] == list(range(6))


def test_an_empty_feed_is_refused_for_a_listing_but_allowed_for_a_search() -> None:
    with pytest.raises(SourceGone, match="empty list"):
        parse_posts("[]", "korean-drama")
    assert parse_posts("[]", "search", allow_empty=True) == []


def test_a_feed_error_object_fails_with_the_source_message() -> None:
    body = json.dumps({"code": "rest_no_route", "message": "No route was found"})
    with pytest.raises(SourceGone, match="No route was found"):
        parse_posts(body, "korean-drama")


# -- detail page ------------------------------------------------------------


def test_the_series_page_carries_poster_synopsis_and_episodes(adapter: DramacoolAdapter) -> None:
    page = parse_series_page(pages.dramacool_series_page(), "korean-drama", BASE_URL)
    assert page.title == "Family Matters Season 2 (2026)"
    assert page.poster == (
        "https://cdn.invalid/wp-content/uploads/2026/12/family-matters-season-2-600x600.webp"
    )
    assert (
        page.description == "Two families share one house and a secret that will not stay buried."
    )
    assert [episode.episode_no for episode in page.episodes] == [2, 1]
    assert [episode.episode_label for episode in page.episodes] == ["Ep 2", "Ep 1"]
    assert page.episodes[0].source_id == "family-matters-season-2-episode-2"
    assert page.episodes[0].thumb_url == page.poster
    assert page.episodes[0].description == page.description
    assert page.episodes[0].date_label == "1 day ago"
    assert page.episodes[0].page_path == "/family-matters-season-2-episode-2/"


def test_a_film_page_resolves_its_relative_poster_and_has_no_episodes() -> None:
    page = parse_series_page(pages.dramacool_movie_page(), "korean-movies", BASE_URL)
    assert page.poster == f"{BASE_URL}/wp-content/uploads/2026/12/sample-movie-01-600x600.webp"
    assert page.description == "A table, a stranger and one long night."
    assert page.episodes == ()


def test_a_page_without_a_description_or_image_returns_neither() -> None:
    body = "<html><body><div class='info'><h1>No Extras</h1></div></body></html>"
    page = parse_series_page(body, "korean-drama", BASE_URL)
    assert page.title == "No Extras"
    assert page.poster is None
    assert page.description == ""


# -- player chain -----------------------------------------------------------


def test_the_episode_page_names_its_embed_and_the_embed_names_its_source() -> None:
    assert parse_embed_urls(pages.dramacool_episode_page()) == [
        "https://player.invalid/kisskh/abc123"
    ]
    assert parse_player_payload(pages.dramacool_embed_page()) == "/kisskh/abc123/source"
    with pytest.raises(SourceGone, match="no player payload"):
        parse_player_payload("<html><body></body></html>")
    with pytest.raises(SourceGone, match="not JSON"):
        parse_player_payload(
            '<html><script id="player-payload" type="application/json">nope</script></html>'
        )


def test_the_source_answer_names_the_hls_url_and_its_subtitle_languages() -> None:
    stream = parse_source_response(
        pages.dramacool_source_ok(),
        base_url="https://player.invalid/kisskh/abc123/source",
        referer="https://player.invalid/kisskh/abc123",
    )
    assert stream.url == "https://player.invalid/vid/abc/def/master.m3u8"
    assert stream.headers == {"Referer": "https://player.invalid/kisskh/abc123"}
    assert stream.is_direct is True
    assert [(subtitle.lang, subtitle.url) for subtitle in stream.subtitles] == [
        ("en", "https://player.invalid/sub/abc/master.en.srt"),
        ("ar", "https://player.invalid/sub/abc/master.ar.srt"),
    ]


def test_a_relative_media_url_is_resolved_against_the_player_host() -> None:
    body = json.dumps(
        {
            "status": "ok",
            "source": "/vid/master.m3u8",
            "tracks": [{"file": "/subs/master.ko.vtt", "label": "Korean", "kind": "subtitles"}],
        }
    )
    stream = parse_source_response(
        body,
        base_url="https://player.invalid/kisskh/abc123/source",
        referer="https://player.invalid/kisskh/abc123",
    )
    assert stream.url == "https://player.invalid/vid/master.m3u8"
    assert [(subtitle.lang, subtitle.url) for subtitle in stream.subtitles] == [
        ("ko", "https://player.invalid/subs/master.ko.vtt")
    ]


def test_a_busy_player_answer_is_retryable_and_a_refusal_is_not() -> None:
    with pytest.raises(PlayerError, match="retry shortly") as busy:
        parse_source_response(pages.dramacool_source_busy())
    assert busy.value.retryable is True

    refused = json.dumps(
        {"status": "error", "code": 404, "message": "not found", "retryable": False}
    )
    with pytest.raises(PlayerError, match="no source|not found") as dead:
        parse_source_response(refused)
    assert dead.value.retryable is False


def test_media_referers_prefer_the_embed_and_then_its_origin() -> None:
    assert media_referers(
        "https://media.invalid/v/master.m3u8",
        "https://player.invalid/kisskh/abc123",
    ) == [
        "https://player.invalid/kisskh/abc123",
        "https://player.invalid/",
        "https://media.invalid/",
    ]
    assert media_referers(
        "https://player.invalid/v/master.m3u8",
        "https://player.invalid/kisskh/abc123",
    ) == ["https://player.invalid/kisskh/abc123", "https://player.invalid/"]


def test_the_adapter_probes_each_referer_and_keeps_the_one_that_answers() -> None:
    seen: list[str] = []

    def probe(url: str, headers: dict[str, str], timeout: int) -> bool:
        seen.append(headers.get("Referer", ""))
        return headers.get("Referer") == "https://player.invalid/"

    adapter = DramacoolAdapter(BASE_URL, probe=probe)
    stream = parse_source_response(
        pages.dramacool_source_ok(),
        base_url="https://player.invalid/kisskh/abc123/source",
        referer="https://player.invalid/kisskh/abc123",
    )
    picked = adapter._pick_stream(stream, "https://player.invalid/kisskh/abc123")
    assert picked.headers == {"Referer": "https://player.invalid/"}
    assert seen == [
        "https://player.invalid/kisskh/abc123",
        "https://player.invalid/",
    ]


# -- search -----------------------------------------------------------------


def test_an_empty_query_is_refused_before_the_request(adapter: DramacoolAdapter) -> None:
    with pytest.raises(AdapterError, match="empty search"):
        adapter.search("   ")


def test_korean_search_answers_and_enriches_hits_from_the_detail_page() -> None:
    search_body = json.dumps(
        [
            {
                "id": 1,
                "slug": "family-matters-season-2-episode-2",
                "link": "https://source.invalid/family-matters-season-2-episode-2/",
                "date_gmt": "2026-12-18T12:37:08",
                "categories": [11],
                "title": {"rendered": "Family Matters Season 2 Episode 2"},
            },
            {
                "id": 2,
                "slug": "family-matters-season-2-episode-1",
                "link": "https://source.invalid/family-matters-season-2-episode-1/",
                "date_gmt": "2026-12-17T12:37:08",
                "categories": [11],
                "title": {"rendered": "Family Matters Season 2 Episode 1"},
            },
        ]
    )
    fetch = Fetch(
        [
            ("wp-json/wp/v2/posts?search=", search_body),
            ("/drama-detail/family-matters-season-2/", pages.dramacool_series_page()),
        ]
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    items = adapter.search("테이블")
    assert len(items) == 2
    assert all(item.category == "search" for item in items)
    assert all(
        item.description == "Two families share one house and a secret that will not stay buried."
        for item in items
    )
    assert all(
        item.thumb_url and item.thumb_url.startswith("https://cdn.invalid/") for item in items
    )
    assert "search=%ED%85%8C%EC%9D%B4%EB%B8%94" in fetch.calls[0][0]
    details = [call for call in fetch.calls if "/drama-detail/" in call[0]]
    assert len(details) == 1  # both episodes are one series, opened once


def test_an_empty_search_answer_is_returned_as_an_empty_list() -> None:
    fetch = Fetch([("wp-json/wp/v2/posts?search=", pages.dramacool_search_empty())])
    adapter = DramacoolAdapter(BASE_URL, fetch)
    assert adapter.search("테이블") == []
    assert len(fetch.calls) == 1


def test_search_metadata_lookups_are_bounded() -> None:
    rows = [
        {
            "id": index,
            "slug": f"show-{index:02d}",
            "link": f"https://source.invalid/show-{index:02d}/",
            "date_gmt": "2026-12-18T12:00:00",
            "categories": [2],
            "title": {"rendered": f"Show {index:02d} (2026)"},
        }
        for index in range(lane.SEARCH_METADATA_BUDGET + 2)
    ]
    fetch = Fetch(
        [
            ("wp-json/wp/v2/posts?search=", json.dumps(rows)),
            ("/drama-detail/", pages.dramacool_movie_page()),
        ]
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    items = adapter.search("x")
    assert len(items) == lane.SEARCH_METADATA_BUDGET + 2
    details = [call for call in fetch.calls if "/drama-detail/" in call[0]]
    assert len(details) == lane.SEARCH_METADATA_BUDGET
    assert items[0].description and items[-1].description == ""


# -- enrichment -------------------------------------------------------------


def test_enrich_reads_the_detail_page_once_for_the_series_episodes() -> None:
    fetch = Fetch([("/drama-detail/family-matters-season-2/", pages.dramacool_series_page())])
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="/family-matters-season-2-episode-2/",
    )
    description, episodes = adapter.enrich(item)
    assert description == "Two families share one house and a secret that will not stay buried."
    assert [episode.source_id for episode in episodes] == [
        "family-matters-season-2-episode-2",
        "family-matters-season-2-episode-1",
    ]
    assert len(fetch.calls) == 1
    assert adapter.describe(item) == description


def test_enrich_returns_a_film_row_carrying_its_metadata() -> None:
    fetch = Fetch([("/drama-detail/sample-movie-01-2026/", pages.dramacool_movie_page())])
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="sample-movie-01-2026",
        title="Sample Movie 01 (2026)",
        series_title="Sample Movie 01 (2026)",
        category="korean-movies",
        page_path="/sample-movie-01-2026/",
    )
    description, episodes = adapter.enrich(item)
    assert description == "A table, a stranger and one long night."
    assert len(episodes) == 1
    assert episodes[0].source_id == "sample-movie-01-2026"
    assert (
        episodes[0].thumb_url
        == f"{BASE_URL}/wp-content/uploads/2026/12/sample-movie-01-600x600.webp"
    )
    assert episodes[0].description == description


# -- the resolve chain ------------------------------------------------------


def test_resolve_follows_the_episode_embed_source_chain_with_referers() -> None:
    fetch = Fetch(
        [
            ("source.invalid/family-matters-season-2-episode-2/", pages.dramacool_episode_page()),
            ("player.invalid/kisskh/abc123/source", pages.dramacool_source_ok()),
            ("player.invalid/kisskh/abc123", pages.dramacool_embed_page()),
        ]
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="/family-matters-season-2-episode-2/",
    )
    stream = adapter.resolve(item)
    assert stream.url == "https://player.invalid/vid/abc/def/master.m3u8"
    assert stream.headers == {"Referer": "https://player.invalid/kisskh/abc123"}
    assert [subtitle.lang for subtitle in stream.subtitles] == ["en", "ar"]
    assert [call[0] for call in fetch.calls] == [
        f"{BASE_URL}/family-matters-season-2-episode-2/",
        "https://player.invalid/kisskh/abc123",
        "https://player.invalid/kisskh/abc123/source",
    ]
    assert fetch.calls[0][1] == {}
    assert fetch.calls[1][1] == {"Referer": f"{BASE_URL}/family-matters-season-2-episode-2/"}
    assert fetch.calls[2][1] == {"Referer": "https://player.invalid/kisskh/abc123"}
    assert all(call[2] is True for call in fetch.calls)


def test_resolve_retries_a_busy_player_until_it_answers() -> None:
    fetch = Fetch(
        [
            ("source.invalid/family-matters-season-2-episode-2/", pages.dramacool_episode_page()),
            (
                "player.invalid/kisskh/abc123/source",
                [pages.dramacool_source_busy(), pages.dramacool_source_ok()],
            ),
            ("player.invalid/kisskh/abc123", pages.dramacool_embed_page()),
        ]
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="/family-matters-season-2-episode-2/",
    )
    stream = adapter.resolve(item)
    assert stream.url == "https://player.invalid/vid/abc/def/master.m3u8"
    source_calls = [call for call in fetch.calls if call[0].endswith("/source")]
    assert len(source_calls) == 2


def test_resolve_reports_a_player_that_stays_busy() -> None:
    fetch = Fetch(
        [
            ("source.invalid/family-matters-season-2-episode-2/", pages.dramacool_episode_page()),
            ("player.invalid/kisskh/abc123/source", [pages.dramacool_source_busy()]),
            ("player.invalid/kisskh/abc123", pages.dramacool_embed_page()),
        ]
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="/family-matters-season-2-episode-2/",
    )
    with pytest.raises(PlayerError, match="temporarily unavailable"):
        adapter.resolve(item)
    assert len([call for call in fetch.calls if call[0].endswith("/source")]) == lane.SOURCE_LOOKUPS


def test_resolve_tries_the_next_embed_when_the_first_fails() -> None:
    episode = (
        '<html><body><iframe src="https://player.invalid/one"></iframe>'
        '<iframe src="https://player.invalid/two"></iframe></body></html>'
    )
    fetch = Fetch(
        [
            ("source.invalid/family-matters-season-2-episode-2/", episode),
            ("player.invalid/one", AdapterError("network error: 404")),
            ("player.invalid/kisskh/abc123/source", pages.dramacool_source_ok()),
            ("player.invalid/two", pages.dramacool_embed_page()),
        ]
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="/family-matters-season-2-episode-2/",
    )
    stream = adapter.resolve(item)
    assert stream.url == "https://player.invalid/vid/abc/def/master.m3u8"
    assert stream.headers == {"Referer": "https://player.invalid/two"}


def test_a_required_header_is_never_silently_dropped() -> None:
    adapter = DramacoolAdapter(BASE_URL, lambda url: "x")
    with pytest.raises(AdapterError, match="cannot send request headers"):
        adapter.get("/x", headers={"Referer": "https://player.invalid/embed"})


def test_an_episode_page_without_an_embed_fails_loudly() -> None:
    fetch = Fetch(
        [
            (
                "source.invalid/family-matters-season-2-episode-2/",
                "<html><body>no player</body></html>",
            )
        ]
    )
    adapter = DramacoolAdapter(BASE_URL, fetch)
    item = ContentItem(
        source=lane.SOURCE,
        source_id="family-matters-season-2-episode-2",
        title="Family Matters Season 2 Episode 2",
        series_title="Family Matters Season 2",
        category="korean-drama",
        page_path="/family-matters-season-2-episode-2/",
    )
    with pytest.raises(SourceGone, match="no player embed"):
        adapter.resolve(item)


# -- poller + API end to end ------------------------------------------------


def _poll_fetch() -> Fetch:
    rows = json.loads(pages.dramacool_posts(6))
    drama = json.dumps([row for row in rows if 11 in row["categories"]])
    movies = json.dumps([row for row in rows if 2 in row["categories"]])
    return Fetch(
        [
            ("&page=2", "[]"),
            ("player.invalid/kisskh/abc123/source", pages.dramacool_source_ok()),
            ("player.invalid/kisskh/abc123", pages.dramacool_embed_page()),
            ("family-matters-season-2-episode-2/", pages.dramacool_episode_page()),
            ("wp-json/wp/v2/posts?search=", pages.dramacool_posts(6)),
            ("wp-json/wp/v2/posts?categories=11", drama),
            ("wp-json/wp/v2/posts?categories=2", movies),
            ("/drama-detail/family-matters-season-2/", pages.dramacool_series_page()),
            ("/drama-detail/sample-movie", pages.dramacool_movie_page()),
            ("wp-json/wp/v2/categories", pages.dramacool_categories()),
        ]
    )


def test_the_registry_builds_dramacool_through_the_discovery_contract() -> None:
    class Hosts:
        def host_for(self, name: str) -> str:
            return BASE_URL

        def invalidate(self, name: str, reason: str = "") -> None:
            pass

    built = build_adapters(enabled=["dramacool"], fetch=lambda url: "", hosts=Hosts())
    assert isinstance(built["dramacool"], DramacoolAdapter)
    assert built["dramacool"].enabled is True


def test_a_poll_lands_categories_items_and_episodes_and_the_second_poll_is_stable() -> None:
    fetch = _poll_fetch()
    adapter = DramacoolAdapter(BASE_URL, fetch)
    storage = Storage(":memory:")
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first = poller.poll(adapter.name)
    assert first.ok is True
    assert first.categories_ok == 2
    assert first.errors == []
    assert storage.stats()["items"] == 6
    assert storage.stats()["series"] == 5
    assert [row["key"] for row in storage.list_categories(source=adapter.name)] == [
        "korean-drama",
        "korean-movies",
    ]
    stored = storage.find_item(adapter.name, "family-matters-season-2-episode-2")
    assert stored is not None
    assert (
        stored["description"]
        == "Two families share one house and a secret that will not stay buried."
    )
    assert stored["thumb_url"] == (
        "https://cdn.invalid/wp-content/uploads/2026/12/family-matters-season-2-600x600.webp"
    )
    movie = storage.find_item(adapter.name, "sample-movie-01-2026")
    assert movie is not None
    assert movie["description"] == "A table, a stranger and one long night."
    assert (
        movie["thumb_url"] == f"{BASE_URL}/wp-content/uploads/2026/12/sample-movie-01-600x600.webp"
    )

    second = poller.poll(adapter.name)
    assert second.ok is True
    assert second.new == 0
    assert second.updated == 0
    assert storage.stats()["items"] == 6
    assert storage.stats()["series"] == 5
    family = storage.find_item(adapter.name, "family-matters-season-2-episode-2")
    assert family is not None and family["description"] and family["thumb_url"]
    film = storage.find_item(adapter.name, "sample-movie-01-2026")
    assert film is not None and film["description"] and film["thumb_url"]


def test_the_api_serves_dramacool_metadata_live_search_and_resolve() -> None:
    fetch = _poll_fetch()
    adapter = DramacoolAdapter(BASE_URL, fetch)
    storage = Storage(":memory:")
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    assert poller.poll(adapter.name).ok is True
    settings = Settings(adapters=(adapter.name,))
    client = TestClient(create_app(settings, storage, {adapter.name: adapter}, http, poller))

    sources = client.get("/v1/sources", headers=AUTH).json()["sources"]
    entry = next(source for source in sources if source["name"] == "dramacool")
    assert entry["display_name"] == "dramacool"
    assert entry["origin"] == "secondary"

    categories = client.get("/v1/categories", params={"source": "dramacool"}, headers=AUTH).json()
    assert categories["sources"][0]["display_name"] == "dramacool"
    assert [row["title"] for row in categories["sources"][0]["categories"]] == [
        "Korean Drama",
        "Korean Movies",
    ]

    news = client.get(
        "/v1/news",
        params={"since": "2000-01-01T00:00:00+00:00"},
        headers=AUTH,
    ).json()
    assert news["items"]
    assert all(item["source"] == "dramacool" for item in news["items"])
    assert all(item["description"] for item in news["items"])
    assert all(item["poster"] and item["poster"].startswith("https://") for item in news["items"])

    series = client.get("/v1/series", params={"source": "dramacool"}, headers=AUTH).json()["series"]
    family = next(row for row in series if row["title"].startswith("Family Matters"))
    assert (
        family["description"]
        == "Two families share one house and a secret that will not stay buried."
    )
    assert family["poster"] == (
        "https://cdn.invalid/wp-content/uploads/2026/12/family-matters-season-2-600x600.webp"
    )
    episodes = client.get(
        f"/v1/series/{family['source_id']}/episodes",
        params={"source": "dramacool"},
        headers=AUTH,
    ).json()["episodes"]
    assert [row["source_id"] for row in episodes] == [
        "family-matters-season-2-episode-2",
        "family-matters-season-2-episode-1",
    ]
    assert all(row["description"] and row["poster"] for row in episodes)

    search = client.get("/v1/search", params={"q": "테이블"}, headers=AUTH).json()
    live = [row for row in search["live"] if row.get("source") == "dramacool"]
    assert len(live) == 6
    assert all(row["description"] and row["poster"] for row in live)

    resolved = client.post(
        "/v1/resolve",
        json={"source": "dramacool", "id": "family-matters-season-2-episode-2"},
        headers=AUTH,
    )
    assert resolved.status_code == 200
    method = resolved.json()["methods"][0]
    assert method["kind"] == "direct"
    assert method["url"] == "https://player.invalid/vid/abc/def/master.m3u8"
    assert method["headers"] == {"Referer": "https://player.invalid/kisskh/abc123"}
    assert [subtitle["lang"] for subtitle in method["subtitles"]] == ["en", "ar"]
