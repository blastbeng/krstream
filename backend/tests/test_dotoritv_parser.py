from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pages
import pytest

from krstream.adapters.base import AdapterError, SourceGone
from krstream.adapters.dotoritv import DotoritvAdapter, parse_relative_time
from krstream.models import Category, ContentItem

BASE_URL = "https://source.invalid"
NOW = datetime(2026, 11, 29, 18, 0, tzinfo=UTC)


@pytest.fixture()
def adapter() -> DotoritvAdapter:
    return DotoritvAdapter(BASE_URL)


@pytest.fixture(scope="module")
def items(drama_grid: str) -> list:
    return DotoritvAdapter(BASE_URL).parse_listing(drama_grid, "drama", now=NOW)


def test_grid_yields_every_card_once(items) -> None:
    assert len(items) == 180
    ids = [item.source_id for item in items]
    assert len(set(ids)) == len(ids)


def test_first_item_is_fully_normalized(items) -> None:
    first = items[0]
    assert first.source == "dotoritv"
    assert first.source_id == "a497548"
    assert first.series_title == "파이널 테이블"
    assert first.episode_no == 12
    assert first.episode_label == "12"
    assert first.category == "drama"
    assert first.data_target.startswith("a2htd2Fz")
    assert first.page_path.startswith("/video/")
    assert "%" not in first.page_path  # the navigation key is base64url-safe
    assert first.thumb_url == f"{BASE_URL}/thumbs/20261129/telbatlanifcbtj_12.jpg"
    assert first.date_label == "오늘"
    assert first.published_hint == "4 시간 전"
    assert first.published_at == NOW - timedelta(hours=4)
    assert first.uploader == "channel01"


def test_korean_titles_survive_parsing(items) -> None:
    titles = {item.series_title for item in items}
    assert "문무" in titles
    assert "100일의 거짓말" in titles


def test_placeholder_thumbnails_are_not_stored(items) -> None:
    assert all(item.thumb_url for item in items if item.thumb_url)
    assert not any("notfoundThumbs" in (item.thumb_url or "") for item in items)


def test_series_key_groups_episodes_of_one_title(items) -> None:
    final_table = [item for item in items if item.series_title == "파이널 테이블"]
    assert len(final_table) > 1
    assert len({item.series_key for item in final_table}) == 1
    assert {item.episode_no for item in final_table} >= {11, 12}


def test_relative_time_variants() -> None:
    assert parse_relative_time("오늘", NOW) == NOW
    assert parse_relative_time("방금", NOW) == NOW
    assert parse_relative_time("어제", NOW) == NOW - timedelta(days=1)
    assert parse_relative_time("4 시간 전", NOW) == NOW - timedelta(hours=4)
    assert parse_relative_time("2 일 전", NOW) == NOW - timedelta(days=2)
    assert parse_relative_time("3 주 전", NOW) == NOW - timedelta(weeks=3)
    assert parse_relative_time("1 달 전", NOW) == NOW - timedelta(days=30)
    assert parse_relative_time("금/06", NOW) is None
    assert parse_relative_time(None, NOW) is None


def test_listing_is_deterministic(drama_grid: str, adapter: DotoritvAdapter) -> None:
    first = adapter.parse_listing(drama_grid, "drama", now=NOW)
    second = adapter.parse_listing(drama_grid, "drama", now=NOW)
    assert [item.source_id for item in first] == [item.source_id for item in second]


def test_a_page_without_cards_fails_loudly(adapter: DotoritvAdapter) -> None:
    with pytest.raises(SourceGone):
        adapter.parse_listing("<html><body>styled 404</body></html>", "drama", now=NOW)


def test_a_lane_without_a_path_is_rejected(adapter: DotoritvAdapter) -> None:
    with pytest.raises(AdapterError):
        adapter.listing_path(Category(key="does-not-exist", title="does-not-exist"))


def test_play_path_is_built_at_click_time(items) -> None:
    path = DotoritvAdapter(BASE_URL).play_path(items[0])
    assert path.startswith("/view/PLAY.php?v=a497548&title=")
    assert "&data=a2htd2Fz" in path
    assert " " not in path


def test_play_page_yields_the_media_url(play_page: str, adapter: DotoritvAdapter) -> None:
    stream = adapter.parse_play_page(play_page)
    assert stream.url == "https://e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/playlist.m3u8"
    assert stream.is_direct is True
    assert stream.drm is None
    assert stream.expires_at is None
    assert stream.headers == {
        "Referer": "https://source.invalid/",
        "Origin": "https://source.invalid",
    }


def test_the_older_gallery_keeps_the_page_it_links() -> None:
    """A card with no navigation key is still a card: its own page is the address to resolve."""
    items = DotoritvAdapter(BASE_URL).parse_listing(pages.dotoritv_legacy_grid(), "funny", now=NOW)
    assert len(items) == 3
    first = items[0]
    assert first.source_id == "13507"
    assert first.data_target is None
    assert first.page_path == "/cat/funny/video/20180322162418279000"
    assert DotoritvAdapter(BASE_URL).play_path(first) == first.page_path


def test_the_older_gallery_resolves_at_click_time() -> None:
    calls: list[str] = []

    def fake_fetch(url: str) -> str:
        calls.append(url)
        return pages.dotoritv_legacy_play_page()

    items = DotoritvAdapter(BASE_URL).parse_listing(pages.dotoritv_legacy_grid(), "funny", now=NOW)
    adapter = DotoritvAdapter(BASE_URL, fake_fetch)
    stream = adapter.resolve(items[0])
    assert calls == ["https://source.invalid/cat/funny/video/20180322162418279000"]
    assert ".mp4/playlist.m3u8?wmsAuthSign=" in stream.url
    assert stream.headers["Referer"] == (
        "https://source.invalid/cat/funny/video/20180322162418279000"
    )
    # The edge signed this playlist for twenty minutes: the answer says so.
    assert stream.expires_at is not None
    assert 19 <= (stream.expires_at - datetime.now(UTC)).total_seconds() / 60 <= 20


def test_an_item_with_neither_key_nor_page_cannot_play(adapter: DotoritvAdapter) -> None:
    item = ContentItem(
        source="dotoritv",
        source_id="1",
        title="제목",
        series_title="제목",
        category="drama",
        page_path="/video/",
    )
    with pytest.raises(SourceGone):
        adapter.play_path(item)


def test_a_player_page_without_media_fails_loudly(adapter: DotoritvAdapter) -> None:
    page = "<html><script>var autoPlaySources = [];</script></html>"
    with pytest.raises(SourceGone):
        adapter.parse_play_page(page)


def test_resolve_uses_the_injected_fetcher(items) -> None:
    calls: list[str] = []

    def fake_fetch(url: str) -> str:
        calls.append(url)
        return (
            '<video><source src="https://e8.source.invalid/A/20261129/X_1.mp4/playlist.m3u8" '
            'type="application/x-mpegURL"></video>'
        )

    adapter = DotoritvAdapter(BASE_URL, fake_fetch)
    stream = adapter.resolve(items[0])
    # The listing is read again first: the key it prints is bound to the session, so the poll's
    # copy is not the one a click can use. Nothing carries this video id, so the stored key stands.
    assert calls == [
        "https://source.invalid/cat/drama",
        "https://source.invalid/view/PLAY.php?v=a497548"
        "&title=%ED%8C%8C%EC%9D%B4%EB%84%90%20%ED%85%8C%EC%9D%B4%EB%B8%94"
        f"&data={items[0].data_target}&T=1",
    ]
    assert stream.url.endswith("/X_1.mp4/playlist.m3u8")
    assert stream.headers["Origin"] == BASE_URL
    assert stream.headers["Referer"].startswith("https://source.invalid/view/PLAY.php?v=a497548")


def test_the_click_uses_the_key_the_listing_prints_now(items) -> None:
    """The stored key dies with the session: the listing read at click time has the live one."""
    listing = (
        '<html><body><div class="galleryVideo">'
        '<a class="galleryLink galleryALink" videos_id="a497548" data-target="FRESHKEY" '
        'title="파이널 테이블" href="#"></a>'
        "</div></body></html>"
    )
    calls: list[str] = []

    def fetch(url: str, *, fresh: bool = False) -> str:
        calls.append(url)
        if "PLAY.php" in url:
            return (
                '<video><source src="https://e1.source.invalid/A/X_1.mp4/playlist.m3u8" '
                'type="application/x-mpegURL"></video>'
            )
        return listing

    adapter = DotoritvAdapter(BASE_URL, fetch)
    stream = adapter.resolve(items[0])
    assert calls[0] == "https://source.invalid/cat/drama"
    assert "data=FRESHKEY" in calls[1]
    assert "data=" + str(items[0].data_target) not in calls[1]
    assert "&T=1" in calls[1]
    assert stream.url.startswith("https://e1.source.invalid/")


def test_a_dead_edge_is_asked_again_on_a_fresh_page(items) -> None:
    """The player page names one edge per answer: a dead one is replaced, the item is not lost."""
    answers = iter(
        [
            '<video><source src="https://e9.source.invalid/A/X_1.mp4/playlist.m3u8" '
            'type="application/x-mpegURL"></video>',
            '<video><source src="https://e1.source.invalid/A/X_1.mp4/playlist.m3u8" '
            'type="application/x-mpegURL"></video>',
        ]
    )
    listing_calls = 0

    def fetch(url: str, *, fresh: bool = False) -> str:
        nonlocal listing_calls
        if "PLAY.php" in url:
            return next(answers)
        listing_calls += 1
        return '<html><body><div class="row"></div></body></html>'

    def probe(url: str, headers: dict[str, str], timeout: int) -> bool:
        return url.startswith("https://e1.")

    adapter = DotoritvAdapter(BASE_URL, fetch, probe=probe)
    stream = adapter.resolve(items[0])
    assert listing_calls == 1
    assert stream.url.startswith("https://e1.source.invalid/")
    assert stream.headers["Referer"].startswith("https://source.invalid/view/PLAY.php?v=a497548")


def test_fetch_listing_without_a_client_is_an_error(adapter: DotoritvAdapter) -> None:
    with pytest.raises(AdapterError):
        adapter.fetch_listing(Category(key="drama", title="드라마", path="/cat/drama"))
