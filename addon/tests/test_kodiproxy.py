"""The one Kodi setting a hand-off borrows: borrowed for a click, given back on the next run."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.kodiproxy import KodiProxy  # noqa: E402
from krstream.state import Cursor  # noqa: E402

PROFILE = "special://profile/addon_data/plugin.video.krstream/"
HINT = {"host": "203.0.113.7", "port": 8080, "type": "http"}

BOX = {
    "network.usehttpproxy": True,
    "network.httpproxytype": 5,
    "network.httpproxyserver": "box.invalid",
    "network.httpproxyport": 3128,
}


@pytest.fixture
def xbmc(kodi):
    return kodi[0]


def make(xbmc) -> KodiProxy:
    xbmc.KODI_SETTINGS.update(BOX)
    return KodiProxy(Cursor(PROFILE))


def test_a_named_route_is_written_to_kodis_own_settings(xbmc) -> None:
    proxy = make(xbmc)
    assert proxy.apply(HINT) is True
    assert xbmc.KODI_SETTINGS == {
        "network.usehttpproxy": True,
        "network.httpproxytype": 0,
        "network.httpproxyserver": "203.0.113.7",
        "network.httpproxyport": 8080,
    }
    assert proxy.saved()["settings"] == BOX


def test_the_box_gets_its_own_settings_back_and_never_the_borrowed_route(xbmc) -> None:
    proxy = make(xbmc)
    proxy.apply(HINT)
    assert proxy.restore() is True
    assert xbmc.KODI_SETTINGS == BOX
    assert proxy.saved() is None
    # a second restore owes nothing and touches nothing
    assert proxy.restore() is False
    assert xbmc.KODI_SETTINGS == BOX


def test_a_second_stream_in_the_same_session_keeps_the_first_snapshot(xbmc) -> None:
    proxy = make(xbmc)
    proxy.apply(HINT)
    proxy.apply({"host": "203.0.113.8", "port": 3128, "type": "http"})
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == "203.0.113.8"
    proxy.restore()
    assert xbmc.KODI_SETTINGS == BOX


@pytest.mark.parametrize(
    "hint",
    [
        {},
        {"host": "", "port": 8080},
        {"host": "203.0.113.7"},
        {"host": "203.0.113.7", "port": 0},
        {"host": "203.0.113.7", "port": 70000},
        {"host": "203.0.113.7", "port": "eighty"},
    ],
)
def test_a_route_that_is_not_a_route_is_refused_without_touching_kodi(xbmc, hint) -> None:
    proxy = make(xbmc)
    assert proxy.apply(hint) is False
    assert xbmc.KODI_SETTINGS == BOX
    assert proxy.saved() is None


def test_a_setting_kodi_refuses_leaves_nothing_borrowed(xbmc) -> None:
    proxy = make(xbmc)
    del xbmc.KODI_SETTINGS["network.httpproxyport"]
    assert proxy.apply(HINT) is False
    assert proxy.saved() is None


def test_an_unreadable_answer_from_kodi_is_a_refusal_not_a_crash(xbmc) -> None:
    xbmc.KODI_SETTINGS.update(BOX)
    proxy = KodiProxy(Cursor(PROFILE), rpc=lambda method, params: {"error": {"message": "no"}})
    assert proxy.apply(HINT) is False
    assert proxy.saved() is None
