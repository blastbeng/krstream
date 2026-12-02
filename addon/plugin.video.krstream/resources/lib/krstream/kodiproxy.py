"""The proxy a source's own player needs, borrowed for one stream and given back.

Kodi 21 has no per-item proxy for a direct stream (per-item proxy settings arrived in a later
development build), so a route can only be named for the whole player. The service therefore hands
back the source's address plus the route to reach it, and this module applies that route before
playback and puts the box's own values back at the next run of the add-on — Kodi gives an add-on no
callback when playback ends, so the next run is the earliest moment it can be undone.

A route is written in two places, because Kodi uses two different network stacks for one stream.
Kodi's own HTTP layer (the playlist probe) reads the global network settings; ffmpeg, which is what
actually demuxes and plays an HLS stream inside Kodi, does not read them at all and takes its proxy
from ``http_proxy`` in the process environment. Measured on Kodi 21.3: with only the settings
borrowed, the playlists came back through the route and the player then failed to open the media
(``OpenDemuxStream - Error creating demuxer``); with the same route in ``http_proxy`` the stream
played. So both are borrowed, and both are given back from the same snapshot.

The snapshot is kept in the same profile JSON as the cursor: if the add-on is removed while a
stream is playing, Kodi's own settings file still holds the borrowed values, which is why the
restore also runs on the first start after an interrupted session.
"""

from __future__ import annotations

import json
from contextlib import suppress
from datetime import datetime, timezone
from os import environ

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

# What ffmpeg reads, in the names it reads. Only the lower-case pair is written: it is the one
# ffmpeg resolves, and it is what the same process's other network users will see while a stream
# plays — which is why the add-on's own client ignores the environment entirely.
ENV_NAMES = ("http_proxy", "https_proxy")


def _iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _same(left, right) -> bool:
    """Whether Kodi is holding the value we meant to put there.

    The four settings do not come back in one type: the switch is a boolean, the type and the port
    are numbers, the server is a string. Comparing their text would call ``True`` and ``"true"``
    different, so booleans are compared as booleans and everything else as trimmed text.
    """
    if isinstance(left, bool) or isinstance(right, bool):
        return bool(left) is bool(right)
    return str(left).strip().lower() == str(right).strip().lower()


class KodiProxy:
    """Applies a named route to Kodi's proxy settings and environment, and gives both back."""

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
            environment = {name: environ.get(name) for name in ENV_NAMES}
            self._cursor.set(
                **{
                    SNAPSHOT_KEY: {
                        "settings": snapshot,
                        "environment": environment,
                        "applied_at": _iso_now(),
                    }
                }
            )
        values = {
            "network.usehttpproxy": True,
            "network.httpproxytype": PROXY_TYPE_HTTP,
            "network.httpproxyserver": host,
            "network.httpproxyport": port,
        }
        written = all(self._set(name, values[name]) for name in SETTINGS)
        # A write Kodi accepts but does not hold is not a borrowed route: the player would still go
        # out on the box's own proxy while the snapshot says a route is owed. Read it back.
        if written and not all(_same(self._get(name), values[name]) for name in SETTINGS):
            self._log("Kodi did not hold the route it accepted; nothing borrowed", 2)
            written = False
        if not written:
            self.restore()
            return False
        self._set_environment(f"http://{host}:{port}")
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
        self._restore_environment(saved.get("environment") or {})
        # Only a read-back that agrees settles the debt. A restore Kodi accepted and then dropped
        # would leave the box on a third-party route while the file says nothing is owed — the one
        # state from which the next session could mistake a borrowed route for the box's own. The
        # snapshot stays, so the next run tries again.
        stuck = [
            name
            for name in SETTINGS
            if name in settings and not _same(self._get(name), settings[name])
        ]
        if stuck:
            self._log(f"Kodi did not take back {', '.join(stuck)}; still owed", 2)
            return False
        self._cursor.set(**{SNAPSHOT_KEY: None})
        self._log("Kodi's own proxy settings restored")
        return True

    # -- what ffmpeg reads -------------------------------------------------

    @staticmethod
    def _set_environment(address: str) -> None:
        for name in ENV_NAMES:
            environ[name] = address

    @staticmethod
    def _restore_environment(environment: dict) -> None:
        """Give the process back the environment it had: an unset variable is unset again."""
        for name in ENV_NAMES:
            if name not in environment:
                continue
            value = environment[name]
            if value is None:
                environ.pop(name, None)
            else:
                environ[name] = value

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
