# Spike report — dotoritv source resolver

Language: [English](spike-dotoritv.md) · [한국어](../ko/spike-dotoritv.md) · [Italiano](../it/spike-dotoritv.md)

Roadmap step 1. Scope: find the request that returns playable video sources on the dotoritv
third-party source (a YouPHPTube v7.8 instance) and answer three questions with evidence:
(a) is a login required, and is it free; (b) is a source directly playable from a plain HTTP
client / ffmpeg with no browser; (c) does the URL carry session-bound tokens or an expiry.
No feature code in this step. Users are responsible for the rights to the content they access.

## Method

Probes were run from the Docker host with a plain HTTP client (`curl`) and `ffprobe`, and — for
the browser comparison — with headless Chrome on the development machine. Both boxes share the
same egress, so a reachability conclusion is stated once, not per box.

No response is committed as a file. The shapes the adapter has to recognise are reproduced in code
by the test suite (`backend/tests/pages.py`), so CI parses pages without a network and without a
stored capture; the sanitized findings themselves live in this report.

## What the request chain looks like

| Step | Request | Anonymous result |
| --- | --- | --- |
| 1 | `GET /cat/<category>` (server-rendered grid) | 200; the drama grid carries 360 anchors over 180 distinct items, thumbnail dates spanning the last five weeks up to the current day — same-day uploads confirmed |
| 2 | grid anchor: `videos_id="aNNNNNN"`, `data-target="<opaque>"`, `title="<korean title>"` | `data-target` is a server-issued opaque token (variable length, deterministic per item); it is only useful as a navigation key |
| 3 | `GET /video/<data-target>` (URL-encoded form; raw base64 containing `+` or `/` returns 404) | 200 page, no media in it |
| 4 | `GET /view/PLAY.php?v=<id>&title=<title>&data=<data-target>` | 200, and **this page contains the playable URL** |
| 5 | `GET https://eN.<site>/A/<YYYYMMDD>/<mediaId>.mp4/playlist.m3u8` | 403 for every client we could try, plain and browser alike |

Step 4 is the resolver. For an anonymous visitor the server renders:

```html
<source src="https://e8.<site>/A/YYYYMMDD/<mediaId>.mp4/playlist.m3u8" type="application/x-mpegURL">
...
Cookies.set('dtrToken', '<11 hex chars>', {path: '/', expires: 1});
var mediaId = "<mediaId>";
var isMember = "";
var adtagurl = (isMember == "1") ? "" : "//<site>/dotori_vmap.php?cb=<n>";
```

`mediaId` is the reversed file name already visible in the thumbnail path (a reversible
obfuscation, not a capability). The URL has no query string: no signature, no timestamp.

### There is no source XHR

The original hypothesis — that `var autoPlaySources = [];` is empty because sources arrive
through an authenticated XHR — is wrong. Every endpoint referenced by the served HTML and by the
page's JavaScript was enumerated and probed:

| Endpoint | Anonymous result | Returns sources? |
| --- | --- | --- |
| `/view/videosListRelate.json.php` | 200, body `[]` | no |
| `/ZOHO/userGetMembershipInfo.json.php` | styled 404 | no |
| `/subscribe.json.php`, `/subscribeNotify.json.php` | styled 404 | no |
| `/videoAddViewCount.json.php` | view counter | no |
| `/configurationGenerateSiteMap.json.php`, `/configurationClearCache.json.php` | admin-only | no |
| `/api.php?op=*`, `/api_v1*`, `/rss*`, `/opensearch.php`, `POST /ajax/plugin_agallery*` | styled 404 | no |

`var autoPlaySources` is dead code left over from the previous player; the live player uses the
`<source>` element in the same document. Consequence for the adapter: one `GET` on the player page
yields the media URL — no session, no login, no JavaScript, no browser. That is the cheapest
resolver in the whole chain, and it is a page render, not an XHR.

## (a) Is a login required, and is it free?

Obtaining the URL requires no login: the anonymous player page already contains it, and every
anonymous render we captured did.

Registration exists — the account page links to `/sign_Up?redirectUri=` — but that route is
served behind a Cloudflare interactive challenge (`HTTP 403`, `cf-mitigated: challenge`), which a
plain HTTP client cannot pass and headless Chrome did not pass either. So:

- no account was created, and none was needed for the spike;
- `var isMember = ""` for anonymous visitors, and members are the ones who get the ad-free path
  (`adtagurl` empty). Whether a member additionally receives a *different* or signed media URL is
  **unproven**: it needs an account that a human owns, and the credentials must stay outside the
  repository.
- the "no signup, no ads" claim from older community write-ups is neither confirmed nor refuted:
  the gate we hit sits below the account layer, at the CDN.

## (b) Is a source directly playable from a plain HTTP client / ffmpeg?

**No — not from this network, and not from a browser either.** Evidence, all reproduced today:

| Variable tried | Result |
| --- | --- |
| honest `User-Agent`, no cookies, no referer | 403 |
| `PHPSESSID` from the origin session | 403 |
| page-issued `dtrToken` cookie, and the value as a query parameter | 403 |
| exact player-page `Referer`, `Origin`, `Sec-Fetch-*` video hints, `Range: bytes=0-` | 403 |
| Chrome `User-Agent` | 403 |
| nodes `e1`, `e6`, `e8`, `e9`; four items across four different days | 403 on all |
| plain `.mp4` instead of `/playlist.m3u8` | 403 |
| real Chrome, player page, ads allowed to load | manifest 403 |

The browser run matters: with the player's ad stack reachable, `dotori_vmap.php` answers 200 and
`pagead2.googlesyndication.com/gampad/ads` answers 200, and the media request is **still** 403.
So the earlier "the ad blocker breaks playback" hypothesis is disproved — ads are not the gate.

The decisive observation is that the denial is not per item and not per token: a **non-existent**
path under `/A/` also returns 403, while `/` and `/robots.txt` on the same node return 404. The
`/A/` tree is refused wholesale for our addresses, by the CDN (`server: Nimble`, OVH ranges),
before any per-file check happens.

Therefore the premise that justified holding a session server-side does not hold here: there is no
session step to replay. The backend cannot fix this by logging in, warming cookies or driving a
browser — the refusal is network-level and path-level.

What we could not test, and why the answer stays conditional:

1. a request from a network the CDN does allow (public proxies either refused the domain or
   failed; no other vantage point was available);
2. a member account, because registration is challenge-gated and an account must belong to a human;
3. the site's own player in an interactive (non-headless) browser on a machine with ads allowed —
   headless Chrome is the closest we got.

## (c) Session-bound tokens / expiry

Nothing in the URL expires and nothing in it is tied to a session: no query string, no signature,
no timestamp, and the same path shape is reused across days.

Two tokens do exist, and both are red herrings for playback:

- `data-target` on the grid anchor — validated by the origin when navigating to the video page;
- `dtrToken` — written by the player page as a host-only cookie with a one-day expiry. Because it
  is host-only, the browser does **not** send it to `eN.<site>`; the browser's own manifest request
  carries no cookie at all (verified in the captured request headers).

So there is no capability to refresh and no expiry to race.

## Search, checked the same way (roadmap step 7)

The question a running service has to answer is whether a text query can be resolved by one
browser-free request. It cannot. The form the page ships submits `search=<query>` to the site root;
the server answers that request with a page whose grid is empty, and the grid on that page is filled
by JavaScript, not by the render. Every address that might answer was probed:

| Request | Anonymous result | Returns results? |
| --- | --- | --- |
| `GET /?search=<query>` (the form's own target, Korean input) | 200, the shell page, no cards in the HTML | no |
| `GET /search/<query>` | styled 404 | no |
| `GET /index.php?op=search&qa=<query>` | 200, the same shell page | no |
| `GET /opensearch.php` | styled 404 | no |
| `GET /api.php?op=search&qa=<query>&pn=1` | styled 404 | no |
| `GET /ajax/plugin_agalleryYouPHPtube.php` | styled 404 | no |

The browser comparison settles it. A headless browser was pointed at the search URL with a Korean
query: the analytics event `view_search_results` fires with the term, so the server did take the
query, but the grid stays empty and no request for results is ever made — the only requests on the
page are its assets, its ads and its analytics.

Consequences, all three stated once here and mirrored in the user documentation:

- a text query has no browser-free request on this source, so `/v1/search` answers from the stored
  catalogue, which is what live polling fills; `Adapter.search` stays unimplemented for `dotoritv`;
- the novelty feed is anchored on the publish time the source stamps (Korean `4 시간 전` = four hours
  ago, `어제` = yesterday, `방금` = just now), not
  on `first_seen_at`: a first poll sees a whole grid at once, and a six-year-old clip sitting on a
  category's top row is not news;
- no new capture was needed: the grid, video page and player page are already reproduced in code by
  the tests, and CI stays offline.

## Decision points before step 3

1. **Playback lane for the dotoritv source is blocked at the CDN.** The adapter can deliver the
   listing and the novelty feed today (categories, items, first-seen timestamps, search over
   titles) but it cannot deliver a playable URL from this network. Options: (i) confirm whether the
   block is network-based by testing from an allowed network, (ii) test the member path with an
   account the operator owns, (iii) treat the dotoritv source as a *listing-only* lane and resolve
   playback elsewhere.
2. **Parser can be written from the recorded shapes** — the grid, the video page and the player page,
   reproduced in code by the tests, are enough to build and test the adapter for step 3 without
   touching the network.
3. **No self-service account**: registration sits behind an interactive challenge, so the project
   must never depend on creating accounts automatically.

## Answered, from an allowed network (2026-11-30)

The three questions were closed by the method the report itself asked for: the same media address,
requested from many networks at once. The table below is a record of observations, not a source of
truth — the service polls live.

| Where the request came from | Answer |
| --- | --- |
| this network | **403** |
| most of Europe (at, bg, ch, de, es, fr, hu, it, nl, pl, pt, ro, se, si, ua, uk, …) and much of Asia (hk, jp, kr, sg, vn, id, il, kz, …) | **403** |
| North America (ca, us), Brazil (br), India (in) | **200** |

Headers, user agents, cookies, the page token, `Range`, HTTP/1.1 versus HTTP/2 and the TLS shape
change nothing; DNS is identical for every client on our LAN, so DNS is not the mechanism either.
Note that `kr1` — the country the content is made in — answers 403 too: the exit has to be one of the
answered regions, not the content's own.

- **(a) login:** not required — no account, no interactive challenge in this path. Confirmed as
  before.
- **(b) playable from a plain HTTP client / ffmpeg:** yes, from a network the media host answers — the
  same address serves the full playlist and its segments to a plain HTTP client at those nodes, no
  browser involved. From our own address the answer stays 403, and a fetch of ours routed through an
  exit in a refused region stays 403 too: what answers is the region the request comes from.
- **(c) session-bound tokens / expiry:** none; the address is stable and carries no signature, so
  nothing needs refreshing.

The decision point is therefore closed in favour of option (i): the media host applies a network
policy, the listing lane is unaffected, and the media lane can be routed through an `http(s)` proxy
placed in an answered region — implemented as
[media routing](configuration.md#media-routing), where resolve answers with an ordered list of ways
and a proxied route is one of them. **Corrected 2026-12-03:** that report predates the egress engine;
the backend is now a relay as well (§9.2b), so a route that cannot be played directly is served as
`/v1/relay/{token}` and the service does carry the bytes — in memory, through a proxy or the
in-container VPN when the ladder needs one, and it stores none of them.

## Session state

This report and the tests that reproduce those shapes in code are committed; the release for this
step is published from that commit.
No feature code was written — this is the stop-and-report point required before step 3.

## Corrected at click time (2026-12-03, 0.30.1)

Two facts about the resolver were found in the 0.30.0 gate and supersede the corresponding
sentences above:

- **The navigation key is session-bound and short-lived.** `GET /view/PLAY.php` with the key the
  poll stored renders the page with an empty media element — the page answers 200 and names
  nothing. The key the listing prints *now* is the one that works, so resolve reads the item's own
  category grid once at click time and takes the anchor carrying the same `videos_id`; the stored
  key stays as a fallback for an item the grid no longer lists.
- **The player route carries `&T=1`,** and the player page names one of several equivalent media
  edges per request (`e1`…`e9`). An edge can be down, or refuse this network, while a sibling
  answers. Resolve probes the address it got and asks the page again, uncached, at most three
  times, before handing the last answer to the proxy ladder — so a dead edge costs a retry, not
  the item.

Everything else in this report still holds: no login, no cookie, the page render is the resolver,
and the media address itself carries no signature. The older template's `wmsAuthSign` is a lifetime,
read as `expires_at`, not a session token.
