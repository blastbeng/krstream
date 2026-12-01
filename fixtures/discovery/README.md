# Captured fixtures — host discovery

Sanitized captures of the public web search answers the service reads to find where a source is
serving right now (`backend/krstream/discovery.py`). They exist so the discovery logic is testable
offline, in CI, with no network call.

| File | What it is |
| --- | --- |
| `search-dotoritv.html` | A search answer for the `dotoritv` query: the source's own links, an unrelated instance, and the engine/platform links that must never be taken for a source |
| `search-nunoo.html` | A search answer for the rotating family's Korean query: two fronts of the family, plus a wiki page and a messenger link |
| `search-dramacool.html` | A search answer for the community lane's query: a front that answers every path with one shell first, then the front whose lane page carries the markup the adapter parses — only the second may be accepted |
| `tracker-address-list.html` | A community address list: a page *about* the family that names its fronts, the kind of answer the one allowed hop reads |

## Sanitization

- every source host is a placeholder under `.invalid`; the real front is discovered at runtime and
  never committed;
- the engine's own links and the platforms every result page links stay in, because rejecting them
  is part of what the tests check;
- no cookies, no account identifiers, no session parameters: the pages are the public result lists.

## Notes

- These files are inputs to a test, never to the service: `test_runtime_package_never_reads_the_committed_fixtures`
  fails if a runtime module names a fixture path.
