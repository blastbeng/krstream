#!/usr/bin/env python3
"""Build the one zip the Pages ``/repo`` path publishes: ``krstream-installer.zip``.

The zip is a bootstrap add-on with the same id as krstream, not the add-on itself. It carries only
the modules needed to read the current release, download it, verify its checksum and write it over
itself; the full add-on then replaces it on first run. That is why the repository path holds one
file that never goes stale, instead of a catalogue and a versioned zip per release.

    python3 scripts/build_installer.py [--out dist]

The zip is deterministic (fixed timestamps, sorted entries), so two runs on the same commit produce
the same bytes. ``index.html`` is written beside it because GitHub Pages has no directory listing:
Kodi reads that page as the source listing and finds the zip there.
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
PLUGIN_DIR = REPO_ROOT / "addon" / "plugin.video.krstream"
INSTALLER_DIR = REPO_ROOT / "installer"
PLUGIN_ID = "plugin.video.krstream"
OUTPUT_NAME = "krstream-installer.zip"
FIXED_TIME = (2020, 1, 1, 0, 0, 0)

# The modules the bootstrap imports, and nothing else: the release writes the rest on first run.
BOOTSTRAP_MODULES = ("__init__.py", "bootstrap.py", "selfupdate.py", "state.py", "transport.py")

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


def render_index(version: str) -> str:
    """A directory listing Kodi can browse: one anchor whose text equals its target."""
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            "<title>krstream installer</title>",
            "<style>",
            "body { font-family: system-ui, sans-serif; line-height: 1.55; margin: 3rem auto;"
            " max-width: 42rem; padding: 0 1rem; }",
            "code { background: #edf0f3; padding: 0.1em 0.35em; }",
            "</style>",
            "</head>",
            "<body>",
            "<h1>krstream installer</h1>",
            '<p>Language: <a href="../en/install-from-installer/">English</a> ·'
            ' <a href="../ko/install-from-installer/">한국어</a> ·'
            ' <a href="../it/install-from-installer/">Italiano</a></p>',
            "<ul>",
            f'  <li><a href="{OUTPUT_NAME}">{OUTPUT_NAME}</a> installs krstream and the add-on'
            " keeps itself current</li>",
            "</ul>",
            "<p>In Kodi add this address as a file source, open this folder and install the zip."
            " The add-on needs no other module. You are responsible for the rights to the content"
            " you access.</p>",
            "</body>",
            "</html>",
            "",
        ]
    )


def _staging() -> list[tuple[str, Path | bytes]]:
    """Every file of the installer, as (path inside the add-on, source or bytes)."""
    files: list[tuple[str, Path | bytes]] = [
        ("addon.xml", render_manifest(addon_version())),
        ("default.py", INSTALLER_DIR / "default.py"),
        ("service.py", INSTALLER_DIR / "service.py"),
        ("icon.png", PLUGIN_DIR / "icon.png"),
        ("resources/settings.xml", PLUGIN_DIR / "resources" / "settings.xml"),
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
    version = addon_version()
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / OUTPUT_NAME
    with tempfile.TemporaryDirectory(prefix="krstream-installer-") as scratch:
        staging = Path(scratch)
        files = _staging()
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
    (out_dir / "index.html").write_text(render_index(version), encoding="utf-8")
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
