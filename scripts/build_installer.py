#!/usr/bin/env python3
"""Build the one Kodi artifact: ``krstream-installer.zip``.

The zip is a small Kodi add-on with krstream's own id that carries the version-matched add-on
payload inside it, at ``resources/payload/plugin.video.krstream.zip``. On its first start it
installs that payload over its own directory and then no-ops; the installed add-on keeps itself
current by downloading this same zip from the newest release and taking only the payload out of it.
Nothing is fetched at install time, so the artifact is self-contained.

    python3 scripts/build_installer.py [--out dist]

Both zips are deterministic (fixed timestamps, sorted entries), so two runs on the same commit
produce the same bytes and CI can prove it.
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
OUTPUT_NAME = "krstream-installer.zip"
FIXED_TIME = (2020, 1, 1, 0, 0, 0)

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
    if root.get("id") != PLUGIN_ID or root.get("version") != version:
        raise SystemExit("installer/addon.xml does not name this add-on and version")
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
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for relative, _source in sorted(files, key=lambda item: item[0]):
                info = zipfile.ZipInfo(f"{PLUGIN_ID}/{relative}", date_time=FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, (staging / relative).read_bytes())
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
