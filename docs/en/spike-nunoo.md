# Spike report — nunoo source resolver

Language: [English](spike-nunoo.md) · [한국어](../ko/spike-nunoo.md) · [Italiano](../it/spike-nunoo.md)

Roadmap step 9. Scope: resolve the nunoo source from scratch — the rotating front of a
Korean community platform — and answer the three standing questions with evidence: (a) is a login
required, and is it free; (b) is a source directly playable from a plain HTTP client / ffmpeg with
no browser; (c) does the URL carry session-bound tokens or an expiry. Nothing from the first
dotoritv source is transferred: it runs on a different platform. Users are responsible for the
rights to the content they access.

## Method

Probes were run with a plain HTTP client (`curl`) and an honest `User-Agent`, from the development
machine and the Docker host — both boxes share the same egress, so a reachability conclusion is
stated once, not per box. No browser was involved anywhere, and none is needed anywhere: every hop
of the chain is server-rendered. No response is committed as a file: the shapes the adapter has to
recognise are reproduced in code by the test suite (`backend/tests/pages.py`), and the sanitized
findings live in this report. The real base URL is
runtime configuration — the front domain belongs to a family that rotates it, which is exactly why
the repository carries only placeholders.

## What the request chain looks like

| Step | Request | Anonymous result |
| --- | --- | --- |
| 1 | `GET <front>/all/program_list.php` (the source's own browse route; its front redirects here) | 200, server-rendered: cards linking `program_view.php?id=<n>`, posters on the platform's backend host, recent cards carrying the source's own *new* badge; the grid prints no date, but every cover sits under `/uploads/movie/YYMM/` — the month the platform filed it (measured 2026-12-06) |
| 2 | `GET <front>/all/program_view.php?id=<n>` | 200, server-rendered: Korean title and synopsis, the episode list as list items linking with `epi_id=<n>`, each entry's title stamped by the source with an absolute date (`YYYY-MM-DD`) or with the episode number (`제14회`) — both measured live on 2026-12-06 — and one `iframe` — the embed of the platform's player |
| 3 | `GET https://<backend-host>/stream/getPlayer/<id>` (the iframe's own address) | 200, and **this page prints the media address in its body** (`var hls_url = "https://<cdn>/<yyyymmdd>/<sha>.mp4"`; some entries answer `.m3u8` instead) |
| 4 | `GET <media address>` direct, as the player asks it | **200 `video/mp4`** when the request's `Referer` is the media edge's own origin; **403** with no referer or with the player page as referer — the edge's condition is a referer allowlist, not geography: see (b), corrected 2026-12-03 |

Step 3 is the resolver. It is a plain server render, not an XHR: the address arrives in the HTML of
the embed page, so the whole chain is two `GET`s on pages plus one on the media, no browser, no
session, nothing kept alive. The chain was re-run live on 2026-12-01 and answered the same way —
browse grid 200, program page 200, embed page printing the media address, and
the media edge answering 403 from our exit. The embed hop answers in full when no cookie jar is
used; its session cookies (`XSRF-TOKEN`, `laravel_session`) are set on the response and needed by
nothing.

Two routes needed mentioning and both work browser-free, which the dotoritv source cannot do:

- **listing**: the default order is the source's own front, which stamps its recent cards itself;
  `?genre=<korean word>` narrows it and `?page=<n>` paginates it, all server-rendered;
- **search**: `GET <front>/family/search.php?stx=<query>` (the route the platform's family uses;
  the recorded pages show the shape) answers a Korean query natively — results with titles, the
  source's own genre labels and synopses — in server-rendered HTML, no JavaScript.

## (a) Is a login required, and is it free?

No login, anywhere in the chain, and it is free because there is nothing to sign up for: listing,
program page, embed page and media address all answered an anonymous plain HTTP client. The run
used no cookie jar and every hop answered in full.

## (b) Is a source directly playable from a plain HTTP client / ffmpeg?

Resolution is — no browser is needed for any hop, which is the part a browser would have been
needed for on other lanes. Playback is too, and this section is rewritten because the earlier
reading of it was wrong: the edge's condition is a **referer allowlist**, not a geographic gate. It
serves the media to a request whose `Referer` is the media edge's own origin; it refuses a request
that carries no referer, and it refuses one that names the player host. The `403` names the
request's country in a response header, which is what led the earlier passes to read it as a
regional refusal; the country was never the cause, and no exit, in any region or on any network,
would have changed the outcome of those probes.

Measured on 2026-12-03 from our exit with a plain HTTP client, three episodes of the same programme,
against exactly the address the embed page printed (`CDN-PullZone: 5662044`):

| Request | Result |
| --- | --- |
| no `Referer` | **403** |
| `Referer: https://<player host>/` | **403** |
| `Referer: https://<media edge>/` | **200, `video/mp4`, `Content-Length: 425766194`** |

The pool measurements of the earlier pass remain history and are consistent with this reading: every
one of them sent no referer or the player page as referer, so every one of them was refused for the
same reason, and the country hints of the pool could not have helped. With the right referer the
file plays from this network with no proxy at all: `ffmpeg` on the test box played **30.04 s** in
real time (722 frames) straight from the edge, no cookie, no session, no third-party route.

The allowlist is per **pull zone**, not per platform: measured again on 2026-12-03, the zone
`CDN-PullZone: 5845833` served the file both to its own origin and to the player host, while a
second zone (`CDN-PullZone` in the `e128` pool) served it **only** to its own origin and answered
**403** to the player host. A referer that is right for one zone is therefore wrong for another, so
the adapter does not assume either: it presents the media edge's origin first and, when the probe
refuses it, the player page's origin next — both read from what the source printed on that click.

Verdict, per the playback rule: the lane is **not blocked** — it is playable direct. The adapter
carries the edge's condition as metadata: resolve derives the referer from the media address the
embed page printed (never a constant, so a rotation of the CDN carries over by itself) and hands it
to the player and to the router's probe. A media address that does not answer is asked again, a
bounded number of times, because the platform names one of several equivalent edges at random.

## (c) Session-bound tokens / expiry

Nothing in the media address expires and nothing in it is tied to a session: no query string, no
signature, no timestamp parameter. The path's date directory is the upload day the platform filed
it under, not a validity window, and the address the embed prints for one episode was asked twice
and came back byte-identical. There is no capability to refresh and no expiry to race; the
per-request id on the CDN's 403 is CDN bookkeeping, not a token.

## What the adapter therefore needs

- the current front address from the discovery step, at runtime — no per-source setting exists; the
  backend host is not configured at all either, because the adapter learns it from the program page,
  from the iframe the source itself serves;
- no cookies and no session, and the honest user agent for every page hop; conditional GET through
  the shared client, so repeat polls answer `304`;
- one header the media edge demands: a `Referer` on the edge's own origin, derived from the media
  address at click time — the metadata resolve hands to the player and to the router's probe;
- a poll budget of one request per browse lane, plus a bounded number of program-page lookups on
  the lane the source marks as new — the grid carries only the badge, and only the program page
  carries a date; the same page is read once for the synopsis and the run's episode list, and a row
  the lookup did not reach stays undated (the month in its cover path still orders it);
- search is the source's own route, asked with a GET, because it answers Korean natively — this
  lane answers search live, unlike the dotoritv source;
- dates are taken only as the source prints them: absolute days, read as midnight UTC, never
  invented.

## Decision points this closes

1. **Playback lane:** direct, with the edge's referer condition carried as metadata — no proxy, no
   cookie, no session, no account. The earlier "blocked" verdict came from a misread `403` and is
   superseded here; the evidence and the 30-second playback are in (b).
2. **No new account, ever, for this lane**: anonymous works end to end.
3. **Nothing is baked:** the media address is read from the embed page at click time; the tests
   reproduce the pages in code so the parsers can be tested offline, and the service never reads a
   stored page.

## Session state

Adapter and this report are committed together
(`backend/krstream/adapters/nunoo.py`, tests in `backend/tests/test_nunoo_adapter.py`):
parsers exercised on the in-code pages only, the live chain re-run on 2026-12-01 and again on
2026-12-03 — browse, program page, embed page and a click-time media address for the day's episode —
and playback re-measured on 2026-12-03, when the edge's referer condition was isolated: 30 s of
real-time playback, direct, recorded in (b).

## Corrected 2026-12-03: the edge's referer is the embed page, and one edge was suspended

The gate measured two things the section above states too narrowly:

- **The referer the edge accepts belongs to the embed page that carries the player** — the player
  host the program page names at request time — not the front domain and not the media edge. From
  our exit, `Referer: https://<embed host>/` answered `200 video/mp4`; the front domain as referer
  answered 403. The adapter derives the referer from the embed URL it has just read, never a
  constant, so a rotation of that host carries over by itself.
- **One of the platform's media edges answered a "domain suspended" page** while a sibling served
  the same file. The adapter already asks the embed page again, a bounded number of times, when the
  address it got does not answer: a suspended edge becomes one skipped answer, not a broken item.

Playback is therefore direct from this network — 30 s of real-time `ffmpeg` in the gate — and the
media address is read at click time, unchanged.

## Measured 2026-12-06: the grid's cover bucket is its chronology, and an undated episode is an episode

Two facts the first pass read too narrowly, both measured live on this date:

- **The cover path carries the month the platform filed the programme.** Every grid poster sits under
  `/uploads/movie/YYMM/`, and the program page's own "registered date" agrees with that bucket
  (observed `2609` against `2026-09`). The grid prints no date, so this month is the only chronology a
  card carries; the adapter stores it as `posted_at`, which orders the shelf without pretending the
  element was released today (the novelty feed still ignores it). Series now follow the release
  month rather than the order in which this service happened to walk the archive.
- **An episode whose title carries no date is still an episode.** Most runs print `제14회` and no
  date: the first parser required an absolute date and therefore dropped them, so a programme with
  fourteen episodes appeared as one. Both forms are the source's own words; the number is kept as
  the episode number and only the printed date, when there is one, becomes a publish time.

No capture is stored: the shapes are reproduced in `backend/tests/pages.py`, and the run is recorded
in the project memory.


## Measured 2026-12-19: the embed page is referer-conditioned, and the live pull zones are suspended

- **The player host picks its answer by referer.** The same embed URL (`/stream/getPlayer/<id>`)
  answered with `noonoo-e128.b-cdn.net` when asked with no referer and with
  `noonoo-e133.b-cdn.net` when asked with the front's own referer (`Referer: https://<front>/`).
  The adapter therefore sends the front as referer on the embed hop, derived from the address the
  finder resolved right now, never a constant.
- **Both pull zones answered the CDN's "domain suspended or not configured" page on this date.**
  The media address returned 403 HTML from our exit and through proxies and in-container VPN exits
  in several countries, so the block is the source's own CDN, not geography and not the ladder.
  The adapter's resolve still returns the live address when the CDN comes back; until then the
  ladder reports the refusal with the CDN's verdict instead of a route that seems to work.
