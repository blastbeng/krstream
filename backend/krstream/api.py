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
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from krstream import __version__
from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter
from krstream.config import Settings
from krstream.discovery import HostResolver
from krstream.httpclient import CircuitOpen, FetchError, HttpClient, redact
from krstream.mediaproxy import (
    MANIFEST_CONTENT_TYPE,
    MAX_BUFFERED_BYTES,
    MOUNT,
    MediaProxy,
    MediaProxyError,
    is_manifest,
    pick_response_headers,
    proxy_path,
    rewrite_manifest,
    split_proxy_path,
    stream_from,
)
from krstream.models import ContentItem, ResolvedStream
from krstream.poller import Poller
from krstream.storage import Storage

DEFAULT_NEW_WINDOW_DAYS = 7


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


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat()


def _router_of(media_proxy: MediaProxy):
    """The route ladder, when this service was booted with one."""
    router = getattr(media_proxy, "router", None)
    return router if router is not None else None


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
                "address": address,
                "address_from": origin,
                "last_proved_at": proved_at,
                "queries": list(rule.queries) if rule else [],
                "probe": rule.probe if rule else "",
            }
        )
    return {"sources": entries, "discovery": statistics}


def _resolve_payload(stream: ResolvedStream) -> dict:
    return {
        "url": stream.url,
        "headers": dict(stream.headers),
        "expires_at": _iso(stream.expires_at) if stream.expires_at else None,
        "is_direct": stream.is_direct,
        "drm": dict(stream.drm) if stream.drm else None,
        "subtitles": [asdict(subtitle) for subtitle in stream.subtitles],
        "proxy": dict(stream.proxy) if stream.proxy else None,
        "via": stream.via,
    }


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
    media_proxy: MediaProxy | None = None,
    *,
    hosts: HostResolver | None = None,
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
    media_proxy = media_proxy or MediaProxy(
        settings.media_proxy_url,
        user_agent=settings.user_agent,
        timeout_seconds=settings.request_timeout_seconds,
    )

    def proxied(source: str, stream: ResolvedStream, base_url: str) -> ResolvedStream:
        """A direct stream the player cannot reach itself is handed the route that can reach it.

        Only the lanes the operator named are touched, and only non-DRM direct streams: the player
        is told a proxy route and asks the source for its own address through it, so the media never
        passes through this service. When no route can be named — no router on this service, or no
        candidate — the address of this service is the remaining answer, and the stream is fetched
        here after all.
        """
        if not media_proxy.enabled or source not in settings.media_proxy_sources:
            return stream
        if stream.drm is not None or not stream.is_direct:
            return stream
        local = proxy_path(stream.url)
        if not local:
            return stream
        host = urlsplit(stream.url).netloc
        if settings.media_proxy_mode == "client":
            router = _router_of(media_proxy)
            route = router.named_route(host) if router is not None else None
            hint = route.hint() if route is not None else None
            if hint is not None and route is not None:
                return replace(stream, proxy=hint, via=f"proxy:{route.label}")
        media_proxy.remember(host, stream.headers)
        return replace(
            stream,
            url=f"{base_url}{local}",
            headers=dict(stream.headers, Authorization=f"Bearer {settings.api_token}"),
            via="service",
        )

    def require_token(request: Request) -> None:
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
        router = _router_of(media_proxy)
        if router is not None:
            pool = router.stats()["pool"]
            payload["media_router"] = {
                "enabled": router.enabled,
                "mode": settings.media_proxy_mode,
                "pool": pool["usable"],
                "pool_size": pool["pool"],
                "banned": pool["banned"],
                "blacklisted": pool["blacklisted"],
                "last_discovery_at": pool["last_discovery_at"],
            }
        payload["sources"] = _sources_report(hosts, adapters, storage)
        return JSONResponse(payload)

    # -- catalogue ----------------------------------------------------------

    @app.get("/v1/categories", dependencies=guard)
    def categories() -> dict:
        groups = []
        for name, adapter in sorted(adapters.items()):
            try:
                entries = [
                    {"key": entry.key, "title": entry.title} for entry in adapter.categories()
                ]
            except AdapterError as error:
                raise HTTPException(status_code=502, detail=redact(str(error))) from error
            groups.append({"source": name, "categories": entries})
        return {"sources": groups}

    @app.get("/v1/series", dependencies=guard)
    def series(
        category: str | None = None,
        source: str | None = None,
        limit: int = Query(200, ge=1, le=500),
    ) -> dict:
        rows = storage.list_series(category=category, source=source, limit=limit)
        return {"series": rows}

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

    @app.get("/v1/new", dependencies=guard)
    def new(
        since: str | None = None,
        source: str | None = None,
        limit: int = Query(200, ge=1, le=500),
    ) -> dict:
        if since:
            try:
                moment = datetime.fromisoformat(since)
            except ValueError as error:
                raise HTTPException(status_code=422, detail="since must be ISO-8601") from error
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
        else:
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
                live.append(
                    {
                        "source": item.source,
                        "source_id": item.source_id,
                        "title": item.title,
                        "series_id": item.series_key,
                        "series_title": item.series_title,
                        "category": item.category,
                        "episode_no": item.episode_no,
                        "published_at": _iso(item.published_at) if item.published_at else None,
                        "thumb_url": item.thumb_url,
                    }
                )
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
        base_url = str(http_request.base_url).rstrip("/")
        key = (payload.source, payload.id)
        cached = resolve_cache.get(key)
        if cached is not None:
            return _resolve_payload(proxied(payload.source, cached, base_url))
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
        return _resolve_payload(proxied(payload.source, stream, base_url))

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
        router = _router_of(media_proxy)
        if router is None:
            return JSONResponse(
                {"recorded": False, "reason": "this service has no media router"}, status_code=202
            )
        recorded = router.note_outcome(host, address, ok=payload.ok)
        reason = None if recorded else "unknown proxy: this service never named that address"
        return {"recorded": recorded, "host": host, "proxy": address, "reason": reason}

    # -- the media passthrough ---------------------------------------------

    @app.api_route(
        f"{MOUNT}/{{full_path:path}}",
        methods=["GET", "HEAD"],
        dependencies=guard,
    )
    def media(full_path: str, http_request: Request) -> Response:
        """Stream one media address of a lane the operator put behind the proxy.

        A playlist is rewritten so the player's next request comes back here too; everything else,
        including a byte range in the middle of a video, is passed through as it arrives. A refusal
        from the source is reported as a refusal, never smoothed over.
        """
        target = split_proxy_path(f"{MOUNT}/{full_path}")
        if target is None:
            raise HTTPException(status_code=404, detail="not an address this service minted")
        if http_request.url.query:
            target = replace(target, query=http_request.url.query)
        if not media_proxy.knows(target.host):
            raise HTTPException(status_code=404, detail="this service never handed out that host")
        try:
            response = media_proxy.open(
                target.url, media_proxy.request_headers(target.host, dict(http_request.headers))
            )
        except MediaProxyError as error:
            raise HTTPException(status_code=502, detail=redact(str(error))) from error
        except Exception as error:  # noqa: BLE001 - a dead proxy must be a clean 502
            raise HTTPException(
                status_code=502, detail=f"{type(error).__name__}: {redact(str(error))}"
            ) from error

        out = pick_response_headers(response.headers)
        status = response.status
        if status >= 400:
            body = response.read(MAX_BUFFERED_BYTES)
            response.close()
            content = body or f"the media host answered HTTP {status}".encode()
            out.pop("content-length", None)
            return Response(content=content, status_code=status, headers=out)

        content_type = out.get("content-type")
        if http_request.method == "HEAD":
            response.close()
            return Response(status_code=status, headers=out, media_type=content_type)

        if "range" not in {key.lower() for key in http_request.headers} and is_manifest(
            target.url, content_type
        ):
            text = response.read(MAX_BUFFERED_BYTES).decode("utf-8", errors="replace")
            response.close()
            rewritten = rewrite_manifest(text, target.url)
            out.pop("content-length", None)
            return Response(
                content=rewritten.encode("utf-8"),
                status_code=status,
                headers=out,
                media_type=MANIFEST_CONTENT_TYPE,
            )
        return StreamingResponse(
            stream_from(response),
            status_code=status,
            headers=out,
            media_type=content_type,
        )

    # -- stats --------------------------------------------------------------

    @app.get("/v1/stats", dependencies=guard)
    def stats() -> dict:
        report = storage.stats()
        report["db_bytes"] = storage.size_bytes()
        router = _router_of(media_proxy)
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
