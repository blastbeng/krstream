-- Sources are called by their own names now: the lanes stored as generic roles get the name of the
-- platform they come from, in the catalogue and in the adapter registry alike. The mapping is the
-- one this release publishes, so an installation upgraded in place keeps its rows, its
-- first_seen_at (which is what /v1/new is honest about) and its poll history.

UPDATE items   SET source = 'dotoritv'  WHERE source = 'primary';
UPDATE items   SET source = 'nunoo'     WHERE source = 'primary_b';
UPDATE items   SET source = 'dramacool' WHERE source = 'secondary';
UPDATE items   SET source = 'viki'      WHERE source = 'viki_api';

UPDATE series  SET source = 'dotoritv'  WHERE source = 'primary';
UPDATE series  SET source = 'nunoo'     WHERE source = 'primary_b';
UPDATE series  SET source = 'dramacool' WHERE source = 'secondary';
UPDATE series  SET source = 'viki'      WHERE source = 'viki_api';

UPDATE adapters SET name = 'dotoritv'  WHERE name = 'primary';
UPDATE adapters SET name = 'nunoo'     WHERE name = 'primary_b';
UPDATE adapters SET name = 'dramacool' WHERE name = 'secondary';
UPDATE adapters SET name = 'viki'      WHERE name = 'viki_api';
