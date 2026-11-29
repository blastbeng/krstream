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

    def list_series(
        self,
        *,
        category: str | None = None,
        source: str | None = None,
        limit: int = 200,
    ) -> list[dict]:
        with self._lock:
            return db.list_series(self._conn, category=category, source=source, limit=limit)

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

    def stats(self) -> dict:
        with self._lock:
            return db.stats(self._conn)
