from __future__ import annotations

import hashlib
import importlib.util
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ADDON = REPO_ROOT / "addon" / "plugin.video.krstream"
DOCS = REPO_ROOT / "docs"
SCRIPT = REPO_ROOT / "scripts" / "build_installer.py"
ADDON_ID = "plugin.video.krstream"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_installer", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_artifact_is_the_add_on_and_nothing_else(tmp_path):
    """One top-level folder, the add-on's own id and name: installing the zip installs krstream."""
    builder = load_builder()
    target = builder.build(tmp_path)
    assert target.name == "krstream-installer.zip"
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert all(name.startswith(f"{ADDON_ID}/") for name in names)
        assert f"{ADDON_ID}/addon.xml" in names
        assert f"{ADDON_ID}/default.py" in names
        assert f"{ADDON_ID}/LICENSE.txt" in names
        assert f"{ADDON_ID}/resources/lib/krstream/plugin.py" in names
        assert f"{ADDON_ID}/service.py" in names
        assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
        assert not any("/tests/" in name for name in names)
        assert not any("installer" in name for name in names), "no second add-on in the artifact"
        assert not any("resources/payload" in name for name in names), "the zip is not a carrier"
        assert f"{ADDON_ID}/resources/language/resource.language.ko_kr/strings.po" in names
        manifest = ElementTree.fromstring(archive.read(f"{ADDON_ID}/addon.xml"))
        assert manifest.get("id") == ADDON_ID
        assert manifest.get("name") == "krstream"
        assert manifest.get("version") == builder.addon_version()


def test_build_is_deterministic(tmp_path):
    builder = load_builder()
    first = builder.build(tmp_path)
    digest_one = hashlib.sha256(first.read_bytes()).hexdigest()
    second = builder.build(tmp_path)
    assert hashlib.sha256(second.read_bytes()).hexdigest() == digest_one


def parse_po(path: Path) -> dict[str, tuple[str, str]]:
    """Return {msgctxt: (msgid, msgstr)} from a Kodi strings.po file."""
    text = path.read_text(encoding="utf-8")
    blocks = re.findall(
        r'msgctxt "(#\d+)"\s*\nmsgid "(.*?)"\s*\nmsgstr "(.*?)"(?=\s*\n\s*\n|\s*\Z)', text, re.S
    )
    return {context: (msgid, msgstr) for context, msgid, msgstr in blocks}


def test_strings_exist_in_en_ko_it():
    english = parse_po(ADDON / "resources/language/resource.language.en_gb/strings.po")
    korean = parse_po(ADDON / "resources/language/resource.language.ko_kr/strings.po")
    italian = parse_po(ADDON / "resources/language/resource.language.it_it/strings.po")
    assert len(english) >= 30
    assert set(english) == set(korean) == set(italian)
    assert all(context.startswith("#3") for context in english)  # add-on strings, not Kodi's
    # en_gb is the source language: its msgstr stays empty and the msgid is the label.
    assert all(msgstr == "" for _, msgstr in english.values())
    assert all(msgstr for _, msgstr in korean.values())
    assert all(msgstr for _, msgstr in italian.values())
    for context in english:
        assert korean[context][0] == english[context][0]  # translations match their source line
        assert italian[context][0] == english[context][0]
    assert (
        sum(1 for _, msgstr in korean.values() if any("가" <= c <= "힣" for c in msgstr))
        > len(english) // 2
    )  # the Korean file really reads in Korean


def test_docs_are_trilingual_and_offer_the_switcher():
    for page in sorted((DOCS / "en").glob("*.md")):
        for language in ("ko", "it"):
            twin = (DOCS / language) / page.name
            assert twin.is_file(), f"{twin} is missing"
            for path in (page, twin):
                text = path.read_text(encoding="utf-8")
                assert "Language:" in text, path
                for marker in ("[English]", "[한국어]", "[Italiano]"):
                    assert marker in text, f"{path} lost the {marker} link"


def test_the_runtime_needs_no_python_newer_than_kodi_ships():
    """Kodi on Windows bundles a Python without ``datetime.UTC`` (3.11): importing it breaks."""
    lib = ADDON / "resources" / "lib" / "krstream"
    for module in lib.rglob("*.py"):
        text = module.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.startswith("from datetime import"):
                assert " UTC" not in line and "UTC," not in line, f"{module}: {line}"
            assert "datetime.now(UTC)" not in line, f"{module}: {line}"


def test_a_build_that_cannot_import_explains_itself_instead_of_dying_silently(monkeypatch):
    """The entry point is the last place able to speak when the package itself will not import."""
    import runpy
    import sys

    import pytest

    dialogs = sys.modules["xbmcgui"].DIALOGS
    dialogs.clear()
    monkeypatch.setitem(sys.modules, "krstream.plugin", None)  # nothing importable behind it
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(ADDON / "default.py"), run_name="not_main")
    assert stopped.value.code == 1
    heading, message = dialogs[-1]
    assert heading == ADDON_ID
    assert "ModuleNotFoundError" in message
