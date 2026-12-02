"""The /v1 HTTP API: JSON, one shared bearer token, and no web UI.

Reads come from SQLite; only ``/v1/resolve`` (and optional adapter search) talks to a source at
request time, which is the whole point: a URL is produced when the client presses play, not when the
container was built.
"""

from __future__ import annotations

import hmac
import threading
import time
from collections.abc import Mapping
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from krstream import __version__
from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter
from krstream.config import Settings
from krstream.discovery import HostResolver
from krstream.httpclient import CircuitOpen, FetchError, HttpClient, redact
from krstream.models import ContentItem, ResolvedStream, normalize_title
from krstream.poller import Poller
from krstream.proxyrouter import ProxyRouter, Route
from krstream.storage import Storage

DEFAULT_NEW_WINDOW_DAYS = 7

# A request that carries one of these reached us through something else, so the address we see is
# the proxy's, not the caller's: it is never treated as a household client.
FORWARDED_HEADERS = ("x-forwarded-for", "x-real-ip", "forwarded")


def _household_client(request: Request) -> bool:
    """Whether this call comes from a device on the private network, straight to this service.

    The token exists to keep the catalogue off the internet, not to make every Kodi box in the
    house hold a secret. So a private-range caller that is talking to us directly is let through,
    while a caller behind a proxy — whose address would otherwise look private too — is not.
    """
    if any(header in request.headers for header in FORWARDED_HEADERS):
        return False
    client = request.client
    if client is None:
        return False
    try:
        address = ip_address(client.host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


class ResolveRequest(BaseModel):
    source: str
    id: str


class ProxyOutcomeRequest(BaseModel):
    """What the player saw when it used a named route: the only way that learning survives."""

    host: str
    proxy: str
    ok: bool
    source: str | None = None
    reason: str | None = None


class PlaybackFailedRequest(BaseModel):
    """The method a player reported dead, so the next way to play the same item can be named."""

    source: str
    id: str
    method_tried: str = ""
    tried: list[str] = Field(default_factory=list)
    error: str | None = None


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat()


def _label(adapter: SourceAdapter) -> str:
    """The source's real name for the client; a stub that declares none answers with its id."""
    return getattr(adapter, "label", "") or getattr(adapter, "name", "")


def _also_on(
    rows: list[dict],
    index: Mapping[str, list[dict]],
    names: Mapping[str, str],
    *,
    title_key: str,
    source_key: str = "source",
) -> None:
    """Attach, to every row of a page, the other sources that carry the same title.

    The client shows one row per source when a title is picked from a screen that mixes providers,
    and it must not ask a second question per row to know where else the title lives. Rows from the
    source the row already belongs to are left out: that source is the row itself.
    """
    for row in rows:
        key = normalize_title(str(row.get(title_key) or ""))
        own = str(row.get(source_key) or "")
        row["also_on"] = [
            {
                "source": carrier["source"],
                "display_name": names.get(carrier["source"], carrier["source"]),
                "series_id": carrier["series_id"],
            }
            for carrier in index.get(key, [])
            if carrier["source"] != own
        ]


def _since_moment(value: str | None) -> datetime | None:
    """The instant a client asked from, or nothing when it did not ask for one."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="since must be ISO-8601") from error
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _content_item(row: Mapping[str, object]) -> ContentItem:
    """Rebuild the adapter's value object from the stored row, without trusting extra columns."""
    return ContentItem(
        source=str(row["source"]),
        source_id=str(row["source_id"]),
        title=str(row["title"]),
        series_title=str(row["series_title"]),
        category=str(row["category"] or ""),
        page_path=str(row["page_path"] or ""),
        data_target=str(row["data_target"] or ""),
        episode_no=row["episode_no"] if isinstance(row["episode_no"], int) else None,
        episode_label=row["episode_label"] if isinstance(row["episode_label"], str) else None,
        thumb_url=row["thumb_url"] if isinstance(row["thumb_url"], str) else None,
        published_hint=row["published_hint"] if isinstance(row["published_hint"], str) else None,
    )


def _sources_report(
    hosts: HostResolver | None,
    adapters: Mapping[str, SourceAdapter],
    storage: Storage,
) -> dict:
    """Where every source answers right now — read from memory or the file, never guessed.

    A source whose front moves is addressed by discovery: the address shown is the one this process
    proved last (memory) or the one it proved before the restart (the SQLite file). A platform with
    one canonical address shows its own. Nothing here triggers a search: the health check stays
    cheap and offline, and an address is only ever reported after a live page proved it.
    """
    entries: list[dict] = []
    known = hosts.known() if hosts is not None else {}
    statistics = hosts.statistics() if hosts is not None else {}
    for name, adapter in sorted(adapters.items()):
        if getattr(adapter, "platform_url", ""):
            entries.append(
                {
                    "name": name,
                    "display_name": _label(adapter),
                    "origin": getattr(adapter, "origin", "research"),
                    "enabled": adapter.enabled,
                    "address": adapter.platform_url,
                    "address_from": "platform",
                    "last_proved_at": None,
                }
            )
            continue
        remembered = storage.source_host(name)
        if name in known:
            address, origin, proved_at = known[name], "discovery", None
        elif remembered is not None:
            address, origin, proved_at = remembered[0], "database", _iso(remembered[1])
        else:
            address, origin, proved_at = None, None, None
        rule = hosts.rules.get(name) if hosts is not None else None
        entries.append(
            {
                "name": name,
                "display_name": _label(adapter),
                "origin": getattr(adapter, "origin", "research"),
                "enabled": adapter.enabled,
                "address": address,
                "address_from": origin,
                "last_proved_at": proved_at,
                "queries": list(rule.queries) if rule else [],
                "probe": rule.probe if rule else "",
            }
        )
    return {"sources": entries, "discovery": statistics}


def _method(stream: ResolvedStream, name: str | None = None, *, relaxed_tls: bool = False) -> dict:
    """One way to play an item, in the one shape every stream uses — DRM or not.

    A method that reaches the player through a proxy carries the named route in ``proxy``; the name
    is what the client reports back when that route does not play, so the service can tell which
    address it has already offered.
    """
    proxy = dict(stream.proxy) if stream.proxy else None
    if proxy is not None:
        proxy["name"] = name or ""
    if stream.drm:
        kind = "drm"
    elif proxy is not None:
        kind = "proxy"
    else:
        kind = "direct"
    return {
        "kind": kind,
        "url": stream.url,
        "headers": dict(stream.headers),
        "expires_at": _iso(stream.expires_at) if stream.expires_at else None,
        "is_direct": stream.is_direct,
        "via": stream.via,
        "proxy": proxy,
        "tls": {"verify": False} if relaxed_tls else None,
        "drm": dict(stream.drm) if stream.drm else None,
        "subtitles": [asdict(subtitle) for subtitle in stream.subtitles],
    }


def _resolve_payload(methods: list[dict]) -> dict:
    """The resolve answer: the ordered ways to play this item, first one also at the top level.

    ``methods`` is the contract: the client plays the first and takes the next one when it fails.
    The flat keys repeat the first method so a client that only knows the older answer keeps
    playing until it has been updated; they carry nothing the list does not.
    """
    first = methods[0]
    return {**first, "subtitles": first["subtitles"], "methods": methods}


def _route_label(route) -> str:
    """A route as the client names it back to us: the label alone would not say which address."""
    return f"proxy:{route.label} {route.address}" if route.address else "direct"


def _address_in_label(label: str) -> str:
    """The proxy address inside a route label, or nothing when the label names no proxy."""
    _, _, rest = (label or "").partition(":")
    _, _, address = rest.partition(" ")
    return address.strip()


def _label_of(method: Mapping[str, object]) -> str:
    """A way to play as the client names it back: its route label, or the kind when direct."""
    proxy = method.get("proxy")
    name = proxy.get("name") if isinstance(proxy, Mapping) else None
    if isinstance(name, str) and name:
        return f"proxy:{name}"
    return str(method.get("kind") or "")


class MethodMemory:
    """Which routes a player has already reported dead, per item, for a short window.

    The pool's own strikes need several failures before a proxy steps aside, but a user only says
    once that a route did not play: what came back from the player is skipped here, on the next
    resolve as well, so pressing play again cannot be handed the same dead address.
    """

    def __init__(self, ttl_seconds: int = 900, *, limit: int = 2048) -> None:
        self.ttl_seconds = max(0, ttl_seconds)
        self.limit = limit
        self._entries: dict[tuple[str, str], dict[str, float]] = {}
        self._lock = threading.Lock()

    def add(self, key: tuple[str, str], label: str) -> None:
        if not label or self.ttl_seconds <= 0:
            return
        now = time.monotonic()
        with self._lock:
            for stored_key, labels in list(self._entries.items()):
                fresh = {name: until for name, until in labels.items() if until > now}
                if fresh:
                    self._entries[stored_key] = fresh
                else:
                    self._entries.pop(stored_key, None)
            if len(self._entries) >= self.limit and key not in self._entries:
                oldest = min(self._entries, key=lambda item: max(self._entries[item].values()))
                self._entries.pop(oldest, None)
            labels = self._entries.setdefault(key, {})
            labels[label] = now + self.ttl_seconds

    def labels(self, key: tuple[str, str]) -> set[str]:
        now = time.monotonic()
        with self._lock:
            labels = self._entries.get(key) or {}
            return {name for name, until in labels.items() if until > now}


class ResolveCache:
    """Short-lived, bounded cache so pressing play twice in a row costs one request."""

    def __init__(self, ttl_seconds: int, *, limit: int = 512) -> None:
        self.ttl_seconds = ttl_seconds
        self.limit = limit
        self._entries: dict[tuple[str, str], tuple[float, ResolvedStream]] = {}
        self._lock = threading.Lock()

    def get(self, key: tuple[str, str]) -> ResolvedStream | None:
        if self.ttl_seconds <= 0:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            stored_at, stream = entry
            if now - stored_at > self.ttl_seconds:
                self._entries.pop(key, None)
                return None
            return stream

    def put(self, key: tuple[str, str], stream: ResolvedStream) -> None:
        if self.ttl_seconds <= 0:
            return
        with self._lock:
            if len(self._entries) >= self.limit:
                oldest = min(self._entries, key=lambda item: self._entries[item][0])
                self._entries.pop(oldest, None)
            self._entries[key] = (time.monotonic(), stream)


def create_app(
    settings: Settings,
    storage: Storage,
    adapters: Mapping[str, SourceAdapter],
    client: HttpClient,
    poller: Poller,
    router: ProxyRouter | None = None,
    *,
    hosts: HostResolver | None = None,
    credentials=None,
) -> FastAPI:
    app = FastAPI(
        title="krstream",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    started = time.monotonic()
    resolve_cache = ResolveCache(settings.resolve_cache_seconds)

    failed_routes = MethodMemory(settings.resolve_cache_seconds or 900)

    def routes_for(host: str, avoid: set[str] | None = None) -> list[Route]:
        """The ladder worth offering for this host, in order, without the routes already dead."""
        if router is None:
            return [Route("direct")] if "direct" not in (avoid or set()) else []
        skip = avoid or set()
        return [route for route in router.plan(host) if _route_label(route) not in skip]

    def ways_to_play(stream: ResolvedStream, key: tuple[str, str]) -> list[dict]:
        """Every way this item can be played, in order: the route that answered, then the rest.

        A stream that the source already answered with somebody else's address has exactly one way
        to play. Everything else — DRM or not, there is no difference here beyond the ``drm`` block
        each method carries — is proved before it is named: the source is asked directly once and,
        when it refuses this network or its certificate cannot be verified, a route that can carry
        it answers instead. The player asks the source for its own address through a named proxy,
        so no byte of media passes through this service. A route the player already reported dead
        for this item is not offered again.
        """
        host = urlsplit(stream.url).netloc
        if not stream.is_direct:
            relaxed = bool(router is not None and router.tls_relaxed(host))
            return [_method(stream, relaxed_tls=relaxed)]
        avoid = failed_routes.labels(key)
        if router is not None:
            # The first way a client is told to play is one this service has just proved. The probe
            # comes before the plan, because what it learns changes the plan: a source that refuses
            # this network is not offered directly any more, and a certificate this box will not
            # verify becomes a fact every method carries. A ranked guess costs the user the
            # player's whole timeout when it is wrong, so the probe is spent here, once.
            proven = router.handoff(host, stream.url, stream.headers)
            plan = routes_for(host, avoid)
            if proven is not None and _route_label(proven) not in avoid:
                # The proved route is named once: a plan that reached the same address under
                # another label would offer the player the same failing way twice.
                plan = [
                    proven,
                    *(route for route in plan if route.address != proven.address),
                ]
        else:
            plan = routes_for(host, avoid)
        relaxed = bool(router is not None and router.tls_relaxed(host))
        methods = []
        for route in plan:
            if route.address is None:
                methods.append(_method(stream, relaxed_tls=relaxed))
                continue
            hint = route.hint()
            if hint is None:
                continue
            handed = replace(stream, proxy=hint, via=f"proxy:{route.label}")
            methods.append(_method(handed, route.describe(), relaxed_tls=relaxed))
        return methods or [_method(stream, relaxed_tls=relaxed)]

    def require_token(request: Request) -> None:
        if settings.lan_open_access and _household_client(request):
            return
        header = request.headers.get("Authorization", "")
        scheme, _, presented = header.partition(" ")
        if scheme.lower() != "bearer" or not presented.strip():
            raise HTTPException(
                status_code=401,
                detail="Authorization: Bearer <token> is required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not hmac.compare_digest(presented.strip(), settings.api_token):
            raise HTTPException(status_code=403, detail="invalid token")

    guard = [Depends(require_token)]

    # -- health -------------------------------------------------------------

    @app.get("/v1/health")
    def health() -> JSONResponse:
        report = storage.stats()
        rows = {row["name"]: row for row in report["adapters"]}
        entries = []
        degraded = False
        for name, adapter in sorted(adapters.items()):
            row = rows.get(name, {})
            breaker = poller.breaker_state(adapter)
            error = redact(row.get("last_error"))
            if error or breaker != "closed":
                degraded = True
            entries.append(
                {
                    "name": name,
                    "enabled": bool(row.get("enabled", 1)),
                    "last_poll_at": row.get("last_poll_at"),
                    "last_ok_at": row.get("last_ok_at"),
                    "last_error": error,
                    "breaker_state": breaker,
                }
            )
        if not entries:
            degraded = True
        payload = {
            "status": "degraded" if degraded else "ok",
            "service": "krstream",
            "version": __version__,
            "uptime_seconds": int(time.monotonic() - started),
            "items": report["items"],
            "series": report["series"],
            "newest_first_seen": report["newest_first_seen"],
            "adapters": entries,
        }
        if router is not None:
            pool = router.stats()["pool"]
            payload["media_router"] = {
                "enabled": router.enabled,
                "pool": pool["usable"],
                "pool_size": pool["pool"],
                "banned": pool["banned"],
                "blacklisted": pool["blacklisted"],
                "last_discovery_at": pool["last_discovery_at"],
            }
        payload["sources"] = _sources_report(hosts, adapters, storage)
        if credentials is not None:
            # What a lane needs from the host, whether it was proved, and why it is missing — never
            # the value itself.
            reported = [
                credentials.status(adapter.name, credential)
                for _, adapter in sorted(adapters.items())
                for credential in getattr(adapter, "credential_names", ())
            ]
            payload["credentials"] = reported
            if any(entry["error"] and not entry["present"] for entry in reported):
                payload["status"] = "degraded"
        return JSONResponse(payload)

    @app.get("/v1/sources", dependencies=guard)
    def sources() -> dict:
        """The enabled sources, by their real names, with where each answers right now.

        The client builds no label of its own: it renders ``display_name`` and the address this
        answer carries, so a rotation changes the menu without a client release.
        """
        report = _sources_report(hosts, adapters, storage)
        return {"sources": report["sources"], "discovery": report["discovery"]}

    # -- catalogue ----------------------------------------------------------

    @app.get("/v1/categories", dependencies=guard)
    def categories(source: str | None = None, kind: str | None = None) -> dict:
        """What each source lists as its own sections right now, grouped by source.

        The rows come from the categories table the last polls wrote — each adapter reads its
        source's navigation live on every poll — so this answer changes when the source changes and
        never carries a list this service made up. A retired section is not offered.
        """
        groups = []
        for name, adapter in sorted(adapters.items()):
            if source and name != source:
                continue
            rows = storage.list_categories(source=name, kind=kind)
            groups.append(
                {
                    "source": name,
                    "display_name": _label(adapter),
                    "categories": [
                        {
                            "key": row["key"],
                            "title": row["title"],
                            "kind": row["kind"],
                            "position": row["position"],
                        }
                        for row in rows
                    ],
                }
            )
        return {"sources": groups}

    @app.get("/v1/series", dependencies=guard)
    def series(
        category: str | None = None,
        source: str | None = None,
        kind: str | None = None,
        sort: str = Query("recent", pattern="^(recent|popular)$"),
        limit: int = Query(200, ge=1, le=500),
    ) -> dict:
        rows = storage.list_series(
            category=category, source=source, kind=kind, sort=sort, limit=limit
        )
        names = {name: _label(adapter) for name, adapter in adapters.items()}
        _also_on(rows, storage.carriers(), names, title_key="title")
        return {"kind": kind, "sort": sort, "series": rows}

    @app.get("/v1/series/{series_id}/episodes", dependencies=guard)
    def episodes(
        series_id: str,
        source: str | None = None,
    ) -> dict:
        chosen = source
        if chosen is None:
            candidates = storage.series_sources(series_id)
            if len(candidates) > 1:
                raise HTTPException(
                    status_code=409,
                    detail="this id exists in more than one source; pass ?source=",
                )
            if not candidates:
                raise HTTPException(status_code=404, detail="unknown series")
            chosen = candidates[0]
        rows = storage.episodes(chosen, series_id)
        if not rows:
            raise HTTPException(status_code=404, detail="unknown series")
        return {"source": chosen, "series_id": series_id, "episodes": rows}

    @app.get("/v1/news", dependencies=guard)
    def news(
        since: str | None = None,
        limit: int = Query(60, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> dict:
        """The newest media across every provider, paginated, grouped by source.

        ``items`` is the flat page in publish order, which is what a client walks; ``sources``
        groups the same rows under their source with the name the backend reports, so the menu
        can badge each entry without knowing a source by heart.
        """
        moment = _since_moment(since)
        rows = storage.list_latest(since=moment, limit=limit, offset=offset)
        total = storage.count_latest(since=moment)
        names = {name: _label(adapter) for name, adapter in adapters.items()}
        _also_on(rows, storage.carriers(), names, title_key="series_title")
        groups: dict[str, list[dict]] = {}
        for row in rows:
            groups.setdefault(str(row["source"]), []).append(row)
        return {
            "since": _iso(moment) if moment else None,
            "limit": limit,
            "offset": offset,
            "count": len(rows),
            "total": total,
            "items": rows,
            "sources": [
                {"source": name, "display_name": names.get(name, name), "items": grouped}
                for name, grouped in groups.items()
            ],
        }

    @app.get("/v1/new", dependencies=guard)
    def new(
        since: str | None = None,
        source: str | None = None,
        limit: int = Query(200, ge=1, le=500),
    ) -> dict:
        moment = _since_moment(since)
        if moment is None:
            moment = datetime.now(UTC) - timedelta(days=DEFAULT_NEW_WINDOW_DAYS)
        rows = storage.list_new(moment, source=source, limit=limit)
        return {"since": _iso(moment), "count": len(rows), "items": rows}

    @app.get("/v1/search", dependencies=guard)
    def search(
        q: str = Query(..., min_length=1, max_length=200),
        source: str | None = None,
        limit: int = Query(100, ge=1, le=500),
    ) -> dict:
        rows = storage.search(q, source=source, limit=limit)
        # Every hit carries where else the same title is carried, so the client can ask the user
        # which source to play from without a second round trip per row.
        by_title = storage.title_sources(q)
        names = {name: _label(adapter) for name, adapter in adapters.items()}
        _also_on(rows, storage.carriers(), names, title_key="series_title")

        def where(title: str) -> list[dict]:
            found = by_title.get(normalize_title(title), [])
            return [
                {"source": name, "display_name": names.get(name, name)}
                for name in found
                if not source or name == source
            ]

        for row in rows:
            row["sources"] = where(str(row["series_title"]))

        live: list[dict] = []
        for name, adapter in sorted(adapters.items()):
            if source and name != source:
                continue
            try:
                found = adapter.search(q)
            except AdapterUnsupported:
                continue
            except AdapterError as error:
                live.append({"source": name, "error": redact(str(error))})
                continue
            for item in found:
                entry = {
                    "source": item.source,
                    "source_id": item.source_id,
                    "title": item.title,
                    "series_id": item.series_key,
                    "series_title": item.series_title,
                    "category": item.category,
                    "episode_no": item.episode_no,
                    "published_at": _iso(item.published_at) if item.published_at else None,
                    "thumb_url": item.thumb_url,
                    "sources": where(item.series_title)
                    or [
                        {
                            "source": item.source,
                            "display_name": names.get(item.source, item.source),
                        }
                    ],
                }
                live.append(entry)
        _also_on(live, storage.carriers(), names, title_key="series_title")
        return {"query": q, "items": rows, "live": live}

    # -- the click ----------------------------------------------------------

    @app.post("/v1/resolve", dependencies=guard)
    def resolve(payload: ResolveRequest, http_request: Request) -> dict:
        adapter = adapters.get(payload.source)
        if adapter is None:
            raise HTTPException(status_code=404, detail=f"unknown source {payload.source!r}")
        item = storage.find_item(payload.source, payload.id)
        if item is None:
            raise HTTPException(status_code=404, detail="unknown item")
        key = (payload.source, payload.id)
        cached = resolve_cache.get(key)
        if cached is not None:
            return _resolve_payload(ways_to_play(cached, key))
        try:
            stream = adapter.resolve(_content_item(item))
        except AdapterUnsupported as error:
            raise HTTPException(status_code=501, detail=str(error)) from error
        except CircuitOpen as error:
            raise HTTPException(
                status_code=503,
                detail="source is backing off; retry shortly",
                headers={"Retry-After": "60"},
            ) from error
        except (FetchError, AdapterError) as error:
            raise HTTPException(status_code=502, detail=redact(str(error))) from error
        except Exception as error:  # noqa: BLE001 - a broken page must be a clean 502
            raise HTTPException(
                status_code=502, detail=f"{type(error).__name__}: {redact(str(error))}"
            ) from error
        resolve_cache.put(key, stream)
        return _resolve_payload(ways_to_play(stream, key))

    @app.post("/v1/playback/failed", dependencies=guard)
    def playback_failed(payload: PlaybackFailedRequest) -> dict:
        """The next way to play the SAME item, after the way the player was handed did not play.

        The stream never passes through this service, so the player is the only witness that a
        route is dead: the route it names is counted against the pool, remembered for this item,
        and the next route that can carry it is handed back. When every route has been tried the
        answer says so, with the list of what was tried, instead of naming a route that already
        failed.
        """
        adapter = adapters.get(payload.source)
        if adapter is None:
            raise HTTPException(status_code=404, detail=f"unknown source {payload.source!r}")
        item = storage.find_item(payload.source, payload.id)
        if item is None:
            raise HTTPException(status_code=404, detail="unknown item")
        key = (payload.source, payload.id)
        stream = resolve_cache.get(key)
        if stream is None:
            try:
                stream = adapter.resolve(_content_item(item))
            except AdapterUnsupported as error:
                raise HTTPException(status_code=501, detail=str(error)) from error
            except CircuitOpen as error:
                raise HTTPException(
                    status_code=503,
                    detail="source is backing off; retry shortly",
                    headers={"Retry-After": "60"},
                ) from error
            except (FetchError, AdapterError) as error:
                raise HTTPException(status_code=502, detail=redact(str(error))) from error
            except Exception as error:  # noqa: BLE001 - a broken page must be a clean 502
                raise HTTPException(
                    status_code=502, detail=f"{type(error).__name__}: {redact(str(error))}"
                ) from error
            resolve_cache.put(key, stream)
        tried = [
            label.strip() for label in payload.tried if isinstance(label, str) and label.strip()
        ]
        if payload.method_tried and payload.method_tried.strip() not in tried:
            tried.append(payload.method_tried.strip())
        for label in tried:
            failed_routes.add(key, label)
        host = urlsplit(stream.url).netloc
        if router is not None:
            for label in tried:
                address = _address_in_label(label)
                if address:
                    router.note_outcome(host, address, ok=False)
        methods = ways_to_play(stream, key)
        methods = [method for method in methods if _label_of(method) not in tried]
        if not methods:
            # A stream the source already answered with somebody else's address has no second
            # route to swap in, and saying otherwise would only loop the player.
            return {"exhausted": True, "tried": tried, "methods": [], "reason": "no route left"}
        return {"exhausted": False, "tried": tried, **_resolve_payload(methods)}

    @app.post("/v1/proxy_outcome", dependencies=guard)
    def proxy_outcome(payload: ProxyOutcomeRequest) -> dict:
        """The player's verdict on a named route, so the pool learns without carrying the stream.

        Nothing about the media passes through this service in the hand-off, which means this is the
        only place a route's success or failure can be noticed, and the only way a proxy that works
        for a host becomes sticky.
        """
        host = payload.host.strip()
        address = payload.proxy.strip().removeprefix("http://").removeprefix("https://").rstrip("/")
        if not host or not address:
            raise HTTPException(status_code=422, detail="host and proxy are required")
        if router is None:
            return JSONResponse(
                {"recorded": False, "reason": "this service has no media router"}, status_code=202
            )
        recorded = router.note_outcome(host, address, ok=payload.ok)
        reason = None if recorded else "unknown proxy: this service never named that address"
        return {"recorded": recorded, "host": host, "proxy": address, "reason": reason}

    # -- stats --------------------------------------------------------------

    @app.get("/v1/stats", dependencies=guard)
    def stats() -> dict:
        report = storage.stats()
        report["db_bytes"] = storage.size_bytes()
        if router is not None:
            hosts = tuple(sorted(router.pool.known_hosts()))[:20]
            report["media_router"] = router.stats(hosts=hosts)
        report["polls"] = {
            name: {
                "ok": result.ok,
                "categories_ok": result.categories_ok,
                "categories_failed": result.categories_failed,
                "seen": result.seen,
                "new": result.new,
                "updated": result.updated,
                "duration_ms": result.duration_ms,
            }
            for name, result in poller.last_results.items()
        }
        return report

    return app
