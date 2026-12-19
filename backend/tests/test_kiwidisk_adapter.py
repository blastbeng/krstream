"""The kiwidisk lane, tested offline on bodies built in code.

No test here touches the network and no source response is kept in this repository: every parser
is handed a small literal, and the live path is exercised through an injected fetch that records
the request the adapter would make. The lane is enabled: it indexes the live catalogue, fills the
source's synopsis and poster URL, and refuses playback with the source's own login/paid blocker.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from conftest import FixedHosts

from krstream.adapters import ADAPTERS, AdapterError, AdapterUnsupported, build_adapters
from krstream.adapters.base import SourceGone
from krstream.adapters.kiwidisk import (
    PLAYBACK_BLOCKED,
    KiwidiskAdapter,
    absolute_image,
    parse_cards,
    parse_description,
)
from krstream.config import CREDENTIAL_ENV_VARS, Settings
from krstream.httpclient import HttpClient
from krstream.models import ContentItem
from krstream.poller import Poller
from krstream.storage import Storage

USERNAME = "operator-account"  # secret-check: allow
PASSWORD = "operator-password"  # secret-check: allow
ENV = {"KIWIDISK_USERNAME": USERNAME, "KIWIDISK_PASSWORD": PASSWORD}
BASE = "https://www.kiwidisk.com"

NAV = """
<div class="sub_gnb">
  <div id="sub_menu_01" class="sub_menu_list">
    <ul>
      <li><a href="/content/today">최신 한국방송</a></li>
      <li><a href="/content/list/2">예능</a></li>
      <li><a href="/content/list/1">드라마</a></li>
      <li><a href="/content/list/4">최신 한국영화</a></li>
    </ul>
  </div>
  <div id="sub_menu_02" class="sub_menu_list">
    <ul>
      <li><a href="/content/popular/7">인기 영화</a></li>
    </ul>
  </div>
  <div id="sub_menu_03" class="sub_menu_list">
    <ul><li><a href="/bbs/notice">공지사항</a></li></ul>
  </div>
</div>
"""

GRID = """
<div id="content_list" class="poster tv">
  <li class="item" data-page="1" data-idx="3310910">
    <dl>
      <dt class="thumb">
        <a class="back" href="/content/view/3310910">
          <img class="thumb_lazy" data-src="//club.kiwidisk.com/amigo/thumb/202612/with_thumb_3112344.jpg" src="/webinc/images/blank.gif">
        </a>
        <span class="bc"><img src="/webinc/images/bc_station/kbs1.png"></span>
      </dt>
      <dd class="title">신의 구슬 <span>(EP.1)</span></dd>
      <dd class="date">2026.12.05 · 주말</dd>
    </dl>
  </li>
  <li class="item" data-page="1" data-idx="3310911">
    <dl>
      <dt class="thumb">
        <a class="back" href="/content/view/3310911">
          <img src="/popular/upload/202609/poster.png">
        </a>
      </dt>
      <dd class="title">인간극장 <span>(EP.3)</span></dd>
      <dd class="date">2026.12.04</dd>
    </dl>
  </li>
</div>
"""

RANK = """
<div id="content_rank">
  <li class="item" data-idx="3310920">
    <dl>
      <dt class="thumb">
        <a href="/content/view/3310920"><img src="/popular/upload/202609/poster.png"></a>
      </dt>
      <dd class="rank" data-value="1"></dd>
      <dd class="infomation">
        <dl>
          <dt class="title"><a href="/content/view/3310920">인간극장</a></dt>
          <dd class="etc">EP.6,542 · 2026.12.03</dd>
        </dl>
      </dd>
    </dl>
  </li>
</div>
"""

SEARCH = """
<div id="content_list" class="search tv" data-tab="N">
  <h1>예능 <span class="color_g">1건</span></h1>
  <li class="item" data-idx="3310910">
    <dl>
      <dt class="thumb">
        <a href="/content/view/3310910"><img data-src="//club.kiwidisk.com/amigo/thumb/202612/with_thumb_3112344.jpg"></a>
      </dt>
      <dd class="title">신의 구슬 <span>(EP.1)</span></dd>
      <dd class="infomation"><dl><dd class="etc">2026.12.05 · 예능</dd></dl></dd>
    </dl>
  </li>
</div>
<div id="content_list" class="search movie" data-tab="N">
  <h1>영화 <span class="color_g">1건</span></h1>
  <li class="item" data-idx="3310912">
    <dl>
      <dt class="thumb">
        <a href="/content/view/3310912"><img src="/popular/upload/202609/film.png"></a>
      </dt>
      <dd class="title">어떤 영화</dd>
      <dd class="infomation"><dl><dd class="etc">2026.11.30 · 영화</dd></dl></dd>
    </dl>
  </li>
</div>
"""

VIEW = """
<div class="content-title"><h2>신의 구슬 <small>EP.1</small></h2></div>
<dl class="intro_wrap">
  <dt>줄거리</dt>
  <dd class="intro"><div class='intro-content'> 고려의 마지막 신의 구슬을 둘러싼 이야기 </div></dd>
</dl>
<a class="kiwitv_play play_btn R1080" data-link="x" data-no="1">재생</a>
"""

EMPTY_VIEW = """
<div class="content-title"><h2>제목만 있는 항목</h2></div>
"""


def item() -> ContentItem:
    return ContentItem(
        source="kiwidisk",
        source_id="3310910",
        title="신의 구슬 (EP.1)",
        series_title="신의 구슬",
        category="list-1",
        page_path="/content/view/3310910",
    )


def adapter(credentials: dict[str, str] | None = None, fetch=None) -> KiwidiskAdapter:
    return KiwidiskAdapter(BASE, fetch=fetch, credentials=credentials)


# -- the enabled registry and its interface ---------------------------------


def test_the_adapter_is_enabled_and_registered() -> None:
    assert ADAPTERS["kiwidisk"] is KiwidiskAdapter
    assert KiwidiskAdapter.enabled is True
    instance = adapter()
    for method in (
        "lanes",
        "parse_categories",
        "parse_listing",
        "parse_play_page",
        "play_path",
        "resolve",
        "search",
        "describe",
        "enrich",
    ):
        assert callable(getattr(instance, method)), method


def test_the_default_build_includes_kiwidisk_and_it_uses_its_own_address() -> None:
    built = build_adapters(enabled=["kiwidisk"], fetch=None)
    assert isinstance(built["kiwidisk"], KiwidiskAdapter)
    assert built["kiwidisk"].base_url == BASE

    default = build_adapters(fetch=None, hosts=FixedHosts())
    assert set(default) == {"dotoritv", "nunoo", "dramacool", "viki", "kiwidisk"}
    assert default["kiwidisk"].enabled is True


# -- live navigation and listings -------------------------------------------


def test_categories_come_from_the_site_navigation_only() -> None:
    categories = adapter().parse_categories(NAV)
    assert [(c.key, c.title, c.path) for c in categories] == [
        ("today", "최신 한국방송", "/content/today"),
        ("list-2", "예능", "/content/list/2"),
        ("list-1", "드라마", "/content/list/1"),
        ("list-4", "최신 한국영화", "/content/list/4"),
        ("popular-7", "인기 영화", "/content/popular/7"),
    ]
    assert not [c for c in categories if "bbs" in c.path]


def test_a_page_without_navigation_is_reported_as_gone() -> None:
    with pytest.raises(SourceGone, match="no content navigation"):
        adapter().parse_categories("<html><body>nothing</body></html>")


def test_listing_cards_keep_the_source_title_episode_date_and_poster() -> None:
    items = parse_cards(GRID, "list-1", BASE)
    assert len(items) == 2
    first, second = items
    assert first.source == "kiwidisk"
    assert first.source_id == "3310910"
    assert first.page_path == "/content/view/3310910"
    assert first.title == "신의 구슬 (EP.1)"
    assert first.series_title == "신의 구슬"
    assert first.episode_no == 1
    assert first.episode_label == "EP.1"
    assert first.thumb_url == (
        "https://club.kiwidisk.com/amigo/thumb/202612/with_thumb_3112344.jpg"
    )
    assert first.date_label == "2026-12-05"
    assert first.published_at == datetime(2026, 12, 5, tzinfo=UTC)
    assert second.thumb_url == f"{BASE}/popular/upload/202609/poster.png"
    assert second.episode_no == 3
    assert second.date_label == "2026-12-04"


def test_a_station_icon_is_never_taken_for_the_poster() -> None:
    html = """
    <div id="content_list">
      <li class="item" data-idx="7">
        <dl>
          <dt class="thumb"><img src="/webinc/images/bc_station/kbs1.png"></dt>
          <dd class="title">방송 제목</dd>
        </dl>
      </li>
    </div>
    """
    items = parse_cards(html, "today", BASE)
    assert items[0].thumb_url == ""


def test_ranked_cards_carry_their_printed_rank_and_episode() -> None:
    items = parse_cards(RANK, "popular-7", BASE)
    assert len(items) == 1
    assert items[0].rank == 1
    assert items[0].series_title == "인간극장"
    assert items[0].episode_no == 6542
    assert items[0].date_label == "2026-12-03"


def test_a_page_without_a_listing_container_is_reported_as_gone() -> None:
    with pytest.raises(SourceGone, match="no content_list"):
        parse_cards("<html><body>empty</body></html>", "today", BASE)


def test_search_reads_every_result_block_and_accepts_korean() -> None:
    calls: list[str] = []

    def fetch(url: str) -> str:
        calls.append(url)
        return SEARCH

    instance = adapter(fetch=fetch)
    found = instance.search("테이블")
    assert calls == [f"{BASE}/content/search?k=C&q=%ED%85%8C%EC%9D%B4%EB%B8%94"]
    assert [entry.source_id for entry in found] == ["3310910", "3310912"]
    assert found[0].episode_no == 1
    assert found[0].thumb_url == (
        "https://club.kiwidisk.com/amigo/thumb/202612/with_thumb_3112344.jpg"
    )
    assert found[1].thumb_url == f"{BASE}/popular/upload/202609/film.png"


def test_an_empty_search_query_is_refused() -> None:
    with pytest.raises(AdapterError, match="empty search query"):
        adapter().search("   ")


def test_absolute_image_resolves_the_three_shapes() -> None:
    assert absolute_image(BASE, "https://img.invalid/a.jpg") == "https://img.invalid/a.jpg"
    assert absolute_image(BASE, "//img.invalid/a.jpg") == "https://img.invalid/a.jpg"
    assert absolute_image(BASE, "/a.jpg") == f"{BASE}/a.jpg"
    assert absolute_image(BASE, "") == ""


# -- metadata: the source's own synopsis and poster --------------------------


def test_the_synopsis_is_the_text_printed_inside_intro_content() -> None:
    assert parse_description(VIEW) == "고려의 마지막 신의 구슬을 둘러싼 이야기"


def test_the_synopsis_falls_back_to_the_intro_block_and_then_empty() -> None:
    html = '<dl><dd class="intro"> 다른 방식의 줄거리 </dd></dl>'
    assert parse_description(html) == "다른 방식의 줄거리"
    assert parse_description(EMPTY_VIEW) == ""


def test_describe_fetches_the_item_page_and_returns_its_synopsis() -> None:
    seen: list[str] = []

    def fetch(url: str) -> str:
        seen.append(url)
        return VIEW

    instance = adapter(fetch=fetch)
    assert instance.describe(item()) == "고려의 마지막 신의 구슬을 둘러싼 이야기"
    assert seen == [f"{BASE}/content/view/3310910"]
    assert instance.enrich(item()) == ("고려의 마지막 신의 구슬을 둘러싼 이야기", [])
    assert instance.enrich(
        ContentItem(
            source="kiwidisk", source_id="", title="x", series_title="x", category="", page_path=""
        )
    ) == ("", [])


# -- playback: honest refusal, never a fabricated URL ------------------------


def test_resolve_refuses_plainly_naming_the_login_and_paid_blocker() -> None:
    instance = adapter(fetch=lambda url: VIEW)
    with pytest.raises(AdapterUnsupported, match="paid") as caught:
        instance.resolve(item())
    assert str(caught.value) == PLAYBACK_BLOCKED
    assert "login" in str(caught.value).lower()


def test_a_page_without_a_content_view_is_reported_as_gone() -> None:
    with pytest.raises(SourceGone, match="no content view"):
        adapter().parse_play_page("<html><body>missing</body></html>", item())


def test_play_path_falls_back_to_the_source_id_when_the_card_had_no_href() -> None:
    bare = ContentItem(
        source="kiwidisk",
        source_id="3310910",
        title="신의 구슬",
        series_title="신의 구슬",
        category="list-1",
        page_path="",
    )
    assert adapter().play_path(bare) == "/content/view/3310910"


# -- credentials: host-secret account values, never printed -----------------


def test_it_reads_the_credentials_the_config_names() -> None:
    assert CREDENTIAL_ENV_VARS["kiwidisk"] == ("KIWIDISK_USERNAME", "KIWIDISK_PASSWORD")
    settings = Settings.from_env({"KRSTREAM_ADAPTERS": "dotoritv,kiwidisk", **ENV})
    assert settings.adapters == ("dotoritv", "kiwidisk")

    report = adapter(credentials=ENV).read_credentials()
    assert report["username"] == USERNAME
    assert report["password_set"] is True
    assert report["enabled"] is True
    assert report["paid_tier"] is True
    assert report["env_vars"] == ["KIWIDISK_USERNAME", "KIWIDISK_PASSWORD"]
    assert PASSWORD not in str(report)
    assert PASSWORD not in repr(report)


def test_the_environment_it_reads_is_the_one_the_config_names(monkeypatch) -> None:
    monkeypatch.setenv("KIWIDISK_USERNAME", USERNAME)
    monkeypatch.setenv("KIWIDISK_PASSWORD", PASSWORD)
    monkeypatch.setenv("KIWIDISK_SOMETHING_ELSE", "ignored")

    report = adapter().read_credentials()
    assert report["username"] == USERNAME
    assert report["password_set"] is True
    assert "ignored" not in str(report)


def test_an_empty_environment_is_a_degraded_lane_not_a_fabricated_value() -> None:
    lane = adapter(credentials={})
    assert lane.read_credentials()["password_set"] is False
    with pytest.raises(AdapterError, match="KIWIDISK_PASSWORD is empty"):
        lane.require_credentials({})
    with pytest.raises(AdapterError, match="KIWIDISK_USERNAME"):
        lane.require_credentials({"KIWIDISK_PASSWORD": PASSWORD})
    assert lane.require_credentials(ENV) == {
        "KIWIDISK_USERNAME": USERNAME,
        "KIWIDISK_PASSWORD": PASSWORD,
    }


# -- polling lands live categories, items and metadata -----------------------


def test_a_poll_lands_the_live_categories_items_and_synopsis() -> None:
    pages = {
        "/content/today": NAV + GRID,
        "/content/list/1": GRID,
        "/content/list/2": GRID,
        "/content/list/4": GRID,
        "/content/popular/7": RANK,
        "/content/view/3310910": VIEW,
        "/content/view/3310911": EMPTY_VIEW,
        "/content/view/3310920": VIEW,
    }

    def fetch(url: str) -> str:
        for marker, body in pages.items():
            if url.endswith(marker) or marker in url:
                return body
        raise AssertionError(f"unexpected request: {url}")

    storage = Storage(":memory:")
    lane = adapter(fetch=fetch, credentials={})
    storage.ensure_adapter(lane.name, enabled=lane.enabled)
    poller = Poller(storage, {lane.name: lane}, HttpClient(user_agent="krstream/test"))

    result = poller.poll(lane.name)
    assert result.errors == []
    assert result.seen > 0

    listed = storage.categories_for("kiwidisk")
    assert {c.key for c in listed} == {"today", "list-2", "list-1", "list-4", "popular-7"}
    rows = storage.list_latest(sources=["kiwidisk"], limit=50)
    assert rows
    first = next(row for row in rows if row["source_id"] == "3310910")
    assert first["thumb_url"].startswith("https://club.kiwidisk.com/")
    assert first["description"] == "고려의 마지막 신의 구슬을 둘러싼 이야기"

    # A second identical poll changes nothing: no duplicates (§4.2).
    poller.poll(lane.name)
    again = storage.list_latest(sources=["kiwidisk"], limit=50)
    assert len(again) == len(rows)
