-- How a proxy must be dialled, not just where it is.
--
-- The pool used to store an address and speak HTTP CONNECT to every one of them. Most of the free
-- addresses that answer from the regions our media edges serve speak SOCKS4/SOCKS5 instead, so they
-- were ranked, probed as HTTP and failed — a large pool that could not carry a byte. The scheme is
-- part of what a candidate is: discovered with the address, kept with it, and used by the transport.

ALTER TABLE proxies ADD COLUMN scheme TEXT NOT NULL DEFAULT 'http';
