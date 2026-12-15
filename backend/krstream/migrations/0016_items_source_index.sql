-- The catalogue counters behind /v1/health and /v1/stats (§9.2b.8) group the items by source and
-- count the distinct series behind each. items carried no index on that shape, so every health
-- probe scanned and sorted the whole table: measured on the box at 0.51 s with 65k items, on a host
-- whose load average sits around 3 from its other stacks, which pushed the health answer past the
-- container's own probe timeout and had the watchdog restart a backend that was answering fine.
--
-- A covering index on (source, series_id) lets the grouping read the index alone; the count stays a
-- cheap scan. The counters are the same numbers, only no longer paid for on every probe.

CREATE INDEX IF NOT EXISTS items_source_series_idx ON items (source, series_id);
