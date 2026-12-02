#!/usr/bin/env python3
"""Fail when a document has no Korean and Italian counterpart.

English is the default: ``docs/en/x.md`` is published as ``docs/ko/x.md`` and ``docs/it/x.md``, and
the three root documents (README, CHANGELOG, CONTRIBUTING) carry ``.ko.md`` and ``.it.md`` twins. A
translation that is missing is a documented feature a third of the readers cannot read, so CI refuses
the build instead of shipping it.

    python3 scripts/check_docs.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS = REPO_ROOT / "docs"
LANGUAGES = ("ko", "it")
ROOT_DOCUMENTS = ("README", "CHANGELOG", "CONTRIBUTING")


def missing_docs() -> list[str]:
    missing = []
    for english in sorted((DOCS / "en").rglob("*.md")):
        relative = english.relative_to(DOCS / "en")
        for language in LANGUAGES:
            if not (DOCS / language / relative).is_file():
                missing.append(
                    f"docs/{language}/{relative.as_posix()} (for docs/en/{relative.as_posix()})"
                )
    for language in LANGUAGES:
        for translated in sorted((DOCS / language).rglob("*.md")):
            relative = translated.relative_to(DOCS / language)
            if not (DOCS / "en" / relative).is_file():
                missing.append(
                    f"docs/en/{relative.as_posix()} (for docs/{language}/{relative.as_posix()})"
                )
    for name in ROOT_DOCUMENTS:
        for language in LANGUAGES:
            twin = REPO_ROOT / f"{name}.{language}.md"
            if not twin.is_file():
                missing.append(twin.relative_to(REPO_ROOT).as_posix())
    return missing


def main() -> int:
    missing = missing_docs()
    if missing:
        print("documents with no counterpart:", file=sys.stderr)
        for path in missing:
            print(f"  {path}", file=sys.stderr)
        return 1
    count = len(list((DOCS / "en").rglob("*.md")))
    print(f"{count} documents in three languages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
