from __future__ import annotations

import hashlib
import importlib.util
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO_ROOT / "scripts" / "build_addon.py"
ADDON_ID = "plugin.video.krstream"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_addon", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_zip_layout(tmp_path):
    builder = load_builder()
    target = builder.build(tmp_path)
    assert target.name == f"{ADDON_ID}-{builder.addon_version()}.zip"
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        assert all(name.startswith(f"{ADDON_ID}/") for name in names)
        assert f"{ADDON_ID}/addon.xml" in names
        assert f"{ADDON_ID}/default.py" in names
        assert f"{ADDON_ID}/LICENSE.txt" in names
        assert f"{ADDON_ID}/resources/lib/krstream/plugin.py" in names
        assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
        assert not any("/tests/" in name for name in names)
        assert f"{ADDON_ID}/resources/language/resource.language.ko_kr/strings.po" in names


def test_build_is_deterministic(tmp_path):
    builder = load_builder()
    first = builder.build(tmp_path)
    digest_one = hashlib.sha256(first.read_bytes()).hexdigest()
    second = builder.build(tmp_path)
    assert hashlib.sha256(second.read_bytes()).hexdigest() == digest_one
