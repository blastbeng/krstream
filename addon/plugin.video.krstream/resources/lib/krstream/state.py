"""The one piece of state the add-on keeps: when the catalogue was last looked at.

It lives in the add-on profile as a tiny JSON file. No database, no catalogue copy: losing this file
only costs one wider "new" feed.
"""

from __future__ import annotations

import json
from contextlib import suppress

import xbmcvfs

STATE_FILE = "state.json"


class Cursor:
    """Reads and writes the profile JSON, tolerating a missing or damaged file."""

    def __init__(self, profile_dir: str, *, name: str = STATE_FILE) -> None:
        self.path = profile_dir.rstrip("/") + "/" + name

    def read(self) -> dict:
        try:
            handle = xbmcvfs.File(self.path)
        except Exception:  # noqa: BLE001 - a missing file is a normal first run
            return {}
        try:
            raw = handle.read()
        finally:
            handle.close()
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, key: str, default=None):
        return self.read().get(key, default)

    def set(self, **values) -> dict:
        data = self.read()
        data.update(values)
        self._write(data)
        return data

    def _write(self, data: dict) -> None:
        with suppress(Exception):  # the profile directory normally exists already
            xbmcvfs.mkdirs(self.path.rsplit("/", 1)[0])
        handle = xbmcvfs.File(self.path, "w")
        try:
            handle.write(json.dumps(data, ensure_ascii=False, sort_keys=True))
        finally:
            handle.close()
