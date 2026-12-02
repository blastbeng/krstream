"""The one Kodi artifact, and the promise it makes.

``krstream-installer.zip`` must be a Kodi-installable add-on with krstream's own id, carry the
complete version-matched add-on inside it, and need no network to install. These tests hold that
shape so a bootstrap without its payload (or a stale manifest) cannot be published.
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


def load_builder():
    spec = importlib.util.spec_from_file_location("build_installer", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def plugin_version() -> str:
    return ElementTree.parse(PLUGIN_DIR / "addon.xml").getroot().get("version")


def test_the_installer_is_a_kodi_add_on_with_krstreams_own_id(tmp_path):
    builder = load_builder()
    target = builder.build(tmp_path)
    assert target.name == "krstream-installer.zip"
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert all(name.startswith(f"{ADDON_ID}/") for name in names)
        manifest = ElementTree.fromstring(archive.read(f"{ADDON_ID}/addon.xml"))
        assert manifest.get("id") == ADDON_ID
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


def test_the_installer_carries_the_complete_version_matched_payload(tmp_path):
    builder = load_builder()
    target = builder.build(tmp_path)
    member = f"{ADDON_ID}/resources/payload/{ADDON_ID}.zip"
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
    lib = f"{ADDON_ID}/resources/lib/krstream"
    for module in ("bootstrap.py", "selfupdate.py", "transport.py", "state.py", "__init__.py"):
        assert f"{lib}/{module}" in names, f"the bootstrap needs {module}"
    assert f"{lib}/api.py" not in names, "the installer must not duplicate the full add-on"
    assert f"{lib}/plugin.py" not in names
    assert f"{ADDON_ID}/resources/language/resource.language.it_it/strings.po" in names
    assert f"{ADDON_ID}/LICENSE.txt" in names
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)


def test_the_installer_is_deterministic(tmp_path):
    builder = load_builder()
    first = builder.build(tmp_path)
    digest = hashlib.sha256(first.read_bytes()).hexdigest()
    second = builder.build(tmp_path)
    assert hashlib.sha256(second.read_bytes()).hexdigest() == digest
