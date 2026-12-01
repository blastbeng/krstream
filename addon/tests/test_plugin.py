from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.plugin import Plugin  # noqa: E402
from krstream.state import Cursor  # noqa: E402

from krstream.api import ApiError  # noqa: E402

PROFILE = "special://profile/addon_data/plugin.video.krstream/"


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

    def categories(self, **kwargs):
        return self._answer("categories", **kwargs)

    def series(self, **kwargs):
        return self._answer("series", **kwargs)

    def episodes(self, series_id, **kwargs):
        return self._answer("episodes", series_id=series_id, **kwargs)

    def new(self, **kwargs):
        return self._answer("new", **kwargs)

    def search(self, query, **kwargs):
        return self._answer("search", query=query, **kwargs)

    def resolve(self, source, item_id):
        return self._answer("resolve", source=source, item_id=item_id)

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


def test_root_lists_the_four_menus_and_settings(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    make_plugin("", client=client, addon=addon).run()
    handle, items, total = xbmcplugin.DIRECTORIES[-1]
    assert handle == 7 and total == 5
    urls = [url for url, _, _ in items]
    assert any("action=new" in url for url in urls)
    assert any("action=categories" in url for url in urls)
    assert any("action=search" in url for url in urls)
    assert any("action=sources" in url for url in urls)
    assert any("action=settings" in url for url in urls)
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, True)


def test_new_feed_asks_since_the_cursor_and_moves_it(kodi, addon):
    xbmcplugin = kodi[2]
    xbmcvfs = sys.modules["xbmcvfs"]
    cursor = Cursor(PROFILE)
    cursor.set(new_since="2026-11-20T00:00:00+00:00")
    client = FakeClient()
    client.payloads["new"] = {
        "items": [
            {
                "source": "dotoritv",
                "source_id": "a1",
                "title": "테이블 17-1화",
                "series_title": "테이블",
            }
        ]
    }
    make_plugin("new", client=client, addon=addon, cursor=cursor).run()
    assert client.calls[0] == ("new", {"since": "2026-11-20T00:00:00+00:00", "limit": 50})
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert items[0][1].label == "테이블 17-1화"
    assert items[0][2] is False  # playable
    stored = Cursor(PROFILE).read()
    assert stored["new_since"] > "2026-11-20"
    assert "last_visit" in stored
    assert Cursor(PROFILE).path in xbmcvfs.FILES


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


def test_a_proxied_address_is_played_from_the_backend_with_the_token_it_asked_for(kodi, addon):
    """The backend minted this address: it is the backend's own, and it wants the household token."""
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "http://backend.invalid:8080/v1/media/e8.source.invalid/A/20261129/x.mp4/playlist.m3u8",
        "headers": {
            "Referer": "http://source.invalid/view/PLAY.php",
            "Authorization": "Bearer " + "x" * 24,
        },
        "is_direct": True,
        "drm": None,
    }
    make_plugin(
        "play", client=client, addon=addon, source="dotoritv", id="a1", title="테이블"
    ).run()
    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert item.path.startswith("http://backend.invalid:8080/v1/media/")
    assert "Authorization=Bearer " in item.path
    assert "Referer=http://source.invalid/view/PLAY.php" in item.path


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


def test_unauthorized_play_reports_the_token(kodi, addon):
    _, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.errors["resolve"] = ApiError("unauthorized", status=403)
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    assert xbmcplugin.RESOLVED[-1][1] is False
    assert (
        xbmcgui.NOTIFICATIONS[-1][1]
        == "The backend rejected the API token. Copy it from the backend secrets file."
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
    assert client.calls[-1] == ("series", {"category": "drama", "source": "dotoritv"})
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


def test_sources_lists_the_adapters(kodi, addon):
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
