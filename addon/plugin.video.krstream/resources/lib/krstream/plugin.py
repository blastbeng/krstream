"""The Kodi side: menus, list items and the click that asks the backend to resolve.

Only xbmc, xbmcgui, xbmcplugin, xbmcaddon, xbmcvfs and requests are used, so the same zip runs on
LibreELEC and Android. Nothing here knows how a source works: that is the backend's job.
"""

from __future__ import annotations

import sys
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from krstream import __version__, views
from krstream.api import ApiError, Client
from krstream.state import Cursor

ADDON_ID = "plugin.video.krstream"
NEW_WINDOW_DAYS = 7


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _default_since() -> str:
    moment = datetime.now(UTC) - timedelta(days=NEW_WINDOW_DAYS)
    return moment.replace(microsecond=0).isoformat()


def _with_headers(url: str, headers: dict) -> str:
    """Kodi's ffmpeg input accepts ``url|Header=value&Header=value`` for a direct stream."""
    pairs = [
        f"{key}={value}"
        for key, value in sorted((headers or {}).items())
        if isinstance(key, str) and isinstance(value, str) and value
    ]
    return url if not pairs else url + "|" + "&".join(pairs)


def _profile_path(addon) -> str:
    raw = addon.getAddonInfo("profile")
    try:
        return xbmcvfs.translatePath(raw)
    except AttributeError:  # very old Kodi exposed it on xbmc
        return xbmc.translatePath(raw)


class Plugin:
    def __init__(self, handle, base_url, params, *, addon=None, client=None, cursor=None) -> None:
        self.handle = int(handle)
        self.base_url = base_url
        self.params = params
        self.addon = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
        self._client = client
        self._cursor = cursor

    # -- settings and services --------------------------------------------

    @property
    def client(self) -> Client:
        if self._client is None:
            try:
                cache_ttl = int(self._setting("cache_ttl", "300") or 300)
            except (TypeError, ValueError):
                cache_ttl = 300
            self._client = Client(
                self._setting("backend_url"),
                self._setting("api_token"),
                cache_ttl=cache_ttl,
            )
        return self._client

    @property
    def cursor(self) -> Cursor:
        if self._cursor is None:
            self._cursor = Cursor(_profile_path(self.addon))
        return self._cursor

    def _setting(self, key: str, default: str = "") -> str:
        value = self.addon.getSetting(key)
        return default if value is None else value

    def _page_size(self, default: int = 50) -> int:
        try:
            value = int(self._setting("page_size", str(default)) or default)
        except (TypeError, ValueError):
            value = default
        return max(1, min(500, value))

    # -- routing -----------------------------------------------------------

    def run(self) -> None:
        handlers = {
            "": self.root,
            "new": self.show_new,
            "categories": self.show_categories,
            "series": self.show_series,
            "episodes": self.show_episodes,
            "search": self.show_search,
            "sources": self.show_sources,
            "settings": self.open_settings,
            "play": self.play,
        }
        action = self.params.get("action", "")
        handler = handlers.get(action)
        if handler is None:
            self._notify(30024)
            xbmcplugin.endOfDirectory(self.handle, succeeded=False, cacheToDisc=False)
            return
        try:
            handler()
        except ApiError as error:
            self._api_error(error)
            if action != "play":
                xbmcplugin.endOfDirectory(self.handle, succeeded=False, cacheToDisc=False)

    # -- menus -------------------------------------------------------------

    def root(self) -> None:
        rows = [
            views.Row(label=self._string(30001), params={"action": "new"}),
            views.Row(label=self._string(30002), params={"action": "categories"}),
            views.Row(label=self._string(30003), params={"action": "search"}),
            views.Row(label=self._string(30004), params={"action": "sources"}),
            views.Row(label=self._string(30005), params={"action": "settings"}),
        ]
        last_visit = self.cursor.get("last_visit")
        if last_visit:
            rows[0].info["plot"] = self._string(30036) % last_visit
        self._end(rows)

    def open_settings(self) -> None:
        xbmc.executebuiltin(f"Addon.OpenSettings({ADDON_ID})")
        self._client = None
        self.root()

    def show_new(self) -> None:
        since = self.cursor.get("new_since") or _default_since()
        payload = self.client.new(since=since, limit=self._page_size())
        rows = views.new_rows(payload)
        self.cursor.set(new_since=_now_iso(), last_visit=_now_iso())
        if not rows:
            self._notify(30006)
        self._end(rows, content="episodes")

    def show_categories(self) -> None:
        rows = views.category_rows(self.client.categories())
        if not rows:
            self._notify(30034)
        self._end(rows)

    def show_series(self) -> None:
        category = self.params.get("category") or None
        source = self.params.get("source") or None
        rows = views.series_rows(self.client.series(category=category, source=source))
        self._end(rows, content="tvshows")

    def show_episodes(self) -> None:
        series_id = self.params.get("series_id", "")
        source = self.params.get("source") or None
        if not series_id:
            self._notify(30024)
            self._end([])
            return
        rows = views.episode_rows(
            self.client.episodes(series_id, source=source), source=source or ""
        )
        self._end(rows, content="episodes")

    def show_search(self) -> None:
        query = (self.params.get("q") or "").strip()
        if not query:
            keyboard = xbmc.Keyboard("", self._string(30020))
            keyboard.doModal()
            if not keyboard.isConfirmed():
                self._notify(30021)
                self._end([])
                return
            query = keyboard.getText().strip()
        if not query:
            self._end([])
            return
        rows = views.search_rows(self.client.search(query, limit=self._page_size()))
        if not rows:
            self._notify(30009)
        self._end(rows, content="videos")

    def show_sources(self) -> None:
        rows = views.source_rows(self.client.health())
        if not rows:
            self._notify(30035)
        self._end(rows)

    # -- the click ---------------------------------------------------------

    def play(self) -> None:
        source = self.params.get("source", "")
        item_id = self.params.get("id", "")
        try:
            payload = self.client.resolve(source, item_id)
        except ApiError as error:
            self._api_error(error)
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        if payload.get("drm"):
            self._notify(30029)
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        url = payload.get("url") if isinstance(payload.get("url"), str) else ""
        if not url:
            self._notify(30031)
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())
            return
        item = xbmcgui.ListItem(path=_with_headers(url, payload.get("headers") or {}))
        item.setProperty("IsPlayable", "true")
        title = self.params.get("title")
        if title:
            item.setInfo("video", {"title": title})
        self._log(f"resolve ok for {source} ({item_id})")
        xbmcplugin.setResolvedUrl(self.handle, True, item)

    # -- rendering ---------------------------------------------------------

    def _url(self, **params) -> str:
        clean = {key: value for key, value in params.items() if value not in (None, "")}
        return self.base_url + "?" + urlencode(clean) if clean else self.base_url

    def _end(self, rows, *, content: str | None = None) -> None:
        items = []
        for row in rows:
            item = xbmcgui.ListItem(label=row.label)
            if row.art:
                item.setArt(row.art)
            self._apply_info(item, row.info)
            if row.playable:
                item.setProperty("IsPlayable", "true")
                target = self._url(**row.params)
                items.append((target, item, False))
            elif row.params:
                items.append((self._url(**row.params), item, True))
            else:
                # An informational row (a source and its health): listed, not clickable.
                items.append(("", item, False))
        self._log(
            "listing {} -> {} item(s)".format(self.params.get("action") or "root", len(items))
        )
        xbmcplugin.addDirectoryItems(self.handle, items, len(items))
        if content:
            xbmcplugin.setContent(self.handle, content)
        xbmcplugin.addSortMethod(self.handle, xbmcplugin.SORT_METHOD_UNSORTED)
        xbmcplugin.endOfDirectory(self.handle, succeeded=True, cacheToDisc=False)

    @staticmethod
    def _apply_info(item, info: dict) -> None:
        if not info:
            return
        setters = {
            "title": "setTitle",
            "plot": "setPlot",
            "mediatype": "setMediaType",
            "episode": "setEpisode",
            "aired": "setAired",
        }
        try:
            tag = item.getVideoInfoTag()
        except AttributeError:
            tag = None
        for key, setter in setters.items():
            if key not in info:
                continue
            value = info[key]
            if tag is not None and hasattr(tag, setter):
                getattr(tag, setter)(value)
            elif hasattr(item, "setInfo"):
                item.setInfo("video", {key: value})

    # -- messages ----------------------------------------------------------

    def _string(self, number: int) -> str:
        try:
            text = self.addon.getLocalizedString(number)
        except Exception:  # noqa: BLE001 - a broken translation must not break the menu
            text = ""
        return text or str(number)

    def _notify(self, number: int, *args) -> None:
        text = self._string(number)
        if args:
            with suppress(TypeError):
                text = text % args
        try:
            xbmcgui.Dialog().notification("krstream", text, xbmcgui.NOTIFICATION_INFO, 5000)
        except Exception:  # noqa: BLE001 - never block playback on a notification
            self._log(text, xbmc.LOGWARNING)

    def _api_error(self, error: ApiError) -> None:
        if error.kind == "unauthorized":
            self._notify(30008)
        elif error.kind == "unreachable":
            self._notify(30007)
        elif error.kind == "not-configured":
            self._notify(30025)
        elif error.kind == "busy":
            self._notify(30023)
        elif error.kind == "http":
            self._notify(30022, error.status)
        else:
            self._notify(30024)
        self._log(f"api error: {error.kind} status={error.status} detail={error.detail}")

    def _log(self, message: str, level: int = xbmc.LOGINFO) -> None:
        token = self._setting("api_token")
        if token:
            message = message.replace(token, "***")
        xbmc.log(f"[krstream {__version__}] {message}", level)


def _params(query: str) -> dict[str, str]:
    return dict(parse_qsl(query[1:] if query.startswith("?") else query, keep_blank_values=True))


def main(argv=None) -> None:
    argv = list(sys.argv if argv is None else argv)
    handle = int(argv[1]) if len(argv) > 1 else -1
    base_url = (argv[0] if argv else "plugin://" + ADDON_ID).split("?", 1)[0]
    query = argv[2] if len(argv) > 2 else ""
    Plugin(handle, base_url, _params(query)).run()
