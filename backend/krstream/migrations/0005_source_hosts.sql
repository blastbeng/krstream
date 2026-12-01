-- Where each source answered last, so a restart does not pay for a web search.
--
-- Nothing about a source's address is configuration: the service finds the current front by asking
-- the web (krstream.discovery) and writes the answer it proved here. A row is a lead, never a
-- stored page: the next request still fetches live, and a fetch that fails drops the row's value by
-- discovering again. base_url carries the scheme, so an https front and an http front are told
-- apart.

CREATE TABLE IF NOT EXISTS source_hosts (
    name       TEXT PRIMARY KEY,
    base_url   TEXT NOT NULL,
    found_at   TEXT NOT NULL
);
