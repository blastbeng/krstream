from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream import views  # noqa: E402

ITEM = {
    "source": "dotoritv",
    "source_id": "a493600",
    "title": "테이블 17-1화",
    "series_title": "테이블",
    "episode_no": 17,
    "episode_label": "17-1화",
    "published_hint": "1 시간 전",
    "published_at": "2026-11-29T10:00:00+00:00",
    "thumb_url": "http://thumbs.invalid/1.jpg",
}


def test_new_rows_are_playable_and_carry_the_title():
    rows = views.new_rows({"items": [ITEM]})
    assert len(rows) == 1
    row = rows[0]
    assert row.playable is True
    assert row.label == "테이블 17-1화"
    assert row.params == {
        "action": "play",
        "source": "dotoritv",
        "id": "a493600",
        "title": "테이블 17-1화",
    }
    assert row.info["episode"] == 17
    assert row.info["aired"] == "2026-11-29"
    assert row.art["thumb"].endswith("1.jpg")


def test_episode_rows_prefer_the_episode_label_and_default_the_source():
    payload = {"episodes": [{k: v for k, v in ITEM.items() if k != "source"}]}
    rows = views.episode_rows(payload, source="dotoritv")
    assert rows[0].label == "17-1화"
    assert rows[0].params["source"] == "dotoritv"


def test_episode_rows_prefix_the_series_title():
    payload = {"episodes": [{k: v for k, v in ITEM.items() if k != "source"}]}
    rows = views.episode_rows(payload, source="dotoritv", series_title="테이블")
    assert rows[0].label == "테이블 17-1화"


def test_series_rows_pass_the_title_to_the_episode_menu():
    payload = {"series": [{"source": "dotoritv", "source_id": "abc", "title": "테이블"}]}
    assert views.series_rows(payload, chooser=False)[0].params["title"] == "테이블"


def test_category_rows_keep_source_and_key():
    payload = {
        "sources": [
            {"source": "dotoritv", "categories": [{"key": "drama", "title": "드라마"}]},
        ]
    }
    rows = views.category_rows(payload)
    assert rows[0].label == "dotoritv · 드라마"
    assert rows[0].params == {"action": "series", "category": "drama", "source": "dotoritv"}
    assert rows[0].playable is False


def test_series_rows_count_episodes():
    payload = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "abc",
                "title": "테이블",
                "category": "drama",
                "episodes": 12,
                "poster_url": "http://thumbs.invalid/p.jpg",
            }
        ]
    }
    rows = views.series_rows(payload, chooser=False)
    assert rows[0].params == {
        "action": "episodes",
        "series_id": "abc",
        "source": "dotoritv",
        "title": "테이블",
    }
    assert "12 episode" in rows[0].info["plot"]
    assert rows[0].art["thumb"].endswith("p.jpg")


def test_search_rows_merge_stored_and_live_without_duplicates():
    stored = dict(ITEM)
    live = dict(ITEM, title="테이블 라이브")
    rows = views.search_rows({"items": [stored], "live": [live, {"source": "dotoritv"}]})
    assert len(rows) == 1
    assert rows[0].label == "테이블 17-1화"


def test_source_rows_list_the_channels_by_their_real_names():
    payload = {
        "sources": [
            {
                "name": "dotoritv",
                "display_name": "dotoritv.com",
                "address": "https://dotoritv.invalid",
                "origin": "primary",
                "enabled": True,
            }
        ]
    }
    rows = views.source_rows(payload)
    assert rows[0].label == "dotoritv.com"
    assert rows[0].params == {"action": "types", "source": "dotoritv"}
    assert "dotoritv.invalid" in rows[0].info["plot"]


def test_source_status_rows_show_health_details():
    payload = {
        "adapters": [
            {
                "name": "dotoritv",
                "enabled": True,
                "last_poll_at": "2026-11-29T22:00:00+00:00",
                "breaker_state": "closed",
                "last_error": None,
            }
        ]
    }
    rows = views.source_status_rows(payload)
    assert rows[0].label == "dotoritv"
    assert "last poll" in rows[0].info["plot"]
    assert "circuit: closed" in rows[0].info["plot"]


CATEGORIES = {
    "sources": [
        {
            "source": "dotoritv",
            "display_name": "dotoritv.com",
            "categories": [
                {"key": "drama", "title": "드라마", "kind": "tvshow"},
                {"key": "movie", "title": "영화", "kind": "movie"},
                {"key": "golf", "title": "골프", "kind": "other"},
            ],
        },
        {
            "source": "nunoo",
            "display_name": "nooo42.tv",
            "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
        },
    ]
}


def test_type_rows_follow_the_kinds_the_source_lists_now():
    rows = views.type_rows(
        CATEGORIES,
        source="dotoritv",
        labels={30057: "All", 30058: "Movies", 30059: "TV Shows", 30062: "More"},
    )
    assert [row.label for row in rows] == ["All", "Movies", "TV Shows", "More"]
    assert rows[0].params == {"action": "type_menu", "source": "dotoritv", "kind": ""}
    assert rows[3].params["kind"] == "other"


def test_a_source_with_only_drama_gets_only_the_types_it_has():
    rows = views.type_rows(CATEGORIES, source="nunoo")
    assert [row.params["kind"] for row in rows] == ["", "tvshow"]


def test_the_type_menu_lists_the_aggregated_views_then_every_provider_with_that_kind():
    carriers = {
        "dotoritv": {"display": "dotoritv.com", "kinds": {"tvshow"}},
        "nunoo": {"display": "nooo42.tv", "kinds": {"tvshow"}},
        "dramacool": {"display": "dramacool", "kinds": {"movie"}},
    }
    rows = views.menu_rows("dotoritv", "tvshow", carriers)
    assert [row.label for row in rows] == [
        "Recently added",
        "Categories",
        "Popular",
        "dotoritv.com",
        "nooo42.tv",
    ]
    assert rows[0].params == {"action": "series", "kind": "tvshow", "sort": "recent"}
    assert rows[3].params == {
        "action": "series",
        "source": "dotoritv",
        "kind": "tvshow",
        "sort": "recent",
    }


def test_a_row_that_other_sources_carry_asks_which_one_first():
    item = dict(ITEM)
    item["series_id"] = "s1"
    item["also_on"] = [{"source": "nunoo", "display_name": "nooo42.tv", "series_id": "s2"}]
    row = views.new_rows({"items": [item]})[0]
    assert row.params["action"] == "choose"
    assert row.params["id"] == item["source_id"]
    assert views.decode_carriers(row.params["also"]) == [
        {"source": "nunoo", "display_name": "nooo42.tv", "series_id": "s2"}
    ]


def test_a_row_nobody_else_carries_plays_straight_from_its_own_source():
    row = views.new_rows({"items": [dict(ITEM)]})[0]
    assert row.params["action"] == "play"


def test_a_provider_menu_never_asks_again_where_to_play():
    payload = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "abc",
                "title": "테이블",
                "also_on": [{"source": "nunoo", "display_name": "nooo42.tv", "series_id": "x"}],
            }
        ]
    }
    row = views.series_rows(payload, chooser=False)[0]
    assert row.params["action"] == "episodes"


def test_the_chooser_puts_the_clicked_source_first_and_names_every_source():
    row = views.new_rows(
        {
            "items": [
                dict(
                    ITEM,
                    series_id="s1",
                    also_on=[{"source": "nunoo", "display_name": "nooo42.tv", "series_id": "s2"}],
                )
            ]
        }
    )[0]
    rows = views.chooser_rows(row.params, names={"dotoritv": "dotoritv.com", "nunoo": "nooo42.tv"})
    assert [r.label for r in rows] == ["dotoritv.com", "nooo42.tv"]
    assert [r.params["action"] for r in rows] == ["from", "from"]
    assert rows[0].params["id"] == ITEM["source_id"]
    assert rows[1].params["id"] == ""


def test_a_broken_carrier_parameter_is_an_empty_list_not_a_crash():
    assert views.decode_carriers("not json") == []
    assert views.decode_carriers("") == []
