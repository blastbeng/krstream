-- The VPN pool: endpoints the service found on the public internet, and what it proved about them.
--
-- A source's public client constants and its rotating addresses are runtime data, and so is this:
-- an endpoint, its protocol, the country it exits in and the profile that dials it live HERE, in the
-- on-host SQLite file, with the provenance and the instant they were last proved. Nothing in this
-- file's shape is configuration: the columns hold values the service discovered, never values someone
-- typed into a compose file.
--
-- The discipline is the proxy pool's, because it is the same problem (§9.2b.2, §9.2b.3): a candidate
-- is only working after a real request for OUR content through it, recorded per host; a failure
-- blacklists with a TTL; a dead one is removed after its strikes. The counters below are what the
-- ladder ranks on, in the order the design fixes: proven for this host first, then a country the
-- host answers, then fastest and least loaded.
--
-- `config` holds one client profile exactly as its publisher served it, which is why a key can live
-- in this row of the on-host database and nowhere else in the tree (§13). The operator's own profiles
-- are not here: they stay in the secrets directory, mode 600.
--
-- `vpn_hosts` exists for the same reason `proxy_hosts` does, and for the same reason (§9.2b.2,
-- §9.2b.3): "recorded per host" needs a place. An endpoint can exit cleanly for one media edge and be
-- refused by another, so proof and failures are remembered per (endpoint, host) and the ladder starts
-- from what already worked.

CREATE TABLE IF NOT EXISTS vpn_endpoints (
    id                   TEXT PRIMARY KEY,
    kind                 TEXT    NOT NULL,
    endpoint             TEXT,
    country              TEXT,
    public_key           TEXT,
    config               TEXT,
    source               TEXT    NOT NULL,
    first_seen_at        TEXT    NOT NULL,
    last_seen_at         TEXT    NOT NULL,
    last_checked_at      TEXT,
    last_ok_at           TEXT,
    checks               INTEGER NOT NULL DEFAULT 0,
    successes            INTEGER NOT NULL DEFAULT 0,
    failures             INTEGER NOT NULL DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    latency_ms           INTEGER,
    capacity_bps         REAL,
    banned_until         TEXT,
    retired              INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS vpn_endpoints_choice_idx ON vpn_endpoints (retired, banned_until, last_ok_at);

CREATE TABLE IF NOT EXISTS vpn_hosts (
    endpoint_id          TEXT    NOT NULL,
    host                 TEXT    NOT NULL,
    successes            INTEGER NOT NULL DEFAULT 0,
    failures             INTEGER NOT NULL DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    latency_ms           INTEGER,
    last_ok_at           TEXT,
    banned_until         TEXT,
    PRIMARY KEY (endpoint_id, host)
);
