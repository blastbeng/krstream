-- Fill the month bucket every cover path already carries into the new ``posted_at`` column.
--
-- 0014 added the column for the chronology a grid prints in its own image path; rows indexed before
-- that column existed kept NULL and fell back to the moment this service first saw them, so the
-- shelf followed the walk instead of the release until each page happened to be read again. The
-- value is derived from the poster URL already stored on the row — no network, no new fact, no
-- guessing: only a path that names a real two-digit year and a month 01..12 is used, and a row that
-- already has a value is never touched. The pattern is the platform's own upload bucket; a source
-- that does not use it is unaffected because the guard rejects everything else.

UPDATE items
SET posted_at = '20'
    || substr(thumb_url, instr(thumb_url, '/uploads/movie/') + 15, 2) || '-'
    || substr(thumb_url, instr(thumb_url, '/uploads/movie/') + 17, 2)
    || '-01T00:00:00+00:00'
WHERE posted_at IS NULL
  AND instr(thumb_url, '/uploads/movie/') > 0
  AND substr(thumb_url, instr(thumb_url, '/uploads/movie/') + 15, 2) GLOB '[0-9][0-9]'
  AND substr(thumb_url, instr(thumb_url, '/uploads/movie/') + 17, 2) GLOB '[0-1][0-9]'
  AND CAST(substr(thumb_url, instr(thumb_url, '/uploads/movie/') + 17, 2) AS INTEGER) BETWEEN 1 AND 12;
