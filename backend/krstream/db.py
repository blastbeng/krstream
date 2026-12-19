"""SQLite storage: schema migrations, the upsert the poll loop uses, and the queries behind the API.

One file, no ORM, additive migrations only. Everything a restart needs lives in here, so the whole
catalogue can be rebuilt by polling again.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from krstream.models import KIND_OTHER, Category, ContentItem, match_key, series_key

MIGRATIONS_DIR = Path(__file__).with_name("migrations")


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    """UTC ISO-8601 with a fixed shape, so string comparison in SQL is chronological."""
    return moment.astimezone(UTC).replace(microsecond=0).isoformat()


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _in_clause(column: str, values: Sequence[str], params: list[object]) -> str:
    """``column IN (...)`` for the sources this service feeds; an empty set matches nothing.

    Rows from an adapter that is no longer fed stay in the file as history, but no menu may offer
    them: the answer must describe what the service carries now.
    """
    if not values:
        return "1 = 0"
    params.extend(values)
    placeholders = ", ".join("?" for _ in values)
    return f"{column} IN ({placeholders})"


@dataclass(frozen=True, slots=True)
class UpsertSummary:
    seen: int = 0
    new: int = 0
    updated: int = 0


def connect(path: str | Path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    # The service runs from a read-only root with a deliberately tiny tmpfs on /tmp (§15.4), so a
    # sort that outgrows it answers SQLITE_FULL and the whole menu dies. Temp b-trees live in
    # memory instead: the catalogue queries are bounded and small, and no query may depend on a
    # scratch filesystem this deployment does not have.
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def migrate(conn: sqlite3.Connection, migrations_dir: Path = MIGRATIONS_DIR) -> list[int]:
    """Apply every migration that has not run yet, in file-name order."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version    INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    applied = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
    ran: list[int] = []
    for path in sorted(migrations_dir.glob("*.sql")):
        try:
            version = int(path.name.split("_", 1)[0])
        except ValueError as error:  # pragma: no cover - a broken filename is a developer mistake
            raise ValueError(f"migration {path.name} does not start with a number") from error
        if version in applied:
            continue
        with conn:
            conn.executescript(path.read_text(encoding="utf-8"))
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (version, path.name, iso(utcnow())),
            )
        ran.append(version)
    return ran


def reconcile_series_keys(conn: sqlite3.Connection) -> int:
    """Fold a series the source spells with and without spaces into the one row it is.

    Korean titles are printed both ways ("아는 형님" / "아는형님"); treating the gap as identity
    split one show into two rows with half its episodes each. The identity is now spacing-blind,
    so an existing file is reconciled once on start: the episodes move to the surviving row and
    the duplicate series is removed. Idempotent — a file already in step is only read.
    """
    rows = conn.execute(
        "SELECT id, source, source_id, title, description, poster_url, metadata_at, "
        "first_seen_at FROM series"
    ).fetchall()
    grouped: dict[tuple[str, str], list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault((row["source"], series_key(row["source"], row["title"])), []).append(row)
    merged = 0
    with conn:
        for (_source, target), members in grouped.items():
            current = next((row for row in members if row["source_id"] == target), None)
            survivor = current or min(members, key=lambda row: (row["first_seen_at"], row["id"]))
            losers = [row for row in members if row["id"] != survivor["id"]]
            if not losers and survivor["source_id"] == target:
                continue
            for loser in losers:
                # A spelling split off half the metadata with it; never lose what one row knew.
                conn.execute(
                    "UPDATE series SET "
                    "description = CASE WHEN description = '' THEN ? ELSE description END, "
                    "poster_url = COALESCE(poster_url, ?), "
                    "metadata_at = COALESCE(metadata_at, ?) "
                    "WHERE id = ?",
                    (
                        loser["description"],
                        loser["poster_url"],
                        loser["metadata_at"],
                        survivor["id"],
                    ),
                )
            if losers:
                placeholders = ", ".join("?" for _ in losers)
                ids = [row["id"] for row in losers]
                conn.execute(
                    f"UPDATE items SET series_id = ? WHERE series_id IN ({placeholders})",
                    [survivor["id"], *ids],
                )
                conn.execute(f"DELETE FROM series WHERE id IN ({placeholders})", ids)
                merged += len(losers)
            if survivor["source_id"] != target:
                conn.execute(
                    "UPDATE series SET source_id = ? WHERE id = ?",
                    (target, survivor["id"]),
                )
    return merged


def ensure_adapter(conn: sqlite3.Connection, name: str, *, enabled: bool = True) -> None:
    with conn:
        conn.execute(
            """
            INSERT INTO adapters (name, enabled) VALUES (?, ?)
            ON CONFLICT (name) DO UPDATE SET enabled = excluded.enabled
            """,
            (name, 1 if enabled else 0),
        )


def record_poll(
    conn: sqlite3.Connection,
    name: str,
    *,
    ok: bool,
    error: str | None = None,
    at: datetime | None = None,
) -> None:
    moment = iso(at or utcnow())
    with conn:
        conn.execute(
            """
            INSERT INTO adapters (name, last_poll_at, last_ok_at, last_error)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (name) DO UPDATE SET
                last_poll_at = excluded.last_poll_at,
                last_ok_at = COALESCE(excluded.last_ok_at, adapters.last_ok_at),
                last_error = excluded.last_error
            """,
            (name, moment, moment if ok else None, error),
        )


def set_breaker(conn: sqlite3.Connection, name: str, state: str) -> None:
    with conn:
        conn.execute("UPDATE adapters SET breaker_state = ? WHERE name = ?", (state, name))


def walk_state(conn: sqlite3.Connection, source: str) -> list[dict]:
    """Where this source's paginated grids were left by the previous poll (§9.2, §15.5).

    Runtime data beside the catalogue, so a deploy or a crash resumes the walk instead of
    re-reading page two of every lane and never reaching the archive.
    """
    rows = conn.execute(
        "SELECT * FROM walk_state WHERE source = ? ORDER BY category", (source,)
    ).fetchall()
    return [dict(row) for row in rows]


def save_walk_state(
    conn: sqlite3.Connection,
    source: str,
    rows: Sequence[Mapping[str, object]],
    *,
    now: datetime | None = None,
) -> None:
    """Persist the walk positions of one adapter, one row per lane, in one transaction."""
    moment = iso(now or utcnow())
    with conn:
        for row in rows:
            conn.execute(
                """
                INSERT INTO walk_state
                    (source, category, page, last_page, rank_offset, failures, first_card,
                     sweep_after, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (source, category) DO UPDATE SET
                    page = excluded.page,
                    last_page = excluded.last_page,
                    rank_offset = excluded.rank_offset,
                    failures = excluded.failures,
                    first_card = excluded.first_card,
                    sweep_after = excluded.sweep_after,
                    updated_at = excluded.updated_at
                """,
                (
                    source,
                    row["category"],
                    int(row["page"]),
                    row["last_page"],
                    int(row["rank_offset"]),
                    int(row["failures"]),
                    row["first_card"],
                    row["sweep_after"],
                    moment,
                ),
            )


def payload_hash(item: ContentItem) -> str:
    payload = json.dumps(
        {
            "title": item.title,
            "series": item.series_title,
            "episode": item.episode_label,
            "thumb": item.thumb_url,
            "description": item.description,
            "published_hint": item.published_hint,
            "posted": iso(item.posted_at) if item.posted_at else None,
            "category": item.category,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha1(payload.encode()).hexdigest()


def upsert_items(
    conn: sqlite3.Connection,
    items: Iterable[ContentItem],
    *,
    now: datetime | None = None,
    universal: bool = False,
) -> UpsertSummary:
    """Store one parsed page. A repeat of the same page changes nothing but ``last_seen_at``.

    ``universal`` says the page was read on a lane that means "everything this source has": such a
    row may create a series, but it never relabels one that a specific section already classified,
    because the catch-all lane is a view and the sections are the genre.
    """
    moment = iso(now or utcnow())
    seen = new = updated = 0
    vacated: set[int] = set()
    with conn:
        for item in items:
            seen += 1
            existing_series = conn.execute(
                "SELECT id, description FROM series WHERE source = ? AND source_id = ?",
                (item.source, item.series_key),
            ).fetchone()
            if existing_series is None:
                conn.execute(
                    """
                    INSERT INTO series
                        (source, source_id, title, category, poster_url, description,
                         first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.source,
                        item.series_key,
                        item.series_title,
                        item.category,
                        item.thumb_url,
                        item.description,
                        moment,
                        moment,
                    ),
                )
                series_id = conn.execute(
                    "SELECT id FROM series WHERE source = ? AND source_id = ?",
                    (item.source, item.series_key),
                ).fetchone()["id"]
                series_description = item.description
            else:
                series_id = existing_series["id"]
                conn.execute(
                    """
                    UPDATE series SET
                        title = ?,
                        category = CASE
                            WHEN ? THEN category
                            WHEN ? = '' THEN category
                            ELSE ?
                        END,
                        poster_url = COALESCE(?, poster_url),
                        description = CASE WHEN ? <> '' THEN ? ELSE description END,
                        last_seen_at = ?
                    WHERE id = ?
                    """,
                    (
                        item.series_title,
                        universal,
                        item.category,
                        item.category,
                        item.thumb_url,
                        item.description,
                        item.description,
                        moment,
                        series_id,
                    ),
                )
                series_description = item.description or existing_series["description"] or ""
            # An episode carries the programme's synopsis when its own page publishes none: the
            # source's text, never a reconstruction, and the same field as every other element.
            description = item.description or series_description

            existing_item = conn.execute(
                "SELECT payload_hash, series_id, thumb_url, description FROM items"
                " WHERE source = ? AND source_id = ?",
                (item.source, item.source_id),
            ).fetchone()
            # A listing feeds rows without the detail page's synopsis or poster; the stored item
            # already carries them. The hash is taken over the merged row so a repeated poll is not
            # reported as an update just because the list page names fewer fields than the detail
            # page did (§21 test 2).
            digest = payload_hash(
                replace(
                    item,
                    description=description,
                    thumb_url=item.thumb_url
                    or (existing_item["thumb_url"] if existing_item is not None else None),
                )
            )
            if existing_item is None:
                new += 1
                conn.execute(
                    """
                    INSERT INTO items
                        (source, source_id, series_id, title, episode_no, episode_label,
                         published_at, posted_at, published_hint, page_path, data_target, thumb_url,
                         description, uploader, rank, payload_hash, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.source,
                        item.source_id,
                        series_id,
                        item.title,
                        item.episode_no,
                        item.episode_label,
                        iso(item.published_at) if item.published_at else None,
                        iso(item.posted_at) if item.posted_at else None,
                        item.published_hint,
                        item.page_path,
                        item.data_target,
                        item.thumb_url,
                        description,
                        item.uploader,
                        item.rank,
                        digest,
                        moment,
                        moment,
                    ),
                )
            else:
                if existing_item["payload_hash"] != digest:
                    updated += 1
                conn.execute(
                    """
                    UPDATE items SET
                        series_id = ?,
                        title = ?,
                        episode_no = ?,
                        episode_label = ?,
                        published_at = COALESCE(?, published_at),
                        posted_at = COALESCE(?, posted_at),
                        published_hint = ?,
                        page_path = ?,
                        data_target = ?,
                        thumb_url = COALESCE(?, thumb_url),
                        description = CASE WHEN ? <> '' THEN ? ELSE description END,
                        uploader = ?,
                        rank = ?,
                        payload_hash = ?,
                        last_seen_at = ?
                    WHERE source = ? AND source_id = ?
                    """,
                    (
                        series_id,
                        item.title,
                        item.episode_no,
                        item.episode_label,
                        iso(item.published_at) if item.published_at else None,
                        iso(item.posted_at) if item.posted_at else None,
                        item.published_hint,
                        item.page_path,
                        item.data_target,
                        item.thumb_url,
                        description,
                        description,
                        item.uploader,
                        item.rank,
                        digest,
                        moment,
                        item.source,
                        item.source_id,
                    ),
                )
                if existing_item["series_id"] != series_id:
                    vacated.add(int(existing_item["series_id"]))
        # A series whose last episode moved to the row the source now files it under has nothing
        # left to open: the catalogue already hides it, and the carrier index must not hand it to a
        # click either, so the empty shell goes instead of accumulating. It returns with content if
        # the source relabels the programme again, under the same deterministic key.
        for stale in vacated:
            conn.execute(
                "DELETE FROM series WHERE id = ? AND NOT EXISTS "
                "(SELECT 1 FROM items WHERE series_id = ?)",
                (stale, stale),
            )
    return UpsertSummary(seen=seen, new=new, updated=updated)


NEW_FEED_SQL = """
    SELECT i.id, i.source, i.source_id, i.title, i.episode_no, i.episode_label,
           i.published_at, i.published_hint, i.first_seen_at, i.last_seen_at,
           i.thumb_url, i.description, i.page_path,
           s.source_id AS series_id, s.title AS series_title, s.category, s.poster_url
    FROM items AS i
    JOIN series AS s ON s.id = i.series_id
    WHERE i.published_at IS NOT NULL AND i.published_at > ?
"""


def replace_categories(
    conn: sqlite3.Connection,
    source: str,
    entries: Sequence[Category],
    *,
    now: datetime | None = None,
) -> int:
    """Store the category list one poll just read from the source, and retire what it no longer has.

    A retired section keeps its row (``removed_at``) instead of vanishing: the series already indexed
    under it keep their grouping and their kind, while the menus — which only read live rows — stop
    offering a category the source dropped. A section that comes back is revived by the next poll.
    """
    moment = iso(now or utcnow())
    with conn:
        for position, entry in enumerate(entries):
            conn.execute(
                """
                INSERT INTO categories
                    (source, key, title, path, kind, position, first_seen_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (source, key) DO UPDATE SET
                    title = excluded.title,
                    path = excluded.path,
                    kind = excluded.kind,
                    position = excluded.position,
                    last_seen_at = excluded.last_seen_at,
                    removed_at = NULL
                """,
                (
                    source,
                    entry.key,
                    entry.title,
                    entry.path,
                    entry.kind or KIND_OTHER,
                    position,
                    moment,
                    moment,
                ),
            )
        keys = [entry.key for entry in entries]
        if keys:
            placeholders = ",".join("?" for _ in keys)
            conn.execute(
                f"""
                UPDATE categories SET removed_at = ?
                WHERE source = ? AND removed_at IS NULL AND key NOT IN ({placeholders})
                """,
                [moment, source, *keys],
            )
        else:
            conn.execute(
                "UPDATE categories SET removed_at = ? WHERE source = ? AND removed_at IS NULL",
                (moment, source),
            )
    return len(entries)


def list_categories(
    conn: sqlite3.Connection,
    *,
    source: str | None = None,
    kind: str | None = None,
    live_only: bool = True,
) -> list[dict]:
    """The categories the sources expose now, in the order each source prints them."""
    sql = """
        SELECT source, key, title, path, kind, position, first_seen_at, last_seen_at
        FROM categories
    """
    clauses: list[str] = []
    params: list[object] = []
    if live_only:
        clauses.append("removed_at IS NULL")
    if source:
        clauses.append("source = ?")
        params.append(source)
    if kind:
        clauses.append("kind = ?")
        params.append(kind)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY source, position, key"
    return [dict(row) for row in conn.execute(sql, params)]


def categories_for(conn: sqlite3.Connection, source: str) -> list[Category]:
    """The last list this process stored for one source, as adapter values (the poll fallback)."""
    return [
        Category(
            key=str(row["key"]),
            title=str(row["title"]),
            path=str(row["path"]),
            kind=str(row["kind"]),
        )
        for row in list_categories(conn, source=source)
    ]


def list_new(
    conn: sqlite3.Connection,
    since: datetime,
    *,
    source: str | None = None,
    sources: Sequence[str] | None = None,
    limit: int = 200,
) -> list[dict]:
    """Items the source published after ``since``, newest first: the novelty feed.

    The cursor is checked against the source's own publish time, not against
    ``first_seen_at``: a first poll sees the whole grid at once, and a six-year-old clip
    that happens to sit on a category's top row is not news. An item whose publish time the
    parser could not read is not news either — the feed says nothing about it, and the menu
    that needs one (search, series, categories) still shows it. Timestamps are stored as
    ISO-8601 UTC, so a lexicographic comparison is the chronological one.
    """
    sql = NEW_FEED_SQL
    params: list[object] = [iso(since)]
    if source:
        sql += " AND i.source = ?"
        params.append(source)
    if sources is not None:
        sql += " AND " + _in_clause("i.source", sources, params)
    sql += " ORDER BY i.published_at DESC, i.id ASC LIMIT ?"
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params)]


LATEST_SQL = """
    SELECT i.id, i.source, i.source_id, i.title, i.episode_no, i.episode_label,
           i.published_at, i.published_hint, i.first_seen_at, i.last_seen_at,
           i.thumb_url, i.description, i.page_path,
           s.source_id AS series_id, s.title AS series_title, s.category, s.poster_url
    FROM items AS i
    JOIN series AS s ON s.id = i.series_id
"""


def list_latest(
    conn: sqlite3.Connection,
    *,
    since: datetime | None = None,
    sources: Sequence[str] | None = None,
    limit: int = 60,
    offset: int = 0,
) -> list[dict]:
    """Everything the catalogue has, newest first: the news feed and nothing else.

    The novelty feed (:func:`list_new`) answers "what appeared since my last visit" and is
    windowed by the source's own publish time. This one answers "what is newest", paginated, so
    the client can walk the whole catalogue when it asks for more; an item the source published
    no date for is never hidden, but it is placed after every dated row, ordered by the moment
    the poll first saw it — an archive read today is not today's release.
    """
    sql = LATEST_SQL
    params: list[object] = []
    clauses: list[str] = []
    if since is not None:
        clauses.append("COALESCE(i.published_at, i.first_seen_at) > ?")
        params.append(iso(since))
    if sources is not None:
        clauses.append(_in_clause("i.source", sources, params))
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    # Chronological, newest release first. A row the source dated always outranks one it did not:
    # the walk of a deep archive discovers undated rows long after they were published, and a
    # discovery instant is not a release date. ``posted_at`` — the month bucket a platform prints
    # in its own cover path — is chronology too, so it sorts with the dates instead of falling to
    # the discovery group. Within each group two rows found by the same poll share their instant,
    # so the insertion order (the source's own order, page one first) breaks the tie.
    sql += (
        " ORDER BY (COALESCE(i.published_at, i.posted_at) IS NULL) ASC,"
        " COALESCE(i.published_at, i.posted_at) DESC,"
        " i.first_seen_at DESC, i.id ASC LIMIT ? OFFSET ?"
    )
    params.extend((limit, offset))
    return [dict(row) for row in conn.execute(sql, params)]


def count_latest(
    conn: sqlite3.Connection,
    *,
    since: datetime | None = None,
    sources: Sequence[str] | None = None,
) -> int:
    """How many rows :func:`list_latest` would walk, so pagination can say where the end is."""
    sql = """
    SELECT COUNT(*) FROM items AS i
    JOIN series AS s ON s.id = i.series_id
    """
    params: list[object] = []
    clauses: list[str] = []
    if since is not None:
        clauses.append("COALESCE(i.published_at, i.first_seen_at) > ?")
        params.append(iso(since))
    if sources is not None:
        clauses.append(_in_clause("i.source", sources, params))
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    return int(conn.execute(sql, params).fetchone()[0])


def find_item(conn: sqlite3.Connection, source: str, source_id: str) -> dict | None:
    row = conn.execute(
        """
        SELECT i.id, i.source, i.source_id, i.title, i.episode_no, i.episode_label,
               i.published_at, i.published_hint, i.first_seen_at, i.thumb_url, i.description,
               i.page_path, i.data_target, s.source_id AS series_id, s.title AS series_title,
               s.category
        FROM items AS i
        JOIN series AS s ON s.id = i.series_id
        WHERE i.source = ? AND i.source_id = ?
        """,
        (source, source_id),
    ).fetchone()
    return dict(row) if row is not None else None


def newest_item(conn: sqlite3.Connection, source: str) -> dict | None:
    """The newest row one source has, shaped like :func:`find_item`.

    The proxy pool proves a candidate against a real media address, and this is where that address
    comes from: the newest item of a source, resolved live at proof time. Nothing is stored here.
    """
    row = conn.execute(
        """
        SELECT i.id, i.source, i.source_id, i.title, i.episode_no, i.episode_label,
               i.published_at, i.published_hint, i.first_seen_at, i.thumb_url, i.description,
               i.page_path, i.data_target, s.source_id AS series_id, s.title AS series_title,
               s.category
        FROM items AS i
        JOIN series AS s ON s.id = i.series_id
        WHERE i.source = ?
        ORDER BY COALESCE(i.published_at, i.first_seen_at) DESC, i.id ASC
        LIMIT 1
        """,
        (source,),
    ).fetchone()
    return dict(row) if row is not None else None


def stats(conn: sqlite3.Connection) -> dict:
    def scalar(sql: str) -> int:
        return int(conn.execute(sql).fetchone()[0])

    per_source = [
        dict(row)
        for row in conn.execute(
            """
            SELECT source, COUNT(*) AS items,
                   COUNT(DISTINCT series_id) AS series,
                   MAX(first_seen_at) AS newest
            FROM items GROUP BY source ORDER BY source
            """
        )
    ]
    adapters = [dict(row) for row in conn.execute("SELECT * FROM adapters ORDER BY name")]
    newest = conn.execute("SELECT MAX(first_seen_at) FROM items").fetchone()[0]
    return {
        "items": scalar("SELECT COUNT(*) FROM items"),
        "series": scalar("SELECT COUNT(*) FROM series"),
        "newest_first_seen": newest,
        "sources": per_source,
        "adapters": adapters,
    }


def list_series(
    conn: sqlite3.Connection,
    *,
    category: str | None = None,
    source: str | None = None,
    sources: Sequence[str] | None = None,
    kind: str | None = None,
    sort: str = "recent",
    limit: int = 200,
    offset: int = 0,
) -> list[dict]:
    """Series rows, grouped by the source's own category and type, in the requested order.

    ``kind`` comes from the live category the series was listed under, not from a constant. ``recent``
    is the last time a poll saw the series; ``popular`` is the best place the sources themselves put
    its rows (``items.rank``), which is the only popularity signal a listing gives us.
    """
    if sort not in ("recent", "popular"):
        raise ValueError(f"unknown sort {sort!r}")
    # ``s.id`` closes the order: two series seen in the same poll still have one stable order, so
    # an offset page never repeats or skips a row another page already showed.
    # "recent" is the release chronology, not the last time a poll looked: the newest element the
    # source published wins. A series whose rows the source dated sorts by that date; one whose grid
    # carries no date (nuunuu) sorts by the moment its lane first saw it, and, when several were
    # found by the same walk, by the source's own order — the first card read is the newest.
    # ``posted_at`` (the month bucket the source prints in its own cover path) is chronology and
    # sorts with the dates; only a series the source never dated at all falls back to the moment
    # this service first saw it.
    order = (
        "COALESCE(MIN(i.rank), 1000000) ASC, s.first_seen_at DESC, MIN(i.id) ASC"
        if sort == "popular"
        else "(MAX(COALESCE(i.published_at, i.posted_at)) IS NULL) ASC, "
        "MAX(COALESCE(i.published_at, i.posted_at)) DESC, "
        "s.first_seen_at DESC, MIN(i.id) ASC"
    )
    sql = """
        SELECT s.source, s.source_id, s.title, s.category, s.poster_url, s.description,
               s.first_seen_at, s.last_seen_at, COUNT(i.id) AS episodes,
               COALESCE(c.kind, ?) AS kind,
               MIN(i.rank) AS source_rank
        FROM series AS s
        LEFT JOIN items AS i ON i.series_id = s.id
        LEFT JOIN categories AS c ON c.source = s.source AND c.key = s.category
    """
    params: list[object] = [KIND_OTHER]
    clauses: list[str] = []
    if category:
        clauses.append("s.category = ?")
        params.append(category)
    if source:
        clauses.append("s.source = ?")
        params.append(source)
    if sources is not None:
        clauses.append(_in_clause("s.source", sources, params))
    if kind:
        clauses.append("COALESCE(c.kind, ?) = ?")
        params.extend((KIND_OTHER, kind))
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    # OFFSET is what lets one screen grow a "next page" row instead of returning a whole source.
    # A series whose every row moved to another series (an episode list regrouped under the card
    # it belongs to) has nothing left to play and is not listed: a row that cannot open is noise,
    # not a catalogue entry.
    sql += f" GROUP BY s.id HAVING COUNT(i.id) > 0 ORDER BY {order} LIMIT ? OFFSET ?"
    params.extend((limit, max(0, offset)))
    return [dict(row) for row in conn.execute(sql, params)]


def series_sources(conn: sqlite3.Connection, series_source_id: str) -> list[str]:
    """Sources that publish a series with this id. The id is only unique inside one source."""
    rows = conn.execute(
        "SELECT source FROM series WHERE source_id = ? ORDER BY source",
        (series_source_id,),
    ).fetchall()
    return [row["source"] for row in rows]


def carrier_index(conn: sqlite3.Connection, *, limit: int = 40000) -> dict[str, list[dict]]:
    """Where each title is carried, by normalized title, for every row of one page.

    The cross-provider rule is asked once per screen — "where else did you find what I am looking
    at?" — so the whole answer is built in one pass instead of a query per row. Titles are grouped
    the same way series keys are, so the same show listed under a slightly different spelling in
    two sources still counts as the same show.

    Only a series with something to play is a carrier. A row whose episodes all moved to another
    series — the source relabelled the programme and the click followed it — carries nothing, and
    offering it would send a click, and the ladder's last rung, to an empty episode list. When one
    source holds a title twice, the richer row is the one offered: it is the one with the media.
    """
    rows = conn.execute(
        """
        SELECT s.source, s.source_id, s.title, s.category, COUNT(i.id) AS episodes
        FROM series AS s
        JOIN items AS i ON i.series_id = s.id
        GROUP BY s.id
        ORDER BY COUNT(i.id) DESC, s.last_seen_at DESC, s.id ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    index: dict[str, list[dict]] = {}
    for row in rows:
        entry = {
            "source": str(row["source"]),
            "series_id": str(row["source_id"]),
            "category": str(row["category"] or ""),
        }
        bucket = index.setdefault(match_key(str(row["title"])), [])
        if not any(other["source"] == entry["source"] for other in bucket):
            bucket.append(entry)
    return index


def title_sources(
    conn: sqlite3.Connection, query: str, *, limit: int = 2000
) -> dict[str, list[str]]:
    """Every source that carries a series whose title matches ``query``, by normalized title.

    The cross-provider rule asks one question per search hit — "where else is this title?" — and it
    must answer from what the service already indexed, without a second live call per hit.
    """
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows = conn.execute(
        """
        SELECT DISTINCT source, title FROM series
        WHERE title LIKE ? ESCAPE '\\'
        ORDER BY source
        LIMIT ?
        """,
        (f"%{escaped}%", limit),
    ).fetchall()
    grouped: dict[str, list[str]] = {}
    for row in rows:
        grouped.setdefault(match_key(str(row["title"])), []).append(str(row["source"]))
    return {key: sorted(set(names)) for key, names in grouped.items()}


def search_items(
    conn: sqlite3.Connection,
    query: str,
    *,
    source: str | None = None,
    sources: Sequence[str] | None = None,
    limit: int = 100,
) -> list[dict]:
    """Substring search over episode and series titles, Korean input included.

    ``LIKE`` with an explicit escape keeps a literal ``%`` in a title from becoming a wildcard.
    """
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    sql = """
        SELECT i.source, i.source_id, i.title, i.episode_no, i.episode_label,
               i.published_at, i.published_hint, i.first_seen_at, i.thumb_url, i.description,
               i.page_path,
               s.source_id AS series_id, s.title AS series_title, s.category, s.poster_url
        FROM items AS i
        JOIN series AS s ON s.id = i.series_id
        WHERE (i.title LIKE ? ESCAPE '\\' OR s.title LIKE ? ESCAPE '\\')
    """
    params: list[object] = [pattern, pattern]
    if source:
        sql += " AND i.source = ?"
        params.append(source)
    if sources is not None:
        sql += " AND " + _in_clause("i.source", sources, params)
    sql += (
        " ORDER BY (COALESCE(i.published_at, i.posted_at) IS NULL) ASC,"
        " COALESCE(i.published_at, i.posted_at) DESC,"
        " i.first_seen_at DESC, i.id ASC LIMIT ?"
    )
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params)]


def episodes(conn: sqlite3.Connection, source: str, series_source_id: str) -> list[dict]:
    series_row = conn.execute(
        "SELECT id, title, poster_url FROM series WHERE source = ? AND source_id = ?",
        (source, series_source_id),
    ).fetchone()
    if series_row is None:
        return []
    rows: Sequence[sqlite3.Row] = conn.execute(
        """
        SELECT i.source, i.source_id, i.title, i.episode_no, i.episode_label, i.published_at,
               i.published_hint, i.first_seen_at, i.thumb_url, i.description, i.page_path,
               s.poster_url
        FROM items AS i
        JOIN series AS s ON s.id = i.series_id
        WHERE i.series_id = ?
        ORDER BY (COALESCE(i.published_at, i.posted_at) IS NULL) ASC,
                 COALESCE(i.published_at, i.posted_at) DESC,
                 i.episode_no DESC,
                 i.rank ASC,
                 i.id DESC
        """,
        (series_row["id"],),
    ).fetchall()
    return [dict(row) for row in rows]


# -- item metadata (§9.2a) --------------------------------------------------


def series_missing_description(
    conn: sqlite3.Connection,
    source: str,
    *,
    limit: int = 40,
    older_than: str | None = None,
) -> list[dict]:
    """One row per series whose description the source has not supplied yet.

    ``metadata_at`` records that the source was asked, so a programme that publishes no synopsis is
    not requested again on every poll. ``older_than`` lets a caller refresh an old answer (a
    synopsis that changed since the last look), while ``None`` means "never looked only".
    Returns a representative item per series, because that is what an adapter needs to fetch its
    page.
    """
    sql = """
        SELECT s.source, s.source_id AS series_key, s.title AS series_title, s.category,
               i.source_id, i.title, i.page_path, i.episode_no, i.episode_label, i.data_target
        FROM series AS s
        JOIN items AS i ON i.series_id = s.id
        WHERE s.source = ? AND i.page_path <> ''
          AND (
                s.metadata_at IS NULL
                OR (? IS NOT NULL AND s.metadata_at < ?)
              )
        GROUP BY s.id
        -- Newest first: what the feed and the top of a category show is described before the
        -- archive, so the catalogue never reads as "News has text, Categories do not".
        ORDER BY MAX(i.first_seen_at) DESC, s.id DESC
        LIMIT ?
    """
    return [dict(row) for row in conn.execute(sql, (source, older_than, older_than, limit))]


def set_series_description(
    conn: sqlite3.Connection,
    source: str,
    series_key: str,
    description: str,
    *,
    poster_url: str | None = None,
    now: datetime | None = None,
) -> int:
    """Store the description the source published (or the fact that it published none).

    The series row is updated, the episodes that still had no description inherit it, and
    ``metadata_at`` records when the source was asked. An empty answer never erases text a previous
    poll stored: it only marks the look. A poster URL read on the same detail page is stored on the
    series row so listing/search/episode rows can carry it even when their own response does not.
    """
    moment = iso(now or utcnow())
    with conn:
        row = conn.execute(
            "SELECT id FROM series WHERE source = ? AND source_id = ?",
            (source, series_key),
        ).fetchone()
        if row is None:
            return 0
        series_id = row["id"]
        if description:
            conn.execute(
                "UPDATE series SET description = ? WHERE id = ?",
                (description, series_id),
            )
            changed = conn.execute(
                "UPDATE items SET description = ? WHERE series_id = ? AND description = ''",
                (description, series_id),
            ).rowcount
        else:
            changed = 0
        if poster_url:
            conn.execute(
                "UPDATE series SET poster_url = ? WHERE id = ?",
                (poster_url, series_id),
            )
        conn.execute("UPDATE series SET metadata_at = ? WHERE id = ?", (moment, series_id))
    return changed


# -- the proxy pool ---------------------------------------------------------

_PROXY_COLUMNS = (
    "address",
    "source",
    "country",
    "first_seen_at",
    "last_seen_at",
    "last_checked_at",
    "last_ok_at",
    "checks",
    "successes",
    "failures",
    "consecutive_failures",
    "latency_ms",
    "banned_until",
    "retired",
    # Added by migrations: how a candidate must be dialled (0011) and the sustained rate measured
    # through it (0012). A column the pool owns has to be written down, or it is a memory that a
    # restart quietly drops.
    "scheme",
    "capacity_bps",
)


def list_proxies(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM proxies").fetchall()
    return [dict(row) for row in rows]


def list_proxy_hosts(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM proxy_hosts").fetchall()
    return [dict(row) for row in rows]


def save_proxies(conn: sqlite3.Connection, rows: Iterable[Mapping[str, object]]) -> None:
    """Upsert whole proxy rows: the pool owns the state, this only writes it down."""
    payload = [tuple(row.get(column) for column in _PROXY_COLUMNS) for row in rows]
    if not payload:
        return
    columns = ", ".join(_PROXY_COLUMNS)
    placeholders = ", ".join("?" for _ in _PROXY_COLUMNS)
    updates = ", ".join(
        f"{column} = excluded.{column}" for column in _PROXY_COLUMNS if column != "address"
    )
    with conn:
        conn.executemany(
            f"INSERT INTO proxies ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT (address) DO UPDATE SET {updates}",
            payload,
        )


def save_proxy_host(conn: sqlite3.Connection, row: Mapping[str, object]) -> None:
    columns = (
        "address",
        "host",
        "successes",
        "failures",
        "consecutive_failures",
        "latency_ms",
        "last_ok_at",
        "banned_until",
    )
    with conn:
        conn.execute(
            f"INSERT INTO proxy_hosts ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' for _ in columns)}) "
            "ON CONFLICT (address, host) DO UPDATE SET "
            + ", ".join(
                f"{column} = excluded.{column}"
                for column in columns
                if column not in ("address", "host")
            ),
            tuple(row.get(column) for column in columns),
        )


def delete_proxies(conn: sqlite3.Connection, addresses: Sequence[str]) -> None:
    if not addresses:
        return
    marks = ", ".join("?" for _ in addresses)
    with conn:
        conn.execute(f"DELETE FROM proxies WHERE address IN ({marks})", tuple(addresses))
        conn.execute(f"DELETE FROM proxy_hosts WHERE address IN ({marks})", tuple(addresses))


_VPN_COLUMNS = (
    "id",
    "kind",
    "endpoint",
    "country",
    "public_key",
    "config",
    "source",
    "first_seen_at",
    "last_seen_at",
    "last_checked_at",
    "last_ok_at",
    "checks",
    "successes",
    "failures",
    "consecutive_failures",
    "latency_ms",
    "capacity_bps",
    "banned_until",
    "retired",
)


def list_vpn_endpoints(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM vpn_endpoints").fetchall()
    return [dict(row) for row in rows]


def list_vpn_hosts(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM vpn_hosts").fetchall()
    return [dict(row) for row in rows]


def save_vpn_endpoints(conn: sqlite3.Connection, rows: Iterable[Mapping[str, object]]) -> None:
    """Upsert whole endpoint rows: the pool owns the state, this only writes it down."""
    payload = [tuple(row.get(column) for column in _VPN_COLUMNS) for row in rows]
    if not payload:
        return
    columns = ", ".join(_VPN_COLUMNS)
    placeholders = ", ".join("?" for _ in _VPN_COLUMNS)
    updates = ", ".join(
        f"{column} = excluded.{column}" for column in _VPN_COLUMNS if column != "id"
    )
    with conn:
        conn.executemany(
            f"INSERT INTO vpn_endpoints ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT (id) DO UPDATE SET {updates}",
            payload,
        )


def save_vpn_host(conn: sqlite3.Connection, row: Mapping[str, object]) -> None:
    columns = (
        "endpoint_id",
        "host",
        "successes",
        "failures",
        "consecutive_failures",
        "latency_ms",
        "last_ok_at",
        "banned_until",
    )
    with conn:
        conn.execute(
            f"INSERT INTO vpn_hosts ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' for _ in columns)}) "
            "ON CONFLICT (endpoint_id, host) DO UPDATE SET "
            + ", ".join(
                f"{column} = excluded.{column}"
                for column in columns
                if column not in ("endpoint_id", "host")
            ),
            tuple(row.get(column) for column in columns),
        )


def delete_vpn_endpoints(conn: sqlite3.Connection, ids: Sequence[str]) -> None:
    if not ids:
        return
    marks = ", ".join("?" for _ in ids)
    with conn:
        conn.execute(f"DELETE FROM vpn_endpoints WHERE id IN ({marks})", tuple(ids))
        conn.execute(f"DELETE FROM vpn_hosts WHERE endpoint_id IN ({marks})", tuple(ids))


def list_blacklist(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM proxy_blacklist").fetchall()
    return [dict(row) for row in rows]


def save_blacklist(conn: sqlite3.Connection, rows: Iterable[Mapping[str, object]]) -> None:
    """Write blacklist entries and their expiry.

    An existing row keeps its original ``created_at`` and takes the new reason and expiry: the
    entry was extended before it lapsed, and the moment the address first earned a blacklist is the
    interesting one.
    """
    payload = [
        (
            str(row["address"]),
            str(row.get("reason") or "blacklisted"),
            str(row["created_at"]),
            str(row["expires_at"]) if row.get("expires_at") else None,
        )
        for row in rows
    ]
    if not payload:
        return
    with conn:
        conn.executemany(
            "INSERT INTO proxy_blacklist (address, reason, created_at, expires_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT (address) DO UPDATE SET "
            "reason = excluded.reason, expires_at = excluded.expires_at",
            payload,
        )


def delete_blacklist(conn: sqlite3.Connection, addresses: Sequence[str]) -> None:
    """Lift a blacklist entry. Nothing calls this on a schedule; it is here for an operator who
    wants a retired address given another chance, by hand, once."""
    if not addresses:
        return
    marks = ", ".join("?" for _ in addresses)
    with conn:
        conn.execute(f"DELETE FROM proxy_blacklist WHERE address IN ({marks})", tuple(addresses))


def record_discovery(
    conn: sqlite3.Connection,
    *,
    found: int,
    added: int,
    ok: bool,
    error: str | None = None,
    at: datetime | None = None,
) -> None:
    with conn:
        conn.execute(
            """
            INSERT INTO proxy_discovery (id, last_run_at, last_added, last_found, last_ok, last_error)
            VALUES (1, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                last_run_at = excluded.last_run_at,
                last_added = excluded.last_added,
                last_found = excluded.last_found,
                last_ok = excluded.last_ok,
                last_error = excluded.last_error
            """,
            (iso(at or utcnow()), added, found, 1 if ok else 0, error),
        )


def discovery(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute("SELECT * FROM proxy_discovery WHERE id = 1").fetchone()
    return dict(row) if row is not None else None


def remember_source_host(
    conn: sqlite3.Connection, name: str, base_url: str, at: datetime | None = None
) -> None:
    """Record the front a source was proved to answer on, so a restart need not search again."""
    with conn:
        conn.execute(
            """
            INSERT INTO source_hosts (name, base_url, found_at, stale_at) VALUES (?, ?, ?, NULL)
            ON CONFLICT (name) DO UPDATE SET
                base_url = excluded.base_url,
                found_at = excluded.found_at,
                stale_at = NULL
            """,
            (name, base_url, iso(at or utcnow())),
        )


def source_host(
    conn: sqlite3.Connection, name: str
) -> tuple[str, datetime, datetime | None] | None:
    """The last address proved for this source, when, and since when it is only a lead.

    A retired address stays in the file: a web search may itself be refused, and the source is not
    gone because a search engine said no. ``stale_at`` non-null means "prove it again before use".
    """
    row = conn.execute(
        "SELECT base_url, found_at, stale_at FROM source_hosts WHERE name = ?", (name,)
    ).fetchone()
    if row is None:
        return None
    stale_at = parse_iso(str(row["stale_at"])) if row["stale_at"] else None
    return str(row["base_url"]), parse_iso(str(row["found_at"])), stale_at


def mark_source_host_stale(conn: sqlite3.Connection, name: str, at: datetime | None = None) -> None:
    """Retire a front without erasing it: the row stays as the lead the next request proves."""
    with conn:
        conn.execute(
            "UPDATE source_hosts SET stale_at = ? WHERE name = ? AND stale_at IS NULL",
            (iso(at or utcnow()), name),
        )


def forget_source_host(conn: sqlite3.Connection, name: str) -> None:
    """Drop the remembered front, so the next request discovers where the source answers now."""
    with conn:
        conn.execute("DELETE FROM source_hosts WHERE name = ?", (name,))


# -- credentials the lanes need at runtime ----------------------------------


def save_credential(
    conn: sqlite3.Connection,
    source: str,
    name: str,
    value: str,
    *,
    provenance: str,
    verified_at: datetime | None = None,
    expires_at: datetime | None = None,
) -> None:
    """Remember a credential that was proved against the provider, and how it was obtained."""
    with conn:
        conn.execute(
            """
            INSERT INTO credentials (source, name, value, provenance, verified_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (source, name) DO UPDATE SET
                value = excluded.value,
                provenance = excluded.provenance,
                verified_at = excluded.verified_at,
                expires_at = excluded.expires_at
            """,
            (
                source,
                name,
                value,
                provenance,
                iso(verified_at or utcnow()),
                iso(expires_at) if expires_at is not None else None,
            ),
        )


def credential(conn: sqlite3.Connection, source: str, name: str) -> dict | None:
    """The stored credential for one (source, name), with the instants as datetimes."""
    row = conn.execute(
        "SELECT source, name, value, provenance, verified_at, expires_at"
        " FROM credentials WHERE source = ? AND name = ?",
        (source, name),
    ).fetchone()
    if row is None:
        return None
    record = dict(row)
    record["verified_at"] = parse_iso(str(record["verified_at"]))
    record["expires_at"] = (
        parse_iso(str(record["expires_at"])) if record["expires_at"] is not None else None
    )
    return record


def forget_credential(conn: sqlite3.Connection, source: str, name: str) -> None:
    with conn:
        conn.execute("DELETE FROM credentials WHERE source = ? AND name = ?", (source, name))


# -- accounts and the two ways a client proves one ---------------------------


USER_FIELDS = (
    "id, username, role, approved, enabled, wants_api_key, api_key_prefix, "
    "api_key_created_at, api_key_last_used_at, created_at, approved_at, last_login_at"
)


def _user_row(row: sqlite3.Row | None) -> dict | None:
    """A user as the rest of the service reads it: no password hash, no API key digest."""
    return dict(row) if row is not None else None


def username_key(username: str) -> str:
    return username.strip().lower()


def create_user(
    conn: sqlite3.Connection,
    username: str,
    password_hash: str,
    *,
    role: str = "user",
    approved: bool = False,
    wants_api_key: bool = False,
    at: datetime | None = None,
) -> int:
    """Add one account. The folded name is unique, so a second one raises ``sqlite3.IntegrityError``."""
    moment = iso(at or utcnow())
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO users (
                username, username_key, password_hash, role, approved, enabled,
                wants_api_key, created_at, approved_at
            ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                username.strip(),
                username_key(username),
                password_hash,
                role,
                1 if approved else 0,
                wants_api_key,
                moment,
                moment if approved else None,
            ),
        )
        return int(cursor.lastrowid or 0)


def user_by_name(conn: sqlite3.Connection, username: str) -> dict | None:
    row = conn.execute(
        f"SELECT {USER_FIELDS}, password_hash FROM users WHERE username_key = ?",
        (username_key(username),),
    ).fetchone()
    return dict(row) if row is not None else None


def user_by_id(conn: sqlite3.Connection, user_id: int) -> dict | None:
    row = conn.execute(
        f"SELECT {USER_FIELDS}, password_hash FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    return dict(row) if row is not None else None


def user_by_api_key(conn: sqlite3.Connection, key_hash: str) -> dict | None:
    row = conn.execute(
        f"SELECT {USER_FIELDS} FROM users WHERE api_key_hash = ?", (key_hash,)
    ).fetchone()
    return _user_row(row)


def list_users(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        f"SELECT {USER_FIELDS} FROM users ORDER BY approved ASC, created_at ASC, id ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def count_admins(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS total FROM users WHERE role = 'admin' AND approved = 1 AND enabled = 1"
    ).fetchone()
    return int(row["total"])


def set_approved(conn: sqlite3.Connection, user_id: int, approved: bool) -> None:
    with conn:
        conn.execute(
            "UPDATE users SET approved = ?, approved_at = ? WHERE id = ?",
            (1 if approved else 0, iso(utcnow()) if approved else None, user_id),
        )


def set_enabled(conn: sqlite3.Connection, user_id: int, enabled: bool) -> None:
    with conn:
        conn.execute("UPDATE users SET enabled = ? WHERE id = ?", (1 if enabled else 0, user_id))


def set_password(conn: sqlite3.Connection, user_id: int, password_hash: str) -> None:
    with conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))


def set_role(conn: sqlite3.Connection, user_id: int, role: str) -> None:
    with conn:
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))


def set_api_key(
    conn: sqlite3.Connection,
    user_id: int,
    key_hash: str,
    prefix: str,
    *,
    at: datetime | None = None,
) -> None:
    with conn:
        conn.execute(
            """
            UPDATE users
               SET api_key_hash = ?, api_key_prefix = ?, api_key_created_at = ?,
                   api_key_last_used_at = NULL, wants_api_key = 0
             WHERE id = ?
            """,
            (key_hash, prefix, iso(at or utcnow()), user_id),
        )


def clear_api_key(conn: sqlite3.Connection, user_id: int) -> None:
    with conn:
        conn.execute(
            """
            UPDATE users
               SET api_key_hash = NULL, api_key_prefix = NULL, api_key_created_at = NULL,
                   api_key_last_used_at = NULL
             WHERE id = ?
            """,
            (user_id,),
        )


def touch_api_key(conn: sqlite3.Connection, user_id: int, *, at: datetime | None = None) -> None:
    with conn:
        conn.execute(
            "UPDATE users SET api_key_last_used_at = ? WHERE id = ?",
            (iso(at or utcnow()), user_id),
        )


def touch_login(conn: sqlite3.Connection, user_id: int, *, at: datetime | None = None) -> None:
    with conn:
        conn.execute(
            "UPDATE users SET last_login_at = ? WHERE id = ?", (iso(at or utcnow()), user_id)
        )


def delete_user(conn: sqlite3.Connection, user_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


def create_session(
    conn: sqlite3.Connection,
    token_hash: str,
    user_id: int,
    *,
    created_at: datetime,
    expires_at: datetime,
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token_hash, user_id, iso(created_at), iso(expires_at)),
        )


def session_user(
    conn: sqlite3.Connection, token_hash: str, *, at: datetime | None = None
) -> dict | None:
    """The account a live session belongs to, or nothing when it expired or was revoked."""
    now = iso(at or utcnow())
    row = conn.execute(
        f"""
        SELECT {", ".join("u." + field.strip() for field in USER_FIELDS.split(","))}
          FROM sessions AS s
          JOIN users AS u ON u.id = s.user_id
         WHERE s.token_hash = ? AND s.expires_at > ? AND u.enabled = 1
        """,
        (token_hash, now),
    ).fetchone()
    return _user_row(row)


def delete_session(conn: sqlite3.Connection, token_hash: str) -> None:
    with conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def delete_user_sessions(conn: sqlite3.Connection, user_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def purge_sessions(conn: sqlite3.Connection, *, at: datetime | None = None) -> int:
    with conn:
        cursor = conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (iso(at or utcnow()),))
        return int(cursor.rowcount or 0)
