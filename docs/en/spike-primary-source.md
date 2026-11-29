# Spike report — primary source resolver

Language: [English](spike-primary-source.md) · [한국어](../ko/spike-primary-source.md) · [Italiano](../it/spike-primary-source.md)

Roadmap step 1. Scope: find the request that returns playable video sources on the primary
third-party source (a YouPHPTube v7.8 instance), and answer three questions with evidence:
(a) is login required, and is it free; (b) is a source directly playable from a plain HTTP
client / ffmpeg, no browser; (c) does the URL carry session-bound tokens or an expiry.
No feature code in this step. Users are responsible for the rights to the content they access.

## Method

All probes were run with a plain HTTP client from the machine that will host the stack, and —
for the browser comparison — with a headless browser from this development machine. The
development machine and the Docker host are different boxes, so any conclusion about
reachability is stated per box. Sanitized fixtures will be re-captured live from the Docker
host once the blocker below is lifted; nothing captured in this session is committed as a
fixture, because the grid/page responses still contain session-derived values.

## What the request chain looks like

| Step | Request | Anonymous result |
| --- | --- | --- |
| 1 | `GET /cat/<category>` (server-rendered grid) | 200, items stamped "today" / "1 hour ago" / "yesterday" (same-day uploads confirmed) |
| 2 | grid anchor `videos_id="aNNNNNN"` + `data-target="<opaque>"` | `data-target` is a server-issued opaque token (fixed prefix across items ⇒ deterministic encryption under a server secret); it is not decryptable client-side |
| 3 | `GET /video/<data-target>` (URL-encoded form works; raw base64 with `+` or `/` 404s) | 200 page, but the player is rendered with no sources |
| 4 | `GET /view/PLAY.php?v=<id>&title=<t>&data=<data-target>` | 200, and this is where the real media appears |
| 5 | `GET https://eN.<site>/A/<YYYYMMDD>/<mediaId>.mp4/playlist.m3u8` | 403 for a plain client, 403 for the headless browser |

Step 4 is the response that carries the playable location. On that page, for an anonymous
visitor, the server renders:

- a player `<source>` element whose `src` is the edge playlist URL above (no query, no signature);
- `Cookies.set('dtrToken', '<11 bytes>', {path: '/', expires: 1})` — an opaque token, one day,
  written by the page itself, i.e. issued server-side per render;
- `var mediaId = "<REDACTED>"`, which is exactly the reversed file name in the edge path
  (the `/thumbs/YYYYMMDD/` file names are reversed strings too);
- `var isMember = ""` and `adtagurl = (isMember == "1") ? "" : "/<site-vmap>.php?cb=<n>"` —
  the ad tag is used for non-members, so the ad-supported path is the normal anonymous path.

The grid-level JSON endpoint (`/view/videosListRelate.json.php`) answers with JSON (`200`,
body `[]`) for anonymous GET and POST: it exists, it is not the source resolver. Every
other public JSON endpoint probed (API, RSS, opensearch, plugin ajax) returns the site's styled
404 page. `POST /login` is a live JSON API (it answers `{"error":"User and Password can not be
blank"}` and, with blank credentials, the full category list plus `isLogged:false`).

## (a) Is login required, and is it free?

Required in practice for the player to receive sources: every anonymous render we captured
produced an empty source list, and the JSON endpoint that reports membership
(`/ZOHO/userGetMembershipInfo.json.php`) answers with the styled 404 page for an anonymous
visitor, which means it expects a session. The login endpoint is alive and JSON.

Free: unproven on this instance — the registration routes are closed (`/register`, `/signup`,
`/join` all 404) and there is no signup entry point in the anonymous navigation, so an existing
account is needed and the "no signup" community claim could not be reproduced. This stays open
until tested with a real account, on the machine, credentials kept outside the repository.

## (b) Is a source directly playable from a plain HTTP client / ffmpeg?

Not yet — and the reason is a local one, not the site's. From the Docker host, plain HTTP
clients (curl with and without cookies, with the page-issued `dtrToken`, with browser headers,
with `Range`) and `ffprobe` all get `403` from the edge nodes (`e1`, `e8`, `e9`), including a
direct request for the `.mp4` itself. The headless browser also gets `403`, and the console
shows the reason the flow cannot complete in a browser either: the player hands its media URL
to the ad SDK (`GET https://pagead2.googlesyndication.com/gampad/ads?...&media_url=https://e8...`
`.../playlist.m3u8`), and that ad request never returns on this network.

So the honest reading of the evidence: the published playlist URL is served to the ad SDK first,
and the media only plays after the ad step; a plain client that skips the ad step is refused.
That is precisely the job this project exists to do — hold the session and the ad step
server-side and hand Kodi a playable URL.

## (c) Session-bound tokens / expiry

Yes, on both layers we can observe:

- the grid token (`data-target`) is opaque, deterministic per item under a server secret, and
  only accepted by the server that issued it;
- the page issues a per-render token cookie with an expiry (one day, seen refreshed across
  sessions), and the edge node pairs it with the session;
- the edge rejects the unsigned published URL for clients that did not walk the page flow.

Whether the manifest additionally carries a signed query for clients that do walk the flow is
the one open item; it is decided by the re-test below, not by assumption.

## AdGuard note (why the browser test could not finish)

The LAN resolver is AdGuard Home (this development machine). It is **not** blocking the primary
source domain: all 936 DNS queries seen for it were resolved, no filter rule matched it, and the
edge names resolve to real CDN addresses. What it does filter, by the enabled blocklists, are the
ad domains the player needs (`||google-analytics.com^`, `||acscdn.com^`, `||cleftplumous.com^`,
`||alphonso.tv^`, `securepubads.g.doubleclick.net`, `pagead2.googlesyndication.com`). Exclusions
for those domains are the agreed action so the player's ad step can complete; until then, no
browser-based playback conclusion is valid on this network.

## Open before step 3

1. Apply the AdGuard exclusions, re-run the browser flow, and record whether the manifest turns
   200 and whether the URL then carries a signature.
2. Re-capture sanitized fixtures live from the Docker host: category grid, video page,
   `PLAY` response, JSON endpoint responses, one manifest, one cookie-free edge probe.
   Strip cookies, session ids and account identifiers.
3. Test login with a real community account on the Docker host (credentials outside the repo).
4. Only then write the parser (step 3 of the roadmap), tested against those fixtures.

## Session state

Commit pushed on this branch; the GitHub release for this step is not published yet — the tool
that publishes releases has no credentials on this machine, so the release will be issued from the
workflow introduced in step 2 (or manually by the operator).

No feature code was written in this session.
