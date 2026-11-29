#!/usr/bin/env python3
"""Print one version section of CHANGELOG.md, for the release workflow.

Usage:
    python3 scripts/changelog_section.py 0.2.0 > notes.md

The section is the body of the "## [<version>]" heading, up to the next heading of the same level.
Exits non-zero when the version is missing, so a release never publishes an empty changelog.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
HEADING = re.compile(r"^##\s+\[(?P<version>[^\]]+)\]", re.MULTILINE)


def extract(text: str, version: str) -> str | None:
    headings = list(HEADING.finditer(text))
    for index, heading in enumerate(headings):
        if heading.group("version").strip() != version:
            continue
        # Skip the rest of the heading line, which carries the release date.
        start = text.find("\n", heading.end())
        start = len(text) if start == -1 else start + 1
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        body = text[start:end]
        # Drop the trailing link-reference block that belongs to the document, not to the section.
        body = re.split(r"^\[[^\]]+\]:\s+https?://", body, maxsplit=1, flags=re.MULTILINE)[0]
        return body.strip()
    return None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2

    version = argv[1].strip().lstrip("v")
    section = extract(CHANGELOG.read_text(encoding="utf-8"), version)
    if not section:
        print(f"No changelog section for version {version} in {CHANGELOG}", file=sys.stderr)
        return 1

    print(f"## krstream {version}\n")
    print(section)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
