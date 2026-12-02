"""The two places a hand-off borrows: Kodi's proxy settings and the environment ffmpeg reads."""

from __future__ import annotations

import os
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


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """No borrowed route survives a test, and the host running the tests keeps its own."""
    monkeypatch.delenv("http_proxy", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)
    Cursor(PROFILE).set(kodi_proxy=None)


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


def test_the_same_route_also_reaches_ffmpeg_through_the_environment(xbmc) -> None:
    """Kodi's settings carry its own HTTP layer; the player takes its proxy from the environment."""
    proxy = make(xbmc)
    assert proxy.apply(HINT) is True
    assert os.environ["http_proxy"] == "http://203.0.113.7:8080"
    assert os.environ["https_proxy"] == "http://203.0.113.7:8080"
    assert proxy.saved()["environment"] == {"http_proxy": None, "https_proxy": None}


def test_the_box_gets_its_own_settings_back_and_never_the_borrowed_route(xbmc) -> None:
    proxy = make(xbmc)
    proxy.apply(HINT)
    assert proxy.restore() is True
    assert xbmc.KODI_SETTINGS == BOX
    assert proxy.saved() is None
    # a second restore owes nothing and touches nothing
    assert proxy.restore() is False
    assert xbmc.KODI_SETTINGS == BOX


def test_the_box_gets_its_own_environment_back_too(xbmc, monkeypatch) -> None:
    monkeypatch.setenv("http_proxy", "http://box.invalid:8888")
    proxy = make(xbmc)
    proxy.apply(HINT)
    assert proxy.restore() is True
    assert os.environ["http_proxy"] == "http://box.invalid:8888"
    # what was unset before the stream is unset again, not left pointing at a route
    assert "https_proxy" not in os.environ


def test_a_second_stream_in_the_same_session_keeps_the_first_snapshot(xbmc) -> None:
    proxy = make(xbmc)
    proxy.apply(HINT)
    proxy.apply({"host": "203.0.113.8", "port": 3128, "type": "http"})
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == "203.0.113.8"
    assert os.environ["http_proxy"] == "http://203.0.113.8:3128"
    proxy.restore()
    assert xbmc.KODI_SETTINGS == BOX
    assert "http_proxy" not in os.environ


def test_a_snapshot_from_before_the_environment_was_borrowed_restores_what_it_has(xbmc) -> None:
    """A box that was mid-stream across the upgrade owes its settings, and nothing else."""
    proxy = make(xbmc)
    proxy._cursor.set(kodi_proxy={"settings": dict(BOX), "applied_at": "2026-01-01T00:00:00"})
    assert proxy.restore() is True
    assert xbmc.KODI_SETTINGS == BOX


def test_a_refused_setting_never_leaves_the_environment_borrowed(xbmc) -> None:
    proxy = make(xbmc)
    del xbmc.KODI_SETTINGS["network.httpproxyport"]
    assert proxy.apply(HINT) is False
    assert proxy.saved() is None
    assert "http_proxy" not in os.environ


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
    assert "http_proxy" not in os.environ


def test_a_setting_kodi_refuses_leaves_nothing_borrowed(xbmc) -> None:
    proxy = make(xbmc)
    del xbmc.KODI_SETTINGS["network.httpproxyport"]
    assert proxy.apply(HINT) is False
    assert proxy.saved() is None


def test_a_route_kodi_accepts_and_does_not_hold_is_not_a_borrow(xbmc) -> None:
    """On the box a write can be accepted and dropped; the player would then go out on the box's own
    proxy while the file claims a route is owed. The read-back is what decides."""
    make(xbmc)

    def rpc(method, params):
        if method == "Settings.GetSettingValue":
            return {"result": {"value": BOX[params["setting"]]}}
        return {"result": True}

    dropped = KodiProxy(Cursor(PROFILE), rpc=rpc)
    assert dropped.apply(HINT) is False
    assert dropped.saved() is None
    assert "http_proxy" not in os.environ


def test_a_restore_kodi_does_not_keep_stays_owed_for_the_next_run(xbmc) -> None:
    proxy = make(xbmc)
    proxy.apply(HINT)
    borrowed = dict(xbmc.KODI_SETTINGS)

    def stubborn(method, params):
        if method == "Settings.GetSettingValue":
            return {"result": {"value": borrowed[params["setting"]]}}
        return {"result": True}

    stuck = KodiProxy(Cursor(PROFILE), rpc=stubborn)
    assert stuck.restore() is False
    assert stuck.saved() is not None
    assert stuck.saved()["settings"] == BOX
    # the environment is given back even when Kodi keeps the settings: ffmpeg must not inherit a route
    assert "http_proxy" not in os.environ


def test_an_unreadable_answer_from_kodi_is_a_refusal_not_a_crash(xbmc) -> None:
    xbmc.KODI_SETTINGS.update(BOX)
    proxy = KodiProxy(Cursor(PROFILE), rpc=lambda method, params: {"error": {"message": "no"}})
    assert proxy.apply(HINT) is False
    assert proxy.saved() is None
