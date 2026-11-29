#!/usr/bin/env python3
"""Package the Kodi add-on as an installable zip.

The zip is what users install: ``plugin.video.krstream-<version>.zip`` with the add-on directory as
its only member. It is deterministic (fixed timestamps, sorted entries), so the same tag always
yields the same bytes and CI can prove it.

    python3 scripts/build_addon.py [--out dist]
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent
ADDON_ID = "plugin.video.krstream"
ADDON_DIR = REPO_ROOT / "addon" / ADDON_ID
INIT_FILE = ADDON_DIR / "resources" / "lib" / "krstream" / "__init__.py"
EXCLUDE_DIRS = {"__pycache__", "tests"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".DS_Store"}
FIXED_TIME = (2020, 1, 1, 0, 0, 0)


def addon_version() -> str:
    root = ElementTree.parse(ADDON_DIR / "addon.xml").getroot()
    version = root.get("version")
    if not version:
        raise SystemExit("addon.xml has no version")
    return version


def module_version() -> str:
    match = re.search(r'__version__ = "([^"]+)"', INIT_FILE.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("krstream/__init__.py has no __version__")
    return match.group(1)


def collect() -> list[Path]:
    files = []
    for path in sorted(ADDON_DIR.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ADDON_DIR)
        if any(part in EXCLUDE_DIRS for part in relative.parts):
            continue
        if path.suffix in EXCLUDE_SUFFIXES:
            continue
        files.append(relative)
    return files


def build(out_dir: Path) -> Path:
    version = addon_version()
    if version != module_version():
        raise SystemExit(f"addon.xml says {version}, krstream/__init__.py says {module_version()}")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{ADDON_ID}-{version}.zip"
    staging = out_dir / ADDON_ID
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    files = collect()
    for relative in files:
        destination = staging / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ADDON_DIR / relative, destination)
    license_file = REPO_ROOT / "LICENSE"
    if license_file.exists():
        shutil.copy2(license_file, staging / "LICENSE.txt")
    if target.exists():
        target.unlink()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative in sorted([*files, Path("LICENSE.txt")]):
            info = zipfile.ZipInfo(f"{ADDON_ID}/{relative.as_posix()}", date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, (staging / relative).read_bytes())
    shutil.rmtree(staging)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the krstream Kodi add-on zip")
    parser.add_argument("--out", default=str(REPO_ROOT / "dist"), help="output directory")
    arguments = parser.parse_args(argv)
    target = build(Path(arguments.out))
    print(f"built {target.relative_to(REPO_ROOT)} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
