#!/usr/bin/env python3
"""Build the one Kodi artifact: ``krstream-installer.zip``.

The zip is a small Kodi add-on with an id of its own (``plugin.video.krstream.installer``) that
carries the version-matched ``plugin.video.krstream`` add-on inside it, at
``resources/payload/plugin.video.krstream.zip``. On its first start it installs that payload beside
itself and then no-ops; the installed add-on keeps itself current by downloading this same zip from
the newest release and taking only the payload out of it. Nothing is fetched at install time, so the
artifact is self-contained.

The archive is written the way every extractor expects a directory tree: one explicit entry per
folder, then the files, with MS-DOS attributes (``create_system = 0``). Kodi's own zip reader
synthesises the folders anyway, but Windows' extractors and Kodi's installer on Windows are happier
with a conventional archive, and there is no reason to publish an unusual one. Both zips are
deterministic (fixed timestamps, sorted entries), so two runs on the same commit produce the same
bytes and CI can prove it.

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

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_addon import build as build_addon_zip  # noqa: E402  (the payload builder)

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "addon" / "plugin.video.krstream"
INSTALLER_DIR = REPO_ROOT / "installer"
PLUGIN_ID = "plugin.video.krstream"
INSTALLER_ID = "plugin.video.krstream.installer"
OUTPUT_NAME = "krstream-installer.zip"
FIXED_TIME = (2020, 1, 1, 0, 0, 0)

# MS-DOS attributes: what a plain zip on any platform carries.
FILE_ATTRIBUTE_DIRECTORY = 0x10
FILE_ATTRIBUTE_ARCHIVE = 0x20

# The modules the bootstrap imports, and nothing else: the bundled payload provides the rest.
BOOTSTRAP_MODULES = ("__init__.py", "bootstrap.py", "selfupdate.py", "state.py", "transport.py")
PAYLOAD_MEMBER = f"resources/payload/{PLUGIN_ID}.zip"

MANIFEST_VERSION = re.compile(r'(^<addon\b[^>]*\bversion=")[^"]+(")', re.MULTILINE)


def addon_version() -> str:
    version = ElementTree.parse(PLUGIN_DIR / "addon.xml").getroot().get("version")
    if not version:
        raise SystemExit("addon/plugin.video.krstream/addon.xml has no version")
    return version


def render_manifest(version: str) -> bytes:
    """The installer manifest, carrying the release version it installs."""
    text = (INSTALLER_DIR / "addon.xml").read_text(encoding="utf-8")
    updated, count = MANIFEST_VERSION.subn(
        lambda match: f"{match.group(1)}{version}{match.group(2)}", text
    )
    if count != 1:
        raise SystemExit("installer/addon.xml has no version on its <addon> root")
    root = ElementTree.fromstring(updated)
    if root.get("id") != INSTALLER_ID or root.get("version") != version:
        raise SystemExit("installer/addon.xml does not name the installer and this version")
    return updated.encode("utf-8")


def payload_zip(scratch: Path) -> bytes:
    """The complete, version-matched add-on, as the bytes the installer carries."""
    target = build_addon_zip(scratch)
    version = addon_version()
    if not target.name.endswith(f"-{version}.zip"):
        raise SystemExit(f"payload {target.name} does not match addon.xml {version}")
    return target.read_bytes()


def _staging(scratch: Path) -> list[tuple[str, Path | bytes]]:
    """Every file of the installer, as (path inside the add-on, source or bytes)."""
    files: list[tuple[str, Path | bytes]] = [
        ("addon.xml", render_manifest(addon_version())),
        ("default.py", INSTALLER_DIR / "default.py"),
        ("service.py", INSTALLER_DIR / "service.py"),
        ("icon.png", PLUGIN_DIR / "icon.png"),
        ("resources/settings.xml", PLUGIN_DIR / "resources" / "settings.xml"),
        (PAYLOAD_MEMBER, payload_zip(scratch / "payload")),
        ("LICENSE.txt", REPO_ROOT / "LICENSE"),
    ]
    lib = PLUGIN_DIR / "resources" / "lib" / "krstream"
    for name in BOOTSTRAP_MODULES:
        files.append((f"resources/lib/krstream/{name}", lib / name))
    for language in sorted((PLUGIN_DIR / "resources" / "language").iterdir()):
        for source in sorted(language.rglob("*")):
            if source.is_file() and "__pycache__" not in source.parts:
                relative = source.relative_to(PLUGIN_DIR / "resources")
                files.append((f"resources/{relative.as_posix()}", source))
    return files


def _directories(paths: list[str]) -> list[str]:
    """Every folder the archive must declare, top-level first."""
    folders = {INSTALLER_ID + "/"}
    for path in paths:
        parts = path.split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            folders.add("/".join(parts[:depth]) + "/")
    return sorted(folders)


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


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / OUTPUT_NAME
    with tempfile.TemporaryDirectory(prefix="krstream-installer-") as scratch:
        staging = Path(scratch) / "staging"
        files = _staging(Path(scratch))
        for relative, source in files:
            destination = staging / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(source, bytes):
                destination.write_bytes(source)
            else:
                shutil.copy2(source, destination)
        if target.exists():
            target.unlink()
        members = {f"{INSTALLER_ID}/{relative}": relative for relative, _source in files}
        with zipfile.ZipFile(target, "w") as archive:
            for folder in _directories(list(members)):
                archive.writestr(_entry(folder, directory=True), b"")
            for member in sorted(members, key=str.lower):
                archive.writestr(
                    _entry(member, directory=False), (staging / members[member]).read_bytes()
                )
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the krstream installer zip")
    parser.add_argument("--out", default=str(REPO_ROOT / "dist"), help="output directory")
    arguments = parser.parse_args(argv)
    target = build(Path(arguments.out).resolve())
    print(f"built {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
