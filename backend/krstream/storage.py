"""Thread-safe facade over the single SQLite file.

The poll loop runs in scheduler threads and the API answers from worker threads; one connection with
a lock is simpler and smaller than a pool, and SQLite in WAL mode is fast enough for one household.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from krstream import db
from krstream.models import ContentItem


class Storage:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection = db.connect(self.path)
        db.migrate(self._conn)

    # -- lifecycle ----------------------------------------------------------

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def size_bytes(self) -> int:
        """Bytes on disk, write-ahead log included: with WAL, the .sqlite3 file alone lies."""
        if self.path == ":memory:":
            return 0
        total = 0
        for candidate in (self.path, f"{self.path}-wal"):
            try:
                total += Path(candidate).stat().st_size
            except OSError:
                continue
        return total

    # -- adapters -----------------------------------------------------------

    def ensure_adapter(self, name: str, *, enabled: bool = True) -> None:
        with self._lock:
            db.ensure_adapter(self._conn, name, enabled=enabled)

    def record_poll(
        self,
        name: str,
        *,
        ok: bool,
        error: str | None = None,
        at: datetime | None = None,
    ) -> None:
        with self._lock:
            db.record_poll(self._conn, name, ok=ok, error=error, at=at)

    def set_breaker(self, name: str, state: str) -> None:
        with self._lock:
            db.set_breaker(self._conn, name, state)

    # -- content ------------------------------------------------------------

    def upsert_items(self, items: Iterable[ContentItem]) -> db.UpsertSummary:
        with self._lock:
            return db.upsert_items(self._conn, items)

    def list_new(
        self,
        since: datetime,
        *,
        source: str | None = None,
        limit: int = 200,
    ) -> list[dict]:
        with self._lock:
            return db.list_new(self._conn, since, source=source, limit=limit)

    def list_latest(
        self,
        *,
        since: datetime | None = None,
        limit: int = 60,
        offset: int = 0,
    ) -> list[dict]:
        with self._lock:
            return db.list_latest(self._conn, since=since, limit=limit, offset=offset)

    def count_latest(self, *, since: datetime | None = None) -> int:
        with self._lock:
            return db.count_latest(self._conn, since=since)

    def list_series(
        self,
        *,
        category: str | None = None,
        source: str | None = None,
        kind: str | None = None,
        sort: str = "recent",
        limit: int = 200,
    ) -> list[dict]:
        with self._lock:
            return db.list_series(
                self._conn,
                category=category,
                source=source,
                kind=kind,
                sort=sort,
                limit=limit,
            )

    # -- the categories each source exposes now -----------------------------

    def replace_categories(
        self,
        source: str,
        entries,
        *,
        now: datetime | None = None,
    ) -> int:
        with self._lock:
            return db.replace_categories(self._conn, source, entries, now=now)

    def list_categories(
        self,
        *,
        source: str | None = None,
        kind: str | None = None,
        live_only: bool = True,
    ) -> list[dict]:
        with self._lock:
            return db.list_categories(self._conn, source=source, kind=kind, live_only=live_only)

    def categories_for(self, source: str):
        with self._lock:
            return db.categories_for(self._conn, source)

    def episodes(self, source: str, series_source_id: str) -> list[dict]:
        with self._lock:
            return db.episodes(self._conn, source, series_source_id)

    def series_sources(self, series_source_id: str) -> list[str]:
        with self._lock:
            return db.series_sources(self._conn, series_source_id)

    def find_item(self, source: str, source_id: str) -> dict | None:
        with self._lock:
            return db.find_item(self._conn, source, source_id)

    def search(self, query: str, *, source: str | None = None, limit: int = 100) -> list[dict]:
        with self._lock:
            return db.search_items(self._conn, query, source=source, limit=limit)

    def title_sources(self, query: str, *, limit: int = 2000) -> dict[str, list[str]]:
        with self._lock:
            return db.title_sources(self._conn, query, limit=limit)

    def carriers(self, *, limit: int = 40000) -> dict[str, list[dict]]:
        with self._lock:
            return db.carrier_index(self._conn, limit=limit)

    def stats(self) -> dict:
        with self._lock:
            return db.stats(self._conn)

    # -- the proxy pool -----------------------------------------------------

    def list_proxies(self) -> list[dict]:
        with self._lock:
            return db.list_proxies(self._conn)

    def list_proxy_hosts(self) -> list[dict]:
        with self._lock:
            return db.list_proxy_hosts(self._conn)

    def save_proxies(self, rows) -> None:
        with self._lock:
            db.save_proxies(self._conn, rows)

    def save_proxy_host(self, row) -> None:
        with self._lock:
            db.save_proxy_host(self._conn, row)

    def delete_proxies(self, addresses) -> None:
        with self._lock:
            db.delete_proxies(self._conn, list(addresses))

    def list_blacklist(self) -> list[dict]:
        with self._lock:
            return db.list_blacklist(self._conn)

    def save_blacklist(self, rows) -> None:
        with self._lock:
            db.save_blacklist(self._conn, rows)

    def delete_blacklist(self, addresses) -> None:
        with self._lock:
            db.delete_blacklist(self._conn, list(addresses))

    def record_discovery(
        self,
        *,
        found: int,
        added: int,
        ok: bool,
        error: str | None = None,
        at: datetime | None = None,
    ) -> None:
        with self._lock:
            db.record_discovery(self._conn, found=found, added=added, ok=ok, error=error, at=at)

    def discovery(self) -> dict | None:
        with self._lock:
            return db.discovery(self._conn)

    # -- where the sources answer -------------------------------------------

    def source_host(self, name: str) -> tuple[str, datetime] | None:
        with self._lock:
            return db.source_host(self._conn, name)

    def remember_source_host(self, name: str, base_url: str, at: datetime | None = None) -> None:
        with self._lock:
            db.remember_source_host(self._conn, name, base_url, at=at)

    def forget_source_host(self, name: str) -> None:
        with self._lock:
            db.forget_source_host(self._conn, name)

    # -- credentials the lanes need at runtime ------------------------------

    def save_credential(
        self,
        source: str,
        name: str,
        value: str,
        *,
        provenance: str,
        verified_at: datetime | None = None,
        expires_at: datetime | None = None,
    ) -> None:
        with self._lock:
            db.save_credential(
                self._conn,
                source,
                name,
                value,
                provenance=provenance,
                verified_at=verified_at,
                expires_at=expires_at,
            )

    def credential(self, source: str, name: str) -> dict | None:
        with self._lock:
            return db.credential(self._conn, source, name)

    def forget_credential(self, source: str, name: str) -> None:
        with self._lock:
            db.forget_credential(self._conn, source, name)
