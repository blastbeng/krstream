"""The second primary lane, tested offline on small inline literals.

No test here touches the network: the parsers are handed bodies built in code, and the live paths
are exercised through an injected fetch that records the requests the adapter would make. The shapes
asserted below are the ones the spike observed on the live source — the report in
``docs/en/spike-nunoo.md`` is their evidence, and no captured response is ever stored.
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

    def fetch(url: str, *, fresh: bool = False, headers: dict[str, str] | None = None) -> str:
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


def test_a_long_episode_list_costs_one_document_parse(monkeypatch, nunoo_program_page: str) -> None:
    """The synopsis is page metadata, read once — not rebuilt for every episode on the page.

    The page publishes hundreds of episode rows on long-running programmes; parsing the whole body
    per row kept a poll at full CPU for minutes and starved the API. One tree must answer both.
    """
    import krstream.adapters.nunoo as nunoo

    real = nunoo.parse_html
    calls: list[int] = []

    def counting(text: str):
        calls.append(1)
        return real(text)

    monkeypatch.setattr(nunoo, "parse_html", counting)
    items = nunoo.parse_episodes(nunoo_program_page)
    assert len(items) == 25
    assert all(item.description == items[0].description for item in items)
    assert len(calls) == 1


def test_the_metadata_pass_parses_the_program_page_once(monkeypatch) -> None:
    import krstream.adapters.nunoo as nunoo

    body = (
        '<html><head><meta property="og:description" content="두 남자의 마지막 승부."></head>'
        '<body><ul class="episode-list">'
        '<li data-filter="낮에 뜨는 달 제14회">'
        '<h2><a href="/all/program_view.php?id=2752&amp;epi_id=70001">낮에 뜨는 달 제14회</a></h2>'
        "</li>"
        '<li data-filter="낮에 뜨는 달 제13회">'
        '<h2><a href="/all/program_view.php?id=2752&amp;epi_id=70000">낮에 뜨는 달 제13회</a></h2>'
        "</li>"
        "</ul></body></html>"
    )
    adapter = NunooAdapter(BASE_URL)
    _, fetch = _fetcher({"id=2752": body})
    adapter._fetch = fetch
    real = nunoo.parse_html
    calls: list[int] = []

    def counting(text: str):
        calls.append(1)
        return real(text)

    monkeypatch.setattr(nunoo, "parse_html", counting)
    description, entries = adapter.enrich(_item(adapter))
    assert description == "두 남자의 마지막 승부."
    assert [entry.source_id for entry in entries] == ["70001", "70000"]
    assert len(calls) == 1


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


# -- the metadata every element must carry (§9.2a) --------------------------


def test_the_program_page_synopsis_is_the_source_s_own_text(adapter: NunooAdapter) -> None:
    page = (
        "<html><head>"
        '<meta property="og:description" content="  두 남자의   마지막 승부.  ">'
        '<meta name="description" content="이 값은 두 번째다">'
        "</head><body></body></html>"
    )
    # describe() reads a live page; the parser is the piece being tested here.
    from krstream.adapters.nunoo import parse_description

    assert parse_description(page) == "두 남자의 마지막 승부."


def test_a_page_without_a_synopsis_yields_an_empty_description() -> None:
    from krstream.adapters.nunoo import parse_description

    assert parse_description("<html><head></head><body>설명 없음</body></html>") == ""


def test_a_search_block_overview_is_the_description_it_prints() -> None:
    page = (
        '<div class="info">'
        '<a href="/all/program_view.php?id=9"><img src="/data/thumb/9.jpg"></a>'
        '<h2><a href="/all/program_view.php?id=9">파이널 테이블</a></h2>'
        '<div class="overview"><p>  테이블 위의   마지막 게임  </p></div>'
        "</div>"
    )
    items = NunooAdapter(BASE_URL).parse_search(page)
    assert items[0].description == "테이블 위의 마지막 게임"


def test_a_relative_cover_is_resolved_against_the_front_serving_it_now() -> None:
    adapter = NunooAdapter(BASE_URL)
    grid = (
        '<ul class="movie-list"><li>'
        '<a href="/all/program_view.php?id=42">'
        '<img src="/data/thumb/42.jpg">'
        "<strong>상대 경로</strong></a></li></ul>"
    )
    item = adapter.parse_listing(grid, "latest")[0]
    assert item.thumb_url == f"{BASE_URL}/data/thumb/42.jpg"
    # An element the source shows without an image keeps no poster at all.
    grid = (
        '<ul class="movie-list"><li>'
        '<a href="/all/program_view.php?id=43"><strong>이미지 없음</strong></a></li></ul>'
    )
    assert adapter.parse_listing(grid, "latest")[0].thumb_url == ""


# -- the embed page: server-rendered media, no browser anywhere -------------


def test_the_embed_page_carries_the_media_address(
    adapter: NunooAdapter, nunoo_embed_page: str
) -> None:
    stream = adapter.parse_play_page(nunoo_embed_page)
    assert stream.url == (
        "https://cdn.invalid/260107/"
        "0bd02506048cc39180b32a45ab3b422c90dd57af765c9f62f6e3bc1a9be1be7b.mp4"
    )
    # The edge's allowlist is its own origin: nothing else, and certainly not the player host.
    assert stream.is_direct and stream.drm is None
    assert stream.headers == {"Referer": "https://cdn.invalid/"}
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
    # Every pull zone allowlists its own origin; the player host is only accepted by some of them,
    # so the media origin is presented first and the player origin is the probe's fallback.
    assert stream.headers == {"Referer": "https://cdn.invalid/"}
    assert calls == [
        "https://source.invalid/nnnn/search.php?stx=%ED%85%8C%EC%9D%B4%EB%B8%94",
        "https://source.invalid/all/program_view.php?id=2752",
        # the embed host is whatever the page itself names — this is the capture's placeholder,
        # learned at request time, never a constant in the adapter:
        "https://backend.invalid/stream/getPlayer/92943",
    ]


def test_the_embed_page_is_asked_with_the_front_referer(adapter: NunooAdapter) -> None:
    """The player host answers by referer, measured live on 2026-12-19.

    Without the front's referer the embed page named a pull zone the CDN had suspended; with the
    front's referer it named the live pool. The header travels with the embed request and names
    the front the finder resolved right now, never a constant.
    """
    seen: list[dict[str, str] | None] = []

    def fetch(url: str, *, fresh: bool = False, headers: dict[str, str] | None = None) -> str:
        if "program_view.php" in url:
            return (
                "<html><body>"
                '<iframe src="https://backend.invalid/stream/getPlayer/1"></iframe>'
                "</body></html>"
            )
        seen.append(headers)
        return (
            '<html><body><script>var hls_url = "https://cdn.invalid/one.mp4";'
            "</script></body></html>"
        )

    adapter._fetch = fetch
    adapter.resolve(_item(adapter))
    assert seen == [{"Referer": "https://source.invalid/"}]


def test_a_media_address_from_a_dead_edge_is_asked_again(adapter: NunooAdapter) -> None:
    """The platform hands out one edge per answer; a refused edge is replaced, not the item.

    Observed live on 2026-12-03: the same file was served by one edge of the platform's pool and
    refused by another, and the embed page named either of them at random.
    """
    answers = iter(
        [
            '<html><body><script>var hls_url = "https://dead.invalid/a.mp4";</script></body></html>',
            '<html><body><script>var hls_url = "https://live.invalid/a.mp4";</script></body></html>',
        ]
    )
    calls: list[str] = []

    def fetch(url: str, *, fresh: bool = False, headers: dict[str, str] | None = None) -> str:
        calls.append(("fresh " if fresh else "cached ") + url)
        if "program_view.php" in url:
            return (
                "<html><body>"
                '<iframe src="https://backend.invalid/stream/getPlayer/1"></iframe>'
                "</body></html>"
            )
        return next(answers)

    probed: list[str] = []

    def probe(url: str, headers: dict[str, str], timeout: int) -> bool:
        probed.append(url)
        return url.startswith("https://live.")

    adapter._fetch = fetch
    adapter._probe = probe
    stream = adapter.resolve(_item(adapter))
    assert stream.url == "https://live.invalid/a.mp4"
    assert set(probed) == {"https://dead.invalid/a.mp4", "https://live.invalid/a.mp4"}
    # The second answer had to come from the source, not from the body the dead edge came out of.
    assert any(call.startswith("fresh ") for call in calls)


def test_a_dead_player_is_replaced_by_another_player_from_the_page(
    adapter: NunooAdapter,
) -> None:
    """The page, not the embed, chooses the player: a dead one is replaced by asking it again.

    Measured live on 2026-12-04: two loads of the same program page named two different players,
    and the first one pointed at a pull zone that had been suspended (403 HTML to every referer).
    Re-fetching that embed returned the same dead address, so the page itself is what must be
    asked again.
    """
    pages = iter(
        [
            "<html><body>"
            '<iframe src="https://backend.invalid/stream/getPlayer/1"></iframe>'
            "</body></html>",
            "<html><body>"
            '<iframe src="https://backend.invalid/stream/getPlayer/2"></iframe>'
            "</body></html>",
        ]
    )
    embeds = {
        "getPlayer/1": (
            '<html><body><script>var hls_url = "https://suspended.invalid/vod/playlist.m3u8";'
            "</script></body></html>"
        ),
        "getPlayer/2": (
            '<html><body><script>var hls_url = "https://cdn.invalid/live.mp4";'
            "</script></body></html>"
        ),
    }
    calls: list[str] = []

    def fetch(url: str, *, fresh: bool = False, headers: dict[str, str] | None = None) -> str:
        calls.append(url)
        if "program_view.php" in url:
            return next(pages)
        return embeds["getPlayer/1" if "getPlayer/1" in url else "getPlayer/2"]

    def probe(url: str, headers: dict[str, str], timeout: int) -> bool:
        return url.startswith("https://cdn.invalid/")

    adapter._fetch = fetch
    adapter._probe = probe
    stream = adapter.resolve(_item(adapter))
    assert stream.url == "https://cdn.invalid/live.mp4"
    # The second player came from a second load of the program page.
    assert any("getPlayer/2" in call for call in calls)
    assert sum(1 for call in calls if "program_view.php" in call) == 2


def test_a_zone_that_refuses_the_media_origin_falls_back_to_the_player_origin(
    adapter: NunooAdapter,
) -> None:
    """Each pull zone allowlists its own origin; the player host is accepted by some zones only.

    Measured live on 2026-12-03: the same platform served one file to a referer naming the player
    and another only to a referer naming the media origin, so the probe picks between the two
    instead of trusting either.
    """
    calls, fetch = _fetcher(
        {
            "program_view.php": (
                "<html><body>"
                '<iframe src="https://backend.invalid/stream/getPlayer/1"></iframe>'
                "</body></html>"
            ),
            "getPlayer": (
                '<html><body><script>var hls_url = "https://cdn.invalid/one.mp4";'
                "</script></body></html>"
            ),
        }
    )

    def probe(url: str, headers: dict[str, str], timeout: int) -> bool:
        return headers.get("Referer") == "https://backend.invalid/"

    adapter._fetch = fetch
    adapter._probe = probe
    stream = adapter.resolve(_item(adapter))
    assert stream.headers == {"Referer": "https://backend.invalid/"}
    assert len(calls) == 2  # the program page and the embed: the fallback is a probe, not a fetch


def test_without_a_probe_the_first_media_address_is_taken_as_it_comes(
    adapter: NunooAdapter,
) -> None:
    calls, fetch = _fetcher(
        {
            "program_view.php": (
                "<html><body>"
                '<iframe src="https://backend.invalid/stream/getPlayer/1"></iframe>'
                "</body></html>"
            ),
            "getPlayer": (
                '<html><body><script>var hls_url = "https://cdn.invalid/one.mp4";'
                "</script></body></html>"
            ),
        }
    )
    adapter._fetch = fetch
    stream = adapter.resolve(_item(adapter))
    assert stream.url == "https://cdn.invalid/one.mp4"
    assert len(calls) == 2  # the program page and the embed: nothing else is asked


def test_a_page_without_an_embed_says_so(adapter: NunooAdapter) -> None:
    calls, fetch = _fetcher({"id=2752": "<html><body>no player today</body></html>"})
    adapter._fetch = fetch
    with pytest.raises(SourceGone):
        adapter.resolve(_item(adapter))


# -- chronology the grid does not print but the source does ----------------


def test_an_undated_episode_keeps_its_own_number(adapter: NunooAdapter) -> None:
    """Most of a programme's run prints ``제14회`` and no date; dropping it hid the run.

    Observed live on 2026-12-06: the program page listed ``낮에 뜨는 달 제14회`` with no date, and
    the old parser kept only dated entries, so a programme with 14 episodes appeared single.
    """
    page = (
        '<html><body><ul class="episode-list">'
        '<li data-filter="낮에 뜨는 달 제14회">'
        '<a href="/all/program_view.php?id=2752&amp;epi_id=70001">'
        "<h2>"
        '<a href="/all/program_view.php?id=2752&amp;epi_id=70001">'
        '<img src="/data/thumb/70001.jpg">낮에 뜨는 달 제14회'
        "</a></h2></a></li>"
        "</ul></body></html>"
    )
    items = adapter.parse_episodes(page)
    assert len(items) == 1
    entry = items[0]
    assert entry.source_id == "70001"
    assert entry.episode_no == 14
    assert entry.episode_label == "14회"
    assert entry.series_title == "낮에 뜨는 달"
    assert entry.published_at is None
    assert entry.date_label is None


def test_the_cover_bucket_names_the_month_the_source_filed_it() -> None:
    from krstream.adapters.nunoo import posted_from_cover

    assert posted_from_cover("https://backend.invalid/uploads/movie/2609/abc.jpg") == datetime(
        2026, 9, 1, tzinfo=UTC
    )
    # Not a month: an upload folder that merely looks numeric is not a date.
    assert posted_from_cover("https://backend.invalid/uploads/movie/2613/abc.jpg") is None
    assert posted_from_cover("https://backend.invalid/uploads/movie/x/abc.jpg") is None
    assert posted_from_cover("") is None


def test_the_grid_carries_the_cover_month_as_chronology(adapter: NunooAdapter) -> None:
    grid = (
        '<ul class="movie-list"><li>'
        '<a href="/all/program_view.php?id=42">'
        '<img src="/uploads/movie/2609/42.jpg"><strong>가을 드라마</strong></a></li></ul>'
    )
    item = adapter.parse_listing(grid, "latest")[0]
    assert item.published_at is None  # the grid printed no date
    assert item.posted_at == datetime(2026, 9, 1, tzinfo=UTC)  # its own bucket said the month


def test_the_program_page_fills_synopsis_and_episodes_from_one_read(
    adapter: NunooAdapter, nunoo_program_page: str
) -> None:
    """The metadata pass already reads the page; the episodes come out of the same answer."""
    body = (
        '<html><head><meta property="og:description" content="두 남자의 마지막 승부."></head>'
        '<body><ul class="episode-list">'
        '<li data-filter="낮에 뜨는 달 제14회">'
        '<a href="/all/program_view.php?id=2752&amp;epi_id=70001">'
        "<h2>"
        '<a href="/all/program_view.php?id=2752&amp;epi_id=70001">낮에 뜨는 달 제14회</a>'
        "</h2></a></li>"
        "</ul></body></html>"
    )
    calls, fetch = _fetcher({"id=2752": body})
    adapter._fetch = fetch

    description, entries = adapter.enrich(_item(adapter))

    assert description == "두 남자의 마지막 승부."
    assert [entry.source_id for entry in entries] == ["70001"]
    # Filed under the card the caller opened, not the year-less name the entry printed.
    assert entries[0].series_title == "신빨토크쇼 귀묘한 이야기 2"
    assert len(calls) == 1  # one page, one request


# -- the registry and the operator's word ------------------------------------


def test_the_lane_is_registered_and_configurable() -> None:
    built = build_adapters(enabled=["nunoo"], fetch=lambda url: "", hosts=FixedHosts(BASE_URL))
    assert "nunoo" in built
    settings = Settings.from_env({"KRSTREAM_ADAPTERS": "nunoo"})
    assert settings.adapters == ("nunoo",)
