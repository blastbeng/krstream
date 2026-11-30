# Captured fixtures — Viki lane

Sanitized responses of the third-party public API this lane reads, captured on 2026-11-30 from an
anonymous client using the public client credentials published in the community add-on source, with
an honest `User-Agent`. They exist so the adapter can be built and tested offline, in CI, without any
network call: at runtime the service always asks the API itself.

| File | Request it came from |
| --- | --- |
| `search-drama.json` | `GET /v4/search.json?app=<app>&per_page=40&term=drama` — browse lane |
| `search-variety.json` | `GET /v4/search.json?app=<app>&per_page=40&term=variety` — browse lane |
| `search-movie.json` | `GET /v4/search.json?app=<app>&per_page=40&term=movie` — browse lane |
| `search-korean-input.json` | `GET /v4/search.json?app=<app>&per_page=40&term=<korean query>` — the same endpoint asked in Korean |
| `videos.json` | `GET /v4/videos.json?app=<app>&per_page=40` — the recent lane, in the order the API returns it |
| `series-episodes.json` | `GET /v4/series/<id>/episodes.json?app=<app>&per_page=40` — one series' episodes |

## Sanitization

- hosts replaced with names under the reserved `.invalid` zone (`api.api.invalid`, `cdn.cdn.invalid`,
  `site.site.invalid`) in every URL; the
  real API host lives in the on-host environment file, never in the repository;
- every `titles` and `descriptions` value replaced with `Sample title NN` / `Description sample NN.`
  — the per-language keys, including `ko`, `en` and `it`, are kept so the parser's language choice is
  exercised on the real shape;
- authors, content owners, distributors and genres replaced with `communityNN`, `content_ownerNN`,
  `genreNN`;
- item ids, timestamps, durations, ratings, `blocked` flags and image paths kept as they came, so
  tests assert against real shapes and real counts;
- no session data of any kind: these endpoints answer an anonymous client, so there are no cookies,
  no account identifiers and no user tokens in the captures.

## Notes for the adapter

- The signature scheme is `HMAC-SHA1(secret, "<path>?<sorted query>&t=<timestamp>")`, published in
  the community add-on's source. `app` belongs in the signed query; `t` and the signature may be sent
  as query parameters instead of as headers, and that is what the adapter does, because the shared
  HTTP client it is given sends no extra headers.
- On these public browse endpoints the API is not picky: on 2026-11-30 the same payload came back for
  a correct signature, for a deliberately broken one and for no signature at all. The adapter signs
  anyway, because that is the documented shape, and it does not depend on the signature being
  accepted.
- `sort=` is ignored on both `search.json` and `videos.json`: several sort values return byte-identical
  results. The recent lane is therefore "the order the API itself calls recent", which is by
  `updated_at`.
- Browse responses list series and films; the episode rows live under `videos.json` and
  `series/<id>/episodes.json`. An episode row often carries no `titles` of its own: its name comes
  from the `container` it belongs to, or from `number`.
- `blocked` is `true` on rows the API will not serve to this client. The adapter does not list them,
  which is why the number of items a test sees is smaller than the number of rows captured:
  `search-drama.json` 8 rows → 8 items, `search-variety.json` 8 → 7, `search-movie.json` 8 → 6,
  `search-korean-input.json` 4 → 4, `videos.json` 8 → 3, `series-episodes.json` 5 → 2.
- titles in the captures are placeholders numbered per row, so two episodes of one series do not
  share a title here even though they share the `container` id; grouping tests therefore assert on
  the parent id the parser keeps, not on a placeholder match.
- Playback is out of scope for this lane on purpose (see `docs/en/sources.md`), so these captures stop
  where a JSON response stops: there is no media URL in any of them.
