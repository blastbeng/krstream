from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.plugin import Plugin  # noqa: E402
from krstream.state import Cursor  # noqa: E402

from krstream.api import ApiError  # noqa: E402

PROFILE = "special://profile/addon_data/plugin.video.krstream/"


@pytest.fixture(autouse=True)
def answering_routes(monkeypatch):
    """Every route answers unless a test says otherwise: the probe has its own tests."""
    monkeypatch.setattr(Plugin, "_route_answers", staticmethod(lambda method: True))


class FakeClient:
    def __init__(self):
        self.calls = []
        self.payloads = {}
        self.errors = {}

    def _answer(self, name, **kwargs):
        self.calls.append((name, kwargs))
        error = self.errors.get(name)
        if error is not None:
            raise error
        return self.payloads.get(name, {})

    def health(self, **kwargs):
        return self._answer("health", **kwargs)

    def sources(self, **kwargs):
        return self._answer("sources", **kwargs)

    def categories(self, **kwargs):
        return self._answer("categories", **kwargs)

    def series(self, **kwargs):
        return self._answer("series", **kwargs)

    def episodes(self, series_id, **kwargs):
        return self._answer("episodes", series_id=series_id, **kwargs)

    def news(self, **kwargs):
        return self._answer("news", **kwargs)

    def new(self, **kwargs):
        return self._answer("new", **kwargs)

    def search(self, query, **kwargs):
        return self._answer("search", query=query, **kwargs)

    def resolve(self, source, item_id):
        return self._answer("resolve", source=source, item_id=item_id)

    def playback_failed(self, source, item_id, **kwargs):
        return self._answer("playback_failed", source=source, item_id=item_id, **kwargs)

    def proxy_outcome(self, host, proxy, **kwargs):
        return self._answer("proxy_outcome", host=host, proxy=proxy, **kwargs)


def make_plugin(action="", *, client, addon, cursor=None, **params):
    merged = {"action": action}
    merged.update(params)
    return Plugin(
        7,
        "plugin://plugin.video.krstream/",
        merged,
        addon=addon,
        client=client,
        cursor=cursor or Cursor(PROFILE),
    )


def test_root_lists_the_menus_and_settings(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    make_plugin("", client=client, addon=addon).run()
    handle, items, total = xbmcplugin.DIRECTORIES[-1]
    assert handle == 7 and total == 4
    labels = [item[1].label for item in items]
    assert labels == ["News", "Channels", "Search", "Settings"]
    urls = [url for url, _, _ in items]
    assert any("action=new" in url for url in urls)
    assert any("action=channels" in url for url in urls)
    assert any("action=search" in url for url in urls)
    assert any("action=settings" in url for url in urls)
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, True)


def test_news_lists_the_latest_and_moves_the_cursor(kodi, addon):
    xbmcplugin = kodi[2]
    xbmcvfs = sys.modules["xbmcvfs"]
    cursor = Cursor(PROFILE)
    cursor.set(new_since="2026-11-20T00:00:00+00:00")
    client = FakeClient()
    client.payloads["news"] = {
        "items": [
            {
                "source": "dotoritv",
                "source_id": "a1",
                "title": "테이블 17-1화",
                "series_title": "테이블",
            }
        ],
        "total": 1,
    }
    make_plugin("new", client=client, addon=addon, cursor=cursor).run()
    assert client.calls[0] == ("news", {"since": None, "limit": 50, "offset": 0})
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    # The first row is the "new since last visit" filter, then the feed itself.
    assert items[0][1].label == "New since last visit"
    assert "since=2026-11-20" in items[0][0]
    assert items[1][1].label == "테이블 17-1화"
    assert items[1][2] is False  # playable
    stored = Cursor(PROFILE).read()
    assert stored["new_since"] > "2026-11-20"
    assert "last_visit" in stored
    assert Cursor(PROFILE).path in xbmcvfs.FILES


def test_the_new_since_filter_asks_since_the_cursor(kodi, addon):
    cursor = Cursor(PROFILE)
    cursor.set(new_since="2026-11-20T00:00:00+00:00")
    client = FakeClient()
    client.payloads["news"] = {"items": [], "total": 0}
    make_plugin(
        "new", client=client, addon=addon, cursor=cursor, since="2026-11-20T00:00:00+00:00"
    ).run()
    assert client.calls[0] == (
        "news",
        {"since": "2026-11-20T00:00:00+00:00", "limit": 50, "offset": 0},
    )


def test_news_offers_the_next_page_when_there_is_more(kodi, addon):
    xbmcplugin = kodi[2]
    client = FakeClient()
    client.payloads["news"] = {
        "items": [
            {"source": "dotoritv", "source_id": f"a{i}", "title": f"t{i}"} for i in range(50)
        ],
        "total": 120,
    }
    make_plugin("new", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    # 50 rows, the filter row in front, the next-page row last.
    assert len(items) == 52
    assert "offset=50" in items[-1][0]


def test_play_hands_a_direct_url_with_headers_to_the_player(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "http://media.invalid/a.m3u8",
        "headers": {"Referer": "http://source.invalid/"},
        "is_direct": True,
        "drm": None,
    }
    make_plugin(
        "play", client=client, addon=addon, source="dotoritv", id="a1", title="테이블"
    ).run()
    handle, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert handle == 7 and succeeded is True
    assert item.path == "http://media.invalid/a.m3u8|Referer=http://source.invalid/"
    assert client.calls[0] == ("resolve", {"source": "dotoritv", "item_id": "a1"})


def test_a_direct_way_to_play_is_the_sources_own_address_and_borrows_nothing(kodi, addon):
    """The first way to play is the source itself: no route to borrow, no outcome to report."""
    xbmc, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://e8.source.invalid/A/20261129/x.mp4/playlist.m3u8",
        "headers": {
            "Referer": "http://source.invalid/view/PLAY.php",
            "User-Agent": "krstream/test",
        },
        "is_direct": True,
        "drm": None,
        "proxy": None,
        "via": "direct",
    }
    make_plugin(
        "play", client=client, addon=addon, source="dotoritv", id="a1", title="테이블"
    ).run()
    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert item.path == (
        "https://e8.source.invalid/A/20261129/x.mp4/playlist.m3u8"
        "|Referer=http://source.invalid/view/PLAY.php&User-Agent=krstream/test"
    )
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    assert all(call[0] != "proxy_outcome" for call in client.calls)


def test_drm_answer_without_a_license_is_refused_with_an_explanation(kodi, addon):
    _, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://manifest.invalid/x.m3u8",
        "drm": {"keysystem": "com.widevine.alpha"},
    }
    make_plugin("play", client=client, addon=addon, source="viki", id="9").run()
    assert xbmcplugin.RESOLVED[-1][1] is False
    assert xbmcgui.NOTIFICATIONS[-1][1] == "The DRM answer has no license address"


def test_drm_is_handed_to_inputstream_with_manifest_and_license(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://manifest.invalid/x.m3u8",
        "headers": {"Referer": "http://source.invalid/"},
        "drm": {
            "keysystem": "com.widevine.alpha",
            "license_url": "https://license.invalid/collect",
            "manifest_type": "hls",
        },
    }
    make_plugin("play", client=client, addon=addon, source="viki", id="9", title="테이블").run()
    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert item.path == "https://manifest.invalid/x.m3u8"
    assert item.content_lookup is False
    assert item.properties["inputstream"] == "inputstream.adaptive"
    assert item.properties["inputstream.adaptive.manifest_type"] == "hls"
    assert item.properties["inputstream.adaptive.license_type"] == "com.widevine.alpha"
    assert item.properties["inputstream.adaptive.license_key"] == (
        "https://license.invalid/collect||R{SSM}|"
    )
    assert item.properties["inputstream.adaptive.stream_headers"] == (
        "Referer=http%3A%2F%2Fsource.invalid%2F"
    )


def test_drm_without_a_manifest_type_and_without_a_hint_is_refused(kodi, addon):
    _, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://manifest.invalid/stream",
        "drm": {"license_url": "https://license.invalid/collect"},
    }
    make_plugin("play", client=client, addon=addon, source="viki", id="9").run()
    assert xbmcplugin.RESOLVED[-1][1] is False
    assert xbmcgui.NOTIFICATIONS[-1][1] == "Unexpected answer from the backend"


def test_drm_manifest_type_is_inferred_from_the_extension(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://manifest.invalid/stream.mpd",
        "drm": {"license_url": "https://license.invalid/collect"},
    }
    make_plugin("play", client=client, addon=addon, source="viki", id="9").run()
    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert item.properties["inputstream.adaptive.manifest_type"] == "mpd"


def test_subtitles_the_backend_offered_are_attached(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "http://media.invalid/a.m3u8",
        "headers": {},
        "drm": None,
        "subtitles": [{"lang": "it", "url": "https://subs.invalid/it.srt"}],
    }
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert item.subtitles == ["https://subs.invalid/it.srt"]


def test_unauthorized_play_reports_the_credentials(kodi, addon):
    _, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.errors["resolve"] = ApiError("unauthorized", status=403)
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    assert xbmcplugin.RESOLVED[-1][1] is False
    assert (
        xbmcgui.NOTIFICATIONS[-1][1]
        == "The backend rejected your credentials. Sign in at /web on the backend and check "
        "the API key, or the username and password."
    )


def test_unreachable_backend_is_reported_on_a_menu(kodi, addon):
    _, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.errors["categories"] = ApiError("unreachable")
    make_plugin("categories", client=client, addon=addon).run()
    assert xbmcgui.NOTIFICATIONS[-1][1] == (
        "The backend cannot be reached. Check the backend base URL and that the service is running."
    )
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, False)


def test_categories_series_episodes_keep_source_and_ids(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {
        "sources": [
            {"source": "dotoritv", "categories": [{"key": "drama", "title": "드라마"}]},
        ]
    }
    client.payloads["series"] = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "abc",
                "title": "테이블",
                "category": "drama",
                "episodes": 2,
            }
        ]
    }
    client.payloads["episodes"] = {
        "episodes": [
            {"source": "dotoritv", "source_id": "e1", "title": "테이블 1화", "episode_no": 1},
        ]
    }
    make_plugin("categories", client=client, addon=addon).run()
    assert "category=drama" in xbmcplugin.DIRECTORIES[-1][1][0][0]
    make_plugin("series", client=client, addon=addon, category="drama", source="dotoritv").run()
    assert client.calls[-1] == (
        "series",
        {"category": "drama", "source": "dotoritv", "kind": None, "sort": "recent"},
    )
    assert "series_id=abc" in xbmcplugin.DIRECTORIES[-1][1][0][0]
    make_plugin("episodes", client=client, addon=addon, series_id="abc", source="dotoritv").run()
    assert client.calls[-1] == ("episodes", {"series_id": "abc", "source": "dotoritv"})
    assert xbmcplugin.CONTENTS[-1] == "episodes"
    url, item, folder = xbmcplugin.DIRECTORIES[-1][1][0]
    assert folder is False and item.properties["IsPlayable"] == "true"


def test_search_uses_the_keyboard_text(kodi, addon):
    xbmc, _, xbmcplugin = kodi
    xbmc.KEYBOARD_TEXT.update({"value": "테이블", "confirmed": True})
    client = FakeClient()
    client.payloads["search"] = {
        "items": [{"source": "dotoritv", "source_id": "e1", "title": "테이블 1화"}],
        "live": [],
    }
    make_plugin("search", client=client, addon=addon).run()
    assert client.calls[-1] == ("search", {"query": "테이블", "limit": 50})
    assert xbmcplugin.DIRECTORIES[-1][1][0][1].label == "테이블 1화"


def test_search_with_a_q_parameter_skips_the_keyboard(kodi, addon):
    xbmc, _, _ = kodi
    xbmc.KEYBOARD_TEXT.update({"value": "", "confirmed": False})
    client = FakeClient()
    client.payloads["search"] = {"items": [], "live": []}
    make_plugin("search", client=client, addon=addon, q="테이블").run()
    assert client.calls[-1] == ("search", {"query": "테이블", "limit": 50})


def test_sources_lists_the_adapters_health(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["health"] = {
        "adapters": [{"name": "dotoritv", "enabled": True, "breaker_state": "closed"}],
    }
    make_plugin("sources", client=client, addon=addon).run()
    url, item, folder = xbmcplugin.DIRECTORIES[-1][1][0]
    assert item.label == "dotoritv"
    assert url == "" and folder is False


def test_settings_opens_the_dialog_and_redraws_the_root(kodi, addon):
    xbmc, _, xbmcplugin = kodi
    client = FakeClient()
    make_plugin("settings", client=client, addon=addon).run()
    assert xbmc.BUILTINS == ["Addon.OpenSettings(plugin.video.krstream)"]
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, True)


def test_unknown_action_fails_cleanly(kodi, addon):
    _, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    make_plugin("nonsense", client=client, addon=addon).run()
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, False)
    assert xbmcgui.NOTIFICATIONS[-1][1] == "Unexpected answer from the backend"


class _Playing:
    """Kodi's own player, as far as the add-on asks: did playback start?"""

    def __init__(self, playing=True):
        self.playing = playing

    def isPlaying(self):
        return self.playing


def test_a_handed_off_stream_borrows_kodis_proxy_and_reports_that_it_played(
    kodi, addon, monkeypatch
):
    xbmc, _, xbmcplugin = kodi
    monkeypatch.setattr(xbmc, "Player", lambda: _Playing(True), raising=False)
    xbmc.KODI_SETTINGS.update(
        {
            "network.usehttpproxy": False,
            "network.httpproxytype": 0,
            "network.httpproxyserver": "",
            "network.httpproxyport": 8080,
        }
    )
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://e8.source.invalid/A/20261130/x.m3u8",
        "headers": {"Referer": "https://source.invalid/view/PLAY.php"},
        "is_direct": True,
        "drm": None,
        "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http"},
        "via": "proxy:sticky",
    }
    make_plugin(
        "play", client=client, addon=addon, source="dotoritv", id="a1", title="테이블"
    ).run()

    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    # the address is the source's own: the route travels beside it, not inside it
    assert (
        item.path
        == "https://e8.source.invalid/A/20261130/x.m3u8|Referer=https://source.invalid/view/PLAY.php"
    )
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is True
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == "203.0.113.7"
    assert xbmc.KODI_SETTINGS["network.httpproxyport"] == 8080
    assert xbmc.KODI_SETTINGS["network.httpproxytype"] == 0

    reported = [call for call in client.calls if call[0] == "proxy_outcome"]
    assert reported == [
        (
            "proxy_outcome",
            {
                "host": "e8.source.invalid",
                "proxy": "203.0.113.7:8080",
                "ok": True,
                "source": "dotoritv",
                "reason": None,
            },
        )
    ]


def test_a_player_that_never_started_is_reported_as_a_failed_route(kodi, addon, monkeypatch):
    xbmc, _, _ = kodi
    monkeypatch.setattr(xbmc, "Player", lambda: _Playing(False), raising=False)
    monkeypatch.setattr(xbmc, "sleep", lambda ms: None, raising=False)
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://e8.source.invalid/A/20261130/x.m3u8",
        "headers": {},
        "is_direct": True,
        "drm": None,
        "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http"},
        "via": "proxy:pool",
    }
    monkeypatch.setattr(sys.modules["krstream.plugin"], "PLAYBACK_WATCH_SECONDS", 0.01)
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    reported = [call for call in client.calls if call[0] == "proxy_outcome"]
    assert reported[0][1]["ok"] is False
    assert reported[0][1]["reason"] == "player did not start"


def test_a_route_is_not_borrowed_when_the_household_turned_the_proxy_off(kodi, addon):
    xbmc, _, xbmcplugin = kodi
    xbmcaddon = sys.modules["xbmcaddon"]
    xbmcaddon.SETTINGS["use_proxy"] = "false"
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://e8.source.invalid/A/20261130/x.m3u8",
        "headers": {},
        "is_direct": True,
        "drm": None,
        "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http"},
        "via": "proxy:pool",
    }
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    assert xbmcplugin.RESOLVED[-1][1] is True
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    assert all(call[0] != "proxy_outcome" for call in client.calls)


def test_the_next_run_gives_the_box_back_its_own_proxy_settings(kodi, addon):
    xbmc, _, _ = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://e8.source.invalid/A/20261130/x.m3u8",
        "headers": {},
        "is_direct": True,
        "drm": None,
        "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http"},
        "via": "proxy:pool",
    }
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == "203.0.113.7"

    make_plugin("", client=FakeClient(), addon=addon).run()
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == ""
    assert Cursor(PROFILE).get("kodi_proxy") is None


class _Sequence:
    """Kodi's player, with the second route starting when the first one never does."""

    def __init__(self, playing: bool):
        self.playing = playing
        self.played = []

    def isPlaying(self):
        return self.playing

    def play(self, path, item):
        assert path == item.getPath(), "the address handed to the player is the item's own"
        self.played.append(item)
        # The first route does not come up; a later one does, which is what the fallback is for.
        self.playing = self.playing or len(self.played) > 1


def _method(*, proxy, label, via, url="https://e8.source.invalid/A/20261130/x.m3u8"):
    return {
        "kind": "proxy",
        "url": url,
        "headers": {},
        "is_direct": True,
        "drm": None,
        "proxy": {
            "name": f"{label} {proxy[0]}:{proxy[1]}",
            "host": proxy[0],
            "port": proxy[1],
            "type": "http",
        },
        "via": via,
        "subtitles": [],
    }


def _answer(*methods):
    """A resolve answer in the one shape the service uses: an ordered list, first one repeated."""
    first = methods[0]
    return {**first, "methods": list(methods)}


def test_a_dead_route_is_replaced_with_the_next_one_without_a_word(kodi, addon, monkeypatch):
    xbmc, xbmcgui, _ = kodi
    player = _Sequence(playing=False)
    monkeypatch.setattr(xbmc, "Player", lambda: player, raising=False)
    monkeypatch.setattr(xbmc, "sleep", lambda ms: None, raising=False)
    monkeypatch.setattr(sys.modules["krstream.plugin"], "PLAYBACK_WATCH_SECONDS", 0.01)
    client = FakeClient()
    client.payloads["resolve"] = _answer(
        _method(proxy=("203.0.113.7", 8080), label="sticky", via="proxy:sticky")
    )
    client.payloads["playback_failed"] = _answer(
        _method(proxy=("203.0.113.8", 3128), label="pool", via="proxy:pool")
    )
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()

    asked = [call for call in client.calls if call[0] == "playback_failed"]
    assert asked == [
        (
            "playback_failed",
            {
                "source": "dotoritv",
                "item_id": "a1",
                "method_tried": "proxy:sticky 203.0.113.7:8080",
                "tried": ["proxy:sticky 203.0.113.7:8080"],
                "error": "route did not play",
            },
        )
    ]
    # the next route was handed to the player, without a notification in between
    assert [item.path for item in player.played] == [
        "https://e8.source.invalid/A/20261130/x.m3u8",
        "https://e8.source.invalid/A/20261130/x.m3u8",
    ]
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == "203.0.113.8"
    assert xbmc.KODI_SETTINGS["network.httpproxyport"] == 3128
    assert xbmcgui.NOTIFICATIONS == []
    outcomes = [call[1] for call in client.calls if call[0] == "proxy_outcome"]
    assert outcomes[0]["ok"] is False and outcomes[0]["proxy"] == "203.0.113.7:8080"
    assert outcomes[-1]["ok"] is True and outcomes[-1]["proxy"] == "203.0.113.8:3128"


def test_a_direct_route_that_never_starts_falls_through_to_the_next_one(kodi, addon, monkeypatch):
    xbmc, xbmcgui, _ = kodi
    player = _Sequence(playing=False)
    monkeypatch.setattr(xbmc, "Player", lambda: player, raising=False)
    monkeypatch.setattr(xbmc, "sleep", lambda ms: None, raising=False)
    monkeypatch.setattr(sys.modules["krstream.plugin"], "PLAYBACK_WATCH_SECONDS", 0.01)
    xbmc.KODI_SETTINGS.update(
        {
            "network.usehttpproxy": False,
            "network.httpproxytype": 0,
            "network.httpproxyserver": "",
            "network.httpproxyport": 8080,
        }
    )
    direct = {
        "kind": "direct",
        "url": "https://e8.source.invalid/A/20261130/direct.m3u8",
        "headers": {},
        "is_direct": True,
        "drm": None,
        "proxy": None,
        "via": "direct",
        "subtitles": [],
        "tls": None,
    }
    client = FakeClient()
    client.payloads["resolve"] = _answer(
        direct,
        _method(proxy=("203.0.113.8", 3128), label="pool", via="proxy:pool"),
    )
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()

    # The source's own address was tried first and did not play; the next way needed no question
    # to the service, because the answer had already carried it.
    assert [item.path for item in player.played] == [
        "https://e8.source.invalid/A/20261130/direct.m3u8",
        "https://e8.source.invalid/A/20261130/x.m3u8",
    ]
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == "203.0.113.8"
    assert xbmcgui.NOTIFICATIONS == []
    assert not [call for call in client.calls if call[0] == "playback_failed"]


def test_a_certificate_the_service_could_not_verify_is_skipped_for_that_address(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "methods": [
            {
                "kind": "direct",
                "url": "https://e8.source.invalid/A/20261130/x.m3u8",
                "headers": {"Referer": "https://source.invalid/view/PLAY.php"},
                "is_direct": True,
                "drm": None,
                "proxy": None,
                "via": "direct",
                "subtitles": [],
                "tls": {"verify": False},
            }
        ]
    }
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert item.path.endswith("verifypeer=false")
    assert "Referer=https://source.invalid/view/PLAY.php" in item.path


def test_when_every_route_is_dead_the_message_names_them(kodi, addon, monkeypatch):
    xbmc, xbmcgui, _ = kodi
    player = _Sequence(playing=False)
    monkeypatch.setattr(xbmc, "Player", lambda: player, raising=False)
    monkeypatch.setattr(xbmc, "sleep", lambda ms: None, raising=False)
    monkeypatch.setattr(sys.modules["krstream.plugin"], "PLAYBACK_WATCH_SECONDS", 0.01)
    client = FakeClient()
    client.payloads["resolve"] = _answer(
        _method(proxy=("203.0.113.7", 8080), label="sticky", via="proxy:sticky")
    )
    client.payloads["playback_failed"] = {
        "exhausted": True,
        "tried": ["proxy:sticky 203.0.113.7:8080"],
        "methods": [],
        "reason": "no route left",
    }
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()

    assert [call[0] for call in client.calls].count("playback_failed") == 1
    assert len(player.played) == 1  # the one route was tried, and never came up
    assert xbmcgui.NOTIFICATIONS[-1][1] == (
        "Playback stopped: every route failed (proxy:sticky 203.0.113.7:8080)"
    )


def test_the_next_way_to_play_comes_from_the_answer_without_asking(kodi, addon, monkeypatch):
    """The answer lists every route: a dead one is replaced from the list, no request needed."""
    xbmc, xbmcgui, _ = kodi
    player = _Sequence(playing=False)
    monkeypatch.setattr(xbmc, "Player", lambda: player, raising=False)
    monkeypatch.setattr(xbmc, "sleep", lambda ms: None, raising=False)
    monkeypatch.setattr(sys.modules["krstream.plugin"], "PLAYBACK_WATCH_SECONDS", 0.01)
    client = FakeClient()
    client.payloads["resolve"] = _answer(
        _method(proxy=("203.0.113.7", 8080), label="sticky", via="proxy:sticky"),
        _method(proxy=("203.0.113.8", 3128), label="pool", via="proxy:pool"),
    )
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()

    assert [call[0] for call in client.calls].count("playback_failed") == 0
    assert [item.path for item in player.played] == [
        "https://e8.source.invalid/A/20261130/x.m3u8",
        "https://e8.source.invalid/A/20261130/x.m3u8",
    ]
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == "203.0.113.8"
    outcomes = [call[1] for call in client.calls if call[0] == "proxy_outcome"]
    assert [outcome["proxy"] for outcome in outcomes] == ["203.0.113.7:8080", "203.0.113.8:3128"]
    assert [outcome["ok"] for outcome in outcomes] == [False, True]
    assert xbmcgui.NOTIFICATIONS == []


def test_an_answer_without_a_list_is_still_played_once(kodi, addon):
    """A service that answers in the older flat shape is played, and not asked for more."""
    _xbmc, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "https://e8.source.invalid/A/20261130/y.mp4",
        "headers": {"Referer": "https://source.invalid/"},
        "drm": None,
        "proxy": None,
        "via": "direct",
    }
    make_plugin("play", client=client, addon=addon, source="nunoo", id="b2").run()

    assert client.calls[0][0] == "resolve"
    assert [call[0] for call in client.calls] == ["resolve"]
    assert xbmcplugin.RESOLVED[-1][1] is True
    assert xbmcgui.NOTIFICATIONS == []


def test_a_route_the_source_refuses_never_reaches_the_player(kodi, addon, monkeypatch):
    """The refusal is learned before playback, so no dialog is shown for it."""
    xbmc, xbmcgui, _ = kodi
    player = _Sequence(playing=True)
    monkeypatch.setattr(xbmc, "Player", lambda: player, raising=False)
    monkeypatch.setattr(
        Plugin,
        "_route_answers",
        staticmethod(lambda method: "refused" not in method["url"]),
    )
    direct = {
        "kind": "direct",
        "url": "https://e8.source.invalid/A/20261130/refused.m3u8",
        "headers": {},
        "is_direct": True,
        "drm": None,
        "proxy": None,
        "via": "direct",
        "subtitles": [],
        "tls": None,
    }
    client = FakeClient()
    client.payloads["resolve"] = _answer(
        direct, _method(proxy=("203.0.113.8", 3128), label="pool", via="proxy:pool")
    )
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()

    assert [item.path for item in player.played] == ["https://e8.source.invalid/A/20261130/x.m3u8"]
    assert [call[0] for call in client.calls].count("playback_failed") == 0
    assert xbmcgui.NOTIFICATIONS == []


def test_the_watch_window_outlasts_a_proxied_stream_start():
    """Measured on the box: a route through a proxy opens in ten to twenty seconds."""
    assert sys.modules["krstream.plugin"].PLAYBACK_WATCH_SECONDS >= 15


def test_channels_lists_the_live_sources_by_their_real_names(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [
            {
                "name": "dotoritv",
                "display_name": "dotoritv.com",
                "address": "https://dotoritv.invalid",
                "origin": "primary",
                "enabled": True,
            },
            {"name": "kiwidisk", "display_name": "kiwidisk", "enabled": False},
        ]
    }
    make_plugin("channels", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == ["dotoritv.com"]
    assert "action=types" in items[0][0] and "source=dotoritv" in items[0][0]


def test_the_types_menu_offers_what_the_source_lists_today(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv.com",
                "categories": [
                    {"key": "drama", "title": "드라마", "kind": "tvshow"},
                    {"key": "movie", "title": "영화", "kind": "movie"},
                ],
            }
        ]
    }
    make_plugin("types", client=client, addon=addon, source="dotoritv").run()
    assert client.calls[-1] == ("categories", {"source": "dotoritv"})
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == ["All", "Movies", "TV Shows"]


def test_a_type_menu_offers_the_aggregated_views_and_every_provider(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv.com",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
            {
                "source": "nunoo",
                "display_name": "nooo42.tv",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
        ]
    }
    make_plugin("type_menu", client=client, addon=addon, source="dotoritv", kind="tvshow").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == [
        "Recently added",
        "Categories",
        "Popular",
        "dotoritv.com",
        "nooo42.tv",
    ]
    urls = [item[0] for item in items]
    assert "kind=tvshow" in urls[0] and "source=" not in urls[0].split("?")[1]
    assert "source=nunoo" in urls[-1]


def test_a_global_row_asks_where_to_play_before_touching_the_player(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    item = {
        "source": "dotoritv",
        "source_id": "a1",
        "title": "테이블 17-1화",
        "series_title": "테이블",
        "series_id": "s1",
        "also_on": [{"source": "nunoo", "display_name": "nooo42.tv", "series_id": "s2"}],
    }
    client.payloads["news"] = {"items": [item], "total": 1}
    make_plugin("new", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    row_url = items[1][0]
    assert "action=choose" in row_url and "id=a1" in row_url


def test_the_chooser_names_each_source_and_plays_the_own_one_directly(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [
            {"name": "dotoritv", "display_name": "dotoritv.com", "enabled": True},
            {"name": "nunoo", "display_name": "nooo42.tv", "enabled": True},
        ]
    }
    also = '[["nunoo","nooo42.tv","s2"]]'
    make_plugin(
        "choose",
        client=client,
        addon=addon,
        source="dotoritv",
        id="a1",
        series_id="s1",
        title="테이블",
        also=also,
    ).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == ["dotoritv.com", "nooo42.tv"]
    assert "id=a1" in items[0][0] and "&id=" not in items[1][0]


def test_choosing_a_source_without_the_item_opens_its_episode_list(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["episodes"] = {
        "episodes": [{"source": "nunoo", "source_id": "e1", "title": "테이블 1화"}]
    }
    make_plugin(
        "from", client=client, addon=addon, source="nunoo", series_id="s2", title="테이블"
    ).run()
    assert client.calls[-1] == ("episodes", {"series_id": "s2", "source": "nunoo"})
    assert xbmcplugin.CONTENTS[-1] == "episodes"


def test_choosing_the_source_that_has_the_item_plays_it(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "http://media.invalid/a.m3u8",
        "headers": {},
        "is_direct": True,
        "drm": None,
    }
    make_plugin(
        "from", client=client, addon=addon, source="dotoritv", id="a1", title="테이블 17-1화"
    ).run()
    assert any(call[0] == "resolve" for call in client.calls)
