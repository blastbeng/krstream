#!/usr/bin/env python3
"""Write one version number into every place that carries it, and nothing else.

The changelog entry is written by hand: this script only keeps the three technical places in step, so a
release never ships a manifest that disagrees with the code it packages. The installer manifest takes
its version from the add-on manifest at build time, so it is not stamped separately.
``scripts/check_versions.py`` then proves the changelogs name the same version.

    python3 scripts/bump_version.py 0.21.9
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "addon" / "plugin.video.krstream"
MANIFESTS = (PLUGIN_DIR / "addon.xml",)
MODULES = (
    PLUGIN_DIR / "resources" / "lib" / "krstream" / "__init__.py",
    REPO_ROOT / "backend" / "krstream" / "__init__.py",
)
MODULE_VERSION = re.compile(r'__version__ = "[^"]+"')
# The root element only: an XML declaration also carries version="1.0".
MANIFEST_VERSION = re.compile(r'^<addon\b[^>]*\bversion="[^"]+"', re.MULTILINE)
SEMVER = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def rewrite(path: Path, pattern: re.Pattern[str], replacement: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated, count = pattern.subn(replacement, text, count=1)
    if count != 1:
        raise SystemExit(f"no version to replace in {path.relative_to(REPO_ROOT)}")
    path.write_text(updated, encoding="utf-8")


def bumped_manifest(match: re.Match[str], version: str) -> str:
    return re.sub(r'version="[^"]+"', f'version="{version}"', match.group(0), count=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="write the version number everywhere")
    parser.add_argument("version", help="the new version, e.g. 0.21.9")
    arguments = parser.parse_args(argv)
    if not SEMVER.match(arguments.version):
        raise SystemExit(f"{arguments.version} is not a plain x.y.z version")
    for path in MANIFESTS:
        text = path.read_text(encoding="utf-8")
        updated, count = MANIFEST_VERSION.subn(
            lambda match: bumped_manifest(match, arguments.version), text, count=1
        )
        if count != 1:
            raise SystemExit(f"no version to replace in {path.relative_to(REPO_ROOT)}")
        path.write_text(updated, encoding="utf-8")
    for path in MODULES:
        rewrite(path, MODULE_VERSION, f'__version__ = "{arguments.version}"')
    print(f"version {arguments.version} written to {len(MANIFESTS) + len(MODULES)} files")
    print("now add the changelog entry in CHANGELOG.md, CHANGELOG.ko.md and CHANGELOG.it.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
