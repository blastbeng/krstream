-- The blacklist: addresses this service will not ask again until their entry lapses.
--
-- A ban (see `proxies.banned_until`) is short and belongs to one proxy or one (proxy, host) pair.
-- A blacklist entry is the result of evidence: the address was retired for never answering, or it
-- was judged dead (checked often, negligible success rate, no answer for a while). The entry is not
-- permanent on purpose — a proxy that is dead today can be fixed tomorrow, and a public list will
-- publish it again. `expires_at` is the moment it becomes a candidate again, and the next discovery
-- cycle lifts the row and re-checks it from scratch.
--
-- The row deliberately outlives the `proxies` row: a dead proxy is deleted from the pool, but
-- without this table the same address would be pulled from a list again on the very next cycle and
-- cost six more checks to reach the same conclusion.
--
-- `address` is either `ip:port` (one proxy) or a bare `ip` (every port on that host, which is what
-- an operator wants for a provider that spams a whole address). `reason` is for the operator
-- reading `/v1/stats`, not for the code.

CREATE TABLE IF NOT EXISTS proxy_blacklist (
    address    TEXT PRIMARY KEY,
    reason     TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT
);

CREATE INDEX IF NOT EXISTS proxy_blacklist_expiry_idx ON proxy_blacklist (expires_at);
