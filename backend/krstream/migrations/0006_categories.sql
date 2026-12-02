-- The category list each source exposes, read from the source on every poll.
--
-- Nothing here is a constant: a row exists because the source published that section at the last
-- poll. A section the source drops is soft-deleted (removed_at) so the menus stop offering it while
-- the series already indexed under it keep their grouping; the next poll that sees it again clears
-- removed_at. position keeps the order the source itself printed.
--
-- items.rank is where the source itself placed the row on the page it was read from. It is the only
-- popularity signal a listing offers, so "popular" means "the sources list it high" and never a
-- number this service made up.

CREATE TABLE IF NOT EXISTS categories (
    source        TEXT    NOT NULL,
    key           TEXT    NOT NULL,
    title         TEXT    NOT NULL,
    path          TEXT    NOT NULL,
    kind          TEXT    NOT NULL DEFAULT 'other',
    position      INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT    NOT NULL,
    last_seen_at  TEXT    NOT NULL,
    removed_at    TEXT,
    PRIMARY KEY (source, key)
);

CREATE INDEX IF NOT EXISTS categories_source_idx ON categories (source, removed_at);

ALTER TABLE items ADD COLUMN rank INTEGER;
