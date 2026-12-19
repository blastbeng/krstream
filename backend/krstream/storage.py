"""Thread-safe facade over the single SQLite file.

The poll loop runs in scheduler threads and the API answers from worker threads; one connection with
a lock is simpler and smaller than a pool, and SQLite in WAL mode is fast enough for one household.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable, Sequence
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
        db.reconcile_series_keys(self._conn)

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

    # -- where each paginated grid was left ---------------------------------

    def walk_state(self, source: str) -> list[dict]:
        with self._lock:
            return db.walk_state(self._conn, source)

    def save_walk_state(self, source: str, rows, *, now: datetime | None = None) -> None:
        with self._lock:
            db.save_walk_state(self._conn, source, rows, now=now)

    # -- content ------------------------------------------------------------

    def upsert_items(
        self,
        items: Iterable[ContentItem],
        *,
        now: datetime | None = None,
        universal: bool = False,
    ) -> db.UpsertSummary:
        with self._lock:
            return db.upsert_items(self._conn, items, now=now, universal=universal)

    def list_new(
        self,
        since: datetime,
        *,
        source: str | None = None,
        sources: Sequence[str] | None = None,
        limit: int = 200,
    ) -> list[dict]:
        with self._lock:
            return db.list_new(self._conn, since, source=source, sources=sources, limit=limit)

    def list_latest(
        self,
        *,
        since: datetime | None = None,
        sources: Sequence[str] | None = None,
        limit: int = 60,
        offset: int = 0,
    ) -> list[dict]:
        with self._lock:
            return db.list_latest(
                self._conn, since=since, sources=sources, limit=limit, offset=offset
            )

    def count_latest(
        self, *, since: datetime | None = None, sources: Sequence[str] | None = None
    ) -> int:
        with self._lock:
            return db.count_latest(self._conn, since=since, sources=sources)

    def list_series(
        self,
        *,
        category: str | None = None,
        source: str | None = None,
        sources: Sequence[str] | None = None,
        kind: str | None = None,
        sort: str = "recent",
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict]:
        with self._lock:
            return db.list_series(
                self._conn,
                category=category,
                source=source,
                sources=sources,
                kind=kind,
                sort=sort,
                limit=limit,
                offset=offset,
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

    # -- the description each source publishes (§9.2a) ----------------------

    def series_missing_description(
        self,
        source: str,
        *,
        limit: int = 40,
        older_than: str | None = None,
    ) -> list[dict]:
        with self._lock:
            return db.series_missing_description(
                self._conn, source, limit=limit, older_than=older_than
            )

    def set_series_description(
        self,
        source: str,
        series_key: str,
        description: str,
        *,
        poster_url: str | None = None,
        now: datetime | None = None,
    ) -> int:
        with self._lock:
            return db.set_series_description(
                self._conn,
                source,
                series_key,
                description,
                poster_url=poster_url,
                now=now,
            )

    def find_item(self, source: str, source_id: str) -> dict | None:
        with self._lock:
            return db.find_item(self._conn, source, source_id)

    def newest_item(self, source: str) -> dict | None:
        """The newest row a source has: what the pool proves a candidate against."""
        with self._lock:
            return db.newest_item(self._conn, source)

    def search(
        self,
        query: str,
        *,
        source: str | None = None,
        sources: Sequence[str] | None = None,
        limit: int = 100,
    ) -> list[dict]:
        with self._lock:
            return db.search_items(self._conn, query, source=source, sources=sources, limit=limit)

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

    # -- the VPN pool -------------------------------------------------------

    def list_vpn_endpoints(self) -> list[dict]:
        with self._lock:
            return db.list_vpn_endpoints(self._conn)

    def list_vpn_hosts(self) -> list[dict]:
        with self._lock:
            return db.list_vpn_hosts(self._conn)

    def save_vpn_endpoints(self, rows) -> None:
        with self._lock:
            db.save_vpn_endpoints(self._conn, rows)

    def save_vpn_host(self, row) -> None:
        with self._lock:
            db.save_vpn_host(self._conn, row)

    def delete_vpn_endpoints(self, ids) -> None:
        with self._lock:
            db.delete_vpn_endpoints(self._conn, list(ids))

    # -- where the sources answer -------------------------------------------

    def source_host(self, name: str) -> tuple[str, datetime, datetime | None] | None:
        with self._lock:
            return db.source_host(self._conn, name)

    def remember_source_host(self, name: str, base_url: str, at: datetime | None = None) -> None:
        with self._lock:
            db.remember_source_host(self._conn, name, base_url, at=at)

    def mark_source_host_stale(self, name: str, at: datetime | None = None) -> None:
        with self._lock:
            db.mark_source_host_stale(self._conn, name, at=at)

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

    # -- accounts and sessions ----------------------------------------------

    def create_user(self, username: str, password_hash: str, **options) -> int:
        with self._lock:
            return db.create_user(self._conn, username, password_hash, **options)

    def user_by_name(self, username: str) -> dict | None:
        with self._lock:
            return db.user_by_name(self._conn, username)

    def user_by_id(self, user_id: int) -> dict | None:
        with self._lock:
            return db.user_by_id(self._conn, user_id)

    def user_by_api_key(self, key_hash: str) -> dict | None:
        with self._lock:
            return db.user_by_api_key(self._conn, key_hash)

    def list_users(self) -> list[dict]:
        with self._lock:
            return db.list_users(self._conn)

    def count_admins(self) -> int:
        with self._lock:
            return db.count_admins(self._conn)

    def set_approved(self, user_id: int, approved: bool) -> None:
        with self._lock:
            db.set_approved(self._conn, user_id, approved)

    def set_enabled(self, user_id: int, enabled: bool) -> None:
        with self._lock:
            db.set_enabled(self._conn, user_id, enabled)

    def set_password(self, user_id: int, password_hash: str) -> None:
        with self._lock:
            db.set_password(self._conn, user_id, password_hash)

    def set_role(self, user_id: int, role: str) -> None:
        with self._lock:
            db.set_role(self._conn, user_id, role)

    def set_api_key(self, user_id: int, key_hash: str, prefix: str, **options) -> None:
        with self._lock:
            db.set_api_key(self._conn, user_id, key_hash, prefix, **options)

    def clear_api_key(self, user_id: int) -> None:
        with self._lock:
            db.clear_api_key(self._conn, user_id)

    def touch_api_key(self, user_id: int, **options) -> None:
        with self._lock:
            db.touch_api_key(self._conn, user_id, **options)

    def touch_login(self, user_id: int, **options) -> None:
        with self._lock:
            db.touch_login(self._conn, user_id, **options)

    def delete_user(self, user_id: int) -> None:
        with self._lock:
            db.delete_user(self._conn, user_id)

    def create_session(
        self,
        token_hash: str,
        user_id: int,
        *,
        created_at: datetime,
        expires_at: datetime,
    ) -> None:
        with self._lock:
            db.create_session(
                self._conn,
                token_hash,
                user_id,
                created_at=created_at,
                expires_at=expires_at,
            )

    def session_user(self, token_hash: str) -> dict | None:
        with self._lock:
            return db.session_user(self._conn, token_hash)

    def delete_session(self, token_hash: str) -> None:
        with self._lock:
            db.delete_session(self._conn, token_hash)

    def delete_user_sessions(self, user_id: int) -> None:
        with self._lock:
            db.delete_user_sessions(self._conn, user_id)

    def purge_sessions(self) -> int:
        with self._lock:
            return db.purge_sessions(self._conn)
