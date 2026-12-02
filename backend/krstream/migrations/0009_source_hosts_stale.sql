-- A proved front that stopped answering is a lead, not a deleted row.
--
-- When a page's host fails to answer, the address is retired but not erased: the web search that
-- should name the new front can itself be refused (engines rate-limit a shared address), and a
-- source is not gone because a search engine said no. The next request proves the lead again with
-- the same page test, and only a lead that no longer proves sends the resolver back to the web.
--
-- stale_at is NULL while the address is trusted and carries the moment it was retired otherwise.

ALTER TABLE source_hosts ADD COLUMN stale_at TEXT;
