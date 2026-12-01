"""The proxy a source's own player needs, borrowed from Kodi for one stream and given back.

Kodi 21 has no per-item proxy for a direct stream (per-item proxy settings arrived in a later
development build), so the only place a proxy can be named for playback is the global network
setting. The service therefore hands back the source's address plus the route to reach it, and this
module sets that route before playback and puts the box's own settings back at the next run of the
add-on — Kodi gives an add-on no callback when playback ends, so the next run is the earliest
moment it can be undone.

The snapshot is kept in the same profile JSON as the cursor: if the add-on is removed while a
stream is playing, Kodi's own settings file still holds the borrowed values, which is why the
restore also runs on the first start after an interrupted session.
"""

from __future__ import annotations

import json
from contextlib import suppress
from datetime import UTC, datetime

import xbmc

SNAPSHOT_KEY = "kodi_proxy"

# The four settings that make up Kodi's global HTTP proxy, in the order they are read and written.
SETTINGS = (
    "network.usehttpproxy",
    "network.httpproxytype",
    "network.httpproxyserver",
    "network.httpproxyport",
)

# Kodi's own numbering for the proxy type: 0 is HTTP. The service only names an HTTP proxy.
PROXY_TYPE_HTTP = 0


def _iso_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class KodiProxy:
    """Applies a named route to Kodi's global proxy settings, and restores what was there before."""

    def __init__(self, cursor, *, rpc=None, log=None) -> None:
        self._cursor = cursor
        self._rpc = rpc if rpc is not None else _json_rpc
        self._log = log if log is not None else (lambda message, level=None: None)

    # -- the snapshot -------------------------------------------------------

    def saved(self) -> dict | None:
        """The settings as they were before the borrowed route, or ``None`` when nothing is owed."""
        value = self._cursor.get(SNAPSHOT_KEY)
        if not isinstance(value, dict):
            return None
        settings = value.get("settings")
        return value if isinstance(settings, dict) and settings else None

    def applied_at(self) -> str | None:
        saved = self.saved()
        return saved.get("applied_at") if saved else None

    # -- borrowing and giving back -----------------------------------------

    def apply(self, hint: dict) -> bool:
        """Set Kodi's proxy to the named route, keeping the first snapshot of the session.

        Returns whether the route was applied. A second stream in the same session re-uses the
        snapshot taken before the first one, so restoring never leaves a borrowed route behind.
        """
        host = hint.get("host") if isinstance(hint, dict) else None
        try:
            port = int(hint.get("port")) if isinstance(hint, dict) else 0
        except (TypeError, ValueError):
            port = 0
        if not isinstance(host, str) or not host or not 1 <= port <= 65535:
            return False
        if self.saved() is None:
            snapshot = {name: self._get(name) for name in SETTINGS}
            self._cursor.set(**{SNAPSHOT_KEY: {"settings": snapshot, "applied_at": _iso_now()}})
        values = {
            "network.usehttpproxy": True,
            "network.httpproxytype": PROXY_TYPE_HTTP,
            "network.httpproxyserver": host,
            "network.httpproxyport": port,
        }
        written = all(self._set(name, values[name]) for name in SETTINGS)
        if not written:
            self.restore()
            return False
        self._log(f"proxy handed to the player: {host}:{port}")
        return True

    def restore(self) -> bool:
        """Put the box's own proxy settings back. Safe to call when nothing was borrowed."""
        saved = self.saved()
        if saved is None:
            self._cursor.set(**{SNAPSHOT_KEY: None})
            return False
        settings = saved["settings"]
        for name in SETTINGS:
            if name in settings:
                self._set(name, settings[name])
        self._cursor.set(**{SNAPSHOT_KEY: None})
        self._log("Kodi's own proxy settings restored")
        return True

    # -- Kodi's own interface ----------------------------------------------

    def _get(self, setting: str):
        answer = self._rpc("Settings.GetSettingValue", {"setting": setting})
        result = answer.get("result") if isinstance(answer, dict) else None
        return result.get("value") if isinstance(result, dict) else None

    def _set(self, setting: str, value) -> bool:
        answer = self._rpc("Settings.SetSettingValue", {"setting": setting, "value": value})
        return isinstance(answer, dict) and "error" not in answer


def _json_rpc(method: str, params: dict) -> dict:
    """One JSON-RPC call, over Kodi's own interface. A refusal is an answer, not an exception."""
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    try:
        raw = xbmc.executeJSONRPC(json.dumps(request))
    except Exception as error:  # noqa: BLE001 - a Kodi without the method must not break playback
        return {"error": {"message": str(error)}}
    with suppress(ValueError):
        answer = json.loads(raw)
        if isinstance(answer, dict):
            return answer
    return {"error": {"message": "unreadable answer from Kodi"}}
