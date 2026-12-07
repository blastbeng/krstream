from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from krstream.adapters.dotoritv import DotoritvAdapter
from krstream.db import (
    carrier_index,
    connect,
    delete_blacklist,
    ensure_adapter,
    episodes,
    find_item,
    list_blacklist,
    list_latest,
    list_new,
    list_proxies,
    list_series,
    migrate,
    reconcile_series_keys,
    record_poll,
    save_blacklist,
    save_proxies,
    series_missing_description,
    set_breaker,
    stats,
    upsert_items,
)
from krstream.models import ContentItem, match_key, series_key

BASE_URL = "https://source.invalid"
NOW = datetime(2026, 11, 29, 18, 0, tzinfo=UTC)


@pytest.fixture()
def conn():
    connection = connect(":memory:")
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def parsed_items(drama_grid: str) -> list[ContentItem]:
    return DotoritvAdapter(BASE_URL).parse_listing(drama_grid, "drama", now=NOW)


def test_migrations_are_additive_and_idempotent(conn) -> None:
    assert migrate(conn) == []
    tables = {
        row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"series", "items", "adapters", "schema_migrations"} <= tables


def test_ordering_never_needs_a_scratch_filesystem(conn) -> None:
    # A read-only root with a tiny /tmp must not be able to fail a menu: SQLite sorts in memory
    # (2 == MEMORY), so no temp file is opened while a catalogue page is ordered.
    assert conn.execute("PRAGMA temp_store").fetchone()[0] == 2


def test_first_poll_inserts_rows(conn, parsed_items) -> None:
    summary = upsert_items(conn, parsed_items, now=NOW)
    assert summary.seen == len(parsed_items) == 180
    assert summary.new == 180
    assert stats(conn)["items"] == 180
    assert stats(conn)["series"] > 1


def test_second_poll_creates_no_duplicates(conn, parsed_items) -> None:
    upsert_items(conn, parsed_items, now=NOW)
    summary = upsert_items(conn, parsed_items, now=NOW + timedelta(minutes=12))
    assert summary.new == 0
    assert summary.updated == 0
    assert stats(conn)["items"] == 180


def test_first_seen_at_is_written_once(conn, parsed_items) -> None:
    upsert_items(conn, parsed_items, now=NOW)
    upsert_items(conn, parsed_items, now=NOW + timedelta(minutes=12))
    row = find_item(conn, "dotoritv", parsed_items[0].source_id)
    assert row is not None
    assert row["first_seen_at"] == NOW.replace(microsecond=0).isoformat()
    item_last_seen = conn.execute(
        "SELECT last_seen_at FROM items WHERE source = ? AND source_id = ?",
        ("dotoritv", parsed_items[0].source_id),
    ).fetchone()
    assert item_last_seen["last_seen_at"] == (NOW + timedelta(minutes=12)).isoformat()


def test_new_feed_only_reports_what_arrived_after_the_cursor(conn, parsed_items) -> None:
    """The cursor is checked against the source's publish time, not against the poll time."""
    upsert_items(conn, parsed_items, now=NOW)
    # the newest card is stamped "4 시간 전", so a one-minute-old cursor is news to none
    assert list_new(conn, NOW - timedelta(minutes=1)) == []
    hours = list_new(conn, NOW - timedelta(hours=5))
    assert [row["published_hint"] for row in hours] == ["4 시간 전"]
    week = list_new(conn, NOW - timedelta(days=7))
    assert len(week) == 39  # the week's worth of cards; a month ago is not news
    assert [row["published_hint"] for row in week[:3]] == ["4 시간 전", "5 시간 전", "6 시간 전"]
    assert all(row["published_at"] > (NOW - timedelta(days=7)).isoformat() for row in week)
    assert week[-1]["published_hint"] == "6 일 전"
    month = list_new(conn, NOW - timedelta(days=30))
    assert len(month) == 149  # the month adds the four-week cards, not the month-old ones
    assert month[-1]["published_hint"] == "4 주 전"

    # a card stamped "right now" at the next poll is what the feed is for — it is news to a
    # cursor left at the previous visit, and to nothing earlier than that
    fresh = replace(
        parsed_items[0],
        source_id="a999999",
        title="새 드라마",
        series_title="새 드라마",
        episode_no=1,
        episode_label="1",
        published_hint="방금",
        published_at=NOW + timedelta(minutes=12),
    )
    upsert_items(conn, [fresh], now=NOW + timedelta(minutes=12))
    feed = list_new(conn, NOW + timedelta(minutes=1))
    assert [row["source_id"] for row in feed] == ["a999999"]
    assert feed[0]["published_hint"] == "방금"
    assert feed[0]["series_title"] == "새 드라마"
    assert feed[0]["category"] == "drama"
    assert list_new(conn, NOW + timedelta(minutes=13)) == []


def test_an_item_without_a_publish_time_is_not_news(conn, parsed_items) -> None:
    """A first poll sees the whole grid at once; a card with no readable time stays out of the feed."""
    upsert_items(conn, parsed_items, now=NOW)
    old = replace(
        parsed_items[0],
        source_id="a777777",
        published_at=None,
        published_hint=None,
        date_label=None,
    )
    upsert_items(conn, [old], now=NOW)
    feed = list_new(conn, NOW - timedelta(days=30))
    assert "a777777" not in [row["source_id"] for row in feed]
    assert len(feed) == 149  # the cards the source stamps within a month; a month old is not news
    assert find_item(conn, "dotoritv", "a777777") is not None


def test_changed_metadata_updates_without_touching_first_seen(conn, parsed_items) -> None:
    upsert_items(conn, parsed_items, now=NOW)
    changed = replace(parsed_items[0], thumb_url=f"{BASE_URL}/thumbs/20261130/new.jpg")
    summary = upsert_items(conn, [changed], now=NOW + timedelta(minutes=12))
    assert summary.updated == 1
    row = find_item(conn, "dotoritv", changed.source_id)
    assert row["thumb_url"].endswith("new.jpg")
    assert row["first_seen_at"] == NOW.isoformat()


def test_item_without_published_time_still_lands(conn, parsed_items) -> None:
    unscheduled = replace(
        parsed_items[0],
        source_id="a888888",
        published_at=None,
        published_hint=None,
        date_label=None,
    )
    upsert_items(conn, [unscheduled], now=NOW)
    row = find_item(conn, "dotoritv", "a888888")
    assert row["published_at"] is None
    assert row["first_seen_at"] == NOW.isoformat()


def test_series_and_episode_queries(conn, parsed_items) -> None:
    upsert_items(conn, parsed_items, now=NOW)
    series = list_series(conn, category="drama")
    assert series and all(row["category"] == "drama" for row in series)
    assert list_series(conn, category="news") == []

    final_table = [item for item in parsed_items if item.series_title == "파이널 테이블"]
    rows = episodes(conn, "dotoritv", final_table[0].series_key)
    numbers = [row["episode_no"] for row in rows]
    assert numbers == sorted(numbers, reverse=True)
    assert {11, 12} <= set(numbers)
    assert episodes(conn, "dotoritv", "missing") == []


def test_series_pages_are_stable_and_do_not_repeat(conn, parsed_items) -> None:
    """One screen at a time: the offset page never shows a row the previous page already had."""
    upsert_items(conn, parsed_items, now=NOW)
    first = list_series(conn, limit=3)
    second = list_series(conn, limit=3, offset=3)
    assert len(first) == 3 and len(second) == 3
    first_keys = {(row["source"], row["source_id"]) for row in first}
    second_keys = {(row["source"], row["source_id"]) for row in second}
    assert first_keys.isdisjoint(second_keys)
    assert list_series(conn, limit=3, offset=100_000) == []


def test_adapter_registry_state(conn) -> None:
    ensure_adapter(conn, "dotoritv", enabled=True)
    ensure_adapter(conn, "dotoritv", enabled=True)
    record_poll(conn, "dotoritv", ok=True, at=NOW)
    record_poll(conn, "dotoritv", ok=False, error="HTTP 503", at=NOW + timedelta(minutes=12))
    rows = stats(conn)["adapters"]
    assert len(rows) == 1
    assert rows[0]["last_ok_at"] == NOW.isoformat()
    assert rows[0]["last_error"] == "HTTP 503"
    set_breaker(conn, "dotoritv", "open")
    assert stats(conn)["adapters"][0]["breaker_state"] == "open"


def test_database_survives_a_restart(tmp_path, parsed_items) -> None:
    path = tmp_path / "krstream.sqlite3"
    first = connect(path)
    migrate(first)
    upsert_items(first, parsed_items, now=NOW)
    first.close()

    second = connect(path)
    try:
        assert migrate(second) == []
        assert stats(second)["items"] == 180
        assert find_item(second, "dotoritv", parsed_items[0].source_id) is not None
    finally:
        second.close()


def test_a_blacklist_entry_keeps_its_created_at_and_takes_a_new_expiry(conn) -> None:
    created = NOW
    first = NOW + timedelta(hours=24)
    save_blacklist(
        conn,
        [
            {
                "address": "203.0.113.9:8080",
                "reason": "never answered",
                "created_at": created.isoformat(),
                "expires_at": first.isoformat(),
            }
        ],
    )
    extended = first + timedelta(hours=24)
    save_blacklist(
        conn,
        [
            {
                "address": "203.0.113.9:8080",
                "reason": "no success in a window",
                "created_at": (NOW + timedelta(hours=1)).isoformat(),
                "expires_at": extended.isoformat(),
            }
        ],
    )
    rows = list_blacklist(conn)
    assert len(rows) == 1
    assert rows[0]["created_at"] == created.isoformat()
    assert rows[0]["reason"] == "no success in a window"
    assert rows[0]["expires_at"] == extended.isoformat()

    delete_blacklist(conn, ["203.0.113.9:8080"])
    assert list_blacklist(conn) == []


def test_a_proxy_row_keeps_what_the_pool_owns(conn) -> None:
    """The pool's memory has to survive the process that made it, in every column it wrote.

    Two of these are the ones that a restart used to lose quietly: the protocol a candidate was
    found speaking (a SOCKS-only address came back dialled as HTTP) and the sustained rate a proof
    measured through it (the number the ranking needs and a burst-only answer cannot give).
    """
    save_proxies(
        conn,
        [
            {
                "address": "203.0.113.7:8080",
                "source": "list",
                "country": "US",
                "first_seen_at": NOW.isoformat(),
                "last_seen_at": NOW.isoformat(),
                "checks": 3,
                "successes": 2,
                "failures": 1,
                "consecutive_failures": 0,
                "retired": 0,
                "latency_ms": 240,
                "scheme": "socks5",
                "capacity_bps": 180_000.0,
            }
        ],
    )
    rows = {row["address"]: row for row in list_proxies(conn)}
    row = rows["203.0.113.7:8080"]
    assert row["scheme"] == "socks5"
    assert row["capacity_bps"] == 180_000.0

    # An upsert is the pool writing its own state down: neither value may be dropped on the way.
    save_proxies(conn, [{**row, "successes": 3, "capacity_bps": 90_000.0}])
    row = {item["address"]: item for item in list_proxies(conn)}["203.0.113.7:8080"]
    assert row["scheme"] == "socks5"
    assert row["capacity_bps"] == 90_000.0


def test_the_newest_element_is_described_first(conn) -> None:
    """The backfill walks the feed's own order: what the user sees now is never the blank row."""
    older = ContentItem(
        source="nunoo",
        source_id="1",
        title="오래된 프로그램",
        series_title="오래된 프로그램",
        category="all",
        page_path="/all/program_view.php?id=1",
    )
    newer = replace(
        older,
        source_id="2",
        title="새 프로그램",
        series_title="새 프로그램",
        page_path="/all/program_view.php?id=2",
    )
    upsert_items(conn, [older], now=NOW)
    upsert_items(conn, [newer], now=NOW + timedelta(hours=1))
    pending = series_missing_description(conn, "nunoo", limit=1)
    assert [row["series_title"] for row in pending] == ["새 프로그램"]
    assert [row["series_title"] for row in series_missing_description(conn, "nunoo", limit=5)] == [
        "새 프로그램",
        "오래된 프로그램",
    ]


def _episode(source_id: str, series: str, *, category: str = "drama", published_at=None):
    return ContentItem(
        source="dotoritv",
        source_id=source_id,
        title=series,
        series_title=series,
        category=category,
        page_path=f"/video/{source_id}",
        published_at=published_at,
    )


def test_a_universal_lane_never_relabels_a_series_a_section_classified(conn) -> None:
    """§9.2: "everything" is a view; the sections are the genre a series belongs to."""
    upsert_items(conn, [_episode("e1", "테이블", category="drama")], now=NOW)
    upsert_items(conn, [_episode("e1", "테이블", category="all")], now=NOW, universal=True)
    assert list_series(conn, source="dotoritv")[0]["category"] == "drama"
    # A specific section still updates it.
    upsert_items(conn, [_episode("e1", "테이블", category="kr_movie")], now=NOW)
    assert list_series(conn, source="dotoritv")[0]["category"] == "kr_movie"


def test_episodes_are_listed_newest_release_first(conn) -> None:
    """Chronology, not the number the source happened to print."""
    upsert_items(
        conn,
        [
            _episode("old", "테이블", published_at=NOW - timedelta(days=30)),
            _episode("new", "테이블", published_at=NOW),
            _episode("middle", "테이블", published_at=NOW - timedelta(days=7)),
        ],
        now=NOW,
    )
    series = list_series(conn, source="dotoritv")[0]
    assert [row["source_id"] for row in episodes(conn, "dotoritv", series["source_id"])] == [
        "new",
        "middle",
        "old",
    ]


def test_series_recent_is_the_release_chronology_not_the_last_poll(conn) -> None:
    """A series seen again by a later poll does not jump above a newer release."""
    upsert_items(
        conn,
        [
            _episode("a1", "오래된 드라마", published_at=NOW - timedelta(days=90)),
            _episode("b1", "새 드라마", published_at=NOW),
        ],
        now=NOW,
    )
    # The older series is still being polled; that changes last_seen_at, not its release date.
    upsert_items(
        conn,
        [_episode("a1", "오래된 드라마", published_at=NOW - timedelta(days=90))],
        now=NOW + timedelta(hours=2),
    )
    rows = list_series(conn, source="dotoritv", sort="recent")
    assert [row["title"] for row in rows] == ["새 드라마", "오래된 드라마"]


def test_series_found_by_one_walk_keep_the_sources_own_order(conn) -> None:
    """Undated lanes (nuunuu's grid) fall back to the order the source printed."""
    upsert_items(
        conn,
        [
            _episode("z1", "첫 카드"),
            _episode("z2", "둘째 카드"),
            _episode("z3", "셋째 카드"),
        ],
        now=NOW,
    )
    rows = list_series(conn, source="dotoritv", sort="recent")
    assert [row["title"] for row in rows] == ["첫 카드", "둘째 카드", "셋째 카드"]


def test_news_places_an_undated_row_after_every_dated_one(conn) -> None:
    """An archive read today is not today's release: a dated row always outranks an undated one."""
    upsert_items(
        conn,
        [_episode("dated", "오래된 드라마", published_at=NOW - timedelta(days=90))],
        now=NOW,
    )
    upsert_items(conn, [_episode("undated", "날짜 없는 프로그램")], now=NOW + timedelta(hours=1))
    rows = list_latest(conn)
    assert [row["source_id"] for row in rows] == ["dated", "undated"]


def test_a_cover_month_orders_a_catalogue_the_grid_left_undated(conn) -> None:
    """The month in nuunuu's own cover path is chronology (posted_at), not a discovery instant.

    Measured live on 2026-12-06: the browse grid prints no date and lists its archive out of
    chronological order (2015, 2024, 2022, …); the cover bucket ``/uploads/movie/YYMM/`` names the
    month the platform filed the programme. Without it every series fell back to the moment this
    service first saw it, so the shelf followed the walk instead of the release.
    """
    upsert_items(
        conn,
        [
            replace(_episode("a", "여름 드라마"), posted_at=datetime(2026, 7, 1, tzinfo=UTC)),
            replace(_episode("b", "겨울 드라마"), posted_at=datetime(2026, 12, 1, tzinfo=UTC)),
            replace(_episode("c", "가을 드라마"), posted_at=datetime(2026, 9, 1, tzinfo=UTC)),
        ],
        now=NOW,
    )
    rows = list_series(conn, source="dotoritv", sort="recent")
    assert [row["title"] for row in rows] == ["겨울 드라마", "가을 드라마", "여름 드라마"]


def test_an_undated_lane_sorts_episodes_by_month_then_number(conn) -> None:
    """Inside the month the source prints only the episode number, so the number is the order."""
    series = "낮에 뜨는 달"
    upsert_items(
        conn,
        [
            replace(
                _episode("e1", series),
                posted_at=datetime(2026, 11, 1, tzinfo=UTC),
                episode_no=1,
            ),
            replace(
                _episode("e3", series),
                posted_at=datetime(2026, 11, 1, tzinfo=UTC),
                episode_no=3,
            ),
            replace(
                _episode("e2", series),
                posted_at=datetime(2026, 11, 1, tzinfo=UTC),
                episode_no=2,
            ),
            replace(
                _episode("e0", series),
                posted_at=datetime(2026, 10, 1, tzinfo=UTC),
                episode_no=0,
            ),
        ],
        now=NOW,
    )
    series_row = list_series(conn, source="dotoritv")[0]
    rows = episodes(conn, "dotoritv", series_row["source_id"])
    assert [row["source_id"] for row in rows] == ["e3", "e2", "e1", "e0"]


def test_a_series_left_without_rows_is_not_listed(conn) -> None:
    """A regrouped episode list leaves an empty series behind; a row that cannot open is noise."""
    upsert_items(conn, [_episode("e1", "옛 이름")], now=NOW)
    upsert_items(conn, [replace(_episode("e1", "새 이름"))], now=NOW)
    titles = [row["title"] for row in list_series(conn, source="dotoritv")]
    assert titles == ["새 이름"]
    # The shell the click left behind is gone, not merely hidden: nothing points at it any more,
    # and the carrier index would otherwise offer it as a place the title lives.
    assert conn.execute("SELECT COUNT(*) FROM series").fetchone()[0] == 1


def test_a_carrier_is_a_series_with_something_to_play(conn) -> None:
    """The last rung asks where else a title lives; a series it cannot open is not an answer."""
    upsert_items(conn, [_episode("e1", "옛 이름")], now=NOW)
    upsert_items(conn, [_episode("e1", "새 이름"), _episode("e2", "새 이름")], now=NOW)
    entries = carrier_index(conn)[match_key("새 이름")]
    live = [row for row in entries if row["source"] == "dotoritv"]
    assert [row["series_id"] for row in live] == [series_key("dotoritv", "새 이름")]


def test_the_carrier_offered_is_the_one_that_carries_the_media(conn) -> None:
    """One source, one title, two spellings: the row with the episodes is the place to play from."""
    upsert_items(conn, [_episode("a1", "테이블 (2026)")], now=NOW)
    upsert_items(conn, [_episode("b1", "테이블"), _episode("b2", "테이블")], now=NOW)
    assert conn.execute("SELECT COUNT(*) FROM series").fetchone()[0] == 2
    entries = carrier_index(conn)[match_key("테이블")]
    live = [row for row in entries if row["source"] == "dotoritv"]
    assert [row["series_id"] for row in live] == [series_key("dotoritv", "테이블")]


def test_a_series_spelled_with_and_without_spaces_is_one_row(conn) -> None:
    """The same show printed two ways must not split its episodes (Korean spacing is optional)."""
    spaced = conn.execute(
        "INSERT INTO series (source, source_id, title, first_seen_at, last_seen_at) "
        "VALUES (?, ?, ?, ?, ?)",
        ("dotoritv", "old-spaced", "아는 형님", "2026-11-01T00:00:00+00:00", NOW.isoformat()),
    ).lastrowid
    compact = conn.execute(
        "INSERT INTO series (source, source_id, title, description, first_seen_at, last_seen_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "dotoritv",
            "old-compact",
            "아는형님",
            "설명",
            "2026-11-02T00:00:00+00:00",
            NOW.isoformat(),
        ),
    ).lastrowid
    for index, series in enumerate((spaced, compact), start=1):
        conn.execute(
            "INSERT INTO items "
            "(source, source_id, series_id, title, payload_hash, first_seen_at, last_seen_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "dotoritv",
                f"e{index}",
                series,
                "아는형님",
                f"h{index}",
                NOW.isoformat(),
                NOW.isoformat(),
            ),
        )
    conn.commit()

    assert reconcile_series_keys(conn) == 1
    rows = conn.execute("SELECT id, source_id, description FROM series").fetchall()
    assert len(rows) == 1
    assert rows[0]["source_id"] == series_key("dotoritv", "아는형님")
    # The metadata a different spelling carried is kept, not dropped with the duplicate.
    assert rows[0]["description"] == "설명"
    assert {row["series_id"] for row in conn.execute("SELECT series_id FROM items")} == {
        rows[0]["id"]
    }
    # Running it again on a file already in step changes nothing.
    assert reconcile_series_keys(conn) == 0


def test_walk_state_is_persisted_and_updated_in_place(conn) -> None:
    from krstream.db import save_walk_state, walk_state

    save_walk_state(
        conn,
        "nunoo",
        [
            {
                "category": "all",
                "page": 7,
                "last_page": None,
                "rank_offset": 60,
                "failures": 0,
                "first_card": "2752",
                "sweep_after": None,
            }
        ],
        now=NOW,
    )
    [row] = walk_state(conn, "nunoo")
    assert (row["page"], row["rank_offset"], row["first_card"]) == (7, 60, "2752")

    deadline = (NOW + timedelta(hours=6)).isoformat()
    save_walk_state(
        conn,
        "nunoo",
        [
            {
                "category": "all",
                "page": 2,
                "last_page": 288,
                "rank_offset": 0,
                "failures": 1,
                "first_card": None,
                "sweep_after": deadline,
            }
        ],
        now=NOW,
    )
    [row] = walk_state(conn, "nunoo")
    assert (row["page"], row["last_page"], row["failures"]) == (2, 288, 1)
    assert row["sweep_after"] == deadline


def test_the_month_bucket_already_stored_is_backfilled_into_the_chronology(conn) -> None:
    """Rows indexed before posted_at existed get their month from the cover URL they already hold."""
    from krstream.db import migrate

    upsert_items(
        conn,
        [
            replace(
                _episode("bucket", "가을 드라마"),
                thumb_url="https://backend.invalid/uploads/movie/2609/poster/x.jpg",
            ),
            replace(
                _episode("other", "다른 프로그램"),
                thumb_url="https://backend.invalid/data/noonoo/episode/x.jpg",
            ),
            replace(
                _episode("bad", "달이 아닌 것"),
                thumb_url="https://backend.invalid/uploads/movie/2613/poster/x.jpg",
            ),
        ],
        now=NOW,
    )
    # Forget that 0015 ran, so the migration executes over the rows that are now present.
    conn.execute("DELETE FROM schema_migrations WHERE version = 15")
    assert migrate(conn) == [15]

    rows = {
        row["source_id"]: row["posted_at"]
        for row in conn.execute("SELECT source_id, posted_at FROM items")
    }
    assert rows["bucket"] == "2026-09-01T00:00:00+00:00"
    # A path that names no real month, and one that names none at all, stay without one.
    assert rows["other"] is None
    assert rows["bad"] is None
