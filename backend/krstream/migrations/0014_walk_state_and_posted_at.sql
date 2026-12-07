-- Where the walk of a paginated grid stopped.
--
-- The deeper pages of a browse grid are read over successive polls, a bounded number per cycle
-- (§15.5). Keeping that position in memory meant every restart — a deploy, a crash, a compose
-- recreate — began again at page two and re-read what was already indexed, so the archive of a
-- large source was never reached. The position is runtime data, so it lives beside the catalogue.

CREATE TABLE IF NOT EXISTS walk_state (
    source      TEXT    NOT NULL,
    category    TEXT    NOT NULL,
    page        INTEGER NOT NULL DEFAULT 2,
    last_page   INTEGER,
    rank_offset INTEGER NOT NULL DEFAULT 0,
    failures    INTEGER NOT NULL DEFAULT 0,
    first_card  TEXT,
    sweep_after TEXT,
    updated_at  TEXT    NOT NULL,
    PRIMARY KEY (source, category)
);

-- The moment the source itself filed an element, when it prints one but not as a release date:
-- the platform whose covers sit under ``/uploads/movie/YYMM/`` stamps the month a programme was
-- added there, and that is the chronology its browse grid does not otherwise carry. It is a
-- separate column from ``published_at`` because it is not a release time and must never feed the
-- novelty feed: a whole archive indexed today is not today's news (§9.2, §11).

ALTER TABLE items ADD COLUMN posted_at TEXT;

CREATE INDEX IF NOT EXISTS items_posted_idx ON items (posted_at);
