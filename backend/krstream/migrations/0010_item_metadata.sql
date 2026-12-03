-- Every element carries the description its source publishes and the poster URL the source page
-- uses (§9.2a). Text only: no image bytes, no cache, no BLOB. A source that publishes no
-- description leaves the column empty; a source with no image leaves poster_url NULL.

ALTER TABLE items ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE series ADD COLUMN description TEXT NOT NULL DEFAULT '';
-- When the metadata backfill last looked at this series, so an element whose source publishes no
-- description is not re-fetched on every poll: absent means "never looked", a timestamp means
-- "looked, and the answer is what is stored" (including an empty answer).
ALTER TABLE series ADD COLUMN metadata_at TEXT;
