"""The settings the contract names besides the connection (§11): source filter, device id, log.

Like the rest of the add-on suite these run on the stand-in Kodi modules and inline payloads only.
"""

from __future__ import annotations

import sys

from krstream.state import Cursor
from test_plugin import FakeClient, make_plugin, shown

PROFILE = "special://profile/addon_data/plugin.video.krstream/"


def _store():
    return sys.modules["xbmcaddon"].SETTINGS


SOURCES = {
    "sources": [
        {"name": "dotoritv", "display_name": "dotoritv", "enabled": True},
        {"name": "nunoo", "display_name": "nuunuu", "enabled": True},
    ]
}


def test_without_a_filter_every_enabled_source_appears(kodi, addon):
    xbmcplugin = kodi[2]
    client = FakeClient()
    client.payloads["sources"] = SOURCES
    make_plugin("channels", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    labels = [shown(item).strip() for _, item, _ in items]
    assert "dotoritv" in labels and "nuunuu" in labels


def test_the_source_filter_narrows_channels_by_name_or_display_name(kodi, addon):
    xbmcplugin = kodi[2]
    client = FakeClient()
    client.payloads["sources"] = SOURCES
    _store()["source_filter"] = "dotoritv"
    make_plugin("channels", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    labels = [shown(item).strip() for _, item, _ in items]
    assert "dotoritv" in labels
    assert "nuunuu" not in labels

    _store()["source_filter"] = "Nuunuu"  # the real display name works too
    make_plugin("channels", client=client, addon=addon).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    labels = [shown(item).strip() for _, item, _ in items]
    assert "nuunuu" in labels and "dotoritv" not in labels


def test_the_source_filter_narrows_the_enabled_set_the_views_use(addon):
    client = FakeClient()
    client.payloads["sources"] = SOURCES
    _store()["source_filter"] = "nunoo"
    plugin = make_plugin("", client=client, addon=addon)
    assert plugin._enabled_sources() == {"nunoo"}
    _store()["source_filter"] = ""
    assert plugin._enabled_sources() == {"dotoritv", "nunoo"}


def test_a_changed_device_id_starts_its_own_place_in_the_new_feed(kodi, addon):
    xbmcplugin = kodi[2]
    cursor = Cursor(PROFILE)
    cursor.set(new_since="2026-11-20T00:00:00+00:00", device_id="box-a")
    _store()["device_id"] = "box-b"
    client = FakeClient()
    client.payloads["news"] = {"items": [], "total": 0}
    make_plugin("new", client=client, addon=addon, cursor=cursor).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    # The "new since last visit" row no longer carries the other device's cursor.
    assert "since=" not in items[0][0]
    stored = Cursor(PROFILE).read()
    assert stored["device_id"] == "box-b"
    assert stored["new_since"] > "2026-11-20T00:00:00+00:00"


def test_the_same_device_id_keeps_its_cursor(kodi, addon):
    xbmcplugin = kodi[2]
    cursor = Cursor(PROFILE)
    cursor.set(new_since="2026-11-20T00:00:00+00:00", device_id="box-a")
    _store()["device_id"] = "box-a"
    client = FakeClient()
    client.payloads["news"] = {"items": [], "total": 0}
    make_plugin("new", client=client, addon=addon, cursor=cursor).run()
    _, items, _ = xbmcplugin.DIRECTORIES[-1]
    assert "since=2026-11-20" in items[0][0]


def test_verbose_logging_gates_debug_lines(kodi, addon):
    xbmc = kodi[0]
    client = FakeClient()
    client.payloads["sources"] = {"sources": []}
    make_plugin("channels", client=client, addon=addon).run()
    assert not any(level == xbmc.LOGDEBUG for level, _ in xbmc.LOG)

    xbmc.LOG.clear()
    _store()["verbose_logging"] = "true"
    make_plugin("channels", client=client, addon=addon).run()
    assert any(level == xbmc.LOGDEBUG and "action=channels" in text for level, text in xbmc.LOG)
    # Even with verbose logging the stored credentials never reach the log.
    assert not any("krs_" in text for _, text in xbmc.LOG)
