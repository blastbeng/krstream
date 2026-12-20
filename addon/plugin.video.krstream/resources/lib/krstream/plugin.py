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
from urllib.parse import parse_qsl, urlencode

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from krstream import __version__, art, i18n, playback, probe, views, wizard
from krstream.api import ApiError, Client
from krstream.selfupdate import Updater, addon_icon
from krstream.state import Cursor

ADDON_ID = "plugin.video.krstream"
# The click answers Kodi within this many seconds. Probing a route before handing it over is what
# keeps a refused stream from becoming a dialog, but the probing may not outlast Kodi's patience:
# a plugin still running when Kodi gives up leaves a "Playback failed" dialog over a stream that
# starts a moment later. Whatever is left when the budget runs out is handed over unprobed.
PROBE_BUDGET_SECONDS = 12.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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
    """A route named the way the service knows it, so it can be reported back as the dead one.

    The backend names every way to play with an explicit ``label``: it is the only name that
    distinguishes one relay route from the next. Recomputing it from the method's shape would turn
    every proxy into "relay-proxy", so a dead route could never be counted as dead and the same
    one would be handed back forever (the loop that kept a failed open retrying every ten seconds).
    """
    explicit = method.get("label")
    if isinstance(explicit, str) and explicit:
        return explicit
    hint = method.get("proxy") if isinstance(method.get("proxy"), dict) else None
    if hint is not None:
        name = hint.get("name")
        if isinstance(name, str) and name:
            return f"proxy:{name}"
        return f"proxy:{hint.get('host')}:{hint.get('port')}"
    kind = method.get("kind")
    return kind if isinstance(kind, str) and kind else "direct"


def _display_label(row) -> str:
    """The row's title with its quiet context folded in, because the default skin keeps one line.

    The context (which source, how many categories, when an episode aired) is composed into the
    label in a dimmer colour: Estuary draws no ``Label2`` for plugin items, so a second line set
    on the ``ListItem`` is invisible there. It is still set below for skins that do draw it.
    """
    suffix = row.label2
    if not suffix:
        return row.label

    return f"{row.label}[COLOR=ff9b9b9b]  ·  {suffix}[/COLOR]"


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
    ) -> None:
        self.handle = int(handle)
        self.base_url = base_url
        self.params = params
        self.addon = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
        self._client = client
        self._cursor = cursor
        self._updater = updater

    # -- settings and services --------------------------------------------

    def _build_client(self) -> Client:
        """A client built from the settings as they stand now, never from an older snapshot."""
        try:
            cache_ttl = int(self._setting("cache_ttl", "300") or 300)
        except (TypeError, ValueError):
            cache_ttl = 300
        try:
            request_timeout = int(self._setting("request_timeout", "60") or 60)
        except (TypeError, ValueError):
            request_timeout = 60
        try:
            request_retries = int(self._setting("request_retries", "1") or 1)
        except (TypeError, ValueError):
            request_retries = 1
        # ``api_token`` is the 0.22 setting name, read directly (not through ``_setting``) so a
        # migration can see the value an upgrade left behind without advertising a setting the
        # screen no longer shows.
        legacy = self.addon.getSetting("api_token") or ""
        api_key = self._setting("api_key") or legacy
        return Client(
            self._setting("backend_url"),
            api_key,
            username=self._setting("username"),
            password=self._setting("password"),
            auth_method=self._setting("auth_method", "api_key") or "api_key",
            timeout=request_timeout,
            retries=request_retries,
            cache_ttl=cache_ttl,
        )

    @property
    def client(self) -> Client:
        if self._client is None:
            self._client = self._build_client()
        return self._client

    @property
    def profile(self) -> str:
        return _profile_path(self.addon)

    @property
    def cursor(self) -> Cursor:
        if self._cursor is None:
            self._cursor = Cursor(_profile_path(self.addon))
        return self._cursor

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
        # The first-run wizard stands before every menu (§11): a fresh install (no backend
        # address stored yet) is set up first, and the reset switch re-runs it on the next start.
        if wizard.due(self.addon, self.cursor):
            check = (
                self._client.health
                if self._client is not None
                else lambda: self._build_client().health()
            )
            wizard.run(self.addon, check=check, state=self.cursor, log=self._log)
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
        self._log(f"action={action or 'root'} params={sorted(self.params)}", xbmc.LOGDEBUG)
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
        """The content first (Novità, Film, Serie TV), then the doors (Canali, Cerca,
        Impostazioni), each with its own icon and one line saying what stands behind it.

        Film and Serie TV are shown only while some enabled source lists that kind: the first
        screen never grows a door that opens an empty room. The kinds are read from the live
        categories, never from a list written here.
        """
        kinds = self._available_kinds()
        doors = (
            (
                30055,
                "new",
                "news",
                30083,
                "Everything new from every source, newest first. See what appeared since your last visit.",
                {},
            ),
            (
                30058,
                "type_menu",
                "movie",
                30110,
                "The films every source published, newest first.",
                {"kind": "movie"},
            ),
            (
                30059,
                "type_menu",
                "tvshow",
                30111,
                "Series and episodes from every source, newest first.",
                {"kind": "tvshow"},
            ),
            (
                30056,
                "channels",
                "channels",
                30084,
                "Browse by source: everything together, or one source at a time.",
                {},
            ),
            (
                30003,
                "search",
                "search",
                30085,
                "Search across every source at once. Korean titles work.",
                {},
            ),
            (
                30005,
                "settings",
                "settings",
                30086,
                "Connection, sign-in, language and updates.",
                {},
            ),
        )
        rows = []
        for label_number, action, icon, plot_number, default_plot, extra in doors:
            if extra.get("kind") and kinds is not None and extra["kind"] not in kinds:
                continue
            label = self._string(label_number)
            rows.append(
                views.Row(
                    label=label,
                    params={"action": action, **extra},
                    info={"title": label, "plot": self._string(plot_number) or default_plot},
                    icon=icon,
                )
            )
        self._end(rows)
        # After the listing: the menu is already on screen, so an update can never cost the user a
        # menu, however the check ends.
        self._self_update()

    def _self_update(self) -> None:
        """The add-on-start trigger; the announcement is the updater's own, so it happens once.

        The updater tells the user which version is now running after it installs, whether this
        menu started the check or the service did at Kodi's start. Announcing it here as well would
        show the same notification twice.
        """
        try:
            self.updater.run()
        except Exception as error:  # noqa: BLE001 - never break the menu on the updater's account
            self._log(f"self-update skipped: {error!r}", xbmc.LOGWARNING)

    def open_settings(self) -> None:
        xbmc.executebuiltin(f"Addon.OpenSettings({ADDON_ID})")
        self._client = None
        self.root()

    # -- news --------------------------------------------------------------

    def show_news(self) -> None:
        """The latest additions across every provider, with a "since your last visit" filter.

        The saved cursor narrows the same feed, it does not replace it: a first visit still shows
        the newest of everything, and the filter row is what turns the cursor on. The same row turns
        it back off while it is on, so a filtered feed is never a screen without a way back.
        """
        since = self.params.get("since") or None
        offset = self._offset() if since is None else 0
        # A different per-device id starts its own place in the feed; the stored values are never
        # blanked, only re-scoped to the device that is now asking.
        device = self._setting("device_id", "").strip()
        if device and self.cursor.get("device_id") != device:
            self.cursor.set(device_id=device, new_since=None, last_visit=None)
        # The feed answers at most 200 rows per request, whatever the page-size setting says.
        payload = self.client.news(since=since, limit=min(self._page_size(), 200), offset=offset)
        # The feed's own per-source groups carry the real names, so a badge costs no extra call.
        names: dict[str, str] = {}
        for group in payload.get("sources") or []:
            if isinstance(group, dict) and isinstance(group.get("source"), str):
                names[group["source"]] = group.get("display_name") or group["source"]
        feed = views.new_rows(payload, labels=self._labels(), names=names)
        if since is None:
            label = self._string(30001)
            params = {"action": "new"}
            cursor_since = self.cursor.get("new_since")
            if cursor_since:
                params["since"] = cursor_since
            plot = self._string(30109)
            last_visit = self.cursor.get("last_visit")
            if last_visit:
                plot = self._string(30036) % last_visit
        else:
            # Filtered: the same row returns to the full feed, or the screen would be a one-way trip.
            label = self._string(30101)
            params = {"action": "new"}
            plot = self._string(30100)
        rows = [
            views.Row(
                label=label,
                params=params,
                info={"title": label, "plot": plot},
                icon="filter",
            )
        ]
        rows.extend(feed)
        if not feed:
            message = self._string(30006 if since else 30103)
            rows.append(
                views.Row(
                    label=message,
                    info={"title": message, "plot": self._string(30104)},
                    icon="status",
                )
            )
            self._notify(30006 if since else 30009)
        elif since is None:
            total = payload.get("total") if isinstance(payload.get("total"), int) else 0
            if offset + len(feed) < total:
                label = self._string(30053)
                rows.append(
                    views.Row(
                        label=label,
                        params={"action": "new", "offset": str(offset + len(feed))},
                        info={"title": label},
                        icon="next",
                    )
                )
        cursor_values = {"new_since": _now_iso(), "last_visit": _now_iso()}
        if device:
            cursor_values["device_id"] = device
        self.cursor.set(**cursor_values)
        self._end(rows, content="episodes")

    # -- channels ----------------------------------------------------------

    def show_channels(self) -> None:
        """The sources themselves, by the real name and the address the backend resolved now.

        The aggregate entry comes first: the same types and views across every source. The last
        row is the adapters' health, which is where troubleshooting starts.
        """
        payload = self.client.sources()
        entries = payload.get("sources") if isinstance(payload, dict) else None
        if isinstance(entries, list):
            payload = dict(payload)
            payload["sources"] = self._visible_entries(entries)
        rows = views.channel_rows(payload, labels=self._labels())
        if len(rows) == 1:
            # An aggregate entry that leads to nothing is a dead end: drop it, and say on the
            # screen itself that there is no source, with the status screen one row below.
            self._notify(30035)
            rows = []
            label = self._string(30106)
            rows.append(
                views.Row(
                    label=label,
                    info={"title": label, "plot": self._string(30107)},
                    icon="status",
                )
            )
        label = self._string(30082)
        rows.append(
            views.Row(
                label=label,
                params={"action": "sources"},
                info={"title": label, "plot": self._string(30089)},
                icon="status",
            )
        )
        self._end(rows)

    def show_types(self) -> None:
        """All · Movies · TV Shows · whatever other kind the source lists right now.

        Without a ``source`` this is the aggregate entry: the kinds every enabled source lists.
        """
        source = self.params.get("source", "")
        payload = self.client.categories(source=source or None)
        allowed = None if source else self._enabled_sources()
        rows = views.type_rows(payload, source=source, labels=self._labels(), allowed=allowed)
        has_sections = any(
            isinstance(entry, dict) and entry.get("title")
            for group in payload.get("sources") or []
            if isinstance(group, dict) and (not source or group.get("source") == source)
            for entry in group.get("categories") or []
        )
        if len(rows) == 1 and not has_sections:
            # "All" still opens the three views, so nothing is blocked; the row below says why no
            # typed section is offered yet instead of leaving the user to wonder.
            label = self._string(30103)
            rows.append(
                views.Row(
                    label=label,
                    info={"title": label, "plot": self._string(30065 if source else 30034)},
                    icon="status",
                )
            )
        self._end(rows)

    def show_type_menu(self) -> None:
        """Recently added · Categories · Popular, plus one row per provider in the aggregate.

        Inside a source the views are that source's own and no other channel is offered; the
        aggregate entry is where a provider can be picked.
        """
        kind = self.params.get("kind", "")
        source = self.params.get("source", "")
        if source:
            rows = views.menu_rows(source, kind, {}, labels=self._labels())
        else:
            carriers = self._kind_carriers(
                self.client.categories(), allowed=self._enabled_sources()
            )
            rows = views.menu_rows("", kind, carriers, labels=self._labels())
        self._end(rows)

    def _kind_carriers(self, payload: dict, *, allowed: set[str] | None = None) -> dict[str, dict]:
        """Each enabled source with its display name and the kinds its live categories fall into."""
        carriers: dict[str, dict] = {}
        for group in payload.get("sources") or []:
            if not isinstance(group, dict):
                continue
            name = group.get("source")
            if not isinstance(name, str) or not name:
                continue
            if allowed is not None and name not in allowed:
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

    def _enabled_sources(self) -> set[str] | None:
        """The sources the backend reports as enabled, or ``None`` when that cannot be read.

        An empty set is a real answer (every adapter is off) and filters every menu row out; only a
        failed read returns ``None``, which leaves the menus built from what the catalogue answers.
        """
        try:
            payload = self.client.sources()
        except ApiError as error:
            self._log(f"enabled sources not read: {error.kind}", xbmc.LOGWARNING)
            return None
        entries = payload.get("sources")
        if not isinstance(entries, list):
            # An answer without the list is not an answer: do not filter the menus on a guess.
            return None
        names = {
            entry["name"]
            for entry in self._visible_entries(entries)
            if isinstance(entry.get("name"), str)
            and entry.get("name")
            and entry.get("enabled", True)
        }
        return names

    def _visible_entries(self, entries) -> list[dict]:
        """The sources the optional ``source_filter`` setting lets through.

        Empty means every enabled source the backend reports. A comma-separated list matches
        either the backend's identifier or the real display name, all case-insensitive.
        """
        rows = [entry for entry in entries if isinstance(entry, dict)]
        raw = self._setting("source_filter", "")
        wanted = {
            part.strip().lower()
            for part in raw.replace("\n", ",").split(",")
            if part.strip()
        }
        if not wanted:
            return rows
        chosen = []
        for entry in rows:
            labels = {
                str(entry.get(key) or "").strip().lower()
                for key in ("name", "source", "display_name")
            }
            if labels & wanted:
                chosen.append(entry)
        return chosen

    def _available_kinds(self) -> set[str] | None:
        """The kinds some enabled source lists right now, or ``None`` when that cannot be read.

        The first screen uses it to offer Film and Serie TV only where there is something behind
        them. The kinds come from the live categories, so a source that starts or stops listing a
        kind moves the door by itself.
        """
        try:
            allowed = self._enabled_sources()
            payload = self.client.categories()
        except ApiError as error:
            self._log(f"kinds not read: {error.kind}", xbmc.LOGWARNING)
            return None
        kinds: set[str] = set()
        for group in payload.get("sources") or []:
            if not isinstance(group, dict):
                continue
            name = group.get("source")
            if allowed is not None and name not in allowed:
                continue
            for entry in group.get("categories") or []:
                if isinstance(entry, dict) and entry.get("kind"):
                    kinds.add(str(entry["kind"]))
        return kinds

    def _labels(self) -> dict[int, str]:
        return {
            number: self._string(number)
            for number in (
                30002,
                30026,
                30027,
                30028,
                30032,
                30057,
                30058,
                30059,
                30060,
                30061,
                30062,
                30066,
                30079,
                30080,
                30081,
                30087,
                30088,
                30090,
                30091,
                30092,
                30093,
                30094,
                30095,
                30096,
                30097,
                30098,
                30099,
                30108,
                30112,
                30113,
                30114,
                30115,
                30119,
            )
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
        """Inside a provider its own sections, exactly as it lists them now.

        Across providers the screen is grouped: one row per source with its own list behind it,
        instead of a long flat list of "source · category". When only one source has sections
        there is nothing to group, so its list is shown directly and the extra click is saved.
        """
        kind = self.params.get("kind") or None
        source = self.params.get("source") or None
        # Inside a source, only that source's sections are its own, whatever the answer also carries.
        allowed = {source} if source else self._enabled_sources()
        payload = self.client.categories(source=source, kind=kind)
        if source is None:
            groups = [
                group
                for group in payload.get("sources") or []
                if isinstance(group, dict)
                and (allowed is None or group.get("source") in allowed)
                and any(
                    isinstance(entry, dict) and (not kind or entry.get("kind") == kind)
                    for entry in group.get("categories") or []
                )
            ]
            if len(groups) == 1:
                rows = views.category_rows(
                    payload,
                    kind=kind,
                    show_source=False,
                    allowed=allowed,
                    labels=self._labels(),
                )
            else:
                rows = views.category_rows(
                    payload,
                    kind=kind,
                    allowed=allowed,
                    group_by_source=True,
                    labels=self._labels(),
                )
        else:
            rows = views.category_rows(
                payload,
                kind=kind,
                show_source=False,
                allowed=allowed,
                labels=self._labels(),
            )
        if not rows:
            self._empty(30103, 30034, dict(self.params))
            return
        self._end(rows)

    def show_series(self) -> None:
        """A page of series or films, ordered the way the menu asked.

        The page size is the one set on the device, and a full page grows a "Next page" row so a
        large source is browsable without dumping hundreds of rows into one screen. The second
        line names the source in an aggregate view and the episode count everywhere.
        """
        category = self.params.get("category") or None
        source = self.params.get("source") or None
        kind = self.params.get("kind") or None
        sort = self.params.get("sort") or "recent"
        offset = self._offset()
        limit = self._page_size()
        payload = self.client.series(
            category=category,
            source=source,
            kind=kind,
            sort=sort,
            limit=limit,
            offset=offset,
        )
        rows = views.series_rows(
            payload,
            chooser=source is None,
            kind=kind,
            names={} if source else self._display_names(),
            labels=self._labels(),
        )
        if not rows:
            self._empty(30009, 30104, dict(self.params))
            return
        if len(rows) >= limit:
            label = self._string(30053)
            more = dict(self.params)
            more["offset"] = str(offset + len(rows))
            rows.append(
                views.Row(
                    label=label,
                    params=more,
                    info={"title": label, "plot": self._string(30104)},
                    icon="next",
                )
            )
        content = {"movie": "movies", "tvshow": "tvshows"}.get(kind or "", "videos")
        self._end(rows, content=content)

    def show_episodes(self) -> None:
        series_id = self.params.get("series_id", "")
        source = self.params.get("source") or None
        kind = self.params.get("kind") or None
        if not series_id:
            # A carrier the service named without a series id has nothing to open: that is an
            # empty result, not a broken answer.
            self._notify(30009)
            self._cancel()
            return
        rows = views.episode_rows(
            self.client.episodes(series_id, source=source),
            source=source or "",
            # ``series`` is the title the chooser carried; ``title`` is the row that was clicked.
            series_title=self.params.get("series") or self.params.get("title", ""),
            kind=kind,
            labels=self._labels(),
        )
        if not rows:
            self._empty(30009, 30104, dict(self.params))
            return
        self._end(rows, content="movies" if kind == "movie" else "episodes")

    def show_search(self) -> None:
        query = (self.params.get("q") or "").strip()
        if not query:
            keyboard = xbmc.Keyboard("", self._string(30020))
            keyboard.doModal()
            if not keyboard.isConfirmed():
                # A cancelled search must leave the user where they were: answering Kodi with a
                # directory would open an empty screen behind the dismissed keyboard.
                self._notify(30021)
                self._cancel()
                return
            query = keyboard.getText().strip()
        if not query:
            self._end([])
            return
        rows = views.search_rows(
            self.client.search(query, limit=self._page_size()),
            labels=self._labels(),
            names=self._display_names(),
        )
        if not rows:
            # A query with no hits is a screen, not a popup: the message stays, with the way to
            # type another query beside it.
            self._empty(30009, 30102, {"action": "search"})
            self._notify(30009)
            return
        # A result screen without a way to type another query is a dead end: the first row reopens
        # the keyboard, the same way the feed's filter row is the way back to the whole feed.
        label = self._string(30116)
        rows.insert(
            0,
            views.Row(
                label=label,
                params={"action": "search"},
                info={"title": label, "plot": self._string(30117)},
                icon="search",
            ),
        )
        self._end(rows, content="videos")

    # -- the cross-provider chooser ---------------------------------------

    def show_choose(self) -> None:
        """One row per source that carries the picked title, named the way the backend names it."""
        rows = views.chooser_rows(self.params, names=self._display_names(), labels=self._labels())
        self._end(rows)

    def show_from(self) -> None:
        """Play from the chosen source when it has this item, else open that source's episodes."""
        if self.params.get("id"):
            self.play()
            return
        self.show_episodes()

    def show_source_status(self) -> None:
        """Per-adapter health, the last row of Channels, for troubleshooting."""
        self._end(
            views.source_status_rows(
                self.client.health(),
                names=self._display_names(),
                labels=self._labels(),
            )
        )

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
        origin = source
        tried: list[str] = []
        seen: set[tuple[str, str, str]] = set()

        def follow(answer) -> bool:
            """Take the other source the service named, when this click was rescued by it.

            Rung (i) of the ladder: a source whose own lanes are spent is answered with the same
            title from another enabled source, and the answer says which. The click continues on
            that source, its routes are tried from the beginning, and the user is told where the
            stream now comes from — the source that plays stays named, not the one that failed
            (§9.2b.1, §9.1).
            """
            nonlocal source, item_id
            other = answer.get("source") if isinstance(answer, dict) else None
            new_id = answer.get("id") if isinstance(answer, dict) else None
            if not isinstance(other, str) or not other or other == source:
                return False
            if not isinstance(new_id, str) or not new_id:
                return False
            source, item_id = other, new_id
            self.params["source"], self.params["id"] = source, item_id
            self.params["origin"] = origin
            tried.clear()
            seen.clear()
            self._log(f"last resort: playing {item_id} from {source}", xbmc.LOGINFO)
            self._notify(30120, answer.get("source_name") or source)
            return True

        try:
            answer = self.client.resolve(source, item_id)
        except ApiError as error:
            self._api_error(error)
            self._fail()
            return
        pending = _methods(answer)
        if follow(answer):
            pending = _methods(answer)
        deadline = time.monotonic() + PROBE_BUDGET_SECONDS
        while pending:
            method = pending.pop(0)
            key = _route_key(method)
            if key in seen:
                continue
            seen.add(key)
            label = _method_label(method)
            left = deadline - time.monotonic()
            if left <= 0:
                # Out of time: answer Kodi now with the best-ranked route left, unprobed. The
                # service follows the playback either way, so a route that does not play is still
                # replaced — but a click that keeps probing is a click Kodi gives up on.
                self._log(
                    f"probe budget spent; handing over {playback.rung_name(label)} unproven",
                    xbmc.LOGWARNING,
                )
                if self._hand_over(method, tried=tried) is None:
                    return
                return
            if self._route_answers(method, timeout=min(left, probe.timeout_for(method))):
                # The answer Kodi asked for, and the whole of what a plugin may do here: its script
                # is stopped the moment the item is resolved, so everything after playback starts
                # belongs to the service, which reads the note written by the hand-over.
                if self._hand_over(method, tried=tried) is None:
                    return
                return
            # The player is not asked to open what the source already refused: one small request
            # replaces a failed playback and the dialog that comes with it.
            tried.append(label)
            self._log(
                f"route refused for {source} ({item_id}): {playback.rung_name(label)}",
                xbmc.LOGWARNING,
            )
            if pending:
                continue
            try:
                answer = self.client.playback_failed(
                    source,
                    item_id,
                    method_tried=label,
                    tried=tried,
                    error="route did not answer",
                    origin_source=origin,
                )
            except ApiError as error:
                self._log(f"next route not asked: {error.kind}", xbmc.LOGWARNING)
                self._give_up(source, item_id, tried)
                return
            if answer.get("exhausted"):
                self._give_up(source, item_id, answer.get("tried") or tried)
                return
            if follow(answer):
                pending = _methods(answer)
                continue
            pending = _methods(answer)
        if tried:
            self._give_up(source, item_id, tried)

    def _hand_over(
        self, method: dict, *, tried: list[str] | None = None
    ) -> tuple[dict | None, str] | None:
        """Answer Kodi with one way to play, and leave the note the service follows.

        ``setResolvedUrl`` is the only answer Kodi accepts from the plugin it asked to play an item;
        a plugin that starts the player itself and never resolves leaves the request unanswered, and
        Kodi puts its error dialog on top of a stream that is already playing. That is the reported
        bug. The cost of answering is measured too: Kodi stops this script the moment the item is
        resolved, so the note below is what carries the playback into the service, where the rest of
        the fallback happens.
        """
        item, message = playback.build_item(method, title=self.params.get("title"))
        if item is None:
            if message is not None:
                self._notify(message)
            self._fail()
            return None
        url = method.get("url") if isinstance(method.get("url"), str) else ""
        # Every way to play is a plain URL: direct, or a relay sub-path the service itself fetches.
        # The add-on never borrows Kodi's proxy settings and never runs a proxy of its own.
        kind = (
            method.get("kind")
            if isinstance(method.get("kind"), str)
            else ("drm" if method.get("drm") else "direct")
        )
        via = method.get("via") if isinstance(method.get("via"), str) else kind
        # The rung, never the address: ``via`` names the exit that carried the stream (§13.3).
        self._log(
            f"resolve ok for {self.params.get('source', '')} ({self.params.get('id', '')}) "
            f"{playback.rung_name(via)} subs={len(playback.subtitle_paths(method.get('subtitles')))}"
        )
        playback.write_record(
            self.profile,
            {
                "source": self.params.get("source", ""),
                "id": self.params.get("id", ""),
                "title": self.params.get("title", ""),
                "url": url,
                "method": method,
                "label": _method_label(method),
                "tried": list(tried or []),
            },
        )
        xbmcplugin.setResolvedUrl(self.handle, True, item)
        return None, url

    @staticmethod
    def _route_answers(method: dict, *, timeout: float | None = None) -> bool:
        """Ask the route first, so the player is never handed what the source already refused."""
        return probe.answers(method, timeout=timeout)

    def _give_up(self, source: str, item_id: str, tried: list[str]) -> None:
        """The answer, once there is no route left: one message, naming what was tried.

        Kodi's request is answered too. A plugin that runs out of routes and simply returns leaves
        the item unresolved, which is Kodi's own "Playback failed" dialog; answering with a refusal
        closes the request once, so the dialog is not followed by a retry of the same dead item.
        """
        # Both the log and the message name the rungs, not the exits: the user is told what kinds of
        # route were tried, and no address is printed or drawn (§9.2b.8, §11).
        labels = ", ".join(
            playback.rung_name(label) for label in tried if isinstance(label, str) and label
        )
        self._log(f"every route failed for {source} ({item_id}): {labels}", xbmc.LOGERROR)
        self._notify(30051, labels or "-")
        self._fail()

    def _fail(self) -> None:
        """Refuse the resolution, for the player or for a Kodi that has already been answered."""
        with suppress(Exception):
            xbmcplugin.setResolvedUrl(self.handle, False, xbmcgui.ListItem())

    def _url(self, **params) -> str:
        clean = {key: value for key, value in params.items() if value not in (None, "")}
        return self.base_url + "?" + urlencode(clean) if clean else self.base_url

    def _cancel(self) -> None:
        """Answer Kodi without entering a directory, so the previous screen keeps its place."""
        xbmcplugin.endOfDirectory(self.handle, succeeded=False, cacheToDisc=False)

    def _empty(self, label: int, plot: int, retry: dict[str, str] | None = None) -> None:
        """A listing with nothing in it, said out loud and with a way to try again.

        An empty directory is indistinguishable from a broken one; a designed row names the state
        in the user's language, and the retry row runs the very screen again.
        """
        text = self._string(label)
        rows = [
            views.Row(
                label=text,
                info={"title": text, "plot": self._string(plot)},
                icon="status",
            )
        ]
        if retry is not None:
            again = self._string(30105)
            rows.append(
                views.Row(
                    label=again,
                    params=retry,
                    info={"title": again, "plot": self._string(30104)},
                    icon="retry",
                )
            )
        self._end(rows)

    def _end(self, rows, *, content: str | None = None) -> None:
        items = []
        for row in rows:
            line = _display_label(row)
            item = xbmcgui.ListItem(label=line)
            if row.label2:
                # Set as well, for a skin that draws the second line itself; the label above carries
                # the same words because the default skin does not.
                with suppress(AttributeError):
                    item.setLabel2(row.label2)
            graphic = dict(row.art)
            # Catalogue art (the source's poster) wins; the bundled icon only fills the navigation
            # rows that carry no poster of their own. Never both, and never our art on an item.
            bundled = art.path(row.icon)
            if bundled:
                graphic.setdefault("thumb", bundled)
                graphic.setdefault("icon", bundled)
            if graphic:
                item.setArt(graphic)
            info = dict(row.info)
            if info:
                # Kodi draws a video tag's title in place of the list label the moment the tag is
                # set, so the composed line must travel as the title too: measured on the box with
                # 0.31.2, where a label set before the tag simply vanished and every row read as
                # its bare title.
                info["title"] = line
            self._apply_info(item, info)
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
            "year": "setYear",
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

    def _verbose_logging(self) -> bool:
        return (self._setting("verbose_logging", "false") or "").strip().lower() in ("true", "1")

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
            icon = addon_icon() or xbmcgui.NOTIFICATION_INFO
            xbmcgui.Dialog().notification("krstream", text, icon, 5000)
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
        elif error.kind == "http" and error.status == 404:
            # A series or an episode the catalogue no longer has is an empty result, not a fault.
            self._notify(30009)
        elif error.kind == "http" and error.status == 501:
            # The source protects this stream and issues its licence only to its own app, so no
            # route exists for the player to carry (§9.2b, §14): said as a designed state, never as
            # a raw status the user cannot act on.
            self._notify(30121)
        elif error.kind == "http":
            self._notify(30022, error.status)
        else:
            self._notify(30024)
        self._log(f"api error: {error.kind} status={error.status} detail={error.detail}")

    def _log(self, message: str, level: int = xbmc.LOGINFO) -> None:
        if level == xbmc.LOGDEBUG and not self._verbose_logging():
            return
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
    try:
        Plugin(handle, base_url, _params(query)).run()
    except Exception:
        import traceback

        xbmc.log("[krstream] TRACE main failed: " + traceback.format_exc(), xbmc.LOGERROR)
        raise
