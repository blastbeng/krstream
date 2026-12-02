"""The Kodi side: menus, list items and the click that asks the backend to resolve.

Only the Kodi modules and the Python standard library are used, so the same zip runs on LibreELEC
and Android with no external module to install. Nothing here knows how a source works: that is the
backend's job.
"""

from __future__ import annotations

import sys
import time
from contextlib import suppress
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from krstream import __version__, i18n, probe, views
from krstream.api import ApiError, Client
from krstream.kodiproxy import KodiProxy
from krstream.selfupdate import Updater
from krstream.state import Cursor

ADDON_ID = "plugin.video.krstream"

# Kodi's own interface for a DRM stream, so the names below are not ours to invent: the manifest is
# handed to inputstream.adaptive, which asks for the licence itself. The backend never proxies DRM.
INPUTSTREAM = "inputstream.adaptive"
# ``license_key`` is "<license url>|<headers for the licence request>|<challenge>|<response type>",
# and the challenge placeholder is what inputstream.adaptive fills in with the CDM's own data.
LICENSE_KEY_FORMAT = "{}|{}|R{{SSM}}|"
MANIFEST_TYPES = {".m3u8": "hls", ".mpd": "mpd", ".ism": "smooth"}

# How long the add-on watches for the player to start before calling a handed-off route failed. A
# route through a proxy opens the stream in ten to twenty seconds on the box, so a short window
# would call a working route dead and spend its good name on a false report.
PLAYBACK_WATCH_SECONDS = 20.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _header_pairs(headers: dict, *, encode: bool = False) -> str:
    """The ``Key=value&Key2=value2`` form, in a stable order so a cached answer looks the same."""
    pairs = [
        f"{key}={quote_plus(value) if encode else value}"
        for key, value in sorted((headers or {}).items())
        if isinstance(key, str) and isinstance(value, str) and value
    ]
    return "&".join(pairs)


def _with_headers(url: str, headers: dict) -> str:
    """Kodi's ffmpeg input accepts ``url|Header=value&Header=value`` for a direct stream."""
    pairs = _header_pairs(headers)
    return url if not pairs else url + "|" + pairs


def _manifest_type(url: str, declared: str | None) -> str | None:
    """Which manifest Kodi is being handed: the payload decides, the extension is the fallback."""
    if declared:
        return declared
    path = urlsplit(url).path.lower()
    for suffix, kind in MANIFEST_TYPES.items():
        if path.endswith(suffix):
            return kind
    return None


def _drm_fields(drm: dict) -> tuple[str, str, dict, str | None]:
    """Licence address, key system, extra licence headers and manifest type, as the payload gives them."""
    license_url = drm.get("license_url") if isinstance(drm.get("license_url"), str) else ""
    keysystem = drm.get("keysystem") if isinstance(drm.get("keysystem"), str) else ""
    license_headers = (
        drm.get("license_headers") if isinstance(drm.get("license_headers"), dict) else {}
    )
    declared = drm.get("manifest_type") if isinstance(drm.get("manifest_type"), str) else None
    return license_url, keysystem, license_headers, declared


def _subtitle_paths(subtitles) -> list[str]:
    """Subtitle addresses the backend handed over, in the order it listed them."""
    paths: list[str] = []
    for subtitle in subtitles or []:
        if not isinstance(subtitle, dict):
            continue
        url = subtitle.get("url")
        if isinstance(url, str) and url:
            paths.append(url)
    return paths


def _route_key(payload: dict) -> tuple[str, str, str]:
    """What tells one handed-over route from another: the address and the proxy it travels through."""
    hint = payload.get("proxy") if isinstance(payload.get("proxy"), dict) else {}
    url = payload.get("url") if isinstance(payload.get("url"), str) else ""
    return (url, str(hint.get("host") or ""), str(hint.get("port") or ""))


def _methods(answer) -> list[dict]:
    """The ordered ways to play an item the service answered with.

    The answer's ``methods`` list is the contract; an older service answers with a single flat
    description, which is one way to play and is treated as such.
    """
    if not isinstance(answer, dict):
        return []
    listed = answer.get("methods")
    if isinstance(listed, list):
        return [method for method in listed if isinstance(method, dict) and method.get("url")]
    return [answer] if isinstance(answer.get("url"), str) and answer.get("url") else []


def _method_label(method: dict) -> str:
    """A route named the way the service knows it, so it can be reported back as the dead one."""
    hint = method.get("proxy") if isinstance(method.get("proxy"), dict) else None
    if hint is not None:
        name = hint.get("name")
        if isinstance(name, str) and name:
            return f"proxy:{name}"
        return f"proxy:{hint.get('host')}:{hint.get('port')}"
    kind = method.get("kind")
    return kind if isinstance(kind, str) and kind else "direct"


def _profile_path(addon) -> str:
    raw = addon.getAddonInfo("profile")
    try:
        return xbmcvfs.translatePath(raw)
    except AttributeError:  # very old Kodi exposed it on xbmc
        return xbmc.translatePath(raw)


class Plugin:
    def __init__(
        self,
        handle,
        base_url,
        params,
        *,
        addon=None,
        client=None,
        cursor=None,
        updater=None,
        proxy=None,
    ) -> None:
        self.handle = int(handle)
        self.base_url = base_url
        self.params = params
        self.addon = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
        self._client = client
        self._cursor = cursor
        self._updater = updater
        self._proxy = proxy

    # -- settings and services --------------------------------------------

    @property
    def client(self) -> Client:
        if self._client is None:
            try:
                cache_ttl = int(self._setting("cache_ttl", "300") or 300)
            except (TypeError, ValueError):
                cache_ttl = 300
            # ``api_token`` is the 0.22 setting name, read directly (not through ``_setting``) so a
            # migration can see the value an upgrade left behind without advertising a setting the
            # screen no longer shows.
            legacy = self.addon.getSetting("api_token") or ""
            api_key = self._setting("api_key") or legacy
            self._client = Client(
                self._setting("backend_url"),
                api_key,
                username=self._setting("username"),
                password=self._setting("password"),
                auth_method=self._setting("auth_method", "api_key") or "api_key",
                cache_ttl=cache_ttl,
            )
        return self._client

    @property
    def cursor(self) -> Cursor:
        if self._cursor is None:
            self._cursor = Cursor(_profile_path(self.addon))
        return self._cursor

    @property
    def kodiproxy(self) -> KodiProxy:
        if self._proxy is None:
            self._proxy = KodiProxy(self.cursor, log=self._log)
        return self._proxy

    @property
    def updater(self) -> Updater:
        if self._updater is None:
            self._updater = Updater(self.addon, self.cursor, log=self._log)
        return self._updater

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
        # The last stream borrowed Kodi's proxy settings; give the box its own back before anything
        # else happens, so browsing after a play never inherits a route that was meant for one click.
        with suppress(Exception):
            self.kodiproxy.restore()
        handlers = {
            "": self.root,
            "new": self.show_news,
            "channels": self.show_channels,
            "types": self.show_types,
            "type_menu": self.show_type_menu,
            "categories": self.show_categories,
            "series": self.show_series,
            "episodes": self.show_episodes,
            "search": self.show_search,
            "choose": self.show_choose,
            "from": self.show_from,
            "sources": self.show_source_status,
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
        """News, Channels, Search, Settings — the four doors, and nothing else."""
        rows = [
            views.Row(label=self._string(30055), params={"action": "new"}),
            views.Row(label=self._string(30056), params={"action": "channels"}),
            views.Row(label=self._string(30003), params={"action": "search"}),
            views.Row(label=self._string(30005), params={"action": "settings"}),
        ]
        self._end(rows)
        # After the listing: the menu is already on screen, so an update can never cost the user a
        # menu, however the check ends.
        self._self_update()

    def _self_update(self) -> None:
        try:
            outcome = self.updater.run()
        except Exception as error:  # noqa: BLE001 - never break the menu on the updater's account
            self._log(f"self-update skipped: {error!r}", xbmc.LOGWARNING)
            return
        if outcome.installed:
            self._notify(30047, outcome.version)
        elif outcome.reason == "failed":
            self._notify(30048)

    def open_settings(self) -> None:
        xbmc.executebuiltin(f"Addon.OpenSettings({ADDON_ID})")
        self._client = None
        self.root()

    # -- news --------------------------------------------------------------

    def show_news(self) -> None:
        """The latest additions across every provider, with a "since your last visit" filter.

        The saved cursor narrows the same feed, it does not replace it: a first visit still shows
        the newest of everything, and the filter row is what turns the cursor on.
        """
        since = self.params.get("since") or None
        offset = self._offset() if since is None else 0
        payload = self.client.news(since=since, limit=self._page_size(), offset=offset)
        rows = views.new_rows(payload)
        if since is None:
            filter_params = {"action": "new"}
            if self.cursor.get("new_since"):
                filter_params["since"] = self.cursor.get("new_since") or ""
            filter_row = views.Row(label=self._string(30001), params=filter_params)
            last_visit = self.cursor.get("last_visit")
            if last_visit:
                filter_row.info["plot"] = self._string(30036) % last_visit
            rows.insert(0, filter_row)
            total = payload.get("total") if isinstance(payload.get("total"), int) else 0
            if offset + len(rows) - 1 < total:
                rows.append(
                    views.Row(
                        label=self._string(30053),
                        params={"action": "new", "offset": str(offset + len(rows) - 1)},
                    )
                )
        self.cursor.set(new_since=_now_iso(), last_visit=_now_iso())
        if len(rows) <= 1:
            # Only the filter row (or nothing at all): the feed itself is empty.
            self._notify(30006)
        self._end(rows, content="episodes")

    # -- channels ----------------------------------------------------------

    def show_channels(self) -> None:
        """The sources themselves, by the real name and the address the backend resolved now."""
        rows = views.source_rows(self.client.sources())
        if not rows:
            self._notify(30035)
        self._end(rows)

    def show_types(self) -> None:
        """All · Movies · TV Shows · whatever other kind the source lists right now."""
        source = self.params.get("source", "")
        payload = self.client.categories(source=source)
        rows = views.type_rows(payload, source=source, labels=self._labels())
        if len(rows) == 1:
            self._notify(30065)
        self._end(rows)

    def show_type_menu(self) -> None:
        """Recently added · Categories · Popular · one row per provider that has this kind."""
        kind = self.params.get("kind", "")
        source = self.params.get("source", "")
        carriers = self._kind_carriers(self.client.categories())
        rows = views.menu_rows(source, kind, carriers, labels=self._labels())
        self._end(rows)

    def _kind_carriers(self, payload: dict) -> dict[str, dict]:
        """Each source with its display name and the kinds its live categories fall into."""
        carriers: dict[str, dict] = {}
        for group in payload.get("sources") or []:
            if not isinstance(group, dict):
                continue
            name = group.get("source")
            if not isinstance(name, str) or not name:
                continue
            kinds = {
                entry.get("kind")
                for entry in group.get("categories") or []
                if isinstance(entry, dict) and entry.get("kind")
            }
            carriers[name] = {
                "display": group.get("display_name") or name,
                "kinds": kinds,
            }
        return carriers

    def _labels(self) -> dict[int, str]:
        return {
            number: self._string(number)
            for number in (30057, 30058, 30059, 30060, 30061, 30062, 30002)
        }

    def _display_names(self) -> dict[str, str]:
        """Slug to real name, so the chooser never shows an internal identifier."""
        try:
            payload = self.client.sources()
        except ApiError as error:
            self._log(f"source names not read: {error.kind}", xbmc.LOGWARNING)
            return {}
        names = {}
        for entry in payload.get("sources") or []:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                names[entry["name"]] = entry.get("display_name") or entry["name"]
        return names

    # -- catalogue ---------------------------------------------------------

    def _offset(self) -> int:
        raw = self.params.get("offset", "")
        return int(raw) if raw.isdigit() else 0

    def show_categories(self) -> None:
        kind = self.params.get("kind") or None
        source = self.params.get("source") or None
        rows = views.category_rows(self.client.categories(source=source, kind=kind), kind=kind)
        if not rows:
            self._notify(30034)
        self._end(rows)

    def show_series(self) -> None:
        category = self.params.get("category") or None
        source = self.params.get("source") or None
        kind = self.params.get("kind") or None
        sort = self.params.get("sort") or "recent"
        rows = views.series_rows(
            self.client.series(category=category, source=source, kind=kind, sort=sort),
            chooser=source is None,
        )
        if not rows:
            self._notify(30009)
        self._end(rows, content="tvshows")

    def show_episodes(self) -> None:
        series_id = self.params.get("series_id", "")
        source = self.params.get("source") or None
        if not series_id:
            self._notify(30024)
            self._end([])
            return
        rows = views.episode_rows(
            self.client.episodes(series_id, source=source),
            source=source or "",
            series_title=self.params.get("title", ""),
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

    # -- the cross-provider chooser ---------------------------------------

    def show_choose(self) -> None:
        """One row per source that carries the picked title, named the way the backend names it."""
        rows = views.chooser_rows(self.params, names=self._display_names())
        self._end(rows)

    def show_from(self) -> None:
        """Play from the chosen source when it has this item, else open that source's episodes."""
        if self.params.get("id"):
            self.play()
            return
        self.show_episodes()

    def show_source_status(self) -> None:
        """Per-adapter health, kept off the main menu and reachable for troubleshooting."""
        self._end(views.source_status_rows(self.client.health()))

    # -- the click ---------------------------------------------------------

    def play(self) -> None:
        """Hand the item to the player, and keep handing it another way while ways fail.

        The service answers with the ordered ways to play an item: a source that refuses this
        network is reached through a route it names, and the next route is already in the answer.
        Each way is asked first, so a refusal costs one small request instead of a failed playback
        and its dialog; when the player does not come up on a route anyway, the next is handed over
        without a prompt, and when the answer has no more, the service is asked for what it did not
        list yet. The user hears about the item only when there is nothing left, and then the
        message names what was tried.
        """
        source = self.params.get("source", "")
        item_id = self.params.get("id", "")
        try:
            answer = self.client.resolve(source, item_id)
        except ApiError as error:
            self._api_error(error)
            self._fail()
            return
        tried: list[str] = []
        seen: set[tuple[str, str, str]] = set()
        pending = _methods(answer)
        while pending:
            method = pending.pop(0)
            key = _route_key(method)
            if key in seen:
                continue
            seen.add(key)
            label = _method_label(method)
            if not self._route_answers(method):
                # The player is not asked to open what the source already refused: one small
                # request replaces a failed playback and the dialog that comes with it.
                tried.append(label)
                self._log(f"route refused for {source} ({item_id}): {label}", xbmc.LOGWARNING)
            else:
                handed = self._hand_over(method)
                if handed is None:
                    return
                hint, url = handed
                started = self._playback_started()
                if started is None:
                    return
                if hint:
                    # Only a route the service named can be judged: a direct address is the
                    # source's own, and the pool learns nothing from a source refusing its URL.
                    self._report_outcome(source, url, hint, started=started)
                if started:
                    return
                tried.append(label)
                self._log(f"route did not play for {source} ({item_id}): {label}", xbmc.LOGWARNING)
            if pending:
                continue
            try:
                answer = self.client.playback_failed(
                    source,
                    item_id,
                    method_tried=label,
                    tried=tried,
                    error="route did not play",
                )
            except ApiError as error:
                self._log(f"next route not asked: {error.kind}", xbmc.LOGWARNING)
                self._give_up(source, item_id, tried)
                return
            if answer.get("exhausted"):
                self._give_up(source, item_id, answer.get("tried") or tried)
                return
            pending = _methods(answer)
        if tried:
            self._give_up(source, item_id, tried)

    def _hand_over(self, method: dict) -> tuple[dict | None, str] | None:
        """Give the player one way to play this item; ``None`` when it could not be handed over.

        Playback starts from the plugin itself instead of through ``setResolvedUrl``: Kodi ends the
        plugin process as soon as a resolved item fails, which would leave nobody to hand over the
        next route. Calling the player keeps the script alive for that watch; a Kodi without a
        player object still gets the item the usual way.
        """
        url = method.get("url") if isinstance(method.get("url"), str) else ""
        if not url:
            self._notify(30031)
            self._fail()
            return None
        headers = (
            dict(method.get("headers") or {}) if isinstance(method.get("headers"), dict) else {}
        )
        tls = method.get("tls") if isinstance(method.get("tls"), dict) else None
        if tls is not None and tls.get("verify") is False:
            # The service proved this media host serves a certificate this box will not accept;
            # Kodi can be told to skip that check for this one address, and nothing else.
            headers["verifypeer"] = "false"
        drm = method.get("drm") if isinstance(method.get("drm"), dict) else None
        hint = method.get("proxy") if isinstance(method.get("proxy"), dict) else None
        # A named route means the service expects the player to ask the source itself, through a
        # proxy. Kodi 21 can only be told that globally, so the settings are borrowed for this click.
        proxied = bool(hint) and self._use_proxy() and self.kodiproxy.apply(hint)
        if hint and not proxied:
            self._log("a proxy route was named but not applied: playing direct", xbmc.LOGWARNING)
        item = xbmcgui.ListItem(path=url if drm else _with_headers(url, headers))
        item.setProperty("IsPlayable", "true")
        if drm:
            reason = self._apply_drm(item, url, drm, headers)
            if reason is not None:
                self._notify(reason)
                self._fail()
                return None
        subtitles = _subtitle_paths(method.get("subtitles"))
        if subtitles:
            item.setSubtitles(subtitles)
        title = self.params.get("title")
        if title:
            item.setInfo("video", {"title": title})
        kind = method.get("kind") if isinstance(method.get("kind"), str) else ("drm" if drm else "")
        via = method.get("via") if isinstance(method.get("via"), str) else (kind or "direct")
        self._log(
            f"resolve ok for {self.params.get('source', '')} ({self.params.get('id', '')}) "
            f"{via} subs={len(subtitles)}"
        )
        player = self._player()
        if player is not None and hasattr(player, "play"):
            # ``play`` takes the address and the item beside it: Kodi's own binding refuses an item
            # as the first argument, and the address carries the headers this method was given.
            player.play(item.getPath(), item)
        else:
            xbmcplugin.setResolvedUrl(self.handle, True, item)
        return (hint if proxied else None), url

    @staticmethod
    def _route_answers(method: dict) -> bool:
        """Ask the route first, so the player is never handed what the source already refused."""
        return probe.answers(method)

    def _give_up(self, source: str, item_id: str, tried: list[str]) -> None:
        """The answer, once there is no route left: one message, naming what was tried."""
        labels = ", ".join(label for label in tried if isinstance(label, str) and label)
        self._log(f"every route failed for {source} ({item_id}): {labels}", xbmc.LOGERROR)
        self._notify(30051, labels or "-")

    def _fail(self) -> None:
        """Refuse the resolution, for the player or for a Kodi that has already been answered."""
        with suppress(Exception):
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())

    def _use_proxy(self) -> bool:
        raw = (self._setting("use_proxy", "true") or "true").strip().lower()
        return raw not in ("false", "0", "no", "off")

    def _report_outcome(self, source: str, url: str, hint: dict, *, started: bool) -> None:
        """Tell the service whether the handed-off route actually played.

        The stream never passes through the service, so this report is the only evidence the pool
        can learn from: a route that plays becomes sticky for that host, one that does not is
        counted against it.
        """
        host = urlsplit(url).netloc
        address = f"{hint.get('host')}:{hint.get('port')}"
        try:
            self.client.proxy_outcome(
                host,
                address,
                ok=started,
                source=source,
                reason=None if started else "player did not start",
            )
        except ApiError as error:
            self._log(f"proxy outcome not recorded: {error.kind}")

    @staticmethod
    def _player():
        """Kodi's player, or ``None`` when this build has none to ask."""
        factory = getattr(xbmc, "Player", None)
        if factory is None:
            return None
        try:
            return factory()
        except Exception:  # noqa: BLE001 - no player means no verdict, not a failure
            return None

    @classmethod
    def _playback_started(cls, timeout: float | None = None) -> bool | None:
        """Whether the player started, or ``None`` when this build has no player to ask."""
        timeout = PLAYBACK_WATCH_SECONDS if timeout is None else timeout
        player = cls._player()
        if player is None:
            return None
        sleep = getattr(xbmc, "sleep", None)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if player.isPlaying():
                    return True
            except Exception:  # noqa: BLE001 - a player that cannot answer is not a verdict
                return None
            if sleep is not None:
                sleep(250)
            else:
                time.sleep(0.25)
        return False

    @staticmethod
    def _apply_drm(item, url: str, drm: dict, headers: dict) -> int | None:
        """Set the properties that let the player open a DRM manifest and fetch its own licence.

        Returns the id of the message explaining why the hand-over cannot happen, or ``None``.
        """
        license_url, keysystem, license_headers, declared = _drm_fields(drm)
        if not license_url:
            return 30029
        manifest = _manifest_type(url, declared)
        if manifest is None:
            return 30024
        item.setContentLookup(False)
        item.setProperty("inputstream", INPUTSTREAM)
        item.setProperty(f"{INPUTSTREAM}.manifest_type", manifest)
        if keysystem:
            item.setProperty(f"{INPUTSTREAM}.license_type", keysystem)
        item.setProperty(
            f"{INPUTSTREAM}.license_key",
            LICENSE_KEY_FORMAT.format(license_url, _header_pairs(license_headers, encode=True)),
        )
        stream_headers = _header_pairs(headers, encode=True)
        if stream_headers:
            item.setProperty(f"{INPUTSTREAM}.stream_headers", stream_headers)
        return None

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
        # The language setting decides; Kodi's own translator cannot, because it always follows
        # Kodi. The catalogue is authoritative for everything the add-on draws; the native call
        # stays as the fallback it always was, and the number as the last resort.
        text = i18n.lookup(self._setting("language"), number, xbmc.getLanguage(xbmc.ISO_639_1))
        if not text:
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
        for secret in (
            self._setting("api_key"),
            self.addon.getSetting("api_token") or "",
            self._setting("password"),
        ):
            if secret:
                message = message.replace(secret, "***")
        xbmc.log(f"[krstream {__version__}] {message}", level)


def _params(query: str) -> dict[str, str]:
    return dict(parse_qsl(query[1:] if query.startswith("?") else query, keep_blank_values=True))


def main(argv=None) -> None:
    argv = list(sys.argv if argv is None else argv)
    handle = int(argv[1]) if len(argv) > 1 else -1
    base_url = (argv[0] if argv else "plugin://" + ADDON_ID).split("?", 1)[0]
    query = argv[2] if len(argv) > 2 else ""
    Plugin(handle, base_url, _params(query)).run()
