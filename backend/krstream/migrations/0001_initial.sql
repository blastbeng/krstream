-- Catalog: one row per series, one row per listed episode.
--
-- first_seen_at is written once and never updated, which is what makes /v1/new?since= honest even
-- when a source only publishes relative timestamps ("4 시간 전"). last_seen_at moves on every poll,
-- so a vanished episode can be noticed without deleting history.

CREATE TABLE IF NOT EXISTS series (
    id            INTEGER PRIMARY KEY,
    source        TEXT    NOT NULL,
    source_id     TEXT    NOT NULL,
    title         TEXT    NOT NULL,
    category      TEXT,
    poster_url    TEXT,
    first_seen_at TEXT    NOT NULL,
    last_seen_at  TEXT    NOT NULL,
    UNIQUE (source, source_id)
);

CREATE TABLE IF NOT EXISTS items (
    id             INTEGER PRIMARY KEY,
    source         TEXT    NOT NULL,
    source_id      TEXT    NOT NULL,
    series_id      INTEGER NOT NULL REFERENCES series (id),
    title          TEXT    NOT NULL,
    episode_no     INTEGER,
    episode_label  TEXT,
    published_at   TEXT,
    published_hint TEXT,
    page_path      TEXT,
    data_target    TEXT,
    thumb_url      TEXT,
    uploader       TEXT,
    payload_hash   TEXT    NOT NULL,
    first_seen_at  TEXT    NOT NULL,
    last_seen_at   TEXT    NOT NULL,
    UNIQUE (source, source_id)
);

CREATE INDEX IF NOT EXISTS items_series_idx ON items (series_id, episode_no);
CREATE INDEX IF NOT EXISTS items_first_seen_idx ON items (first_seen_at);
CREATE INDEX IF NOT EXISTS series_category_idx ON series (source, category);

CREATE TABLE IF NOT EXISTS adapters (
    name         TEXT PRIMARY KEY,
    enabled      INTEGER NOT NULL DEFAULT 1,
    last_poll_at TEXT,
    last_ok_at   TEXT,
    last_error   TEXT,
    breaker_state TEXT NOT NULL DEFAULT 'closed'
);
