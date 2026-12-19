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
import sys
import time
from contextlib import suppress
from urllib.parse import parse_qsl, urlsplit

import xbmc
import xbmcaddon

from . import __version__, playback, probe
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
# A replacement starts where the old route died, not at the first minute: a route swap must be
# invisible to the user. Below this many seconds there is nothing worth seeking back to.
RESUME_MIN_SECONDS = 20.0
RESUME_WINDOW_SECONDS = 180.0
# A replacement is proved before the player is asked to open it: handing Kodi a dead route is its
# "Playback failed" dialog, and one per route is the loop this service used to produce. The proof
# is short, because the viewer is already looking at a stopped picture.
REPLACE_PROBE_SECONDS = 8.0
# The ladder is the backend's to end (§9.2b.1). This service keeps walking while
# /v1/playback/failed answers with routes it has not tried, and stops only on the backend's
# exhausted verdict or on an answer that brings nothing new; a swap count of its own stopped a
# chain at six while proven routes remained. MAX_ROUTES is a runaway guard for a broken answer,
# far above one click's depth plus the carriers a rescue can open (five sources at the maximum
# depth), so it can never truncate a real ladder.
MAX_ROUTES = 512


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
                self.failed = False

            def onPlayBackStarted(self):  # noqa: N802 - Kodi's own spelling
                self.stopped = False
                self.ended = False
                self.failed = False

            def onPlayBackStopped(self):  # noqa: N802 - Kodi's own spelling
                self.stopped = True

            def onPlayBackEnded(self):  # noqa: N802 - Kodi's own spelling
                self.ended = True

            def onPlayBackError(self):  # noqa: N802 - Kodi's own spelling
                # The route died under the player. This is the one "not playing" that is not the
                # user's decision, and the only one that earns a replacement after a picture.
                self.failed = True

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
        prober=None,
        item_file=None,
    ):
        self.addon = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
        self.plugin = plugin if plugin is not None else Plugin(-1, "plugin://" + ADDON_ID, {})
        self.profile = playback.profile_path(self.addon)
        self._log = log if log is not None else self.plugin._log
        self._clock = clock
        self._player_override = player
        self._watch = watch if watch is not None else _ending_watch()
        self._active_override = active
        self._prober = (
            prober
            if prober is not None
            else (lambda method, timeout=None: probe.answers(method, timeout=timeout))
        )
        self._item_file_override = item_file
        self._player_instance = None
        self._state: dict = {}
        # Where the next route must be picked up, while a replacement is being opened.
        self._resume: dict | None = None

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
        if self._playing_ours(record) is False:
            # The note names one item, the player holds another: a note left behind by a hand-over
            # that never played, or the user opening something else. Following it would re-open our
            # item under the user's film, so the note is history and nothing is touched.
            self._forget()
            return
        key = (record.get("url"), record.get("label"))
        if self._state.get("key") != key:
            # A new hand-over arrives with the previous route's verdict still set on Kodi's one
            # player object. Without clearing it, the first seconds of the new route look like a
            # dead open and the service restarts the item — a film that began again at the first
            # minute right after the previous one was stopped.
            self._arm()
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
            failed = self._watch is not None and getattr(self._watch, "failed", False)
            stopped = self._watch is not None and getattr(self._watch, "stopped", False)
            ended = self._watch is not None and getattr(self._watch, "ended", False)
            if (
                state.get("seen")
                and _speed(player) == 0
                and self._player_gone() is not True
                and not (failed or stopped or ended)
            ):
                # Paused: the player still holds the stream, and the clock starts again on resume.
                # Before the first picture a speed of 0 is not a pause — a route Kodi could not
                # open leaves the player object idle at speed 0 (measured on the box), and calling
                # that a pause is what kept a dead route on screen until the user gave up. The
                # player list is the difference: a pause still holds the item, a stop does not.
                state["moved_at"] = now
                return
            if state.get("seen"):
                # The player came up. If no picture ever advanced, this is still a dead open: the
                # demuxer refused the stream and Kodi closed it, with a stop callback either way.
                if not state.get("moved"):
                    self._replace(record, "route did not play")
                    return
                # A picture has been on screen. From here a stop is the user's decision, full
                # stop — including when Kodi also reports an error while closing the stream the
                # user just stopped (a relay's read is aborted, which ffmpeg reports as one). The
                # one "not playing" worth another route is a stream that ended far from its own
                # end: Kodi reads a truncated stream as EOF, and that is the route, not the user.
                position = state.get("position")
                total = state.get("total")
                if (
                    ended
                    and isinstance(position, (int, float))
                    and isinstance(total, (int, float))
                    and total > 0
                    and position < total - EARLY_END_SECONDS
                ):
                    self._replace(record, "route ended before the stream's own end")
                    return
                if failed and not stopped:
                    self._replace(record, "route failed under the player")
                    return
                self._forget()
                return
            # Kodi has not opened the stream yet: the hand-over is younger than its start window.
            age = now - state["since"]
            gone = self._player_gone()
            if failed and age >= DEAD_OPEN_SECONDS:
                # Kodi's own error callback before a single frame: this route did not open.
                self._replace(record, "route failed before a picture")
                return
            if (ended or stopped) and not failed:
                # A route that never showed a picture and whose player closed is a dead route,
                # not a decision of the user: Kodi raises the ended callback when the stream runs
                # out at the door and the stopped callback when it cannot open the URL at all
                # (measured on the box: a relay URL answering 428). Either way the next way to
                # play must be asked for (§11, §9.2b.1).
                self._replace(record, "route did not play")
                return
            # Kodi dropped the player at the demuxer, or the player holds nothing at all once
            # the opening has had its seconds: either way no picture is coming.
            if gone is True and age >= NO_MEDIA_SECONDS:
                self._replace(record, "route did not play")
                return
            if age < START_GRACE_SECONDS:
                return
            # The window passed and nothing ever played: the route is dead at the start, and
            # the next way to play is asked for exactly as it would be after a stall.
            self._replace(record, "route did not play")
            return
        if not state["seen"]:
            state["seen"] = True
            # The open is not the stream. Until this tick Kodi held the player without playing
            # (measured on the box: isPlaying() is False while a stream buffers), so the seconds
            # spent opening must not count as a stalled clock — on a slow CDN the first playing
            # tick used to arrive with the stall window already spent and the route was swapped
            # half a second after its first frame. The watch starts here.
            state["moved_at"] = now
            state["window_at"] = None
            state["window_position"] = None
            self._log(
                f"following playback on {playback.rung_name(record.get('label'))}",
                xbmc.LOGINFO,
            )
        if _speed(player) == 0:
            # The user paused it: nothing is wrong with the route, and the window starts again
            # from the position the stream resumes at.
            state["moved_at"] = now
            state["window_at"] = None
            state["window_position"] = None
            return
        if isinstance(position, (int, float)):
            self._resume_at(player, position)
        if isinstance(position, (int, float)) and position >= 0:
            if state["position"] != position:
                # Picture actually advanced: only then can a stop be the user's own decision.
                if position > 0:
                    if not state.get("moved"):
                        # The starvation window starts with the picture, not with the open: a
                        # proxied route needs tens of seconds before its first frame, and counting
                        # that as delivered nothing swapped a route that was playing at rate 1.
                        state["window_at"] = None
                        state["window_position"] = None
                    state["moved"] = True
                state["position"] = position
                state["moved_at"] = now
            elif not state.get("moved"):
                # The player is up with its clock still at the first second: measured on the box,
                # Kodi reports isPlaying() two seconds after the open while ffmpeg spends the
                # better part of a minute reading a CDN's index, and the picture has not begun.
                # The stall clock starts with the picture; until then only the start window
                # judges the route, and calling a zero clock a stop killed a route that would
                # have played half a second later.
                if now - state["since"] >= START_GRACE_SECONDS:
                    self._replace(record, "route did not play")
                    return
            elif now - state["moved_at"] >= STALL_SECONDS:
                self._replace(record, "route stopped carrying the stream")
                return
            if self._starving(state, position, now):
                self._replace(record, "route is starving")
                return
        else:
            # A player reports a negative position while it rebuilds its clock (a seek, a re-open)
            # and for a stream whose clock it does not know. Before the first picture that is
            # "cannot judge" against the stall clock; after it, a clock that never comes back is a
            # route that stopped — waiting forever is what left a dead stream frozen until the
            # user gave up.
            if state.get("moved"):
                if now - state["moved_at"] >= STALL_SECONDS:
                    self._replace(record, "route stopped carrying the stream")
                    return
            elif isinstance(position, (int, float)):
                # The player is up and its clock is unset: the stream is still opening, and only
                # the start window may call that dead.
                if now - state["since"] >= START_GRACE_SECONDS:
                    self._replace(record, "route did not play")
                    return
            else:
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
        if not state.get("moved"):
            # Nothing is being delivered yet because the picture has not begun: the start window
            # is the only judge before the first frame, and it is the caller's. Measuring from the
            # open called a route starving after 40 s of buffering — before its own first frame.
            return False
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
        swaps = record.get("replaces")
        swaps = swaps + 1 if isinstance(swaps, int) else 1
        self._log(
            f"route stopped after playing: {playback.rung_name(label)} ({reason}, swap {swaps})",
            xbmc.LOGWARNING,
        )
        if len(tried) >= MAX_ROUTES:
            # Only a broken answer gets here: a real ladder is bounded by the backend's own depth
            # and by the carriers a rescue may open, and ends with its exhausted verdict.
            self._give_up(tried)
            return
        method = self._next_route(record, tried, reason)
        if method is None:
            return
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
        resume = self._resume_point(record)
        replacement = {
            **record,
            "url": method.get("url"),
            "method": method,
            "label": _method_label(method),
            "tried": tried,
            "replaces": swaps,
            "resume_at": resume,
        }
        # The proof above takes seconds, and the viewer can stop the item while it runs: the note
        # is read again before anything is handed over, and a stop wins over the replacement.
        current = playback.read_record(self.profile)
        if current is None or current.get("url") != record.get("url"):
            self._forget()
            return
        playback.write_record(self.profile, replacement)
        self._state = {}
        # A route that dies mid-play is replaced under the same picture: the new route is opened
        # and then seeked to where the old one stopped, so the swap is invisible instead of
        # starting the film again from the first minute.
        self._resume = (
            {"target": resume, "until": self._clock() + RESUME_WINDOW_SECONDS}
            if resume is not None
            else None
        )
        # The previous route's verdict belongs to the previous route: Kodi's player is one object
        # for the whole session, so it is cleared before the next route is handed over.
        self._arm()
        player.play(item.getPath(), item)
        self._log(
            f"handed over the next way to play: {playback.rung_name(replacement['label'])}",
            xbmc.LOGINFO,
        )

    def _next_route(self, record: dict, tried: list[str], reason: str) -> dict | None:
        """The first way to play that answers, walking the answer and asking for more.

        Kodi shows its "Playback failed" dialog for every dead route it is asked to open, so a dead
        route is never handed over: the proof happens here, exactly as the click's does. When
        nothing answers, the message names what was tried instead of putting another dialog on
        screen.
        """
        source = record.get("source", "")
        item_id = record.get("id", "")
        label = record.get("label") if isinstance(record.get("label"), str) else ""
        seen: set[tuple[str, str]] = set()
        answer: dict | None = None
        while True:
            if answer is None:
                try:
                    answer = self.plugin.client.playback_failed(
                        source,
                        item_id,
                        method_tried=label,
                        tried=tried,
                        error=reason,
                        origin_source=str(record.get("origin") or ""),
                    )
                except ApiError as error:
                    self._log(f"next route not asked: {error.kind}", xbmc.LOGWARNING)
                    self._give_up(tried)
                    return None
                if answer.get("exhausted"):
                    self._give_up(answer.get("tried") or tried)
                    return None
                # Rung (i): the service may answer for another source carrying the same title.
                # The rest of this playback continues on that source, named, from its own first
                # route — the failed source is not asked again (§9.2b.1).
                other = answer.get("source")
                new_id = answer.get("id")
                if (
                    isinstance(other, str)
                    and other
                    and other != source
                    and isinstance(new_id, str)
                    and new_id
                ):
                    record.setdefault("origin", source)
                    source, item_id = other, new_id
                    record["source"], record["id"] = source, item_id
                    tried.clear()
                    seen.clear()
                    self._log(f"last resort: playing {item_id} from {source}", xbmc.LOGINFO)
                    self.plugin._notify(30120, answer.get("source_name") or source)
            methods = _methods(answer)
            answer = None
            if not methods:
                self._give_up(tried)
                return None
            progressed = False
            for method in methods:
                candidate = (str(method.get("url")), _method_label(method))
                if candidate in seen:
                    continue
                seen.add(candidate)
                candidate_label = candidate[1]
                if candidate_label in tried:
                    continue
                progressed = True
                budget = max(REPLACE_PROBE_SECONDS, probe.timeout_for(method))
                if self._prober(method, timeout=budget):
                    return method
                tried.append(candidate_label)
                self._log(f"route refused: {playback.rung_name(candidate_label)}", xbmc.LOGWARNING)
            if not progressed:
                # The answer brought nothing this service has not already refused: the backend
                # has no further route for this content, and asking again would repeat itself.
                self._give_up(tried)
                return None

    def _resume_point(self, record: dict) -> float | None:
        """Where the next route must pick up, or ``None`` when there is nothing to continue.

        A chain of swaps keeps the point the first stop recorded: by the second swap the player
        never carried a picture, so its own clock says nothing.
        """
        position = record.get("resume_at")
        if not isinstance(position, (int, float)):
            position = self._state.get("position")
        total = (
            record.get("total")
            if isinstance(record.get("total"), (int, float))
            else self._state.get("total")
        )
        if not isinstance(position, (int, float)) or position < RESUME_MIN_SECONDS:
            return None
        if isinstance(total, (int, float)) and total > 0 and position > total - RESUME_MIN_SECONDS:
            return None  # essentially at the end: let it finish, do not seek back
        return float(position)

    def _resume_at(self, player, position: float) -> None:
        """Seek a freshly opened replacement to the point the previous route reached."""
        job = self._resume
        if job is None:
            return
        if self._clock() > job.get("until", 0):
            self._resume = None
            return
        target = job.get("target")
        if not isinstance(target, (int, float)):
            self._resume = None
            return
        if position <= 0:
            # The new route has not put a clock on screen yet: seeking now is a no-op Kodi does
            # not repeat, so the seek waits for the first second of real picture.
            return
        if position >= target - 5:
            self._resume = None
            return
        seek = getattr(player, "seekTime", None)
        if seek is None:
            self._resume = None
            return
        try:
            seek(float(target))
            self._log(f"resumed the stream at {int(target)}s on the new route", xbmc.LOGINFO)
        except Exception:  # noqa: BLE001 - a seek that fails is not worth another route
            self._log("could not resume on the new route", xbmc.LOGWARNING)
        self._resume = None

    def _give_up(self, tried: list[str]) -> None:
        labels = ", ".join(
            playback.rung_name(label) for label in tried if isinstance(label, str) and label
        )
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
            self._watch.failed = False

    def _forget(self) -> None:
        playback.clear_record(self.profile)
        self._state = {}
        self._resume = None

    # -- Kodi's own interface ---------------------------------------------

    def _playing_ours(self, record: dict) -> bool | None:
        """Whether the player holds the item the note names; ``None`` when this build cannot say.

        A note outlives a failed hand-over, and Kodi's player is one object for the whole session:
        without this check the service would follow whatever is playing and, at its stop, reopen
        our item under the user's film. The player's own file is the witness — the plugin path it
        was asked for, or the relay address a replacement handed over.
        """
        if self._item_file_override is not None:
            try:
                file = self._item_file_override()
            except Exception:  # noqa: BLE001 - a check that cannot answer has no verdict
                return None
        else:
            file = self._item_file()
        if file is None:
            return None
        if not file:
            # Nothing plays; whether the note is stale is decided by the tick's own windows.
            return None
        stream = record.get("url") if isinstance(record.get("url"), str) else ""
        head = file.split("|", 1)[0]
        if stream and head == stream:
            return True
        if head.startswith("plugin://" + ADDON_ID):
            params = dict(parse_qsl(urlsplit(head).query))
            return (
                params.get("action") == "play"
                and params.get("source") == record.get("source")
                and params.get("id") == record.get("id")
            )
        return False

    def _item_file(self) -> str | None:
        """The file the active player holds, ``""`` when no player is active, ``None`` if unknown."""
        runner = getattr(xbmc, "executeJSONRPC", None)
        if runner is None:
            return None
        try:
            answer = json.loads(
                runner('{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}')
            )
            players = answer.get("result") if isinstance(answer, dict) else None
            if not isinstance(players, list):
                return None
            if not players:
                return ""
            first = players[0] if isinstance(players[0], dict) else {}
            body = json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "Player.GetItem",
                    "params": {"playerid": first.get("playerid"), "properties": ["file"]},
                }
            )
            held = json.loads(runner(body))
            item = (held.get("result") or {}).get("item") if isinstance(held, dict) else None
            value = item.get("file") if isinstance(item, dict) else None
            return value if isinstance(value, str) else None
        except Exception:  # noqa: BLE001 - a player list that cannot be read has no verdict
            return None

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


def _reload_service_module():
    """Import the service again from the files the on-start update just wrote.

    Kodi keeps this process for the whole session and Python does not re-read an imported module,
    so without this the service would keep the previous version until the next Kodi restart while
    the plugin already runs the new one (§11). Dropping the package's modules from ``sys.modules``
    and importing the service again reads the new tree; the caller runs the fresh PlaybackService.
    """
    import importlib

    package = __package__ or "krstream"
    prefix = package + "."
    for name in [item for item in list(sys.modules) if item == package or item.startswith(prefix)]:
        sys.modules.pop(name, None)
    importlib.invalidate_caches()
    return importlib.import_module(prefix + "service")


def _fresh_service(outcome, *, reloader=None):
    """The reloaded service module after an installed update, or ``None`` when nothing changed.

    A failed reload is logged and the already loaded service goes on: a broken update must never
    cost the playback service.
    """
    if outcome is None or not getattr(outcome, "installed", False):
        return None
    reload_service = reloader or _reload_service_module
    try:
        module = reload_service()
    except Exception as error:  # noqa: BLE001 - the running service is the fallback
        xbmc.log(f"[krstream] self-update: service reload failed: {error!r}", xbmc.LOGWARNING)
        return None
    version = getattr(module, "__version__", "") or getattr(outcome, "version", "")
    xbmc.log(f"[krstream] self-update: playback service running {version}", xbmc.LOGINFO)
    return module


def main() -> None:
    # Kodi starts this service once per session (``start="login|startup"``), which is the moment
    # the add-on checks for a new release without being opened. The check never raises: a playback
    # service must start even with no network.
    addon = xbmcaddon.Addon(ADDON_ID)
    xbmc.log(f"[krstream {__version__}] playback service starting", xbmc.LOGINFO)
    outcome = check_for_update(addon)
    fresh = _fresh_service(outcome)
    if fresh is not None:
        fresh.PlaybackService(addon=addon).run()
        return
    PlaybackService(addon=addon).run()


if __name__ == "__main__":
    main()
