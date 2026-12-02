"""The one zip the Pages ``/repo`` path publishes, and the promise it makes.

``krstream-installer.zip`` must be a Kodi-installable add-on with krstream's own id, carry only the
modules the bootstrap needs, and advertise the release version it installs. These tests hold that
shape so a full add-on (or a stale manifest) cannot be published under the installer's name.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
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
    import zipfile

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


def test_the_installer_carries_the_bootstrap_and_not_the_whole_add_on(tmp_path):
    import zipfile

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


def test_the_index_is_a_listing_kodi_can_browse(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    anchors = re.findall(r'<a href="([^"]+)"[^>]*>\s*(.*?)\s*</a>', html, re.IGNORECASE | re.DOTALL)
    local = [(target, text) for target, text in anchors if not target.startswith("../")]
    assert local == [("krstream-installer.zip", "krstream-installer.zip")], (
        "Kodi keeps an anchor only when its text equals its target"
    )
    for language in ("en", "ko", "it"):
        assert f"../{language}/install-from-installer/" in html
