-- The proxy pool the media router draws from, and what each proxy has done for each media host.
--
-- A row in `proxies` is one candidate `ip:port` the discovery cycle found somewhere on the open web,
-- together with what verifying it taught us: whether it answers at all, its exit country (which is
-- what decides whether a media edge will serve it), its latency, and when it was banned.
-- `consecutive_failures` and `banned_until` are the blacklist: a proxy that keeps failing is not
-- asked again until the ban expires, and one that never worked is retired and pruned.
--
-- A row in `proxy_hosts` is per host on purpose: a proxy can be perfectly good for one media edge
-- and refused by another, so success and failure are remembered per (proxy, host) and the router
-- prefers the proxy that already worked for the host it is about to ask.

CREATE TABLE IF NOT EXISTS proxies (
    address              TEXT PRIMARY KEY,
    source               TEXT    NOT NULL,
    country              TEXT,
    first_seen_at        TEXT    NOT NULL,
    last_seen_at         TEXT    NOT NULL,
    last_checked_at      TEXT,
    last_ok_at           TEXT,
    checks               INTEGER NOT NULL DEFAULT 0,
    successes            INTEGER NOT NULL DEFAULT 0,
    failures             INTEGER NOT NULL DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    latency_ms           INTEGER,
    banned_until         TEXT,
    retired              INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS proxies_choice_idx ON proxies (retired, banned_until, last_ok_at);

CREATE TABLE IF NOT EXISTS proxy_hosts (
    address              TEXT    NOT NULL,
    host                 TEXT    NOT NULL,
    successes            INTEGER NOT NULL DEFAULT 0,
    failures             INTEGER NOT NULL DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    latency_ms           INTEGER,
    last_ok_at           TEXT,
    banned_until         TEXT,
    PRIMARY KEY (address, host)
);

CREATE TABLE IF NOT EXISTS proxy_discovery (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    last_run_at TEXT,
    last_added  INTEGER NOT NULL DEFAULT 0,
    last_found  INTEGER NOT NULL DEFAULT 0,
    last_ok     INTEGER NOT NULL DEFAULT 0,
    last_error  TEXT
);
