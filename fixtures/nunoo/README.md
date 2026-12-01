# Captured fixtures — second primary source

Sanitized responses of the second primary source, captured on 2026-12-01 from an anonymous plain
HTTP client with an honest `User-Agent`, from the network the service runs on. They exist so the
adapter can be built and tested offline, in CI, without any network call: at runtime the service
always asks the source.

| File | Request it came from |
| --- | --- |
| `listing-latest.html` | `GET /all/program_list.php` — the server-rendered browse grid in the order the source's own front shows it; cards link `program_view.php?id=<n>`, posters point at the platform's backend host, recent cards carry a `new-badge`; the grid carries no date |
| `program-page.html` | `GET /all/program_view.php?id=<n>` — one program page: the server-rendered episode list (`li data-filter` anchors carrying `epi_id`, titles stamped with absolute dates) and the `iframe` that embeds the platform player |
| `embed-page.html` | `GET https://<backend-host>/stream/getPlayer/<id>` — the embed page: it prints the media address server-side (`var hls_url`), which is what makes this lane resolvable without a browser |
| `search-korean-input.html` | `GET /nnnn/search.php?stx=<korean query>` — a search answered natively in Korean: title, the source's own genre label, synopsis, no date |
| `response-headers.txt` | request and response headers of the three hops: front `200`, embed `200` (its session cookies set, needed by nothing), media edge `403` from our exit |

## Sanitization

- the front host, the backend host and the media edge are replaced with `source.invalid` /
  `backend.invalid` / `cdn.invalid`; the real base URL lives in the on-host environment file, never
  in the repository — the front domain rotates, which is exactly why it is configuration;
- the brand wordmark in titles, theme paths and class names is replaced with neutral names
  (`brand`, `platf`, `Primary B Source`); the `/nnnn/` route prefix is `/family/` in the captures,
  and the adapter uses the live route it documents;
- session cookies on the embed hop are replaced with `<redacted>` — the capture was made without a
  cookie jar and the page answered in full anyway;
- the edge's per-request id is zeroed;
- program ids, episode ids, Korean titles and the media path are kept as they came, so tests
  exercise real shapes and real counts;
- nothing account-specific: anonymous captures, no accounts, no e-mails.
