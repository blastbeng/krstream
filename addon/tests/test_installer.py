"""The one Kodi artifact, and the promise it makes.

``krstream-installer.zip`` must be a Kodi-installable add-on with an id of its own, carry the
complete version-matched add-on inside it, need no network to install, and be a conventional
directory tree so any Kodi platform unpacks it. These tests hold that shape so a bootstrap without
its payload (or a stale manifest) cannot be published, and so the installer never goes back to
sharing the add-on's id — the shape Windows refuses to install over a loaded add-on.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import zipfile
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO_ROOT / "scripts" / "build_installer.py"
PLUGIN_DIR = REPO_ROOT / "addon" / "plugin.video.krstream"
ADDON_ID = "plugin.video.krstream"
INSTALLER_ID = "plugin.video.krstream.installer"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_installer", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def plugin_version() -> str:
    return ElementTree.parse(PLUGIN_DIR / "addon.xml").getroot().get("version")


def test_the_installer_is_a_kodi_add_on_with_its_own_id(tmp_path):
    builder = load_builder()
    target = builder.build(tmp_path)
    assert target.name == "krstream-installer.zip"
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert all(name.startswith(f"{INSTALLER_ID}/") for name in names)
        manifest = ElementTree.fromstring(archive.read(f"{INSTALLER_ID}/addon.xml"))
        assert manifest.get("id") == INSTALLER_ID
        assert manifest.get("id") != ADDON_ID, (
            "the installer must never replace the add-on's folder"
        )
        assert manifest.get("version") == plugin_version()
        points = {
            (child.get("point"), child.get("library"))
            for child in manifest
            if child.tag == "extension"
        }
        assert ("xbmc.python.pluginsource", "default.py") in points
        assert ("xbmc.service", "service.py") in points
        service = next(
            child
            for child in manifest
            if child.tag == "extension" and child.get("point") == "xbmc.service"
        )
        assert service.get("start") == "login|startup"


def test_the_archive_declares_every_folder_like_a_plain_zip(tmp_path):
    builder = load_builder()
    target = builder.build(tmp_path)
    with zipfile.ZipFile(target) as archive:
        infos = archive.infolist()
        names = {info.filename for info in infos}
        folders = {info.filename for info in infos if info.is_dir()}
        files = {info.filename for info in infos if not info.is_dir()}
    assert INSTALLER_ID + "/" in folders
    assert f"{INSTALLER_ID}/resources/lib/krstream/" in folders
    for name in files:
        parent = name.rsplit("/", 1)[0] + "/"
        assert parent in names, f"{parent} is not declared before {name}"
    for info in infos:
        assert info.create_system == 0, "MS-DOS attributes: every extractor reads them"
        assert not info.filename.startswith(("/", "\\"))
        assert ".." not in info.filename.split("/")
        assert info.external_attr == (0x10 if info.is_dir() else 0x20)


def test_the_installer_carries_the_complete_version_matched_payload(tmp_path):
    builder = load_builder()
    target = builder.build(tmp_path)
    member = f"{INSTALLER_ID}/resources/payload/{ADDON_ID}.zip"
    with zipfile.ZipFile(target) as archive:
        names = set(archive.namelist())
        assert member in names, "the installer must be installable with no network"
        payload = zipfile.ZipFile(io.BytesIO(archive.read(member)))
        inner = set(payload.namelist())
    assert f"{ADDON_ID}/addon.xml" in inner
    assert f"{ADDON_ID}/default.py" in inner
    assert f"{ADDON_ID}/resources/lib/krstream/plugin.py" in inner
    assert f"{ADDON_ID}/resources/language/resource.language.ko_kr/strings.po" in inner
    manifest = ElementTree.fromstring(payload.read(f"{ADDON_ID}/addon.xml"))
    assert manifest.get("id") == ADDON_ID
    assert manifest.get("version") == plugin_version()


def test_the_installer_itself_is_only_the_bootstrap(tmp_path):
    builder = load_builder()
    target = builder.build(tmp_path)
    with zipfile.ZipFile(target) as archive:
        names = set(archive.namelist())
    lib = f"{INSTALLER_ID}/resources/lib/krstream"
    for module in ("bootstrap.py", "selfupdate.py", "transport.py", "state.py", "__init__.py"):
        assert f"{lib}/{module}" in names, f"the bootstrap needs {module}"
    assert f"{lib}/api.py" not in names, "the installer must not duplicate the full add-on"
    assert f"{lib}/plugin.py" not in names
    assert f"{INSTALLER_ID}/resources/language/resource.language.it_it/strings.po" in names
    assert f"{INSTALLER_ID}/LICENSE.txt" in names
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)


def test_the_installer_is_deterministic(tmp_path):
    builder = load_builder()
    first = builder.build(tmp_path)
    digest = hashlib.sha256(first.read_bytes()).hexdigest()
    second = builder.build(tmp_path)
    assert hashlib.sha256(second.read_bytes()).hexdigest() == digest
