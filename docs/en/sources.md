# Sources and adapters

Language: [English](sources.md) · [한국어](../ko/sources.md) · [Italiano](../it/sources.md)

krstream does not host content. It reads pages and APIs that community third-party sources already
serve publicly, and it hands Kodi a playable URL. Each source is one adapter module, and an adapter
is enabled or disabled by configuration.

Users are responsible for the rights to the content they access.

## The adapters

| Adapter | Provides | Playback | State |
| --- | --- | --- | --- |
| `dotoritv` | Categories, series, episodes, search, novelty feed. Server-rendered HTML, same-day uploads. | Direct refused from our network; the ladder serves it through the relay, a proved pool proxy or the in-container VPN | Live: poll, store, novelty feed, search, resolve through the ladder |
| `nuunuu` | Categories, series, episodes, search, novelty feed. Server-rendered HTML, day-granular stamps from the source's own titles. | Direct with the edge's own referer condition; the ladder covers the rest (corrected 2026-12-03: the earlier "blocked" verdict was a referer allowlist, not geography). On 2026-12-07 the provider's own pull zone answered a suspension page to every egress tried, so the last rung carried the click | Live: poll, store, novelty feed, search, resolve through the ladder |
| `viki` | Browse, search, new releases via the public API | The source's own player page names the stream, and the stream is protected: FairPlay on HLS, PlayReady and Widevine on DASH, with the licence issued only to the provider's signed app client. An item the source does not protect is answered as the stream; a protected one is refused naming the protection, and the add-on shows the designed "browsing only" message | Enabled for browse since 0.29.8: its client identifier is read from the provider's public web client at runtime and proved before use, so no host secret is needed |
| `dramacool` | Community sources for Korean content hosted abroad: browse, search, novelty feed | Not ours yet: the module refuses (`resolve` answers 501), and the live front's own player returned no source for every episode sampled | Parked at 0.24.0 and re-measured on 2026-12-04: one live front of the family does list the catalogue, but its player answers no source (TLS handshake failure to its own upstream) for three series sampled — so it stays disabled and registers nothing to poll |
| `kiwidisk` | Live public catalogue: categories, browse, search, synopsis and poster URL from the source | Playback is gated at the source: the anonymous player check answers login required and a media address is released only in a signed-in paid session, so `resolve` answers 501 naming the blocker | Enabled as a live indexer since 0.37.7 (spike 2026-12-17); playback reported blocked per §0B.4/§18 |

## dotoritv adapter

The [spike report](spike-dotoritv.md) documents the whole request chain with evidence. The short
version:

- Category pages are server-rendered and list same-day uploads; the resolver is a single `GET` on
  the player page, which renders the media URL itself. There is no source XHR and no login step.
- A category is a grid of 180 cards that continues over `?page=N`. Page 1 of every lane is read on
  each poll and the deeper pages are walked across polls inside the adapter's page budget, so the
  catalogue the add-on browses is not the first page alone (see
  [paginated discovery](architecture.md#paginated-discovery-and-the-order-of-a-listing)).
- The media URL carries no signature, no query string and no expiry, so nothing needs to be kept
  alive on the backend for it.
- A text query has no browser-free request — the search form posts to a homepage shell that renders
  nothing, and no JSON endpoint is open — so search answers from the stored catalogue, which is what
  the polling fills.
- The media host answers some regions and refuses others, and our network is one it refuses: the
  listing lane works from here, the media does not, whatever the client sends. It is a policy of the
  media host, not of the site — the same address asked from a node in North America, Brazil or India
  returns the playlist (the origin matrix is in the [spike report](spike-dotoritv.md#answered-from-an-allowed-network-2026-11-30)).

- the anonymous catalogue publishes no synopsis. A video page prints `No Description` in its own
  description container, and its `meta` description is the title again with a trailing dash, so a
  dotoritv row carries an **empty** description. Empty is the source's answer, and a title echoed as
  a plot — or a synopsis written by us — is never put in its place (§9.2a.1). Posters are the
  thumbnails the source serves, handed to Kodi as its absolute URL; rows the page gives no usable
  image for are listed without art.

So the adapter delivers categories, series, episodes, search and the novelty feed today, and a
`resolve` that returns the ladder — the source's own address first, then the relay from our address,
the proved pool and the in-container VPN (see [Media routing](proxy-routing.md)). What it never does
is quietly serve a stored copy when the source refuses: a play that cannot happen is reported as a
play that cannot happen.

## nuunuu adapter

The [spike report for this lane](spike-nunoo.md) documents the whole chain with evidence. The short
version — and the reason this lane is a first-class source, not a
catalogue extra: it answers a running service end to end, browser-free, from one anonymous client.

- the front rotates its domain, so nothing about its address is configured: it is discovered on the
  web and proven against the browse grid (see
  [where a source address comes from](configuration.md#where-a-source-address-comes-from));
  the platform's backend host is learned from the program page, from the iframe the source serves;
- browse lanes, program pages and search are all server-rendered HTML; the media address is printed
  in the body of the platform's own embed page, so the resolver is two page fetches and no browser;
- no login, anywhere; free, because there is nothing to sign up for;
- its listing routes paginate (30 programmes a page); page 1 of every lane is read on each poll and
  the deeper pages are drained one lane at a time inside the adapter's page budget, with each lane's
  position stored beside the catalogue so a restart resumes rather than starting page 2 again — the
  catalogue is not cut at the first page and a deep archive is actually reached;
- unlike the dotoritv source, this lane answers a text query itself — its own search route
  answers Korean natively — so `/v1/search` can answer for it live;
- dates are the source's own absolute days, read as midnight UTC; the grid itself carries a badge,
  not a date, but the cover path it serves names the month the platform filed the programme
  (`/uploads/movie/YYMM/`), stored as chronology so the shelf follows the release rather than the
  walk. A bounded number of program-page lookups per poll stamps the cards on the lane the source
  itself marks as new — and that same page also carries the run's episode list, whose entries print
  either an absolute date or the episode number (`제14회`); both are kept and neither is invented;
  a row the lookup did not reach stays undated;
- playback is direct when the request carries the edge's own referer, which the resolver hands over
  as metadata, and the ladder takes over when it refuses. **Corrected 2026-12-03:** the earlier
  "blocked" verdict was the edge's referer allowlist, not geography — the same edge serves the file
  with its own origin as referer and `ffmpeg` played 30 s of it directly (evidence in
  [the spike report](spike-nunoo.md)).

**Measured again on 2026-12-07.** The front resolves and polls exactly as before, but the provider's
media account is off. Forty-seven program pages taken from seven listing pages (down to page 100)
name one and the same pull zone through one embed host, and that zone answers `403` with the CDN's
own page — *Domain suspended or not configured* — to a plain client with and without the referer,
from our address, through the pool's proxies and through the tunnel endpoints, in every country that
was tried. A suspended zone is the provider's switch, not our network, so no egress can bring it
back. The ladder therefore ends where the contract says it must: the item is offered from another
enabled source that carries the same title (rung (i), logged as "last resort" and attributed to the
source that plays it), and a title no other source carries is answered with the designed "no route"
message, naming what was tried. Nothing is faked, and no click waits for ever.

Nothing here reads a stored page at runtime: the tests reproduce the source's shapes in code
(`backend/tests/pages.py`), and a parser that no longer recognises a live response says so loudly.

## Viki adapter

Viki is a catalogue lane on purpose. Its public catalogue no longer carries the same-day Korean
lineup: the KOCOWA catalogue left Viki at the end of 2025, so "new on Viki" is not "new Korean TV
tonight". The adapter therefore provides **browse, search and new releases only**.

What it does from step 8, every bit of it live:

- four browse lanes — drama, variety, films, and the recent order the API itself gives — served through
  the search endpoint, because that is the endpoint that answers an anonymous client;
- a query typed in Korean is answered by that same endpoint, so this is the lane that answers search
  live rather than from the stored catalogue;
- the novelty feed uses the API's own `updated_at` stamps, not a guessed relative time;
- rows the source marks as not servable to this client are not offered to Kodi either;
- the signature is computed over the path, the sorted query and the timestamp, and sent as `t` plus
  `sign` in the query string, because the shared HTTP client sends no extra headers. On 2026-11-30 the
  same payload came back with a correct signature, with a deliberately broken one and without any, so
  this lane signs because the published scheme says to and does not depend on being checked. `sort=` is
  ignored on both endpoints, so the recent lane is "the order the API calls recent";
- titles are shown in Korean when the API carries a Korean title, and fall back to English.

None of this reads a stored page at runtime: the tests reproduce the response shapes in code
(`backend/tests/pages.py`) so the parser is exercised offline, and a parser that no longer recognises
a live response says so loudly.

Playback goes through the source's own player page, read on every click like every other lane. The
page names the stream it would play and the subtitle tracks it ships with it. Then the stream itself
states its condition: the variant of its HLS manifest carries a FairPlay key (`METHOD=SAMPLE-AES`,
with a `KEYFORMAT` that names Apple's key delivery), and the provider's DASH manifest of the same
item names both PlayReady and Widevine. The segments are encrypted, so there is no clear way around
the licence, and the licence address is issued only to a request signed with the pair of the
provider's **app** client — a pair no page a browser reaches carries. A relay, a proxy or the VPN
changes the address a stream is fetched from, never whether a signature can be produced, so the
ladder has nothing to escalate to; and this backend never holds a key, never asks for one and never
decrypts for the client (§10.3, §13.2b.4). An item the source protects not at all is answered as the
stream. A protected one is refused with the protection named, and the add-on turns that answer into a
designed "listed for browsing only" message instead of a raw status. The decision, with its evidence,
is in the [source log](providers.md); the lane is never presented as playable for what it cannot play.

The client identifier this lane sends is a credential like any other, and this repository is public:
none of it is written here, and none of it was carried over from the community add-on's source. The
lane asks `krstream.credentials` at runtime, and there is no operator path for this value (§13.2b.4):
the provider's own public web client names its candidates, the lane proves each one with a real API
request before use, and the accepted value is cached in SQLite with a TTL and its provenance. The host
environment and the secrets directory are not consulted for it; when every candidate is refused the
lane reports itself degraded in `/v1/health` and signs nothing. A fixed value compiled into the
adapter is not an option: a lane that cannot sign says so. A user account, if you need one, is yours
and stays on your box.

Attribution: the signature scheme and endpoint shapes were taken from the public community add-on
`plugin.video.vikir` by Arias800 (GPL-2 in metadata, AGPL in file headers). krstream ships its own
implementation of the documented request shape and copies no code from it; if that ever changes,
the licence of the copied part comes with it.

## dramacool adapter

**Measured again on 2026-12-04.** The shape this module parses is no longer what a live front of the family serves. One live front, reached through a known mirror's redirect chain, does list the catalogue (36 cards on the home page, `/drama-detail/…` series pages with episode links, an absolute poster and a generic description), but its player is a same-host `/streaming.php?id=<n>` iframe that answered `No source found` and a TLS handshake failure to its own upstream for three series sampled. The module therefore stays disabled; the text below describes the shape it still knows, not a live front, and re-running the spike is the precondition of its step.

A community source that hosts Korean content abroad, chosen per roadmap step 10 — and it answers an
anonymous plain HTTP client: no account of yours, no cookie, no key. What it does today, every bit of
it fetched live:

- it answers in two shapes, and the adapter uses each only where it is the documented door: browser
  pages are server-rendered HTML (genre lanes, series pages, episode pages), its own API is JSON (the
  feed and the search endpoint);
- the browse grid carries no date at all, so nothing on it can be claimed as published today, and the
  adapter invents none; the rows it can date absolutely are the ones its own API stamps, and those are
  the ones `/v1/new` returns;
- one term per series is how it groups, so a series name is looked up in the source's own taxonomy —
  one request, and a deterministic slug when that lookup has not happened yet;
- Korean input gets an honest empty list back, because this source stores English titles, so Korean
  search answers from the stored catalogue, which is what the polling fills;
- playback is refused loudly. An episode page carries no media URL: the player container is empty and
  the bundle that fills it is obfuscated JavaScript, so `POST /v1/resolve` answers 501 with that reason
  instead of guessing. Browse, search and "what is new" are this lane's job; the player stays the
  source's own.

Nothing here reads a stored page at runtime: the tests reproduce the source's shapes in code, and a
parser that no longer recognises a live response says so loudly.
The newest thing this source had on 2026-11-30 was published on 2026-11-13, so it is not the same-day
lane — the `dotoritv` adapter is. This lane is for the catalogue.

## kiwidisk adapter

KIWI+ (the kiwidisk / Broad & Media service) targets non-Korean viewers and its Android TV tier
needs a paid monthly subscription; the free tier covers already-downloaded content. Measured live
on 2026-12-17, the public service still serves a plain anonymous HTTP client a full Korean
catalogue, so the adapter leaves stub state as an enabled live indexer.

- the public navigation is read live from the site's own TV and movie submenus; every section the
  source links becomes a category, with nothing hardcoded;
- browse pages and search render cards server-side: title, episode marker, date and poster URL.
  A query reaches the source's own search route and is answered live, Korean included;
- the view page prints the source's own synopsis, scraped for the description (§9.2a.1); the
  poster is the artwork URL the source serves, handed to Kodi absolute and as-is. The image host
  answers a plain client with no referer and no cookie, so the poster is hotlinkable (§9.2a.2);
- playback is gated at the source. The player is opened by a POST to `/content/downplay_check`:
  anonymous it answers `{"code":-2,"msg":"로그인이 필요합니다."}` — login required — and a media
  address is released only through a second POST inside a signed-in paid session. A relay, a
  proxy or the in-container VPN changes where a request comes from, not whether the source has
  issued a session, and this adapter only issues GETs; so `POST /v1/resolve` answers 501 naming
  the login/paid blocker instead of inventing a URL. The lane is enabled, outlined and honest:
  it lists, searches and carries metadata from the live source, and reports playback blocked
  per §0B.4/§18 with its evidence in the [source log](providers.md).

Account credentials for the paid tier are the operator's and live only in the host secret
(`KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD`, mode 600), never in the repository; the adapter reads
them only to report that they are set, and no value is ever printed. The module is
`backend/krstream/adapters/kiwidisk.py`; its tests use inline literals only.

## What krstream will not do

- No evasion of access controls, no DRM handling inside the container, no scraping behind a paywall.
- No downloading and no library management: this is a streaming front end, and the media automation
  lane on your server is a different tool.
- No re-publication of third-party assets: titles, metadata timestamps and poster URLs are fetched
  at runtime, and posters are linked, not mirrored.
