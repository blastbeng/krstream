"""The add-on's background service: it keeps a stream playing when the route under it stops.

Kodi stops a plugin's script the moment the item is resolved, so nothing inside a click can watch
what happens next — that was measured on the box. The service runs for the whole Kodi session, reads
the hand-over note the plugin leaves (see :mod:`krstream.playback`), and follows the playback: a
stream that stops moving, or that ends far from its own end, is a route that stopped carrying it —
which is exactly what a proxy that rate-limits after a while looks like. The next way to play is
asked from the service and handed to the player, so the user never meets a frozen picture.
"""

from __future__ import annotations

import json
import time
from contextlib import suppress

import xbmc
import xbmcaddon

from . import playback
from .api import ApiError
from .plugin import ADDON_ID, Plugin, _method_label, _methods

# A position that stops moving for this long, with the player still up, is a route that stopped.
STALL_SECONDS = 25.0
# A route can also keep the player up while carrying almost nothing: a proxy that rate-limits after
# a while gives a second of picture every few seconds. Over a window, a route must deliver at least
# this share of real time, or it is starving and the next way to play is taken.
STARVE_WINDOW_SECONDS = 40.0
STARVE_RATIO = 0.5
# An end this far from the stream's own end is not an end: Kodi reads a truncated stream as EOF.
EARLY_END_SECONDS = 60.0
# A player that is open but not playing for this long is not buffering: nothing is coming.
IDLE_SECONDS = 10.0
TICK_SECONDS = 2.0
# Kodi takes tens of seconds to open a proxied stream; nothing is decided before then.
START_GRACE_SECONDS = 90.0
# A route the service hands over can be closed by Kodi before a single frame (a demuxer that cannot
# start). That is this route's own verdict, not the start window running out.
DEAD_OPEN_SECONDS = 5.0
# Kodi keeps no player at all when it could not open the item: the answer to "is there a player"
# says the route died at the door without waiting for a callback. Measured on the box: after a
# failed open Player.GetActivePlayers is empty and the player object still reports speed 0, which
# is indistinguishable from a pause unless the player is asked whether it holds anything.
NO_MEDIA_SECONDS = 20.0
MAX_WATCH_SECONDS = 6 * 3600.0


def _ending_watch():
    """A player that also reports how playback finished, or ``None`` when this build has none."""

    factory = getattr(xbmc, "Player", None)
    if factory is None:
        return None
    try:

        class _Watch(factory):  # type: ignore[misc, valid-type]
            def __init__(self):
                super().__init__()
                self.stopped = False
                self.ended = False

            def onPlayBackStarted(self):  # noqa: N802 - Kodi's own spelling
                self.stopped = False
                self.ended = False

            def onPlayBackStopped(self):  # noqa: N802 - Kodi's own spelling
                self.stopped = True

            def onPlayBackEnded(self):  # noqa: N802 - Kodi's own spelling
                self.ended = True

        return _Watch()
    except Exception:  # noqa: BLE001 - without callbacks the position watch still works
        return None


def _speed(player) -> float | None:
    """The player's speed, or ``None`` when this build does not say: 0 is a pause, not a fault."""
    getter = getattr(player, "getSpeed", None)
    if getter is None:
        return None
    try:
        value = getter()
    except Exception:  # noqa: BLE001 - a player that cannot answer has no verdict
        return None
    return float(value) if isinstance(value, (int, float)) else None


class PlaybackService:
    """Follows the hand-over in progress and replaces a route that stopped carrying the stream."""

    def __init__(
        self,
        *,
        addon=None,
        plugin=None,
        log=None,
        clock=time.monotonic,
        player=None,
        watch=None,
        active=None,
    ):
        self.addon = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
        self.plugin = plugin if plugin is not None else Plugin(-1, "plugin://" + ADDON_ID, {})
        self.profile = playback.profile_path(self.addon)
        self._log = log if log is not None else self.plugin._log
        self._clock = clock
        self._player_override = player
        self._watch = watch if watch is not None else _ending_watch()
        self._active_override = active
        self._player_instance = None
        self._state: dict = {}

    # -- the loop ----------------------------------------------------------

    def run(self, monitor=None) -> None:
        monitor = monitor if monitor is not None else xbmc.Monitor()
        # A note can outlive the session that wrote it: Kodi closed while a stream was playing.
        # Nothing is playing at startup, so the note is history, not a hand-over.
        with suppress(Exception):
            player = self._player()
            if player is None or not player.isPlaying():
                playback.clear_record(self.profile)
        while not monitor.waitForAbort(TICK_SECONDS):
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - a service must survive one bad tick
                import traceback

                self._log("playback service tick failed", xbmc.LOGERROR)
                self._log(traceback.format_exc(), xbmc.LOGERROR)

    def tick(self) -> None:
        record = playback.read_record(self.profile)
        if record is None:
            self._state = {}
            return
        player = self._player()
        if player is None or not hasattr(player, "isPlaying"):
            return
        key = (record.get("url"), record.get("label"))
        if self._state.get("key") != key:
            self._state = {
                "key": key,
                "position": None,
                "moved_at": self._clock(),
                "total": None,
                "since": self._clock(),
                "seen": False,
                "moved": False,
                "window_at": None,
                "window_position": None,
            }
            return
        state = self._state
        now = self._clock()
        if now - state["since"] > MAX_WATCH_SECONDS:
            self._forget()
            return
        try:
            playing = player.isPlaying()
            position = player.getTime() if playing and hasattr(player, "getTime") else None
        except Exception:  # noqa: BLE001 - a player that cannot answer has no verdict
            return
        if not playing:
            if state.get("seen") and _speed(player) == 0:
                # Paused: the player still holds the stream, and the clock starts again on resume.
                # Before the first picture a speed of 0 is not a pause — a route Kodi could not
                # open leaves the player object idle at speed 0 (measured on the box), and calling
                # that a pause is what kept a dead route on screen until the user gave up.
                state["moved_at"] = now
                return
            # Kodi has not opened the stream yet: the hand-over is younger than its start window.
            if not state["seen"]:
                closed = self._watch is not None and (
                    getattr(self._watch, "stopped", False) or getattr(self._watch, "ended", False)
                )
                age = now - state["since"]
                gone = self._player_gone()
                # Kodi dropped the player at the demuxer, or the player holds nothing at all once
                # the opening has had its seconds: either way no picture is coming.
                dead = (closed and age >= DEAD_OPEN_SECONDS) or (
                    gone is True and age >= NO_MEDIA_SECONDS
                )
                if dead:
                    # This route died before one frame of picture: it is dead now, not after the
                    # whole start window.
                    self._replace(record, "route did not play")
                    return
                if now - state["since"] < START_GRACE_SECONDS:
                    return
                # The window passed and nothing ever played: the route is dead at the start, and
                # the next way to play is asked for exactly as it would be after a stall.
                self._replace(record, "route did not play")
                return
            total = state.get("total")
            last = state.get("position")
            if self._watch is not None and self._watch.ended:
                self._forget()
                return
            if total and last is not None and total - last <= EARLY_END_SECONDS:
                # The stream reached (or nearly reached) its own end: finished, not broken.
                self._forget()
                return
            stopped = self._watch is not None and self._watch.stopped
            ended = self._watch is not None and self._watch.ended
            near_end = bool(total and last is not None and total - last <= EARLY_END_SECONDS)
            if ended and near_end:
                self._forget()
                return
            if stopped and state.get("moved") and now - state["moved_at"] < IDLE_SECONDS:
                # The player closed right after the picture moved: that is the user's own decision.
                self._forget()
                return
            if now - state["moved_at"] >= IDLE_SECONDS or not near_end:
                # The player is open but nothing arrives, or it closed itself far from the end.
                # A stream that dies under the player looks exactly like this — Kodi keeps the
                # player up while it buffers and says "not playing" until audio and video start,
                # which is what a rate-limited proxy leaves behind when it stops answering.
                self._replace(record, "route stopped carrying the stream")
                return
            self._forget()
        if not state["seen"]:
            state["seen"] = True
            self._log(f"following playback on {record.get('label') or 'direct'}", xbmc.LOGINFO)
        if _speed(player) == 0:
            # The user paused it: nothing is wrong with the route, and the window starts again
            # from the position the stream resumes at.
            state["moved_at"] = now
            state["window_at"] = None
            state["window_position"] = None
            return
        if isinstance(position, (int, float)) and position >= 0:
            if state["position"] != position:
                # Picture actually advanced: only then can a stop be the user's own decision.
                if position > 0:
                    state["moved"] = True
                state["position"] = position
                state["moved_at"] = now
            elif now - state["moved_at"] >= STALL_SECONDS:
                self._replace(record, "route stopped carrying the stream")
                return
            if self._starving(state, position, now):
                self._replace(record, "route is starving")
                return
        else:
            # A player reports a negative position for a stream whose clock it does not know: that
            # is "cannot judge", not a frozen picture, so the watch does not hold it against the route.
            state["moved_at"] = now
        if state["total"] is None and hasattr(player, "getTotalTime"):
            with suppress(Exception):
                total = player.getTotalTime()
                if isinstance(total, (int, float)) and total > 0:
                    state["total"] = float(total)

    def _starving(self, state: dict, position: float, now: float) -> bool:
        """Whether the route delivered too little media time over the last window.

        A frozen picture is caught by the stall watch; this catches the slower failure a
        rate-limited proxy produces — the player stays up and the clock crawls. Measured only
        after a full window, so startup and a short hiccup are not held against the route.
        """
        mark_at = state.get("window_at")
        mark_position = state.get("window_position")
        if mark_at is None or mark_position is None:
            state["window_at"] = now
            state["window_position"] = position
            return False
        elapsed = now - mark_at
        if elapsed < STARVE_WINDOW_SECONDS:
            return False
        gained = position - mark_position
        if gained < 0:
            # A seek backwards is not a verdict: measure again from here.
            state["window_at"] = now
            state["window_position"] = position
            return False
        if gained < elapsed * STARVE_RATIO:
            self._log(
                f"route delivered {gained:.1f}s of picture in {elapsed:.0f}s",
                xbmc.LOGWARNING,
            )
            return True
        state["window_at"] = now
        state["window_position"] = position
        return False

    # -- the replacement ---------------------------------------------------

    def _replace(self, record: dict, reason: str) -> None:
        tried = [label for label in record.get("tried") or [] if isinstance(label, str)]
        label = record.get("label") if isinstance(record.get("label"), str) else ""
        if label and label not in tried:
            tried.append(label)
        self._log(f"route stopped after playing: {label or 'direct'}", xbmc.LOGWARNING)
        try:
            answer = self.plugin.client.playback_failed(
                record.get("source", ""),
                record.get("id", ""),
                method_tried=label,
                tried=tried,
                error=reason,
            )
        except ApiError as error:
            self._log(f"next route not asked: {error.kind}", xbmc.LOGWARNING)
            self._give_up(tried)
            return
        if answer.get("exhausted"):
            self._give_up(answer.get("tried") or tried)
            return
        methods = _methods(answer)
        if not methods:
            self._give_up(tried)
            return
        method = methods[0]
        item, message = playback.build_item(method, title=record.get("title"))
        if item is None:
            if message is not None:
                self.plugin._notify(message)
            self._give_up(tried)
            return
        player = self._player()
        if player is None or not hasattr(player, "play"):
            self._give_up(tried)
            return
        replacement = {
            **record,
            "url": method.get("url"),
            "method": method,
            "label": _method_label(method),
            "tried": tried,
        }
        playback.write_record(self.profile, replacement)
        self._state = {}
        # The previous route's verdict belongs to the previous route: Kodi's player is one object
        # for the whole session, so it is cleared before the next route is handed over.
        self._arm()
        player.play(item.getPath(), item)
        self._log(f"handed over the next way to play: {replacement['label']}", xbmc.LOGINFO)

    def _give_up(self, tried: list[str]) -> None:
        labels = ", ".join(label for label in tried if isinstance(label, str) and label)
        self._log(f"every route failed after playing: {labels or '-'}", xbmc.LOGERROR)
        self.plugin._notify(30051, labels or "-")
        self._forget()

    def _arm(self) -> None:
        """Forget what the player said about the route before: the next one has its own verdict."""
        if self._watch is None:
            return
        with suppress(Exception):
            self._watch.stopped = False
            self._watch.ended = False

    def _forget(self) -> None:
        playback.clear_record(self.profile)
        self._state = {}

    # -- Kodi's own interface ---------------------------------------------

    def _player_gone(self) -> bool | None:
        """Whether Kodi holds no player at all, or ``None`` when this build cannot say.

        A failed open leaves the player object alive and answering speed 0, which is what a pause
        looks like; only the player list says that nothing is loaded and no picture is coming.
        """
        if self._active_override is not None:
            try:
                return not self._active_override()
            except Exception:  # noqa: BLE001 - a check that cannot answer has no verdict
                return None
        runner = getattr(xbmc, "executeJSONRPC", None)
        if runner is None:
            return None
        try:
            answer = json.loads(
                runner('{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}')
            )
        except Exception:  # noqa: BLE001 - a player list that cannot be read has no verdict
            return None
        players = answer.get("result") if isinstance(answer, dict) else None
        if not isinstance(players, list):
            return None
        return not players

    def _player(self):
        if self._player_override is not None:
            return self._player_override
        if self._player_instance is not None:
            return self._player_instance
        factory = getattr(xbmc, "Player", None)
        if factory is None:
            return None
        try:
            self._player_instance = factory()
        except Exception:  # noqa: BLE001 - no player means no verdict
            return None
        return self._player_instance


def _log_update(message: str, level: int = xbmc.LOGINFO) -> None:
    xbmc.log(f"[krstream] {message}", level)


def check_for_update(addon=None):
    """One release check at Kodi's start; ``None`` when the check itself could not be built."""
    addon = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
    try:
        from .selfupdate import Updater
        from .state import Cursor

        return Updater(addon, Cursor(playback.profile_path(addon)), log=_log_update).run()
    except Exception as error:  # noqa: BLE001 - an update problem must not cost the service
        xbmc.log(f"[krstream] startup update check failed: {error!r}", xbmc.LOGERROR)
        return None


def main() -> None:
    # Kodi starts this service once per session (``start="login|startup"``), which is the moment
    # the add-on checks for a new release without being opened. The check never raises: a playback
    # service must start even with no network.
    addon = xbmcaddon.Addon(ADDON_ID)
    check_for_update(addon)
    PlaybackService(addon=addon).run()


if __name__ == "__main__":
    main()
