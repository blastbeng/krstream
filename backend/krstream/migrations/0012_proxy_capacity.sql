-- What a candidate can actually carry, measured on our own content.
--
-- The ranking is empirical and per host: the candidate already proven for this host, then one in a
-- country the host answers, then the fastest and the least loaded. Throughput was the stored
-- dimension this schema lacked: a click-time proof reads a real piece of the stream, measures the
-- rate it arrives at, and threw the number away, so a proxy that delivers a burst and then trickled
-- stayed ranked first and starved the player. `capacity_bps` is the last sustained rate measured
-- through this candidate, in bytes per second, and the ranking uses it exactly where the design puts
-- it: below the per-host proof and the country hint, inside the latency tier.
--
-- The same column set also gains `scheme`, which 0011 added and `db.save_proxies` never wrote: a
-- SOCKS-only candidate came back from the database as HTTP after a restart, so the ladder dialled a
-- route in a protocol it does not speak. Discovered with the address, kept with it: that write path
-- is fixed in `db.py`, and this file records why the column list changed.

ALTER TABLE proxies ADD COLUMN capacity_bps REAL;
