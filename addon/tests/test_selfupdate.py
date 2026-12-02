from __future__ import annotations

import io
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.plugin import Plugin  # noqa: E402
from krstream.selfupdate import (  # noqa: E402
    ADDON_ID,
    CHECKED_KEY,
    VERSION_KEY,
    Outcome,
    SelfUpdateError,
    Updater,
    install,
    is_newer,
    package_url,
    published_version,
    read_package,
    version_key,
)
from krstream.selfupdate import (
    _fetch as real_fetch,
)

from krstream import selfupdate  # noqa: E402

ADDON_XML = '<?xml version="1.0"?><addon id="{addon_id}" version="{version}" provider-name="x"/>'
MANIFEST = (
    '<?xml version="1.0"?><addons>'
    '<addon id="plugin.video.krstream" version="{version}"/>'
    '<addon id="repository.krstream" version="{version}"/>'
    "</addons>"
)


def manifest(version: str) -> bytes:
    return MANIFEST.format(version=version).encode()


def package(version: str = "0.19.0", *, addon_id: str = ADDON_ID, extra=None) -> bytes:
    files = {
        "addon.xml": ADDON_XML.format(addon_id=addon_id, version=version).encode(),
        "default.py": b"from krstream.plugin import main\n",
        "resources/lib/krstream/plugin.py": b"# the new plugin\n",
    }
    files.update(extra or {})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in files.items():
            archive.writestr(f"{addon_id}/{name}", payload)
    return buffer.getvalue()


class FakeCursor:
    """The state file, in memory: the mechanism only needs get and set."""

    def __init__(self, **values) -> None:
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, **values):
        self.values.update(values)
        return self.values


class FakeAddon:
    def __init__(self, *, version="0.18.0", path="/tmp/addon", setting="true") -> None:
        self.version = version
        self.path = path
        self.setting = setting

    def getSetting(self, key):
        return self.setting if key == selfupdate.SETTING else ""

    def getAddonInfo(self, key):
        return {"version": self.version, "path": self.path}.get(key, ADDON_ID)


class Fetch:
    """One HTTP seam: the catalogue and the zip, with no socket in sight."""

    def __init__(self, answers: dict[str, bytes]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        try:
            return self.answers[url]
        except KeyError:
            raise SelfUpdateError(f"{url} answered 404") from None


def make_updater(
    target: Path, *, version="0.18.0", published="0.19.0", setting="true", cursor=None
):
    target.mkdir(parents=True, exist_ok=True)
    (target / "addon.xml").write_text(
        ADDON_XML.format(addon_id=ADDON_ID, version=version), encoding="utf-8"
    )
    (target / "default.py").write_text("old", encoding="utf-8")
    manifest_url = selfupdate.MANIFEST_URL
    answers = {
        manifest_url: manifest(published),
        package_url(published): package(published),
    }
    fetch = Fetch(answers)
    updater = Updater(
        FakeAddon(version=version, path=str(target), setting=setting),
        cursor or FakeCursor(),
        fetch=fetch,
        manifest_url=manifest_url,
    )
    return updater, fetch


# -- versions -----------------------------------------------------------------


def test_version_key_reads_what_it_can():
    assert version_key("0.18.0") == (0, 18, 0)
    assert version_key("1.2") == (1, 2)
    assert version_key("") == ()
    assert version_key("nonsense") == ()


def test_is_newer_orders_versions_not_strings():
    assert is_newer("0.18.0", "0.17.9")
    assert is_newer("0.18.1", "0.18.0")
    assert is_newer("1.0", "0.18.0")
    assert not is_newer("0.18.0", "0.18.0")
    assert not is_newer("0.18", "0.18.0")  # the same version, written short
    assert not is_newer("0.9.0", "0.18.0")  # string order would say otherwise
    assert not is_newer("", "0.18.0")


def test_published_version_reads_the_catalogue():
    assert published_version(manifest("0.19.0").decode()) == "0.19.0"
    assert published_version(manifest("0.19.0").decode(), "repository.krstream") == "0.19.0"
    assert published_version(manifest("0.19.0").decode(), "plugin.video.absent") == ""


def test_published_version_refuses_a_broken_catalogue():
    with pytest.raises(SelfUpdateError):
        published_version("<addons><addon")


def test_package_url_follows_the_repository_layout():
    assert package_url("0.19.0") == (
        "https://blastbeng.github.io/krstream/repo/plugin.video.krstream/"
        "plugin.video.krstream-0.19.0.zip"
    )


# -- the package --------------------------------------------------------------


def test_read_package_keeps_the_tree_inside_the_add_on():
    files = read_package(package("0.19.0"), "0.19.0")
    assert files["addon.xml"].startswith(b"<?xml")
    assert set(files) == {
        "addon.xml",
        "default.py",
        "resources/lib/krstream/plugin.py",
    }


def test_read_package_refuses_a_path_that_escapes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../../etc/passwd", b"root")
        archive.writestr(
            f"{ADDON_ID}/addon.xml", ADDON_XML.format(addon_id=ADDON_ID, version="0.19.0")
        )
        archive.writestr(f"{ADDON_ID}/default.py", b"x")
    with pytest.raises(SelfUpdateError):
        read_package(buffer.getvalue(), "0.19.0")


def test_read_package_refuses_another_add_on():
    with pytest.raises(SelfUpdateError):
        read_package(package("0.19.0", addon_id="plugin.video.somethingelse"), "0.19.0")


def test_read_package_refuses_a_version_mismatch():
    with pytest.raises(SelfUpdateError):
        read_package(package("0.19.0"), "0.20.0")


def test_read_package_refuses_what_is_not_a_zip_or_is_incomplete():
    with pytest.raises(SelfUpdateError):
        read_package(b"not a zip", "0.19.0")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            f"{ADDON_ID}/addon.xml", ADDON_XML.format(addon_id=ADDON_ID, version="0.19.0")
        )
    with pytest.raises(SelfUpdateError):
        read_package(buffer.getvalue(), "0.19.0")


# -- writing it over the running add-on ---------------------------------------


def test_install_writes_the_tree_and_drops_stale_bytecode(tmp_path):
    stale = tmp_path / "resources" / "lib" / "krstream" / "__pycache__"
    stale.mkdir(parents=True)
    (stale / "plugin.cpython-311.pyc").write_bytes(b"old")
    written = install(read_package(package("0.19.0"), "0.19.0"), str(tmp_path))
    assert written == 3
    assert (tmp_path / "resources/lib/krstream/plugin.py").read_text() == "# the new plugin\n"
    assert not (tmp_path / "resources/lib/krstream/__pycache__").exists()


def test_install_restores_what_it_replaced_when_a_write_fails(tmp_path):
    (tmp_path / "addon.xml").write_text("old addon.xml", encoding="utf-8")
    (tmp_path / "blocker").write_text("a file where a directory has to go", encoding="utf-8")
    with pytest.raises(SelfUpdateError):
        install({"addon.xml": b"new addon.xml", "blocker/child.txt": b"x"}, str(tmp_path))
    assert (tmp_path / "addon.xml").read_text(encoding="utf-8") == "old addon.xml"
    assert (tmp_path / "blocker").is_file()


# -- the check ----------------------------------------------------------------


def test_updater_installs_the_newer_version(tmp_path, kodi):
    xbmc, _xbmcgui, _xbmcplugin = kodi
    cursor = FakeCursor()
    updater, fetch = make_updater(tmp_path, cursor=cursor)
    outcome = updater.run()
    assert outcome == Outcome(True, "0.19.0", "installed")
    assert fetch.calls[0] == selfupdate.MANIFEST_URL
    assert fetch.calls[1] == package_url("0.19.0")
    assert (tmp_path / "default.py").read_text(encoding="utf-8") != "old"
    assert "UpdateLocalAddons" in xbmc.BUILTINS
    assert cursor.get(VERSION_KEY) == "0.19.0"
    assert cursor.get(CHECKED_KEY)


def test_updater_does_nothing_when_the_catalogue_is_not_newer(tmp_path):
    updater, fetch = make_updater(tmp_path, published="0.18.0")
    assert updater.run() == Outcome(False, "0.18.0", "current")
    assert len(fetch.calls) == 1  # the catalogue, nothing else
    assert (tmp_path / "default.py").read_text(encoding="utf-8") == "old"


def test_updater_asks_at_most_once_per_interval(tmp_path):
    stamp = datetime.now(UTC).replace(tzinfo=None).replace(microsecond=0)
    cursor = FakeCursor(**{CHECKED_KEY: (stamp - timedelta(minutes=30)).isoformat()})
    updater, fetch = make_updater(tmp_path, cursor=cursor)
    assert updater.run() == Outcome(False, "0.18.0", "throttled")
    assert fetch.calls == []


def test_updater_checks_again_after_the_interval(tmp_path):
    stamp = datetime.now(UTC).replace(tzinfo=None)
    cursor = FakeCursor(**{CHECKED_KEY: (stamp - timedelta(hours=7)).isoformat()})
    updater, _fetch = make_updater(tmp_path, cursor=cursor)
    assert updater.run() == Outcome(True, "0.19.0", "installed")


def test_the_setting_turns_it_off(tmp_path):
    updater, fetch = make_updater(tmp_path, setting="false")
    assert updater.run() == Outcome(False, "0.18.0", "disabled")
    assert fetch.calls == []


def test_a_failure_is_reported_and_not_retried_every_menu_open(tmp_path):
    cursor = FakeCursor()
    updater, _fetch = make_updater(tmp_path, cursor=cursor)
    updater._fetch = Fetch({})  # every URL answers 404
    assert updater.run() == Outcome(False, "0.18.0", "failed")
    assert cursor.get(CHECKED_KEY)  # stamped, so the next launch waits
    assert updater.run() == Outcome(False, "0.18.0", "throttled")


def test_a_version_that_the_catalogue_does_not_list_changes_nothing(tmp_path):
    cursor = FakeCursor()
    fetch = Fetch({selfupdate.MANIFEST_URL: b'<?xml version="1.0"?><addons/>'})
    updater = Updater(
        FakeAddon(version="0.18.0", path=str(tmp_path)), cursor, fetch=fetch, interval=1
    )
    assert updater.run() == Outcome(False, "0.18.0", "current")
    assert cursor.get(CHECKED_KEY)


# -- the launch hook ----------------------------------------------------------


class StubUpdater:
    def __init__(self, outcome: Outcome | Exception) -> None:
        self.outcome = outcome
        self.calls = 0

    def run(self):
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def root_plugin(updater):
    return Plugin(
        7,
        "plugin://plugin.video.krstream/",
        {"action": ""},
        addon=sys.modules["xbmcaddon"].Addon(ADDON_ID),
        cursor=FakeCursor(),
        updater=updater,
    )


def test_the_menu_is_drawn_before_the_check_and_survives_it(kodi):
    _xbmc, xbmcgui, xbmcplugin = kodi
    stub = StubUpdater(Outcome(True, "0.19.0", "installed"))
    root_plugin(stub).root()
    assert stub.calls == 1
    assert xbmcplugin.END_OF_DIRECTORY == [(7, True)]
    assert ("krstream", "Update installed: 0.19.0", "info") in xbmcgui.NOTIFICATIONS


def test_a_failed_install_says_so(kodi):
    _xbmc, xbmcgui, _xbmcplugin = kodi
    root_plugin(StubUpdater(Outcome(False, "0.18.0", "failed"))).root()
    assert ("krstream", "Update check failed: see kodi.log", "info") in xbmcgui.NOTIFICATIONS


def test_a_quiet_outcome_says_nothing(kodi):
    _xbmc, xbmcgui, xbmcplugin = kodi
    for reason in ("current", "throttled", "disabled"):
        root_plugin(StubUpdater(Outcome(False, "0.18.0", reason))).root()
    assert xbmcgui.NOTIFICATIONS == []
    assert xbmcplugin.END_OF_DIRECTORY == [(7, True)] * 3


def test_an_updater_that_explodes_still_leaves_a_menu(kodi):
    _xbmc, _xbmcgui, xbmcplugin = kodi
    root_plugin(StubUpdater(RuntimeError("boom"))).root()
    assert xbmcplugin.END_OF_DIRECTORY == [(7, True)]


def test_the_real_updater_runs_from_the_menu(kodi, tmp_path):
    _xbmc, xbmcgui, xbmcplugin = kodi
    cursor = FakeCursor()
    updater, _fetch = make_updater(tmp_path, version="0.17.0", cursor=cursor)
    root_plugin(updater).root()
    assert (tmp_path / "default.py").read_text(encoding="utf-8") != "old"
    assert ("krstream", "Update installed: 0.19.0", "info") in xbmcgui.NOTIFICATIONS
    assert xbmcplugin.END_OF_DIRECTORY == [(7, True)]


def test_the_catalogue_is_fetched_through_the_addons_own_transport(monkeypatch) -> None:
    """``_fetch`` runs on a launch that may follow a stream, and never borrows its route.

    The transport is the one place proxies are excluded (``krstream.transport``), so the check that
    matters here is that the catalogue goes through it and not through anything that follows the
    environment.
    """
    seen = {}

    class FakeSession:
        def get(self, url, timeout=None, headers=None):
            seen["url"] = url
            seen["user_agent"] = headers["User-Agent"]

            class Answer:
                status_code = 200
                content = b"<addons/>"

            return Answer()

    monkeypatch.setattr(selfupdate, "Session", FakeSession)
    assert real_fetch("https://example.invalid/addons.xml") == b"<addons/>"
    assert seen["url"] == "https://example.invalid/addons.xml"
    assert seen["user_agent"].startswith("krstream-addon/")
