from __future__ import annotations

import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.plugin import Plugin  # noqa: E402
from krstream.selfupdate import (  # noqa: E402
    ADDON_ID,
    CHECKED_KEY,
    INSTALLER_ID,
    VERSION_KEY,
    Outcome,
    SelfUpdateError,
    Updater,
    expected_checksum,
    install,
    install_latest,
    is_newer,
    published_version,
    read_installer,
    read_package,
    verify_checksum,
    version_key,
)

from krstream import bootstrap, selfupdate  # noqa: E402

ADDON_XML = '<?xml version="1.0"?><addon id="{addon_id}" version="{version}" provider-name="x"/>'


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


def installer_zip(
    version: str = "0.19.0",
    *,
    payload=None,
    addon_id: str = ADDON_ID,
    installer_id: str = INSTALLER_ID,
) -> bytes:
    """The published artifact: an installer add-on with the version-matched add-on inside it.

    ``installer_id`` may be set to ``addon_id`` to build the shape published before 0.28, which is
    still the only thing an installed 0.27 add-on can be updated from.
    """
    bundled = package(version, addon_id=addon_id) if payload is None else payload
    files = {
        "addon.xml": ADDON_XML.format(addon_id=installer_id, version=version).encode(),
        "default.py": b"from krstream.bootstrap import install_current\n",
        selfupdate.PAYLOAD_PATH: bundled,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(f"{installer_id}/{name}", content)
    return buffer.getvalue()


def checksum(payload: bytes, name: str = "krstream-installer.zip") -> bytes:
    return f"{hashlib.sha256(payload).hexdigest()}  {name}\n".encode()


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
        return {
            "version": self.version,
            "path": self.path,
            "profile": "special://profile/addon_data/plugin.video.krstream/",
        }.get(key, ADDON_ID)


class Fetch:
    """One HTTP seam: the version, the zip and its checksum, with no socket in sight."""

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
    target: Path,
    *,
    version="0.18.0",
    published="0.19.0",
    setting="true",
    cursor=None,
    payload=None,
    checksum_for=None,
):
    target.mkdir(parents=True, exist_ok=True)
    (target / "addon.xml").write_text(
        ADDON_XML.format(addon_id=ADDON_ID, version=version), encoding="utf-8"
    )
    (target / "default.py").write_text("old", encoding="utf-8")
    payload = installer_zip(published) if payload is None else payload
    answers = {
        selfupdate.VERSION_URL: published.encode(),
        selfupdate.INSTALLER_URL: payload,
        selfupdate.INSTALLER_CHECKSUM_URL: (
            checksum(payload) if checksum_for is None else checksum_for
        ),
    }
    fetch = Fetch(answers)
    updater = Updater(
        FakeAddon(version=version, path=str(target), setting=setting),
        cursor or FakeCursor(),
        fetch=fetch,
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


def test_published_version_reads_the_release_text():
    assert published_version(b"0.19.0\n") == "0.19.0"


def test_published_version_refuses_what_is_not_a_version():
    for payload in (b"", b"latest", b"<html>404</html>"):
        with pytest.raises(SelfUpdateError):
            published_version(payload)


def test_release_assets_are_the_stable_latest_download_paths():
    assert selfupdate.VERSION_URL == (
        "https://github.com/blastbeng/krstream/releases/latest/download/version.txt"
    )
    assert selfupdate.INSTALLER_URL.endswith("/krstream-installer.zip")
    assert selfupdate.INSTALLER_CHECKSUM_URL.endswith("/krstream-installer.zip.sha256")


def test_the_mirror_is_the_same_file_in_the_pages_directory():
    assert selfupdate.PAGES_INSTALLER_URL == (
        "https://blastbeng.github.io/krstream/repo/krstream-installer.zip"
    )
    assert selfupdate.PAGES_CHECKSUM_URL.endswith("/krstream-installer.zip.sha256")


# -- the checksum -------------------------------------------------------------


def test_checksum_is_read_from_the_published_file():
    digest = hashlib.sha256(b"package").hexdigest()
    assert expected_checksum(f"{digest}  plugin.video.krstream.zip\n".encode()).upper() == (
        digest.upper()
    )


def test_checksum_file_that_is_not_a_sha256_is_refused():
    with pytest.raises(SelfUpdateError):
        expected_checksum(b"not-a-hash\n")


def test_a_package_that_does_not_match_its_checksum_is_refused():
    payload = b"package"
    verify_checksum(payload, hashlib.sha256(payload).hexdigest())
    with pytest.raises(SelfUpdateError):
        verify_checksum(payload, "0" * 64)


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


# -- the installer the updater actually downloads ------------------------------


def test_read_installer_returns_only_the_bundled_add_on():
    files = read_installer(installer_zip("0.19.0"), "0.19.0")
    assert set(files) == {
        "addon.xml",
        "default.py",
        "resources/lib/krstream/plugin.py",
    }
    assert selfupdate.PAYLOAD_PATH not in files


def test_read_installer_refuses_a_release_version_mismatch():
    with pytest.raises(SelfUpdateError):
        read_installer(installer_zip("0.19.0"), "0.20.0")


def test_read_installer_refuses_a_payload_of_another_version():
    outer = installer_zip("0.19.0", payload=package("0.18.0"))
    with pytest.raises(SelfUpdateError):
        read_installer(outer, "0.19.0")


def test_read_installer_accepts_the_shape_published_before_its_own_id(tmp_path):
    """An installed 0.27 add-on can only update itself from the old shape: keep reading it."""
    old = installer_zip("0.19.0", installer_id=ADDON_ID)
    files = read_installer(old, "0.19.0")
    assert set(files) == {"addon.xml", "default.py", "resources/lib/krstream/plugin.py"}


def test_read_installer_refuses_an_add_on_that_is_not_an_installer():
    with pytest.raises(SelfUpdateError):
        read_installer(package("0.19.0"), "0.19.0")


def test_read_installer_refuses_an_installer_without_its_payload():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            f"{INSTALLER_ID}/addon.xml", ADDON_XML.format(addon_id=INSTALLER_ID, version="0.19.0")
        )
        archive.writestr(f"{INSTALLER_ID}/default.py", b"x")
    with pytest.raises(SelfUpdateError):
        read_installer(buffer.getvalue(), "0.19.0")


def test_read_installer_refuses_a_payload_that_escapes_the_add_on():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            f"{INSTALLER_ID}/addon.xml", ADDON_XML.format(addon_id=INSTALLER_ID, version="0.19.0")
        )
        archive.writestr(f"{INSTALLER_ID}/{selfupdate.PAYLOAD_PATH}", package("0.19.0"))
        archive.writestr("../../etc/passwd", b"root")
    with pytest.raises(SelfUpdateError):
        read_installer(buffer.getvalue(), "0.19.0")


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
    assert fetch.calls == [
        selfupdate.VERSION_URL,
        selfupdate.INSTALLER_URL,
        selfupdate.INSTALLER_CHECKSUM_URL,
    ]
    assert (tmp_path / "default.py").read_text(encoding="utf-8") != "old"
    assert "UpdateLocalAddons" in xbmc.BUILTINS
    assert cursor.get(VERSION_KEY) == "0.19.0"
    assert cursor.get(CHECKED_KEY)


def test_updater_does_nothing_when_the_release_is_not_newer(tmp_path):
    updater, fetch = make_updater(tmp_path, published="0.18.0")
    assert updater.run() == Outcome(False, "0.18.0", "current")
    assert fetch.calls == [selfupdate.VERSION_URL]
    assert (tmp_path / "default.py").read_text(encoding="utf-8") == "old"


def test_the_setting_turns_it_off(tmp_path):
    updater, fetch = make_updater(tmp_path, setting="false")
    assert updater.run() == Outcome(False, "0.18.0", "disabled")
    assert fetch.calls == []


def test_force_installs_even_when_the_version_is_the_same(tmp_path):
    """The installer bootstrap carries the release's own version, so it must not compare."""
    updater, _fetch = make_updater(tmp_path, version="0.19.0", published="0.19.0")
    assert updater.run(force=True) == Outcome(True, "0.19.0", "installed")
    assert (tmp_path / "default.py").read_text(encoding="utf-8") != "old"


def test_every_open_checks_again(tmp_path):
    """No throttle: the check runs at Kodi's start and at every open of the add-on."""
    cursor = FakeCursor()
    updater, fetch = make_updater(tmp_path, cursor=cursor)
    assert updater.run().installed
    assert updater.run().installed
    assert fetch.calls.count(selfupdate.VERSION_URL) == 2


def test_a_checksum_mismatch_installs_nothing(tmp_path):
    cursor = FakeCursor()
    updater, _fetch = make_updater(
        tmp_path, cursor=cursor, checksum_for=b"0" * 64 + b"  plugin.video.krstream.zip\n"
    )
    assert updater.run() == Outcome(False, "0.18.0", "failed")
    assert (tmp_path / "default.py").read_text(encoding="utf-8") == "old"
    assert cursor.get(CHECKED_KEY)  # stamped for the log, not for a throttle


def test_a_failure_is_reported_and_does_not_raise(tmp_path):
    updater, _fetch = make_updater(tmp_path)
    updater._fetch = Fetch({})  # every URL answers 404
    assert updater.run() == Outcome(False, "0.18.0", "failed")


def test_a_release_asset_that_cannot_be_read_uses_the_mirror(tmp_path):
    payload = installer_zip("0.19.0")
    updater, _release = make_updater(tmp_path)
    fetch = Fetch(
        {
            selfupdate.VERSION_URL: b"0.19.0",
            selfupdate.PAGES_INSTALLER_URL: payload,
            selfupdate.PAGES_CHECKSUM_URL: checksum(payload),
        }
    )
    updater._fetch = fetch

    assert updater.run() == Outcome(True, "0.19.0", "installed")
    assert fetch.calls == [
        selfupdate.VERSION_URL,
        selfupdate.INSTALLER_URL,
        selfupdate.PAGES_INSTALLER_URL,
        selfupdate.PAGES_CHECKSUM_URL,
    ]
    assert 'version="0.19.0"' in (tmp_path / "addon.xml").read_text(encoding="utf-8")


def test_the_mirror_is_validated_like_the_release(tmp_path):
    payload = installer_zip("0.19.0")
    updater, _release = make_updater(tmp_path)
    updater._fetch = Fetch(
        {
            selfupdate.VERSION_URL: b"0.19.0",
            selfupdate.PAGES_INSTALLER_URL: payload,
            selfupdate.PAGES_CHECKSUM_URL: b"0" * 64 + b"  krstream-installer.zip\n",
        }
    )

    assert updater.run() == Outcome(False, "0.18.0", "failed")
    assert (tmp_path / "default.py").read_text(encoding="utf-8") == "old"


def test_a_checksum_mismatch_is_not_retried_from_the_mirror(tmp_path):
    """A package that arrived but does not validate is an answer, not a location problem."""
    updater, fetch = make_updater(tmp_path, checksum_for=b"0" * 64 + b"  x.zip\n")
    assert updater.run() == Outcome(False, "0.18.0", "failed")
    assert selfupdate.PAGES_INSTALLER_URL not in fetch.calls


def test_install_latest_installs_the_published_release(tmp_path):
    updater, fetch = make_updater(tmp_path, version="0.19.0", published="0.19.0")
    outcome = install_latest(updater.addon, force=True, fetch=fetch)
    assert outcome == Outcome(True, "0.19.0", "installed")
    assert (tmp_path / "default.py").read_text(encoding="utf-8") != "old"


# -- the installer bootstrap --------------------------------------------------


def bootstrap_tree(tmp_path, version="0.19.0", payload_version=None):
    """The add-ons directory as Kodi unpacks the installer zip into it."""
    root = tmp_path / "addons" / INSTALLER_ID
    payload = root / "resources" / "payload" / f"{ADDON_ID}.zip"
    payload.parent.mkdir(parents=True)
    payload.write_bytes(package(payload_version or version))
    (root / "addon.xml").write_text(
        ADDON_XML.format(addon_id=INSTALLER_ID, version=version), encoding="utf-8"
    )
    (root / "default.py").write_text("bootstrap", encoding="utf-8")
    return root


def test_the_bootstrap_installs_the_bundled_payload_beside_itself(tmp_path, kodi, monkeypatch):
    xbmc, _xbmcgui, _xbmcplugin = kodi
    root = bootstrap_tree(tmp_path)
    profile = tmp_path / "profile"
    monkeypatch.setattr(bootstrap, "profile_dir", lambda _addon: str(profile))

    outcome = bootstrap.install_current(addon=FakeAddon(version="0.19.0", path=str(root)))

    assert outcome == Outcome(True, "0.19.0", "installed")
    target = tmp_path / "addons" / ADDON_ID
    assert (target / "addon.xml").is_file()
    assert (target / "resources/lib/krstream/plugin.py").read_text() == "# the new plugin\n"
    assert (root / "default.py").read_text(encoding="utf-8") == "bootstrap", "its own dir is intact"
    assert not (root / "resources" / "payload").exists(), "the bundled copy is spent"
    assert not (target / "resources" / "payload").exists()
    assert f"EnableAddon({ADDON_ID})" in xbmc.BUILTINS
    assert "UpdateLocalAddons" in xbmc.BUILTINS

    from krstream.state import Cursor

    assert Cursor(str(profile)).get(bootstrap.DONE_KEY) is True


def test_the_bootstrap_never_installs_twice(tmp_path, kodi, monkeypatch):
    _xbmc, _xbmcgui, _xbmcplugin = kodi
    root = bootstrap_tree(tmp_path)
    monkeypatch.setattr(bootstrap, "profile_dir", lambda _addon: str(tmp_path / "profile"))
    addon = FakeAddon(version="0.19.0", path=str(root))
    assert bootstrap.install_current(addon=addon).installed

    target = tmp_path / "addons" / ADDON_ID
    (target / "default.py").write_text("the installed add-on", encoding="utf-8")
    second = bootstrap.install_current(addon=addon)

    assert second == Outcome(False, "0.19.0", "already")
    assert (target / "default.py").read_text(encoding="utf-8") == "the installed add-on"


def test_a_newer_installer_installs_its_payload_over_the_old_flag(tmp_path, kodi, monkeypatch):
    """Kodi replaced the installer's files with a newer zip: its payload must be installed again."""
    _xbmc, _xbmcgui, _xbmcplugin = kodi
    root = bootstrap_tree(tmp_path, version="0.19.0")
    monkeypatch.setattr(bootstrap, "profile_dir", lambda _addon: str(tmp_path / "profile"))
    assert bootstrap.install_current(addon=FakeAddon(version="0.19.0", path=str(root))).installed

    (root / "addon.xml").write_text(
        ADDON_XML.format(addon_id=INSTALLER_ID, version="0.20.0"), encoding="utf-8"
    )
    payload = root / "resources" / "payload" / f"{ADDON_ID}.zip"
    payload.parent.mkdir(parents=True, exist_ok=True)
    payload.write_bytes(package("0.20.0"))
    assert bootstrap.install_current(addon=FakeAddon(version="0.20.0", path=str(root))).installed

    installed = tmp_path / "addons" / ADDON_ID / "addon.xml"
    assert 'version="0.20.0"' in installed.read_text(encoding="utf-8")


def test_the_bootstrap_never_downgrades_the_add_on(tmp_path, kodi, monkeypatch):
    _xbmc, _xbmcgui, _xbmcplugin = kodi
    root = bootstrap_tree(tmp_path, version="0.19.0")
    target = tmp_path / "addons" / ADDON_ID
    target.mkdir(parents=True)
    (target / "addon.xml").write_text(
        ADDON_XML.format(addon_id=ADDON_ID, version="0.20.0"), encoding="utf-8"
    )
    monkeypatch.setattr(bootstrap, "profile_dir", lambda _addon: str(tmp_path / "profile"))

    outcome = bootstrap.install_current(addon=FakeAddon(version="0.19.0", path=str(root)))

    assert outcome == Outcome(False, "0.20.0", "already")
    assert 'version="0.20.0"' in (target / "addon.xml").read_text(encoding="utf-8")


def test_the_bootstrap_refuses_a_payload_of_another_version(tmp_path, kodi, monkeypatch):
    _xbmc, _xbmcgui, _xbmcplugin = kodi
    root = bootstrap_tree(tmp_path, version="0.19.0", payload_version="0.18.0")
    monkeypatch.setattr(bootstrap, "profile_dir", lambda _addon: str(tmp_path / "profile"))
    with pytest.raises(SelfUpdateError):
        bootstrap.install_current(addon=FakeAddon(version="0.19.0", path=str(root)))
    assert (root / "default.py").read_text(encoding="utf-8") == "bootstrap"
    assert not (tmp_path / "addons" / ADDON_ID).exists()


# -- the launch hook ----------------------------------------------------------


class StubUpdater:
    def __init__(self, outcome: Outcome | Exception) -> None:
        self.outcome = outcome
        self.calls = 0

    def run(self, **_kwargs):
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


def test_a_failed_install_is_logged_and_says_nothing(kodi):
    xbmc, xbmcgui, xbmcplugin = kodi
    root_plugin(StubUpdater(Outcome(False, "0.18.0", "failed"))).root()
    assert xbmcgui.NOTIFICATIONS == []
    assert xbmcplugin.END_OF_DIRECTORY == [(7, True)]


def test_a_quiet_outcome_says_nothing(kodi):
    _xbmc, xbmcgui, xbmcplugin = kodi
    for reason in ("current", "disabled"):
        root_plugin(StubUpdater(Outcome(False, "0.18.0", reason))).root()
    assert xbmcgui.NOTIFICATIONS == []
    assert xbmcplugin.END_OF_DIRECTORY == [(7, True)] * 2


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


# -- the Kodi-start hook ------------------------------------------------------


def test_the_service_checks_for_an_update_when_kodi_starts(kodi, monkeypatch):
    from krstream import service

    outcome = Outcome(True, "0.19.0", "installed")
    seen = {}

    class Stub:
        def __init__(self, addon, cursor, log=None):
            seen["addon"] = addon

        def run(self, **_kwargs):
            seen["ran"] = True
            return outcome

    monkeypatch.setattr(selfupdate, "Updater", Stub)
    addon = sys.modules["xbmcaddon"].Addon(ADDON_ID)
    assert service.check_for_update(addon) == outcome
    assert seen["ran"] is True


def test_the_service_start_survives_a_broken_check(kodi, monkeypatch):
    from krstream import service

    class Stub:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("no updater today")

    monkeypatch.setattr(selfupdate, "Updater", Stub)
    assert service.check_for_update(sys.modules["xbmcaddon"].Addon(ADDON_ID)) is None


# -- the transport seam -------------------------------------------------------


def test_the_release_is_fetched_through_the_addons_own_transport(monkeypatch) -> None:
    """``fetch_url`` runs on a launch that may follow a stream, and never borrows its route.

    The transport is the one place proxies are excluded (``krstream.transport``), so the check that
    matters here is that the release goes through it and not through anything that follows the
    environment.
    """
    seen = {}

    class FakeSession:
        def get(self, url, timeout=None, headers=None):
            seen["url"] = url
            seen["user_agent"] = headers["User-Agent"]

            class Answer:
                status_code = 200
                content = b"0.19.0"

            return Answer()

    monkeypatch.setattr(selfupdate, "Session", FakeSession)
    assert selfupdate.fetch_url("https://example.invalid/version.txt") == b"0.19.0"
    assert seen["url"] == "https://example.invalid/version.txt"
    assert seen["user_agent"].startswith("krstream-addon/")
