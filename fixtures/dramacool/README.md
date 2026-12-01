# Captured fixtures — secondary source

Sanitized responses of one community third-party source for Korean content, captured on 2026-11-30
from an anonymous client with an honest `User-Agent`. They exist so the adapter can be built and
tested offline, in CI, without any network call: at runtime the service always asks the source.

Nothing here is a login. The source answers an anonymous plain HTTP client — no signup, no account,
no cookie, no session id — so these captures carry no user data of any kind.

| File | Request it came from |
| --- | --- |
| `genre-korean-drama.html` | `GET /genres/korean-drama/` — the source's own Korean lane, server-rendered cards (`article.bs` with the series link, `title`, `status`, `typez`, `epx`, poster) |
| `latest.json` | `GET /wp-json/wp/v2/posts?orderby=date&order=desc&per_page=6&_fields=id,slug,link,date_gmt,modified_gmt,categories,title` — the newest posts, in the order the source returns them |
| `taxonomy.json` | `GET /wp-json/wp/v2/categories?include=<ids in latest.json>&_fields=id,name,slug` — the terms the posts point at |
| `search-latin.json` | `GET /wp-json/wp/v2/search?search=love&per_page=6` — a search the source answers |
| `search-korean-input.json` | `GET /wp-json/wp/v2/search?search=<korean query>&per_page=6` — the same endpoint asked in Korean: an empty list |
| `series-page.html` | `GET /series/<slug>/` — one series page, with the server-rendered episode block (`eplister` → `epl-num` / `epl-title` / `epl-date`) |
| `watch-page.html` | `GET /<episode-post-slug>/` — an episode page: the player container `<div id="cs-player" data-post-id="…">` and nothing else |
| `asset-blocked.txt` | `GET /wp-content/themes/<theme>/js/<player bundle>.js` — request and response of the edge refusal on asset paths |
| `2026-12-01/lane-cards.html` | `GET /genres/korean-drama/` on the front this lane answers today, captured 2026-12-01: the same route, cards and all — what the parser needs, proved current |
| `2026-12-01/lane-name-only.html` | the same route on a second front of the family, captured 2026-12-01: one shell page answering every path, the lane's name in its own links and nothing parseable — the discovery rule is expected to refuse it |

## Sanitization

- the third-party host and brand are replaced with `source.invalid` / `Secondary Source`, and the
  image CDN with `cdn.invalid`; the real base URL lives in the on-host environment file, never in the
  repository;
- the edge's per-request id (`cf-ray`) is zeroed and its reporting URL's query is redacted;
- series titles, episode titles, ids, slugs, timestamps, statuses and poster paths are kept as they
  came, so tests assert against real shapes and real counts;
- the `data-post-id` on the player container is the source's own internal post id, kept as it came;
- nothing session-specific: anonymous capture, no cookies, no account identifiers.

## Notes for the adapter

- Two response shapes answer this source: **HTML** for the pages a browser sees (genre grids, series
  pages, episode pages) and **JSON** for its own API (`/wp-json/wp/v2/*`). Both answer the honest
  `User-Agent`; the asset paths under `/wp-content/` do not (see `asset-blocked.txt`), and the adapter
  needs none of them.
- On this source the API's `posts` rows are the **episode** pages: the slug of a row is the slug the
  series page links for its episode. `date_gmt` is an absolute publish stamp, so this is the lane that
  can date its own rows — the grid markup carries no date at all.
- A post row's `categories` list holds **one term per series** (that is how the source groups its
  episodes), and the terms are readable over the API, so a series name is looked up live rather than
  guessed from the row title, which carries the page suffix.
- The newest stamp on the source on 2026-11-30 is `2026-11-13`: this lane lags by days. It is a
  community archive of a source, not a same-day uploader — the primary lane is the same-day one.
- The episode page carries no media URL for a plain HTTP client: the player container is empty and the
  bundle that fills it is obfuscated JavaScript (a base64 theme license, blog ids, an encoded string
  table). Reading that bundle is a browser's job, so `resolve` on this adapter says so loudly instead
  of pretending, exactly like the Viki lane.
- The source's own live search is an XHR that answers `GET` too and returns richer rows (genres,
  status, latest episode number, poster) than the API's `search` endpoint, which only gives a title,
  a URL and a subtype. The adapter uses the documented API route, because the shared HTTP client it is
  given performs `GET` and nothing else.
- The API `search` endpoint answers Latin script queries and returns an empty list for Korean input:
  the source stores its titles in English. Search in Korean on this lane therefore answers from the
  stored catalogue, which is what the polling fills.
