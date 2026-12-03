#!/usr/bin/env python3
"""Build the one Kodi artifact: ``krstream-installer.zip``.

The zip **is** the add-on: a single top-level ``plugin.video.krstream`` folder carrying the
complete, version-matched tree and its real manifest (id ``plugin.video.krstream``, name
``krstream``). Installing it installs krstream — one entry in Kodi's add-on list, nothing fetched,
no second add-on and no bootstrap to open. From then on the add-on downloads this same file from
the newest release and writes the package over its own directory.

The archive is written the way every extractor expects a directory tree: one explicit entry per
folder, then the files, with MS-DOS attributes (``create_system = 0``). It is deterministic (fixed
timestamps, sorted entries), so two runs on the same commit produce the same bytes and CI can prove
it.

    python3 scripts/build_installer.py [--out dist]
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent
ADDON_ID = "plugin.video.krstream"
ADDON_NAME = "krstream"
ADDON_DIR = REPO_ROOT / "addon" / ADDON_ID
INIT_FILE = ADDON_DIR / "resources" / "lib" / "krstream" / "__init__.py"
OUTPUT_NAME = "krstream-installer.zip"
EXCLUDE_DIRS = {"__pycache__", "tests"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".DS_Store"}
FIXED_TIME = (2020, 1, 1, 0, 0, 0)

# MS-DOS attributes: what a plain zip on any platform carries.
FILE_ATTRIBUTE_DIRECTORY = 0x10
FILE_ATTRIBUTE_ARCHIVE = 0x20


def manifest() -> ElementTree.Element:
    return ElementTree.parse(ADDON_DIR / "addon.xml").getroot()


def addon_version() -> str:
    version = manifest().get("version")
    if not version:
        raise SystemExit("addon.xml has no version")
    return version


def module_version() -> str:
    match = re.search(r'__version__ = "([^"]+)"', INIT_FILE.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("krstream/__init__.py has no __version__")
    return match.group(1)


def collect() -> list[Path]:
    """Every file of the add-on, minus bytecode and the test tree."""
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


def _entry(name: str, *, directory: bool) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
    info.create_system = 0  # MS-DOS: a plain zip every extractor understands
    info.create_version = 20
    info.extract_version = 20
    if directory:
        info.compress_type = zipfile.ZIP_STORED
        info.external_attr = FILE_ATTRIBUTE_DIRECTORY
    else:
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = FILE_ATTRIBUTE_ARCHIVE
    return info


def _directories(paths: list[str]) -> list[str]:
    """Every folder the archive must declare, top-level first."""
    folders = {ADDON_ID + "/"}
    for path in paths:
        parts = path.split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            folders.add("/".join(parts[:depth]) + "/")
    return sorted(folders)


def build(out_dir: Path) -> Path:
    version = addon_version()
    if version != module_version():
        raise SystemExit(f"addon.xml says {version}, krstream/__init__.py says {module_version()}")
    root = manifest()
    if root.get("id") != ADDON_ID or root.get("name") != ADDON_NAME:
        raise SystemExit(f"addon.xml must declare {ADDON_ID} named {ADDON_NAME}")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / OUTPUT_NAME
    files = collect()
    license_file = REPO_ROOT / "LICENSE"
    if license_file.exists():
        files = [*files, Path("LICENSE.txt")]
    with tempfile.TemporaryDirectory(prefix="krstream-addon-") as scratch:
        staging = Path(scratch) / ADDON_ID
        staging.mkdir(parents=True)
        for relative in files:
            destination = staging / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            source = license_file if relative.name == "LICENSE.txt" else ADDON_DIR / relative
            shutil.copy2(source, destination)
        members = {f"{ADDON_ID}/{relative.as_posix()}": relative for relative in files}
        if target.exists():
            target.unlink()
        with zipfile.ZipFile(target, "w") as archive:
            for folder in _directories(list(members)):
                archive.writestr(_entry(folder, directory=True), b"")
            for member in sorted(members, key=str.lower):
                archive.writestr(
                    _entry(member, directory=False), (staging / members[member]).read_bytes()
                )
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(REPO_ROOT / "dist"), help="output directory")
    arguments = parser.parse_args(argv)
    target = build(Path(arguments.out).resolve())
    print(f"built {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
