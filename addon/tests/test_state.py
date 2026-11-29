from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.state import Cursor  # noqa: E402

PROFILE = "special://profile/addon_data/plugin.video.krstream/"


def test_cursor_round_trip():
    xbmcvfs = sys.modules["xbmcvfs"]
    cursor = Cursor(PROFILE)
    assert cursor.read() == {}
    cursor.set(new_since="2026-11-29T22:00:00+00:00", last_visit="2026-11-29T22:05:00+00:00")
    stored = json.loads(xbmcvfs.FILES[cursor.path])
    assert stored["new_since"].startswith("2026-11-29")
    assert Cursor(PROFILE).get("last_visit").endswith("22:05:00+00:00")


def test_cursor_survives_a_damaged_file():
    xbmcvfs = sys.modules["xbmcvfs"]
    cursor = Cursor(PROFILE)
    xbmcvfs.FILES[cursor.path] = "{not json"
    assert cursor.read() == {}
    cursor.set(new_since="2026-11-30T00:00:00+00:00")
    assert Cursor(PROFILE).get("new_since").startswith("2026-11-30")
