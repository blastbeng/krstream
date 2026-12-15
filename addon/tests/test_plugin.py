from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.plugin import Plugin  # noqa: E402
from krstream.selfupdate import addon_icon  # noqa: E402
from krstream.state import Cursor  # noqa: E402

from krstream.api import ApiError  # noqa: E402

PROFILE = "special://profile/addon_data/plugin.video.krstream/"


def shown(item) -> str:
    """The title as it reads on one line: the row's context is folded into the label, dimmed."""
    return item.label.split("[COLOR")[0]


@pytest.fixture(autouse=True)
def answering_routes(monkeypatch):
    """Every route answers unless a test says otherwise: the probe has its own tests."""
    monkeypatch.setattr(Plugin, "_route_answers", staticmethod(lambda method, timeout=None: True))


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


def test_a_protected_stream_is_reported_as_browsing_only(kodi, addon):
    """A 501 is the source's own protection, said as a designed state and not as a raw status."""
    _, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.errors["resolve"] = ApiError("http", status=501, detail="viki: the stream is protected")
    make_plugin("play", client=client, addon=addon, source="viki", id="41795c").run()
    assert xbmcplugin.RESOLVED[-1][1] is False
    assert xbmcgui.NOTIFICATIONS[-1][1] == (
        "Listed for browsing only: the source protects this stream and issues the licence only to "
        "its own app, so there is no route to play it."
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
        {
            "category": "drama",
            "source": "dotoritv",
            "kind": None,
            "sort": "recent",
            "limit": 50,
            "offset": 0,
        },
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
    assert ("search", {"query": "테이블", "limit": 50}) in client.calls
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    # The result screen starts with the way to type another query, then the hits.
    assert shown(items[0][1]) == "Search again"
    assert items[0][0].endswith("action=search") and "q=" not in items[0][0]
    assert items[1][1].label == "테이블 1화"


def test_search_with_a_q_parameter_skips_the_keyboard(kodi, addon):
    xbmc, _, _ = kodi
    xbmc.KEYBOARD_TEXT.update({"value": "", "confirmed": False})
    client = FakeClient()
    client.payloads["search"] = {"items": [], "live": []}
    make_plugin("search", client=client, addon=addon, q="테이블").run()
    assert ("search", {"query": "테이블", "limit": 50}) in client.calls


def test_sources_lists_the_adapters_health(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["health"] = {
        "adapters": [{"name": "dotoritv", "enabled": True, "breaker_state": "closed"}],
    }
    make_plugin("sources", client=client, addon=addon).run()
    url, item, folder = xbmcplugin.DIRECTORIES[-1][1][0]
    assert item.label == "dotoritv"
    # An informational row is read, not clicked: no URL at all, so a click can never be played as
    # an empty stream or reload the same screen.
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


def test_a_handed_off_stream_leaves_the_note_and_never_touches_kodis_proxy(kodi, addon):
    """The add-on plays a plain URL and writes the hand-over for the service.

    Nothing after the resolve runs — Kodi stops the script there — so everything the service needs
    to carry the stream lives in that note. Egress belongs to the backend: Kodi's proxy is never
    borrowed, even when an older answer still names a route.
    """
    xbmc, _, xbmcplugin = kodi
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
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == ""

    note = sys.modules["krstream.playback"].read_record(PROFILE)
    assert note is not None
    assert note["source"] == "dotoritv" and note["id"] == "a1"
    assert note["url"] == "https://e8.source.invalid/A/20261130/x.m3u8"
    assert note["title"] == "테이블"
    # the label names the route the way the service answers it back, so a report matches the method
    assert note["label"] == "proxy:203.0.113.7:8080"
    assert note["tried"] == []


def test_the_working_route_is_answered_to_kodi_so_no_error_dialog_appears(kodi, addon):
    """The bug this fixes: the plugin started the player and never answered Kodi's request.

    Kodi then reported the item as failed while the video was already playing, and its dialog sat on
    top of the stream. The answer is what Kodi asked for, and no player is involved in it.
    """
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["resolve"] = _answer(
        _method(proxy=("203.0.113.7", 8080), label="sticky", via="proxy:sticky")
    )
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()

    _, succeeded, item = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert item.path == "https://e8.source.invalid/A/20261130/x.m3u8"
    assert not [call for call in client.calls if call[0] == "playback_failed"]


def test_a_relay_route_leaves_kodis_proxy_settings_alone(kodi, addon):
    xbmc, _, _ = kodi
    client = FakeClient()
    client.payloads["resolve"] = {
        "url": "http://krstream.invalid/v1/relay/token",
        "headers": {},
        "is_direct": False,
        "drm": None,
        "proxy": None,
        "via": "relay",
    }
    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == ""
    assert Cursor(PROFILE).get("kodi_proxy") is None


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


def test_when_every_route_is_refused_the_message_names_them(kodi, addon, monkeypatch):
    """Every way was asked before playback and refused: one message, naming what was tried."""
    _, xbmcgui, xbmcplugin = kodi
    monkeypatch.setattr(Plugin, "_route_answers", staticmethod(lambda method, timeout=None: False))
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

    assert xbmcgui.NOTIFICATIONS[-1][1] == (
        "Playback stopped: every route failed (proxy:sticky 203.0.113.7:8080)"
    )
    assert xbmcplugin.RESOLVED[-1][1] is False, "Kodi's request is answered instead of left hanging"


def test_a_click_answers_kodi_before_its_probe_budget_runs_out(kodi, addon, monkeypatch):
    """A click that keeps probing is a click Kodi gives up on: the rest is handed over anyway."""
    import types

    xbmcplugin = kodi[2]
    plugin_module = sys.modules["krstream.plugin"]
    now = {"t": 0.0}

    def probe(method, timeout=None):
        now["t"] += plugin_module.PROBE_BUDGET_SECONDS
        return False

    monkeypatch.setattr(plugin_module, "time", types.SimpleNamespace(monotonic=lambda: now["t"]))
    monkeypatch.setattr(Plugin, "_route_answers", staticmethod(probe))
    client = FakeClient()
    first = _method(proxy=("203.0.113.7", 8080), label="sticky", via="proxy:sticky")
    second = {
        **_method(proxy=("203.0.113.8", 3128), label="pool", via="proxy:pool"),
        "url": "https://e8.source.invalid/A/20261130/unproven.m3u8",
    }
    client.payloads["resolve"] = _answer(first, second)

    make_plugin("play", client=client, addon=addon, source="dotoritv", id="a1").run()

    _, succeeded, resolved = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert resolved.path == "https://e8.source.invalid/A/20261130/unproven.m3u8"
    assert [call[0] for call in client.calls] == ["resolve"]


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


def test_a_spent_ladder_continues_on_the_source_the_service_names(kodi, addon, monkeypatch):
    """Rung (i): a click rescued by another source plays there, from that source's own ladder."""
    _xbmc, xbmcgui, xbmcplugin = kodi
    monkeypatch.setattr(
        Plugin,
        "_route_answers",
        staticmethod(lambda method, timeout=None: "live" in method["url"]),
    )
    client = FakeClient()
    client.payloads["resolve"] = {
        "source": "nunoo",
        "id": "b2",
        "methods": [
            {
                "kind": "relay-proxy",
                "url": "https://relay.invalid/v1/relay/dead",
                "label": "relay-proxy:pool 203.0.113.4:8080",
                "headers": {},
                "subtitles": [],
            }
        ],
    }
    client.payloads["playback_failed"] = {
        "exhausted": False,
        "tried": ["relay-proxy:pool 203.0.113.4:8080"],
        "source": "dotoritv",
        "id": "a498373",
        "source_name": "dotoritv",
        "methods": [
            {
                "kind": "direct",
                "url": "https://e8.source.invalid/A/20261206/live.m3u8",
                "headers": {},
                "drm": None,
                "via": "direct",
                "subtitles": [],
            }
        ],
    }
    make_plugin(
        "play", client=client, addon=addon, source="nunoo", id="b2", title="신의 구슬"
    ).run()

    _, succeeded, resolved = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert resolved.path.startswith("https://e8.source.invalid/A/20261206/live.m3u8")
    asked = [call for call in client.calls if call[0] == "playback_failed"]
    assert asked[0][1]["origin_source"] == "nunoo"
    assert xbmcgui.NOTIFICATIONS[-1][1] == "Playing from dotoritv"


def test_a_route_the_source_refuses_never_reaches_the_player(kodi, addon, monkeypatch):
    """The refusal is learned before playback, so no dialog is shown for it."""
    xbmc, xbmcgui, xbmcplugin = kodi
    monkeypatch.setattr(
        Plugin,
        "_route_answers",
        staticmethod(lambda method, timeout=None: "refused" not in method["url"]),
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

    _, succeeded, resolved = xbmcplugin.RESOLVED[-1]
    assert succeeded is True
    assert resolved.path == "https://e8.source.invalid/A/20261130/x.m3u8"
    assert [call[0] for call in client.calls].count("playback_failed") == 0
    assert xbmcgui.NOTIFICATIONS == []


def test_channels_lists_the_live_sources_by_their_real_names(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [
            {
                "name": "dotoritv",
                "display_name": "dotoritv",
                "address": "https://dotoritv.invalid",
                "origin": "primary",
                "enabled": True,
            },
            {"name": "kiwidisk", "display_name": "kiwidisk", "enabled": False},
        ]
    }
    make_plugin("channels", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [shown(item[1]) for item in items] == [
        "All sources",
        "dotoritv",
        "Source status",
    ]
    # The resolved address rides along, dimmed, on the source's own row.
    assert "dotoritv.invalid" in items[1][1].label2
    assert items[1][1].label.endswith(f"  ·  {items[1][1].label2}[/COLOR]")
    assert items[0][0].endswith("action=types")
    assert "action=types" in items[1][0] and "source=dotoritv" in items[1][0]
    assert items[2][0].endswith("action=sources")


def test_the_context_a_row_builds_is_its_info_title_too(kodi, addon):
    """Kodi draws the video tag's title instead of the label: both must carry the composed line.

    Measured on the box: a label set before the info tag disappears from the screen, because the
    tag's own title takes its place. The context is therefore written into the title as well.
    """
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [
            {
                "name": "dotoritv",
                "display_name": "dotoritv",
                "address": "https://dotoritv.invalid",
                "enabled": True,
            }
        ]
    }
    make_plugin("channels", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    row = next(item[1] for item in items if shown(item[1]) == "dotoritv")
    assert row.tag.data["title"] == row.label
    assert "dotoritv.invalid" in row.tag.data["title"]


def test_the_types_menu_offers_what_the_source_lists_today(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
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
    assert [shown(item[1]) for item in items] == ["All", "Movies", "TV Shows"]
    assert [item[1].label2 for item in items] == ["2 categories", "1 category", "1 category"]


def test_a_provider_type_menu_offers_only_that_providers_views(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    make_plugin("type_menu", client=client, addon=addon, source="dotoritv", kind="tvshow").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == ["Recently added", "Categories", "Popular"]
    urls = [item[0] for item in items]
    assert all("source=dotoritv" in url and "kind=tvshow" in url for url in urls)
    # The provider's own menu never asks the backend what the other providers publish.
    assert ("categories", {}) not in client.calls


def test_the_aggregate_type_menu_offers_the_views_and_every_enabled_provider(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
            {
                "source": "nunoo",
                "display_name": "nuunuu",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
            {
                "source": "kiwidisk",
                "display_name": "kiwidisk",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
        ]
    }
    client.payloads["sources"] = {
        "sources": [
            {"name": "dotoritv", "display_name": "dotoritv", "enabled": True},
            {"name": "nunoo", "display_name": "nuunuu", "enabled": True},
            {"name": "kiwidisk", "display_name": "kiwidisk", "enabled": False},
        ]
    }
    make_plugin("type_menu", client=client, addon=addon, kind="tvshow").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [shown(item[1]) for item in items] == [
        "Recently added",
        "Categories",
        "Popular",
        "dotoritv",
        "nuunuu",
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
        "also_on": [{"source": "nunoo", "display_name": "nuunuu", "series_id": "s2"}],
    }
    client.payloads["news"] = {"items": [item], "total": 1}
    make_plugin("new", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    row_url, row_item, folder = items[1]
    assert "action=choose" in row_url and "id=a1" in row_url
    # A chooser is a menu: Kodi must open it, not hand its URL to the player as a stream.
    assert folder is True
    assert "IsPlayable" not in row_item.properties


def test_the_chooser_names_each_source_and_plays_the_own_one_directly(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [
            {"name": "dotoritv", "display_name": "dotoritv", "enabled": True},
            {"name": "nunoo", "display_name": "nuunuu", "enabled": True},
        ]
    }
    also = '[["nunoo","nuunuu","s2"]]'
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
    assert [item[1].label for item in items] == ["dotoritv", "nuunuu"]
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


def test_the_click_waits_as_long_as_the_settings_allow(kodi, addon):
    """60 s by default: a route is proven on the stream before the answer comes back."""
    addon.setSetting("request_timeout", "75")
    addon.setSetting("request_retries", "2")
    plugin = make_plugin("", client=None, addon=addon)
    assert plugin.client.timeout == 75
    assert plugin.client.retries == 2


def test_an_empty_setting_falls_back_to_the_working_default(kodi, addon):
    addon.setSetting("request_timeout", "")
    plugin = make_plugin("", client=None, addon=addon)
    assert plugin.client.timeout == 60
    assert plugin.client.retries == 1


def test_the_aggregate_types_read_every_enabled_source(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
                "categories": [{"key": "movie", "title": "영화", "kind": "movie"}],
            },
            {
                "source": "nunoo",
                "display_name": "nuunuu",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
        ]
    }
    client.payloads["sources"] = {
        "sources": [
            {"name": "dotoritv", "display_name": "dotoritv", "enabled": True},
            {"name": "nunoo", "display_name": "nuunuu", "enabled": True},
        ]
    }
    make_plugin("types", client=client, addon=addon).run()
    assert ("categories", {"source": None}) in client.calls
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [shown(item[1]) for item in items] == ["All", "Movies", "TV Shows"]


def test_categories_inside_a_provider_stay_that_providers(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
                "categories": [{"key": "movie", "title": "영화", "kind": "movie"}],
            }
        ]
    }
    make_plugin("categories", client=client, addon=addon, kind="movie", source="dotoritv").run()
    assert client.calls[-1] == ("categories", {"source": "dotoritv", "kind": "movie"})
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert items[0][1].label == "영화"
    assert "source=dotoritv" in items[0][0]


def test_an_aggregate_movie_list_shows_real_source_names_and_movie_metadata(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [{"name": "dotoritv", "display_name": "dotoritv", "enabled": True}]
    }
    client.payloads["series"] = {
        "series": [
            {
                "source": "dotoritv",
                "source_id": "abc",
                "title": "반도",
                "kind": "movie",
                "episodes": 1,
            }
        ]
    }
    make_plugin("series", client=client, addon=addon, kind="movie", sort="recent").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    row = items[0][1]
    assert row.tag.data["plot"] == "", "no description published: no fabricated plot"
    assert row.label2.count("dotoritv") == 1, "the source is named once, by its real name"
    assert row.tag.data["mediatype"] == "movie"
    assert xbmcplugin.CONTENTS[-1] == "movies"


def test_a_movie_opens_as_a_movie_not_as_an_episode_list(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["episodes"] = {
        "episodes": [{"source": "dotoritv", "source_id": "25067", "title": "한낮의 피크닉 2018"}]
    }
    make_plugin(
        "episodes",
        client=client,
        addon=addon,
        series_id="abc",
        source="dotoritv",
        kind="movie",
        title="한낮의 피크닉 2018",
    ).run()
    assert xbmcplugin.CONTENTS[-1] == "movies"
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert items[0][1].label == "한낮의 피크닉 2018"


def test_a_cancelled_search_leaves_the_previous_screen_where_it_was(kodi, addon):
    xbmc, xbmcgui, xbmcplugin = kodi
    xbmc.KEYBOARD_TEXT.update({"value": "", "confirmed": False})
    client = FakeClient()
    make_plugin("search", client=client, addon=addon).run()
    assert xbmcgui.NOTIFICATIONS[-1][1] == "Search cancelled"
    # No directory is answered: Kodi keeps the caller's screen instead of opening an empty one.
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, False)
    assert not xbmcplugin.DIRECTORIES or xbmcplugin.DIRECTORIES[-1][0] == 7
    assert all(call[0] != "search" for call in client.calls)


def test_every_notification_shows_the_addons_own_icon(kodi, addon):
    """The add-on speaks with one face: its notices carry the shipped icon, not a skin icon."""
    _xbmc, xbmcgui, _xbmcplugin = kodi
    make_plugin("episodes", client=FakeClient(), addon=addon, source="dotoritv").run()
    heading, _text, icon = xbmcgui.NOTIFICATIONS[-1]
    assert heading == "krstream"
    assert icon == addon_icon()
    assert icon.endswith("icon.png")
    assert Path(icon).is_file()


def test_an_episode_menu_without_a_series_id_does_not_open_an_empty_screen(kodi, addon):
    xbmc, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    before = len(xbmcplugin.DIRECTORIES)
    make_plugin("episodes", client=client, addon=addon, source="dotoritv").run()
    assert xbmcgui.NOTIFICATIONS[-1][1] == "No results"
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, False)
    assert len(xbmcplugin.DIRECTORIES) == before


def test_the_news_feed_badges_every_row_with_its_source(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["news"] = {
        "items": [{"source": "dotoritv", "source_id": "a1", "title": "테이블"}],
        "sources": [
            {"source": "dotoritv", "display_name": "dotoritv", "items": []},
        ],
        "total": 1,
    }
    make_plugin("new", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert shown(items[1][1]) == "테이블"
    assert items[1][1].label2 == "dotoritv"
    assert "dotoritv" in items[1][1].label
    assert "title=%ED%85%8C%EC%9D%B4%EB%B8%94" in items[1][0]


def test_the_news_page_size_never_asks_for_more_than_the_feed_answers(kodi, addon):
    addon.setSetting("page_size", "500")
    client = FakeClient()
    client.payloads["news"] = {"items": [], "total": 0}
    make_plugin("new", client=client, addon=addon).run()
    assert client.calls[0] == ("news", {"since": None, "limit": 200, "offset": 0})


def test_channels_without_an_enabled_source_offers_only_the_health_row(kodi, addon):
    xbmc, xbmcgui, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [{"name": "kiwidisk", "display_name": "kiwidisk", "enabled": False}]
    }
    make_plugin("channels", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    # No aggregate entry that would open an empty type menu: the screen says why, then the health.
    assert [item[1].label for item in items] == [
        "No sources enabled on the backend",
        "Source status",
    ]
    assert xbmcgui.NOTIFICATIONS[-1][1] == "No sources enabled on the backend"


def test_root_rows_carry_their_own_icon(kodi, addon):
    """The four doors are drawn with the add-on's bundled art, not left blank."""
    _, _, xbmcplugin = kodi
    make_plugin("", client=FakeClient(), addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    names = [Path(item[1].art["thumb"]).name for item in items]
    assert names == ["news.png", "channels.png", "search.png", "settings.png"]
    assert all(Path(item[1].art["thumb"]).is_file() for item in items)


def test_the_first_screen_offers_the_kinds_the_sources_list_now(kodi, addon):
    """Film and Serie TV are doors only while a live category stands behind them."""
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [{"name": "dotoritv", "display_name": "dotoritv", "enabled": True}]
    }
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            }
        ]
    }
    make_plugin("", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == [
        "News",
        "TV Shows",
        "Channels",
        "Search",
        "Settings",
    ]
    assert any("action=type_menu" in url and "kind=tvshow" in url for url, _, _ in items)
    assert all("kind=movie" not in url for url, _, _ in items)

    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
                "categories": [{"key": "movie", "title": "영화", "kind": "movie"}],
            }
        ]
    }
    make_plugin("", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    labels = [item[1].label for item in items]
    assert "Movies" in labels and "TV Shows" not in labels


def test_categories_across_sources_ask_which_source_first(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["sources"] = {
        "sources": [
            {"name": "dotoritv", "display_name": "dotoritv", "enabled": True},
            {"name": "nunoo", "display_name": "nuunuu", "enabled": True},
        ]
    }
    client.payloads["categories"] = {
        "sources": [
            {
                "source": "dotoritv",
                "display_name": "dotoritv",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
            {
                "source": "nunoo",
                "display_name": "nuunuu",
                "categories": [{"key": "drama", "title": "드라마", "kind": "tvshow"}],
            },
        ]
    }
    make_plugin("categories", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [shown(item[1]) for item in items] == ["dotoritv", "nuunuu"]
    assert [item[1].label2 for item in items] == ["1 category", "1 category"]
    assert all("action=categories" in url for url, _, _ in items)

    # Inside the chosen source the sections are listed directly, without the source prefix.
    make_plugin("categories", client=client, addon=addon, source="dotoritv").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [shown(item[1]) for item in items] == ["드라마"]


def test_a_full_series_page_offers_the_next_one(kodi, addon):
    _, _, xbmcplugin = kodi
    addon.setSetting("page_size", "2")
    client = FakeClient()
    client.payloads["series"] = {
        "series": [
            {"source": "dotoritv", "source_id": "a", "title": "테이블", "episodes": 2},
            {"source": "dotoritv", "source_id": "b", "title": "반도", "episodes": 1},
        ]
    }
    make_plugin("series", client=client, addon=addon, source="dotoritv", sort="recent").run()
    assert client.calls[-1][1]["limit"] == 2 and client.calls[-1][1]["offset"] == 0
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert items[-1][1].label == "Next page"
    assert "offset=2" in items[-1][0]


def test_the_filtered_feed_offers_the_way_back_to_everything(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["news"] = {"items": [], "total": 0}
    make_plugin("new", client=client, addon=addon, since="2026-11-20T00:00:00+00:00").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert items[0][1].label == "Show the whole feed"
    assert items[0][0].endswith("action=new") and "since=" not in items[0][0]
    assert items[1][1].label == "Nothing new since your last visit"
    assert items[1][0] == ""


def test_an_empty_listing_names_the_state_and_can_be_retried(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["categories"] = {"sources": []}
    make_plugin("categories", client=client, addon=addon, source="dotoritv").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == ["Nothing here yet", "Try again"]
    assert "action=categories" in items[1][0] and "source=dotoritv" in items[1][0]


def test_an_empty_search_is_a_screen_with_a_retry(kodi, addon):
    _, _, xbmcplugin = kodi
    client = FakeClient()
    client.payloads["search"] = {"items": [], "live": []}
    make_plugin("search", client=client, addon=addon, q="없는제목").run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert [item[1].label for item in items] == ["No results", "Try again"]
    assert items[1][0].endswith("action=search")
