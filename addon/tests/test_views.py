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
    assert views.series_rows(payload)[0].params["series_title"] == "테이블"


def test_category_rows_keep_source_and_key():
    payload = {
        "sources": [
            {"source": "dotoritv", "categories": [{"key": "drama", "title": "드라마"}]},
        ]
    }
    rows = views.category_rows(payload)
    assert rows[0].label == "드라마"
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
    rows = views.series_rows(payload)
    assert rows[0].params == {
        "action": "episodes",
        "series_id": "abc",
        "source": "dotoritv",
        "series_title": "테이블",
    }
    assert "12 episode" in rows[0].info["plot"]
    assert rows[0].art["thumb"].endswith("p.jpg")


def test_search_rows_merge_stored_and_live_without_duplicates():
    stored = dict(ITEM)
    live = dict(ITEM, title="테이블 라이브")
    rows = views.search_rows({"items": [stored], "live": [live, {"source": "dotoritv"}]})
    assert len(rows) == 1
    assert rows[0].label == "테이블 17-1화"


def test_source_rows_show_health_details():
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
    rows = views.source_rows(payload)
    assert rows[0].label == "dotoritv"
    assert "last poll" in rows[0].info["plot"]
    assert "circuit: closed" in rows[0].info["plot"]
