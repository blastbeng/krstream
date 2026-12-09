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
    # §9.2a: no description published means no plot — the count is context, so it sits below.
    assert rows[0].info["plot"] == ""
    assert rows[0].label2 == "12 episode(s)"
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
                "display_name": "dotoritv",
                "address": "https://dotoritv.invalid",
                "origin": "primary",
                "enabled": True,
            }
        ]
    }
    rows = views.source_rows(payload)
    assert rows[0].label == "dotoritv"
    assert rows[0].label2 == "https://dotoritv.invalid"
    assert rows[0].params == {"action": "types", "source": "dotoritv"}
    assert "Open this source" in rows[0].info["plot"]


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
    assert "Last poll: 2026-11-29T22:00:00+00:00" in rows[0].info["plot"]
    assert "Circuit: closed" in rows[0].info["plot"]


def test_source_status_rows_use_the_real_name_and_the_selected_language():
    payload = {
        "adapters": [
            {
                "name": "dotoritv",
                "enabled": True,
                "last_poll_at": "2026-11-29T22:00:00+00:00",
                "last_ok_at": "2026-11-29T22:00:00+00:00",
                "breaker_state": "closed",
            }
        ]
    }
    rows = views.source_status_rows(
        payload,
        names={"dotoritv": "dotoritv"},
        labels={30026: "Ultimo polling: %s", 30027: "Circuito: %s", 30080: "Ultimo successo: %s"},
    )
    assert rows[0].label == "dotoritv"
    assert "Ultimo polling: 2026-11-29T22:00:00+00:00" in rows[0].info["plot"]
    assert "Ultimo successo: 2026-11-29T22:00:00+00:00" in rows[0].info["plot"]
    assert "Circuito: closed" in rows[0].info["plot"]


CATEGORIES = {
    "sources": [
        {
            "source": "dotoritv",
            "display_name": "dotoritv",
            "categories": [
                {"key": "drama", "title": "드라마", "kind": "tvshow"},
                {"key": "movie", "title": "영화", "kind": "movie"},
                {"key": "golf", "title": "골프", "kind": "other"},
            ],
        },
        {
            "source": "nunoo",
            "display_name": "nuunuu",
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


def test_a_provider_type_menu_stays_inside_that_provider():
    carriers = {
        "dotoritv": {"display": "dotoritv", "kinds": {"tvshow"}},
        "nunoo": {"display": "nuunuu", "kinds": {"tvshow"}},
    }
    rows = views.menu_rows("dotoritv", "tvshow", carriers)
    assert [row.label for row in rows] == ["Recently added", "Categories", "Popular"]
    assert all(row.params["source"] == "dotoritv" for row in rows)
    assert rows[0].params == {
        "action": "series",
        "source": "dotoritv",
        "kind": "tvshow",
        "sort": "recent",
    }


def test_the_aggregate_type_menu_lists_the_views_then_every_provider_with_that_kind():
    carriers = {
        "dotoritv": {"display": "dotoritv", "kinds": {"tvshow"}},
        "nunoo": {"display": "nuunuu", "kinds": {"tvshow"}},
        "dramacool": {"display": "dramacool", "kinds": {"movie"}},
    }
    rows = views.menu_rows("", "tvshow", carriers)
    assert [row.label for row in rows] == [
        "Recently added",
        "Categories",
        "Popular",
        "dotoritv",
        "nuunuu",
    ]
    # The aggregate views carry no source; the provider rows do.
    assert rows[0].params == {"action": "series", "kind": "tvshow", "sort": "recent"}
    # A provider row opens that provider's own views for the same kind, not a jump into one view.
    assert rows[3].params == {
        "action": "type_menu",
        "source": "dotoritv",
        "kind": "tvshow",
    }


def test_a_row_that_other_sources_carry_asks_which_one_first():
    item = dict(ITEM)
    item["series_id"] = "s1"
    item["also_on"] = [{"source": "nunoo", "display_name": "nuunuu", "series_id": "s2"}]
    row = views.new_rows({"items": [item]})[0]
    assert row.params["action"] == "choose"
    assert row.params["id"] == item["source_id"]
    assert views.decode_carriers(row.params["also"]) == [
        {"source": "nunoo", "display_name": "nuunuu", "series_id": "s2"}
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
                "also_on": [{"source": "nunoo", "display_name": "nuunuu", "series_id": "x"}],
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
                    also_on=[{"source": "nunoo", "display_name": "nuunuu", "series_id": "s2"}],
                )
            ]
        }
    )[0]
    rows = views.chooser_rows(row.params, names={"dotoritv": "dotoritv", "nunoo": "nuunuu"})
    assert [r.label for r in rows] == ["dotoritv", "nuunuu"]
    assert [r.params["action"] for r in rows] == ["from", "from"]
    assert rows[0].params["id"] == ITEM["source_id"]
    assert rows[1].params["id"] == ""


def test_a_broken_carrier_parameter_is_an_empty_list_not_a_crash():
    assert views.decode_carriers("not json") == []
    assert views.decode_carriers("") == []


def test_channels_lists_one_aggregate_entry_then_the_sources():
    rows = views.channel_rows(
        {
            "sources": [
                {"name": "dotoritv", "display_name": "dotoritv", "enabled": True},
                {"name": "kiwidisk", "display_name": "kiwidisk", "enabled": False},
            ]
        },
        labels={30079: "All sources"},
    )
    assert [row.label for row in rows] == ["All sources", "dotoritv"]
    assert rows[0].params == {"action": "types"}


def test_the_aggregate_types_are_the_kinds_of_the_enabled_sources():
    rows = views.type_rows(
        CATEGORIES,
        source="",
        labels={30057: "All", 30058: "Movies", 30059: "TV Shows", 30062: "More"},
        allowed={"dotoritv"},
    )
    assert [row.params["kind"] for row in rows] == ["", "movie", "tvshow", "other"]
    assert all(row.params["source"] == "" for row in rows)


def test_categories_inside_a_provider_do_not_repeat_the_provider_name():
    payload = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
                "categories": [{"key": "movie", "title": "영화", "kind": "movie"}],
            }
        ]
    }
    rows = views.category_rows(payload, kind="movie", show_source=False)
    assert rows[0].label == "영화"
    assert rows[0].params == {"action": "series", "category": "movie", "source": "dotoritv"}


def test_a_row_that_opens_the_source_chooser_is_a_menu_not_a_stream():
    item = dict(
        ITEM,
        series_id="s1",
        also_on=[{"source": "nunoo", "display_name": "nuunuu", "series_id": "s2"}],
    )
    row = views.new_rows({"items": [item]})[0]
    assert row.params["action"] == "choose"
    assert row.playable is False


def test_an_episode_label_that_is_not_in_the_title_is_shown():
    item = {
        "source": "dotoritv",
        "source_id": "a493600",
        "title": "파이널 테이블",
        "series_title": "파이널 테이블",
        "episode_no": 2,
        "episode_label": "2",
    }
    row = views.new_rows({"items": [item]})[0]
    assert row.label == "파이널 테이블 2"
    # The series title is not repeated on the second line either, and never becomes a plot.
    assert "파이널 테이블" not in row.label2
    assert row.info["plot"] == ""


def test_a_film_episode_is_not_named_twice():
    payload = {
        "episodes": [
            {"source": "dotoritv", "source_id": "25067", "title": "한낮의 피크닉 2018"},
        ]
    }
    rows = views.episode_rows(
        payload, source="dotoritv", series_title="한낮의 피크닉 2018", kind="movie"
    )
    assert rows[0].label == "한낮의 피크닉 2018"
    assert rows[0].info["mediatype"] == "movie"


def test_a_movie_series_is_a_movie_not_a_tv_show():
    payload = {
        "series": [
            {"source": "dotoritv", "source_id": "abc", "title": "반도", "kind": "movie"},
        ]
    }
    rows = views.series_rows(payload, chooser=False, kind="movie")
    assert rows[0].info["mediatype"] == "movie"
    assert rows[0].params["kind"] == "movie"


def test_a_scoped_series_row_keeps_the_slug_out_of_its_context_line():
    payload = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "abc",
                "title": "반도",
                "kind": "movie",
                "episodes": 1,
            },
        ]
    }
    row = views.series_rows(payload, chooser=False, kind="movie")[0]
    # Scoped to a provider there is no provider note, and a single film is not "1 episode".
    assert row.info["plot"] == ""
    assert "dotoritv" not in row.label2
    assert "1 episode" not in row.label2
    assert row.info["mediatype"] == "movie"


def test_a_news_row_says_which_source_it_came_from():
    row = views.new_rows({"items": [ITEM]}, names={"dotoritv": "dotoritv"})[0]
    # The title stays clean and the source sits on the second line, the way a skin draws it.
    assert row.label == "테이블 17-1화"
    assert row.label2 == "dotoritv · 1 시간 전"
    assert row.params["title"] == "테이블 17-1화"


def test_the_chooser_carries_the_series_title_not_the_clicked_episode_title():
    item = dict(
        ITEM,
        series_id="s1",
        also_on=[{"source": "nunoo", "display_name": "nuunuu", "series_id": "s2"}],
    )
    row = views.new_rows({"items": [item]})[0]
    assert row.params["series"] == "테이블"


def test_another_sources_episode_is_not_renamed_with_our_row_title():
    payload = {
        "episodes": [
            {"source": "nunoo", "source_id": "e1", "title": "슈퍼맨이 돌아왔다 (2013)"},
            {"source": "nunoo", "source_id": "e2", "title": "슈퍼맨이 돌아왔다 2026-12-02"},
        ]
    }
    rows = views.episode_rows(payload, source="nunoo", series_title="슈퍼맨이 돌아왔다")
    assert rows[0].label == "슈퍼맨이 돌아왔다 (2013)"
    assert rows[1].label == "슈퍼맨이 돌아왔다 2026-12-02"


def test_the_chooser_row_passes_the_series_title_on_to_the_episode_menu():
    also = views.encode_carriers([{"source": "nunoo", "display_name": "nuunuu", "series_id": "s2"}])
    rows = views.chooser_rows(
        {
            "source": "dotoritv",
            "series_id": "s1",
            "id": "a1",
            "title": "테이블 17-1화",
            "series": "테이블",
            "also": also,
        },
        names={"dotoritv": "dotoritv"},
    )
    assert rows[0].params["series"] == "테이블"
    assert rows[1].params["series"] == "테이블"


def test_an_aggregate_list_shows_one_row_for_a_title_two_sources_carry():
    payload = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "a",
                "title": "테이블",
                "episodes": 12,
                "also_on": [{"source": "nunoo", "display_name": "nuunuu", "series_id": "b"}],
            },
            {
                "source": "nunoo",
                "source_id": "b",
                "title": "테이블",
                "episodes": 12,
                "also_on": [{"source": "dotoritv", "display_name": "dotoritv", "series_id": "a"}],
            },
        ]
    }
    rows = views.series_rows(
        payload, chooser=True, names={"dotoritv": "dotoritv", "nunoo": "nuunuu"}
    )
    assert [row.label for row in rows] == ["테이블"]
    assert rows[0].params["action"] == "choose"
    assert [entry["source"] for entry in views.decode_carriers(rows[0].params["also"])] == ["nunoo"]


def test_two_titles_only_one_source_carries_are_both_listed():
    payload = {
        "series": [
            {"source": "dotoritv", "source_id": "a", "title": "테이블"},
            {"source": "dotoritv", "source_id": "b", "title": "테이블"},
        ]
    }
    # Same spelling, no carrier: the source itself lists two series, and both stay reachable.
    assert len(views.series_rows(payload, chooser=True)) == 2


def test_a_search_hit_found_in_two_sources_is_one_row():
    stored = dict(
        ITEM,
        also_on=[{"source": "nunoo", "display_name": "nuunuu", "series_id": "x"}],
    )
    twin = dict(
        ITEM,
        source="nunoo",
        source_id="b2",
        also_on=[{"source": "dotoritv", "display_name": "dotoritv", "series_id": "x"}],
    )
    rows = views.search_rows({"items": [stored, twin]})
    assert [row.label for row in rows] == [ITEM["title"]]
    assert rows[0].params["action"] == "choose"


def test_a_row_shows_the_source_description_whole_and_its_poster():
    """§9.2a/§11: the plot is the source's text, the art is the source's own URL."""
    item = {
        **ITEM,
        "description": "한 남자가 테이블 하나로 세상을 바꾼다.\n두 번째 줄도 그대로 남는다.",
        "poster": "https://images.invalid/poster-1.jpg",
    }
    row = views.new_rows({"items": [item]})[0]
    assert row.info["plot"] == item["description"]
    assert row.art == {
        "thumb": "https://images.invalid/poster-1.jpg",
        "poster": "https://images.invalid/poster-1.jpg",
        "icon": "https://images.invalid/poster-1.jpg",
    }


def test_a_source_that_publishes_no_image_leaves_kodi_s_default_icon():
    item = {**ITEM, "poster": None, "thumb_url": None, "description": "줄거리만 있다."}
    row = views.new_rows({"items": [item]})[0]
    assert row.art == {}
    assert row.info["plot"] == "줄거리만 있다."


def test_when_the_source_publishes_no_description_there_is_no_plot():
    """§9.2a: an empty description stays empty; the menu context is a second line, not a plot."""
    item = {k: v for k, v in ITEM.items() if k != "thumb_url"}
    row = views.episode_rows(
        {"episodes": [{**item, "description": ""}]}, source="dotoritv", series_title="테이블"
    )[0]
    assert row.info["plot"] == ""
    assert "1 시간 전" in row.label2


def test_a_series_row_carries_the_description_and_the_poster_of_the_source():
    payload = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "abc",
                "title": "테이블",
                "description": "줄거리",
                "poster": "https://images.invalid/s.jpg",
                "episodes": 2,
            }
        ]
    }
    row = views.series_rows(payload, chooser=False)[0]
    assert row.info["plot"] == "줄거리"
    assert row.art["poster"] == "https://images.invalid/s.jpg"


def test_every_navigation_row_carries_a_bundled_icon():
    """The menus are drawn with the add-on's own icons; the names point at files we ship."""
    channels = views.channel_rows(
        {
            "sources": [
                {"name": "dotoritv", "display_name": "dotoritv", "enabled": True},
            ]
        }
    )
    assert [row.icon for row in channels] == ["all", "source"]
    assert [row.icon for row in views.type_rows(CATEGORIES, source="dotoritv")] == [
        "all",
        "movie",
        "tvshow",
        "sections",
    ]
    assert [row.icon for row in views.menu_rows("dotoritv", "tvshow", {})] == [
        "recent",
        "categories",
        "popular",
    ]
    categories = views.category_rows(
        {
            "sources": [
                {
                    "source": "dotoritv",
                    "display_name": "dotoritv",
                    "categories": [{"key": "drama", "title": "드라마"}],
                }
            ]
        }
    )
    assert categories[0].icon == "categories"
    health = views.source_status_rows({"adapters": [{"name": "dotoritv"}]})
    assert health[0].icon == "status"


def test_a_catalogue_row_never_borrows_a_menu_icon():
    """§9.2a: an element with no poster keeps Kodi's default, not one of our pictures."""
    item = {**ITEM, "poster": None, "thumb_url": None, "poster_url": None}
    row = views.new_rows({"items": [item]})[0]
    assert row.icon == ""
    assert row.art == {}


def test_categories_across_sources_are_grouped_one_row_per_source():
    rows = views.category_rows(
        CATEGORIES,
        group_by_source=True,
        labels={30112: "%d categories", 30113: "Open this source's categories."},
    )
    assert [row.label for row in rows] == ["dotoritv", "nuunuu"]
    assert rows[0].label2 == "3 categories"
    assert rows[0].params == {"action": "categories", "source": "dotoritv"}
    assert rows[0].info["plot"] == "Open this source's categories."


def test_a_grouped_category_row_keeps_the_kind_it_was_opened_under():
    rows = views.category_rows(CATEGORIES, kind="tvshow", group_by_source=True)
    assert [row.label for row in rows] == ["dotoritv", "nuunuu"]
    assert all(row.params["kind"] == "tvshow" for row in rows)


def test_series_rows_put_the_source_and_the_count_on_the_second_line():
    payload = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "a",
                "title": "테이블",
                "episodes": 12,
                "description": "줄거리",
            }
        ]
    }
    row = views.series_rows(payload, chooser=True, names={"dotoritv": "dotoritv"})[0]
    assert row.label == "테이블"
    assert row.label2 == "dotoritv · 12 episode(s)"
    assert row.info["plot"] == "줄거리"


def test_a_series_year_is_handed_to_kodi_and_left_in_the_title():
    payload = {"series": [{"source": "nunoo", "source_id": "a", "title": "명탐정 코난 8기 (2004)"}]}
    row = views.series_rows(payload, chooser=False)[0]
    assert row.info["year"] == 2004
    assert row.label.endswith("(2004)")


def test_the_chooser_says_what_each_row_will_do():
    rows = views.chooser_rows(
        {
            "source": "dotoritv",
            "id": "a1",
            "series_id": "s1",
            "title": "테이블",
            "also": '[["nunoo","nuunuu","s2"]]',
        },
        names={"dotoritv": "dotoritv", "nunoo": "nuunuu"},
    )
    assert rows[0].info["plot"] == "Play this title from dotoritv."
    assert rows[1].info["plot"] == "Open nuunuu's episode list for this title."
