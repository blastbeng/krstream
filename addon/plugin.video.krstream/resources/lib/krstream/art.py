"""The add-on's own menu art: bundled PNGs that ship inside the zip.

Catalogue art is not here and never will be: a poster is the source's own URL handed to Kodi
untouched (§9.2a). What this module resolves is the add-on's navigation icons — the little picture
beside News, Channels, a category, a retry row — which belong to the add-on the way ``icon.png``
does and travel inside the package.

A name with no file behind it resolves to an empty string, so a row with a typo in its icon name is
still a working row without art rather than a broken screen.
"""

from __future__ import annotations

from pathlib import Path

# This module lives in resources/lib/krstream/; the icons sit in resources/media/.
MEDIA_DIR = Path(__file__).resolve().parents[2] / "media"


def path(name: str) -> str:
    """The absolute path of one bundled icon, or empty when there is no such file."""
    if not name:
        return ""
    icon = MEDIA_DIR / f"{name}.png"
    return str(icon) if icon.is_file() else ""
