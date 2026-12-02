#!/usr/bin/env python3
"""Fail when the version number disagrees anywhere it is written.

One version lives in three places, and the changelog names it in three languages: the add-on manifest,
both ``krstream/__init__.py`` files (add-on and backend) and the newest entry of ``CHANGELOG.md`` /
``CHANGELOG.ko.md`` / ``CHANGELOG.it.md``. The installer manifest carries the same version but is
templated at build time from the add-on manifest, so it is not a fourth stamp. The tag and the release
title follow the manifest. CI runs this so a half-finished bump cannot be shipped.

    python3 scripts/check_versions.py            # compare the files
    python3 scripts/check_versions.py --tag v1.2.3   # also compare the tag being released
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "addon" / "plugin.video.krstream"
MANIFESTS = (PLUGIN_DIR / "addon.xml",)
MODULES = (
    PLUGIN_DIR / "resources" / "lib" / "krstream" / "__init__.py",
    REPO_ROOT / "backend" / "krstream" / "__init__.py",
)
CHANGELOGS = tuple(
    REPO_ROOT / name for name in ("CHANGELOG.md", "CHANGELOG.ko.md", "CHANGELOG.it.md")
)
HEADING = re.compile(r"^## \[([0-9]+\.[0-9]+\.[0-9]+)\]", re.MULTILINE)
MODULE_VERSION = re.compile(r'__version__ = "([^"]+)"')


def manifest_version(path: Path) -> str:
    version = ElementTree.parse(path).getroot().get("version")
    if not version:
        raise SystemExit(f"{path.relative_to(REPO_ROOT)} has no version")
    return version


def module_version(path: Path) -> str:
    match = MODULE_VERSION.search(path.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit(f"{path.relative_to(REPO_ROOT)} has no __version__")
    return match.group(1)


def changelog_version(path: Path) -> str:
    match = HEADING.search(path.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit(f"{path.relative_to(REPO_ROOT)} has no [x.y.z] heading")
    return match.group(1)


def collected() -> dict[str, str]:
    places = {str(path.relative_to(REPO_ROOT)): manifest_version(path) for path in MANIFESTS}
    places.update({str(path.relative_to(REPO_ROOT)): module_version(path) for path in MODULES})
    places.update(
        {str(path.relative_to(REPO_ROOT)): changelog_version(path) for path in CHANGELOGS}
    )
    return places


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="check the version number agrees everywhere")
    parser.add_argument(
        "--tag",
        default=os.environ.get("GITHUB_REF_NAME")
        if os.environ.get("GITHUB_REF_TYPE") == "tag"
        else None,
        help="a release tag (v1.2.3) that must name the same version",
    )
    arguments = parser.parse_args(argv)
    places = collected()
    versions = sorted(set(places.values()))
    if len(versions) > 1:
        print("the version number disagrees:", file=sys.stderr)
        for name, version in places.items():
            print(f"  {version}  {name}", file=sys.stderr)
        print("bump with: python3 scripts/bump_version.py <version>", file=sys.stderr)
        return 1
    version = versions[0]
    if arguments.tag:
        tag = arguments.tag[1:] if arguments.tag.startswith("v") else arguments.tag
        if tag != version:
            print(f"tag {arguments.tag} names {tag}, the tree says {version}", file=sys.stderr)
            return 1
    print(
        f"version {version} in {len(places)} places"
        + (f", tag {arguments.tag}" if arguments.tag else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
