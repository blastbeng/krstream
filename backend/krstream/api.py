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
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from krstream import __version__
from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter
from krstream.config import Settings
from krstream.httpclient import CircuitOpen, FetchError, HttpClient, redact
from krstream.models import ContentItem, ResolvedStream
from krstream.poller import Poller
from krstream.storage import Storage

DEFAULT_NEW_WINDOW_DAYS = 7


class ResolveRequest(BaseModel):
    source: str
    id: str


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat()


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


def _resolve_payload(stream: ResolvedStream) -> dict:
    return {
        "url": stream.url,
        "headers": dict(stream.headers),
        "expires_at": _iso(stream.expires_at) if stream.expires_at else None,
        "is_direct": stream.is_direct,
        "drm": dict(stream.drm) if stream.drm else None,
        "subtitles": [asdict(subtitle) for subtitle in stream.subtitles],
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
        return JSONResponse(
            {
                "status": "degraded" if degraded else "ok",
                "service": "krstream",
                "version": __version__,
                "uptime_seconds": int(time.monotonic() - started),
                "items": report["items"],
                "series": report["series"],
                "newest_first_seen": report["newest_first_seen"],
                "adapters": entries,
            }
        )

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
    def resolve(request: ResolveRequest) -> dict:
        adapter = adapters.get(request.source)
        if adapter is None:
            raise HTTPException(status_code=404, detail=f"unknown source {request.source!r}")
        item = storage.find_item(request.source, request.id)
        if item is None:
            raise HTTPException(status_code=404, detail="unknown item")
        key = (request.source, request.id)
        cached = resolve_cache.get(key)
        if cached is not None:
            return _resolve_payload(cached)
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
        return _resolve_payload(stream)

    # -- stats --------------------------------------------------------------

    @app.get("/v1/stats", dependencies=guard)
    def stats() -> dict:
        report = storage.stats()
        report["db_bytes"] = storage.size_bytes()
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
