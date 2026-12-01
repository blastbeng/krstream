# Spike report — second primary source resolver

Language: [English](spike-provider-b.md) · [한국어](../ko/spike-provider-b.md) · [Italiano](../it/spike-provider-b.md)

Roadmap step 9. Scope: resolve the second primary source from scratch — the rotating front of a
Korean community platform — and answer the three standing questions with evidence: (a) is a login
required, and is it free; (b) is a source directly playable from a plain HTTP client / ffmpeg with
no browser; (c) does the URL carry session-bound tokens or an expiry. Nothing from the first
primary source is transferred: it runs on a different platform. Users are responsible for the
rights to the content they access.

## Method

Probes were run with a plain HTTP client (`curl`) and an honest `User-Agent`, from the development
machine and the Docker host — both boxes share the same egress, so a reachability conclusion is
stated once, not per box. No browser was involved anywhere, and none is needed anywhere: every hop
of the chain is server-rendered. The responses are committed as sanitized fixtures under
[`fixtures/primary_b/2026-12-01/`](https://github.com/blastbeng/krstream/tree/main/fixtures/primary_b/2026-12-01);
see the README in that directory for what was captured and how it was cleaned. The real base URL is
runtime configuration — the front domain belongs to a family that rotates it, which is exactly why
the repository carries only placeholders.

## What the request chain looks like

| Step | Request | Anonymous result |
| --- | --- | --- |
| 1 | `GET <front>/all/program_list.php` (the source's own browse route; its front redirects here) | 200, server-rendered: cards linking `program_view.php?id=<n>`, posters on the platform's backend host, recent cards carrying the source's own *new* badge; the grid itself carries no date |
| 2 | `GET <front>/all/program_view.php?id=<n>` | 200, server-rendered: Korean title and synopsis, the episode list as list items linking with `epi_id=<n>`, each entry's title stamped by the source with an absolute date (`YYYY-MM-DD`), and one `iframe` — the embed of the platform's player |
| 3 | `GET https://<backend-host>/stream/getPlayer/<id>` (the iframe's own address) | 200, and **this page prints the media address in its body** (`var hls_url = "https://<cdn>/<yyyymmdd>/<sha>.mp4"`; some entries answer `.m3u8` instead) |
| 4 | `GET <media address>` direct from our exit | **403** — the pull CDN refuses our network's address, and the denial names the request's country (`cdn-requestcountrycode: IT`); the media proxy was tested against the same edge and it refuses those exits too — see (b) |

Step 3 is the resolver. It is a plain server render, not an XHR: the address arrives in the HTML of
the embed page, so the whole chain is two `GET`s on pages plus one on the media, no browser, no
session, nothing kept alive. The chain was re-run live on 2026-12-01 and answered the same as the
committed fixtures — browse grid 200, program page 200, embed page printing the media address, and
the media edge answering 403 from our exit. The embed hop answers in full when no cookie jar is
used; its session cookies (`XSRF-TOKEN`, `laravel_session`) are set on the response and needed by
nothing.

Two routes needed mentioning and both work browser-free, which the first primary source cannot do:

- **listing**: the default order is the source's own front, which stamps its recent cards itself;
  `?genre=<korean word>` narrows it and `?page=<n>` paginates it, all server-rendered;
- **search**: `GET <front>/family/search.php?stx=<query>` (the route the platform's family uses;
  the committed capture shows the shape) answers a Korean query natively — results with titles, the
  source's own genre labels and synopses — in server-rendered HTML, no JavaScript.

## (a) Is a login required, and is it free?

No login, anywhere in the chain, and it is free because there is nothing to sign up for: listing,
program page, embed page and media address all answered an anonymous plain HTTP client. The capture
was made without a cookie jar and every hop answered in full.

## (b) Is a source directly playable from a plain HTTP client / ffmpeg?

Resolution is — no browser is needed for any hop, which is the part a browser would have been
needed for on other lanes. Playback is not, from this network: the media edge refuses every exit
we can reach, and the measurements are recorded in full because they correct an earlier reading of
this report.

| Route | Result |
| --- | --- |
| our own exit (IT) | 403, the denial naming the request's country |
| the media proxy pool — the 116 exits it holds in the regions its hints favour (US, BR, IN) | 100 unreachable, 16 refused with 403 |
| three Korean exits from a public list | unreachable |
| a fourth Korean exit, a hosting-network address | **403, and the denial names KR** |

The last row is the one that settles the reading: the edge refuses even an exit inside the
platform's own country when that exit sits in a hosting network, so the restriction is not
geography alone. Three further stagings were tested and none carries the stream — a browser user
agent, the player page as `Referer` with the site as `Origin`, and full browser headers on a range
request. The pool's country hints were written for the first primary source's edge and say nothing
about this one.

Verdict, per the playback rule: the lane is reported **blocked** on playback, and this is the option
chosen. `primary_b` stays enabled for browse, search and the novelty feed — it answers the same-day
question anonymously and does so daily — while `/v1/resolve` keeps minting the click-time address
it found, so the day a route the edge accepts exists (an operator-supplied residential exit in the
platform's region, or a change on the edge) the lane plays without touching the adapter. The lane's
`KRSTREAM_MEDIA_PROXY_SOURCES` entry stays too, so a route that answers is used the moment one
exists; nothing is proxied silently. What this lane proves today is listing and resolution, not
playback: the research log says so, and the media router step owns the fix.

## (c) Session-bound tokens / expiry

Nothing in the media address expires and nothing in it is tied to a session: no query string, no
signature, no timestamp parameter. The path's date directory is the upload day the platform filed
it under, not a validity window, and the address the embed prints for one episode was asked twice
and came back byte-identical. There is no capability to refresh and no expiry to race; the
per-request id on the CDN's 403 is CDN bookkeeping, not a token.

## What the adapter therefore needs

- the front base URL from the environment — the one place the rotating domain is allowed to live;
  the backend host is not configured at all, because the adapter learns it from the program page,
  from the iframe the source itself serves;
- no headers beyond the honest user agent, no cookies, no session; conditional GET through the
  shared client, so repeat polls answer `304`;
- a poll budget of one request per browse lane, plus a bounded number of program-page lookups on
  the lane the source marks as new — the grid carries only the badge, and only the program page
  carries a date; a row the lookup did not reach stays undated;
- search is the source's own route, asked with a GET, because it answers Korean natively — this
  lane answers search live, unlike the first primary source;
- dates are taken only as the source prints them: absolute days, read as midnight UTC, never
  invented.

## Decision points this closes

1. **Playback lane:** direct is refused and the media proxy's exits are refused as well, hosting
   networks in the platform's own country included. The refusal is the edge's network policy, not a
   session problem — the backend holds no session for this lane — and it is reported as blocked, per
   the playback rule, with the option chosen in (b).
2. **No new account, ever, for this lane**: anonymous works end to end.
3. **Nothing is baked:** the media address is read from the embed page at click time; the fixtures
   exist so the parsers can be tested offline, and the service never reads them.

## Session state

Fixtures and this report are committed with the adapter they justify
(`backend/krstream/adapters/primary_b.py`, tests in `backend/tests/test_primary_b_adapter.py`):
parsers exercised on the committed fixtures only, the live chain re-run on 2026-12-01 — browse,
program page, embed page and a click-time media address for the day's episode — and playback
measured against every route this network can reach, with the outcome and the option chosen in (b).
