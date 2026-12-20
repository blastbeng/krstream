# Provider source log

Language: [English](providers.md) · [한국어](../ko/providers.md) · [Italiano](../it/providers.md)

The source set is closed at five: the two primaries and the three secondaries, in the order the
contract fixes. There is no discovery loop and no candidate list to grow: a dated entry below is a
re-run of the spike for one of those five, and the older entries are the historical record of how
the set was chosen. A source is promoted only when it answers listing, metadata and a playing route
from this network at the tier the contract defines; a source that cannot is reported with its
evidence and stays disabled. Entries name a source by platform and role, not brand; hostnames here
are the configured placeholders, never the real ones.

Users are responsible for the rights to the content they access.

## Current state (2026-12-20)

All five adapters are enabled in the default set: `dotoritv` and `nunoo` (primaries), and
`dramacool`, `viki` and `kiwidisk` (secondaries). The dated entries below are the historical record
and stay as written; where an older verdict says otherwise, this summary states present truth:

- `dotoritv` — enabled primary; catalogue, metadata and playback through the ladder.
- `nunoo` — enabled primary; catalogue, metadata and playback through the ladder.
- `dramacool` — enabled secondary; live categories, browse, search, metadata and HLS playback
  through the ladder.
- `kiwidisk` — enabled as a live catalogue indexer (categories, browse, search, description,
  poster); playback is blocked by the source's paid-login gate and `POST /v1/resolve` answers 501
  naming that blocker. It is not a disabled stub.
- `viki` — enabled for browse, search, the novelty feed and playback of any unprotected stream it
  publishes; protected DRM streams are refused with the designed message because the licence
  address is issued only to a signed app client. It is not disabled on the box, and playback of
  unprotected titles is not out of this project.

## 2026-12-19 — the community catalogue lane answered listing, metadata and a playing chain

The community catalogue lane (`dramacool`) was re-spiked from scratch before its step. Its family
rotates fronts, and the finder's query names the current live front: a WordPress site with a REST
root. Measured live from the Docker host:

| Read of the source | Evidence |
| --- | --- |
| Categories | `GET /wp-json/wp/v2/categories?per_page=100` answers a JSON list (top-level terms with counts); each usable category lists its posts through `/wp-json/wp/v2/posts?categories=<id>&per_page=40` |
| Listings | each post is one episode: `slug`, `link`, `date_gmt` (UTC), `categories`, `title.rendered`; the trailing `Episode N` splits series and episode number |
| Synopsis and poster | the series detail page `/drama-detail/<series-slug>/` prints the synopsis after `Description:` inside `div.info` and carries the poster in `og:image` / its cover image; the poster URL is resolved absolute on the live front |
| Search | `GET /wp-json/wp/v2/posts?search=<query>&per_page=20` answers episode posts; the adapter opens a bounded first few distinct series detail pages for poster and synopsis |
| Player | episode page → player iframe; the embed answers `403` without a Referer and `200` with the one the source named, carrying JSON `player-payload` with `sourceUrl`; the source endpoint answers JSON `status: ok` + HLS `source` + subtitle `tracks`, or a retryable `503` ("source may be busy"). The media host (playlist, child playlist, segments and subtitles) refuses requests without a Referer and plays with the source's own origin or embed Referer |
| Live playback proof | ffmpeg on the Docker host played the HLS playlist for 10 s with the embed Referer and a browser UA; without the Referer the media host answers `403` |
| Flakiness | of 14 recent episodes sampled from the home page, 6 answered `status: ok` and 8 answered the retryable `503`; the adapter retries a few times before reporting the episode unavailable |

Playback verdict: the chain resolves browser-free from the Docker host and the stream plays through
the ladder when the source's own referer condition is met (and through the relay/proxy/VPN rungs when
the media host refuses). `POST /v1/resolve` answers the HLS URL with the required Referer and the
source's subtitle tracks; each leg carries the Referer the source itself named.

Verdict: **enabled in the default set** — live categories, browse, search, description and poster URL
on the box; its tests use inline literals only.

## 2026-12-17 — kiwidisk answered a live catalogue, and its player named its own gate

The second-tier secondary (`kiwidisk`) was spiked from scratch before its adapter left stub state.
The public front redirects to the www host, and that host serves a plain anonymous client a full
Korean catalogue. Measured live:

| Read of the source | Evidence |
| --- | --- |
| Content navigation | server-rendered TV and movie submenus on `/content/today`; the sections the site links become the adapter's categories with nothing hardcoded |
| Browse and search | cards in `#content_list` / `#content_rank` with title, episode marker, date and poster URL; `/content/search?k=C&q=…` answers a Korean query live |
| Synopsis | printed on the view page inside `intro-content` (fallback `dd.intro`), scraped unchanged for the description (§9.2a.1) |
| Poster | artwork URL from the source (`club.kiwidisk.com/amigo/thumb/…` or `/popular/upload/…`), resolved absolute and passed to Kodi as-is; a plain HTTP client fetched it with no Referer and no cookie: hotlinkable (§9.2a.2). Site station icons are not artwork and are skipped |
| Player | opened by a POST to `/content/downplay_check`; anonymous it answers `{"code":-2,"msg":"로그인이 필요합니다."}` — login required. A paywall answer (`code` 0) and a media address released only by a second POST (`/content/kiwitv_data` with `post_key`) inside a signed-in paid session |

Playback verdict: the media address exists only behind the source's signed-in paid tier and a POST
session call. A relay, proxy or in-container VPN changes where a request comes from, not whether the
source has issued a session, and this adapter is GET-only; so the ladder has no rung to manufacture a
URL the source has not issued. `POST /v1/resolve` therefore answers 501 naming the login/paid
blocker, with this evidence, exactly as §0B.4/§18 allows when a paid subscription is the only route.

Verdict: **enabled as a live catalogue indexer** — live categories, browse, search, description and
poster URL on the box — with playback reported blocked by the source's own gate, never faked and
never silently disabled. Re-run this entry when an operator-owned paid account is available or the
source changes its playback gate.

## 2026-12-15 — the browse lane asked the source's player, and the stream said what protects it

The lane with a canonical API of its own (`viki`) was taken back to the source for the one question its
step left open: what actually plays. The provider's own player page for an episode
(`/videos/<id>`) embeds the stream it would play in its `queue`, JSON-escaped, and
lists the subtitle tracks it ships with it (the page sampled carried tracks in Arabic, German, English,
Spanish, French, Hindi, Indonesian and Italian among others). Reading that page is one request of the
same shape the rest of the lane makes, and the adapter now resolves through it on the path every other
lane takes.

| Read of the source | Evidence |
| --- | --- |
| The HLS master | `200` to a plain client with an honest User-Agent and the page's own Referer; its variant carries `#EXT-X-KEY:METHOD=SAMPLE-AES` with `KEYFORMAT="com.apple.streamingkeydelivery"` — FairPlay, and no clear rendition to fall back on |
| The DASH manifest of the same provider | its `ContentProtection` names both `urn:uuid:9a04f079-…` (PlayReady) and `urn:uuid:edef8ba9-…` (Widevine) |
| The segments | `encv`/`senc` present and the first bytes decode to noise: encrypted, with no clear way in without the key |
| The licence address | answered only to a request signed with the client pair of the provider's **app**; the web client's own pair is refused (`invalid signature`, `vcode` 8003), and the app's secret appears on no page a browser reaches (21 script chunks read) |

So the ladder has nothing to escalate to. A proxy, a relay or the VPN changes the address a stream is
fetched from, never whether a signature can be produced, and this service holds no key, asks for none
and decrypts nothing (§10.3, §13.2b.4). The adapter reads the page, answers the stream when the source
does not protect it at all, and otherwise refuses with the protection named; the add-on turns that
refusal into a designed message instead of a raw `501`.

Verdict: **enabled for browse, search and the novelty feed, and for any stream it can honestly carry.**
Protected items are the case §14.3 allows, recorded here with their evidence rather than presented as
playable. Re-run this entry if the source ever publishes a licence route a browser can carry.

## 2026-12-09 (second pass) — the gate found the family had moved, and the finder followed it

PRIMARY GATE re-check on the box. The first primary stayed green through the same pass (its click
answered a relay-through-proxy route first and played 30 s). The second went red: `/v1/news` carried
no rows for it, `/v1/sources` still named the front proved at the start of the session, and
`/v1/resolve` answered "the page carries no player embed".

The cause was a rotation, not a block. The old front answers every path with a `301` to the domain
the family serves today, programme pages included, so a programme page arrived as the new domain's
home page. The finder's page test looked for the platform's marker in the body it read — which was
the *new* host's browse grid — and therefore proved the old front again and kept it fresh for six
hours.

The page test now reads the address the answer finally came from, and a probe that lands on another
host carrying the marker is proved and kept as the source. Every page an adapter reads doubles as a
report on where the source lives: a front that forwards a page makes the finder prove the host that
answered, and the asked path is read there once, so the poll, the browse and the click follow the
move inside the request. Checked live from the development host: the programme page on the new
domain answers HTTP `200` with its player embed. A redirect to a stranger (a consent or ad domain)
carries no marker, is not adopted, and leaves the lane on its front.

## 2026-12-09 — the session our clock stopped condemning the route

Primary gate re-check, and the red gate fixed at its cause. On the box, dotoritv had no working
rung: the click answered eleven methods (eight pool relay-proxies, three relay-VPN) and every one
returned `502`, while the pool held an address with thirty-two successes against `e6.dotoritv.com`.
It was host-banned, twice, by our own click-time probe. The addresses that carry this source's
media take 7.9 s and 9.9 s to the first byte of the master and the variant (measured through the
container), and the probe's six-second attempt timeout had counted each of those as a strike. A
timeout is now an attempt, never a verdict; only a refusal, a reset or a name that does not resolve
counts against the route, and the hand-off budget is twelve seconds so a slow-but-working free
proxy is proved rather than discarded. The same proxy then played the stream (master `200` in
7.9 s, variant `200` in 9.9 s, first segment 944 888 B at 165 kB/s), directly from the container.

## 2026-12-04 — the community catalogue lists again, and its player has no source

The community catalogue lane already in the tree (`dramacool`) was re-measured from the Docker host
before its step. This is the lane's own re-run, not a new candidate.

| Source (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The community catalogue lane already in the tree (`dramacool`) | The family's fronts answered in three shapes: identical shells for every path, parked domains behind a mirror's redirect chain, and one informational index whose episode pages carry no media anchor. One live front of the family was reached through a known mirror's own redirect chain and does serve the catalogue: a 126 KB home page with 36 cards, `/drama-detail/…` pages with episode links (`/video-watch/…-episode-N`), an absolute poster URL and a generic "Watch …" description. The player is a same-host iframe `/streaming.php?id=<n>`; for three series sampled it answered HTTP 200 with `No source found` and `{"success": false, "error": "… sslv3 alert handshake failure"}`, because the site's own server reports a TLS handshake failure to its upstream. | **Stays parked** — browsing is live, but playback is broken at the source for every episode sampled, and enabling a lane whose player answers no source would put a menu entry with nothing behind it (§21.3). Re-run when its player answers a source. |

## 2026-12-03 (ninth pass) — the operator's list, and what could honestly be enabled

The operator asked for the two secondary lanes and the paid stub to run beside the two primaries.
Each was measured again from the Docker host before the default changed, and only what answered was
enabled.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The browse/search lane with a canonical API of its own (`viki`) | The API answers a signed listing to a plain client. The client identifier is no longer taken from the host: the provider's own public web client names it, the lane proves each candidate with a real request and caches the accepted one with its provenance and a TTL. A live Korean-drama listing returned 39 rows, and a Korean query answered an honest empty list instead of an error. | **Enabled by default** — browse, search and the novelty feed only; playback of its titles stays out of this project, as the contract records for this lane. |
| The community catalogue lane already in the tree (`dramacool`) | The finder's queries through four public engines answer with the platform's old domains, which now either fail (404 on the Korean lane) or answer as a shell with no card markup, plus clones whose episode links are flat slugs instead of the series pages this parser reads. One host still serves the markup, but no public search returns it, and a host written into the code would be configuration of a rotating front. | **Stays parked** — a lane the finder cannot address cannot poll; naming it registers it disabled and sends no request. |
| The paid platform stub (`kiwidisk`) | Nothing to poll: a paid monthly tier, two credential names on the host and no account behind them. | **Stays a disabled stub** — unchanged since step 11. |

No research candidate was promoted, so the session's one-adapter slice went unused.

## 2026-12-03 (eighth pass) — the JSON catalogue opens its player, and closes it again

The parked candidate of the seventh pass was re-probed: the parameters its player computes were
located in the source's own public client bundle, reimplemented, and proved with real requests from
the Docker host.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| A pan-Asian drama catalogue exposing a public JSON API (the JSON catalogue lane) | The list, detail, search and episode routes answer `200` to a plain anonymous client (13,283 titles in the list, the Korean filter answering 2,737). The episode route's computed key was re-derived from the public bundle and accepted: the answer carries a real HLS address, and `ffprobe` read a 51-minute duration directly from this network, no proxy. But the source gates most episodes: of 17 episodes of one Korean series, 5 answered `200` and 12 answered `403`; a spot-check across four countries gave the same mixture. Only a fraction of what the lane lists can be played anonymously, and the rest needs an account. | **Parked** — a lane that lists what it cannot play is unfinished work (§18). Browsing is free and proven; playback is a coin toss per episode. Promote only if a proved free route for the listed episodes appears. |

No candidate was promoted, so the session's one-adapter slice went unused.

## 2026-12-03 (seventh pass) — a JSON catalogue at the token gate, and a rotation caught live

Probed live from the Docker host with a plain HTTP client, no browser, no account.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| A pan-Asian drama catalogue exposing a public JSON API (the JSON catalogue lane) | The list route answers `200` with JSON: 13,283 titles plus the country/type filters the site uses; a detail route answers `200` with the episode ids. The episode route exists but answers `403` from our exit unless the page's own client sends parameters it computes (`kkey`, `time`, `ts`); the mechanism is in the public client bundle. | **Parked pending a playback spike** — browsing, search and episode lists are browser-free, but no stream address is available yet without the client-computed parameters. Per §13 the mechanism may be re-derived and proved at runtime with a real request; a candidate is not promoted on browse evidence alone. |
| A pan-regional ad-supported Korean broadcaster VOD (the free catalogue lane) | The home route ends on a signup region gate before any list. | **Parked** — the gate precedes every list |
| A global ad-supported film/drama catalogue (the free film lane) | The home route answers `200` but is a consent/region shell with no programme or media anchor. | **Parked** — region and consent gate; the list exists only after the page script runs |
| A Korean broadcaster's free VOD portal | No answer from our exit (connection failed). | **Parked** — unreachable |
| The two primaries' fronts (the committed core, not a candidate) | `nooo42.tv` answers `200` only by redirecting to another front of the same family, which the finder had already resolved and polled; `dotoritv.com` answers `200` unchanged. | **Reported** — a rotation observed and already absorbed by the finder |

No candidate was promoted, so the session's one-adapter slice went unused; the JSON catalogue is the
next slot if its playback spike answers yes.

## 2026-12-03 (sixth pass) — the ad-supported lanes stop at the gate

This pass probed the lanes that the search answers name for Korean content. Probed live from the
Docker host with a plain HTTP client, no browser, no account.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| A pan-regional ad-supported Korean broadcaster VOD (the free catalogue lane) | The home route answers `200` with 1.3 MB, but the redirect chain ends on a signup region gate; the page carries no programme anchor and no media address of any kind. | **Parked** — the gate comes before any list, and nothing server-rendered is behind it |
| A global ad-supported streaming catalogue (the free film/drama lane) | The category route answers `200` but resolves to a consent/region gate and serves a 2.8 KB shell: no programme anchors, no media address. | **Parked** — region and consent gates, and the listing exists only after the page script runs |
| The two primaries' fronts (the committed core, not a candidate) | Both answer and poll after the release deploy; no address change today. | **Reported** — unchanged |

No candidate was promoted, so the one-adapter slice is unused and no page generator changed. The
live-channels lane remains carried exactly as the fifth pass recorded it: a list without a media
route that opens from our exit.

## 2026-12-02 (fifth pass) — the finder itself, and a lane that lists but does not play

This pass spent its slice on the discovery route, because the audit found it to be the live blocker:
the two primaries are the committed core, and `dotoritv.com` had lost its address after a failed
fetch while every search endpoint this service can ask without a key was refusing or useless. Probed
live from the Docker host with a plain client, no browser.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The community-maintained public index of live linear channels (the live-channels lane, carried since the third pass) | Its JSON API answers `200` to a plain client today: **311 Korean channels** and **89 stream addresses**, with the live category list (animation, business, cooking, culture, documentary, education, entertainment, general, kids, legislative…). But **0 of 12** stream addresses opened with `ffprobe` from our exit (HLS and plain HTTP alike). | **Carried, not promoted** — the list is browser-free, the media route is not: the engine keeps looking for an address that plays, and the adapter is not written on a list alone (§4, §18) |
| The search route the finder depends on (a platform, not a source) | Brave answers `200` to a single honest request from our exit and `429` to a burst; Bing answers with redirect shells the finder cannot decode into the lane; Naver answers without the front; Mojeek answers `403`. | **Reported** — a refused engine is not evidence that a source moved, and the finder now retires an address instead of deleting it, re-proving it with one live page test before any search |
| Official broadcaster VOD platforms | Carried: the listing and the media address are assembled by the page script. | **Rejected** — needs a browser in the backend (§4) |
| Community metadata indexers / the drama-index lane | Carried: metadata only, and `403` as in the last passes. | **Parked** — carried |

No adapter was written: the promoted candidate of the third pass is blocked at playback today, so it
stays the next slot only when a route that plays is found, and the pass went into keeping the two
primaries addressable instead.

## 2026-12-02 (fourth pass) — what the playback verification found at the media edges

This pass spent its slice on the primaries' playback rather than on a new candidate; the audit and the
code changes are in `CHANGELOG.md` (0.25.1–0.25.5) and in the project memory. Probed live from the
Docker host and from the Kodi box, plain HTTP clients and `ffprobe`, no browser.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The two primaries' media edges (not a candidate: the committed core) | `dotoritv.com`'s media host answers **403** to a plain client and to `ffprobe` from our exit, over both `https` and `http`; the nunoo family's media sits on a CDN that answers **403** to the same client with and without a referer. A 60-address probe of the pool delivered **0 of 60** a 256 KB range, and proxies the click-time probe had proved seconds earlier were already dead when the player asked. | **Reported, not parked** — the sources list, parse and resolve; playback depends on third-party routes that were unreliable on this date. The engine now proves a route on **128 KB** of real media and the player's service replaces a route that starves or never starts, so the moment a route carries the stream, playback holds. **Corrected 2026-12-03:** the nunoo refusal was the edge's referer allowlist, not geography — that same edge serves the file (`200 video/mp4`) to a request whose referer is its own origin, and `ffmpeg` played 30 s of it directly, no proxy. Evidence in `spike-nunoo.md` (b). |
| A newly promoted live-channels index (from the third pass) | Carried: still the one candidate that passed its spike. | **Next session's slot** — one adapter per session. |
| Official broadcaster VOD platforms | Carried: the listing and the media address are derived by page scripts. | **Rejected** — needs a browser in the backend (§4). |

No adapter was written this pass: a candidate that fails its spike is never built, and the primaries'
blocked media edge is a technical fact to report, not a reason to demote them.

## 2026-12-02 (third pass) — a live-channel index and the gate that keeps us honest

The audit work of this session is in `CHANGELOG.md` (0.24.0) and in the project memory; this slice is
the research one. Probed live from the Docker host with a plain HTTP client and `ffprobe`, no browser.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| A community-maintained public index of live linear channels (the live-channels lane) | Its JSON API answers `200` to a plain client: 311 Korean channels and 89 stream entries, each carrying `url`, `user_agent`, `referrer`, `quality` and a category tag from a live list (news, sports, movies, music…). Six of six probed streams open in `ffprobe` from our exit, HLS, no account. | **Promote next session** — this is the first candidate in three passes whose list *and* media address are both available without a browser. It becomes an adapter with a live category list and click-time resolve; one adapter per session, so not this one. |
| Official broadcaster VOD platforms (the same lane as last pass) | Carried: the listing is assembled by the page script, and the media address is derived per session. | **Rejected** — requires a browser in the backend (§4). |
| The community catalogue lane already in the tree (`dramacool`) | Its feed carried no rows in the poll window and an episode page still carries no media address. | **Parked in 0.24.0** — it boots only when an operator names it; the module and tests stay, and the research slice keeps looking for its playback route. |

No adapter was written this pass; the promoted candidate above is the next session's single slot.

## 2026-12-02 (second pass) — the menus went to the box

This pass carried the navigation of step 13 to the box and probed a fresh slice from there.

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The official broadcaster VOD platform (a source publishing its own episodes) | From the box, the VOD home answers `200` with 222 KB of server-rendered markup and 218 references to its own poster host, but the page carries no program anchors and no media address: the navigation and every link are assembled by the page's script. | **Rejected** — a list that exists only after the page's script runs needs a browser, and the backend stays browser-free (§4). |
| Community list pages of free replay sites (the indexer lane) | A Korean list page honoured a plain client and named official VOD and sign-up services, not hosts. | **Parked** — names, not addresses: the finder needs a redirect chain or a server-rendered page, and a host named today rotates tomorrow. |
| The mirror family's front (the second source) | Carried: the finder's front answered for `nooo42.tv` today and the lane polled without an error. | **Parked** — the front is the finder's runtime data, never a constant |

No candidate was promoted, so this pass's one-adapter slice is unused and no page generator changed.
The `viki` lane is not research: it is part of the tree, and it is disabled on the box while the host
holds no client identifier (§13, §21.3) — the reason and the follow-up are in the project memory.

## 2026-12-02 — the session a route was proved before it was named

This session's roadmap work is routing (§18, step 12), and routing is shared code, so this page speaks
for every lane: on the box, resolve named a proxy whose only proof for that host came from an earlier
session. It had died in between, so a same-day episode paid the player's whole timeout before the next
method was tried — the list was ordered, but its first entry was a guess. A handed-off route now needs
a success from the last fifteen minutes; with none, the service spends one bounded probe
of the manifest and records the verdict as pool memory, exactly as a player's success is recorded.

Research slice, probed live from our exit today:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| Official broadcaster and studio channels (the platform that publishes its own episodes) | The channel page answers `200` through one redirect and carries 2.3 MB of markup with the listing embedded as JSON (`ytInitialData`), so a list is parseable without a browser. A watch page answers `200` and carries no plain media address and no player bundle: the media address is derived in JavaScript, per device and per session. | **Rejected** — a parseable listing is not a stream. Without a browser in the backend the address cannot be resolved, and this service does not become one (§4). |
| The search engine's HTML index (the route the finder would use to hunt a family's twins) | The HTML endpoint answered `202` with 15 KB and no result markup to a plain client from our exit; the results exist only after the client runs the engine's own script. | **Parked** — a discovery route that needs a browser cannot serve the finder. The finder keeps to redirect chains and pages that render on the server. |
| The mirror family's own canonical name (the twin lane of the second source) | Carried: no new front appeared in any server-rendered page today. | **Parked** — unchanged; the family's front is the finder's job, not a constant |
| The community catalogue lane (the lane promoted at step 10) | Carried: the return condition written last session is still unmet; the adapter and its tests stay in the tree. | **Still disabled** — unchanged |
| The YouPHPTube family's second public instance (the twin of the first source) | Carried: search answers still name no second instance, and the family's footer signature is not an index. | **Parked** — nothing new to probe |

No candidate was promoted, so the session's one-adapter slice is unused and no page generator changed.

## 2026-12-01 — the session the route was told to the player too

This session's roadmap work is playback, and it is shared, so this page speaks for every lane: on
the box, resolve named a pool proxy for a same-day episode, the add-on applied that route to Kodi's
global proxy, the playlists came back through it — and the player then failed to open the media with
`OpenDemuxStream - Error creating demuxer`. Kodi runs two network stacks for one stream. Its own
HTTP layer reads the global proxy settings; the player is ffmpeg, which never reads them and takes
its proxy from `http_proxy` in the process environment. So the add-on now borrows the route in both
places and gives both back from one snapshot: with the settings alone the episode failed, with the
same route in the environment it played past thirty seconds, speed 1, and a bare URL failed again
after the next run had given the box its own values back.

**Corrected 2026-12-03.** That client-side borrowing is superseded and no longer exists. The
contract makes the backend the only place where egress lives (§9.2b): the add-on runs no proxy and
sets no `http_proxy`, and a route that cannot be played directly is handed out as a relay method —
the client talks to `/v1/relay/{token}` and our backend carries the bytes, through a third-party
proxy or the in-container VPN when the ladder needs it (§9.2b.5, §11). The finding above stays as
history: it is why the relay, not the player's environment, is the only media surface today.

Research slice, probed live from our exit today:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The mirror family's own canonical name (the twin lane of the second source) | The family's hyphenated name answers `301` to a live front serving 875 KB of markup — but that front is a blog, and the lane's own route answers `404` there | **Parked** — same family, different platform: the finder may record it as a lead, never as the lane's address; sharing a name is not sharing a platform |
| The community catalogue lane's parseable front (the lane promoted at step 10) | Two fresh queries today, English and Korean, five phrasings, named official platforms only; no answer carried the lane | **Still disabled** — the return condition written last session has not been met; the adapter and its tests stay in the tree |
| Community list pages of Korean streaming sites (the indexer lane) | A five-site list page honours a plain client and names brands, but sends readers to a search engine for every address | **Parked** — a list that names no host cannot feed the finder, and the addresses it would name rotate anyway |
| Official ad-supported Korean platform (the signup lane) | The home route answers `302` to a plain client from our exit | **Parked** — carried: nothing to parse before the gate, and still no browser-free resolver |
| The YouPHPTube family's second public instance (the twin of the first source) | Search answers still name no second instance | **Parked** — carried; nothing new to probe |

No candidate was promoted, so the session's one-adapter slice is unused and no page generator changed.

## 2026-12-01 — the session a lane was refused for answering nothing

This session's roadmap work is the rule that decides which front of a family a lane may be served
from, and that rule is shared, so this page speaks for every lane: on the box run the community
catalogue lane — the one promoted at roadmap step 10 — failed live, `no series cards on the
korean-drama listing`, and failed loudly, which is what it is for. The parser was not at fault: its
offline tests on the in-code pages still pass, and the lane answered live the session that
promoted it. What had moved is the address. Today the family answers on two fronts at the same route:
one serves the lane with its cards — twenty-five of them, the markup the adapter parses; the other
answers every path with one and the same shell, and on the lane's own route it answers a `302` to its
homepage. The rule had accepted any page that *mentioned* the lane's name — and a page carries that
name in its own URL, which is how the shell was taken for the lane. The rule now asks for the lane's
slug **and** the markup the adapter itself parses there, and the tests reproduce each answer in code,
so both shapes are tested offline and a shell can no longer pass for a list. A stronger
rule alone would not have healed the lane, though: the address was already remembered, so a listing
that answers *without* the lane now retires it as well — a front serving HTTP 200 and no cards is a
moved front, not an outage. The retired address stays in the same SQLite file as a lead, proved again
with one live request before any web search, so a dead front is never served as current and a search
engine that refuses us cannot strand a source that still answers.

Research slice, probed live from our exit today:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The community catalogue lane's parseable front (the lane promoted at step 10) | The lane route answers `200` and 127 KB, and 25 of its cards parse in the adapter's own code — today, live, from our exit | **Not addressable** — the front is live and parseable, but no search answer this service can read names it, so the finder cannot reach it; the lane is disabled in the stack configuration until one does, and its adapter and tests stay in the tree |
| The same platform's second front (the one answering shells) | The same route answers a redirect to that front's own homepage — a `301` today, a `302` when the lane was promoted — and what it serves carries the lane's name in a link and nothing the parser reads | **Parked** — a front that needs a browser to yield a list is a documented exception, and this backend stays `python:3.12-slim`; it stays a lead for the finder, never the answer |
| Community metadata indexers of Korean content (the airing/catalogue lane) | The browse route answered `200` today — seven times the size of a gate page | **Parked** — carried, on the reason it has always had: it is metadata only, no resolver of its own, no poll slot; reachability improving does not change that |
| Community catalogue with a public index page (the drama-index lane) | `403` today, the gate page, same as the last two sessions | **Parked** — carried; reachable-for-the-backend still fails |
| Pan-Asian app-first platform (the one the catalogue departures reshaped) | The app route answers `404` to a plain client today, and it is the app shell | **Parked** — carried; the signup gate stands, and a browser-free resolver is still the question the spike cannot answer |
| The platform family's own reference instance (the twin lane of the first source) | No DNS answer from our network | **Parked** — carried; there is still no second public instance to probe |

No candidate was promoted, so no adapter was built and the one-adapter slice of the session is
unused; what was built is the verification rule itself, on its recorded answers: the community lane's
tests reproduce those two responses in code (hosts replaced with placeholders, cards and counts
intact), together with the search answer that named both fronts.

Proving the rule was the easy half; the second half is the honest one. With the shell refused, the
finder went looking for the lane's real front and did not find it. The engines this service can ask
without a key answered with shells, dead twins and lookalike blogs, and the address lists they point
at link a host that no longer resolves; the same queries in a dozen more engines, tried by hand,
answered `403`, empty shells or nothing at all. Brave, the one endpoint that indexes this family
properly, refused the address with `429` for the whole session. Asked in five phrasings across the
two engines that did answer, no answer named the front that serves the lane, while that front
answered our adapter with its 25 cards throughout. A lane cannot stay live in a service that cannot
address it, so the community catalogue lane is **disabled in the stack configuration**, and this
page is where its return condition is written: it goes back on as soon as a search answer names a
front that honours its Korean-drama route — exactly the check the rule now performs. Nothing was
deleted to make that true: the adapter and its tests stay in the tree, and the poller
simply no longer asks for it.

What did come out of the run is a service that says so instead of failing: `/v1/health` now reports a
lane with no address as `degraded`, with the answers it tried in `last_error`, instead of turning the
whole endpoint into a `500` — the deploy this session had its healthcheck stuck on exactly that `500`
until it was fixed. The box run — three lanes still feeding, the Kodi-box items the last session left
open, and the self-update of this release — is reported at the top of the changelog.

## 2026-12-01 — the session the client was told the proxy

This session's roadmap work changes the shape of playback for every lane that needs an exit in an
answering region: resolve now **names the proxy** — address, port, type — beside the source's own
address, and the client applies Kodi's own proxy settings at play time and puts them back on the
next run. The service carries no bytes at all: a stream is either handed over as the source's own
address or handed over with the proxy the player must use. The client reports the outcome through
`POST /v1/proxy_outcome`, so the pool keeps learning which proxy works for which host even when the
bytes never pass through us.

The evidence for it is recorded here. Headline, from 72 candidates of the shipped discovery lists,
each asked twice: as a real forward
proxy **15 answered**, as a URL in the path **1** — and that one refused the proxy form; no
candidate answered both. A playable URL that simply prefixes a public proxy is not a thing public
proxies do, so the client has to be *told*. The same run records the live check of the discovery
lists from our exit — all shipped defaults answer, and the plain-text list with geography and the
two family twins that no longer answer are written down so nobody adds them from memory; the
geonode rows for the other answering regions (CA, BR, IN) join the defaults, because the answering
set is a fact about the network, not about one list.

**Corrected 2026-12-03.** That client-side borrowing is superseded and no longer exists. The
contract makes the backend the only place where egress lives (§9.2b): the add-on runs no proxy and
sets no `http_proxy`, and a route that cannot be played directly is handed out as a relay method —
the client talks to `/v1/relay/{token}` and our backend carries the bytes, through a third-party
proxy or the in-container VPN when the ladder needs it (§9.2b.5, §11). The finding above stays as
history: it is why the relay, not the player's environment, is the only media surface today.

Research slice, probed live from our exit today:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| Community metadata indexers of Korean content (the airing/catalogue lane) | The web lane answers `403` to a plain client from our network (the gate page, not the index), on both the browse route and a Korean search; its API lane does not even resolve from here | **Parked** — carried from the session that saw `HTTP 500` from the same family: the gate moves and the plain client does not. Metadata-only anyway: no resolver of its own, no poll slot |
| Community catalogue with a public index page (the drama-index lane) | `403` today — the same family, the same gate | **Parked** — carried; reachable-for-the-backend fails today exactly as it did then, and it remains metadata-only |
| Pan-Asian app-first platform (the one the catalogue departures reshaped) | The app route answers `302` with an empty body; only the root answers `200`, and it is the app shell | **Parked** — carried; the signup gate stands, and a browser-free resolver is still the question the spike cannot answer |
| The platform family's own reference instance (the twin lane of the first source) | The reference host no longer resolves from our network — no DNS answer at all | **Parked** — carried; there is no second public instance to probe, and a second live base URL on that module is more than a session's slice |

No candidate was promoted, so no adapter was built and the one-adapter slice of the session is
unused. Two things are honestly open, and both are in the recorded answers: `Settings.SetSettingValue` on the
proxy settings, and streaming through a public proxy end-to-end, have not been run on a real box —
this session had no SSH route from the development machine — so they are checked on the box before
the hand-off is the only path.

## 2026-12-01 — the session of names, and of discovering addresses

This session's roadmap work changes how every lane is addressed. Two things left the tree: the
borrowed stage names (`primary`, `primary_b`, `secondary`) and every `*_BASE_URL` environment
variable. Each adapter now carries the source's own name — `dotoritv`, `nunoo`, `dramacool`, `viki`
— and finds its own address on the web at runtime, so nothing has to be filled in when a front
rotates (see
[Where a source address comes from](configuration.md#where-a-source-address-comes-from)). The
database was migrated in place, so an existing catalogue keeps its rows, its series and its polling
history.

The research slice went on the instrument itself, because a service that scrapes its own addresses
lives or dies by it. Probed live from our network today:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The rotating family's front, and the other two lanes, re-verified through discovery | Discovery run live with the shipped rules for all three lanes: the YouPHPTube instance proved `200` on `/` with the platform's own footer, the rotating family proved `200` on `/all/program_list.php` with its browse grid, the catalogue lane proved its Korean-drama genre page. All three addresses came out of a search, none out of configuration. The family's front had moved since the previous session recorded it, which is exactly the case a constant cannot survive | **Covered** — one platform, one adapter; the address is discovered per request window, never stored as a fact |
| Search engines as the instrument (Brave, Bing, Naver, Mojeek) | Asked live with the honest user agent: Brave answers `429` on a shared address, Bing answers `200` but hides every result URL inside a base64 redirect of its own, Naver answers `200` with a full Korean result page, Mojeek answers `200` with a JavaScript challenge and no results. A naive reader of Mojeek's page takes the engine's own social links for candidates — that is how the first live run failed | **Implemented** — all four are asked in order, redirect-encoded answers are decoded, and one hop into the result pages is allowed: a Korean address list names the front, a search answer does not |
| An engine that would answer properly with a browser | Google answers `200` with no result links from our network; DuckDuckGo answers `202` with a challenge | **Parked** — this backend stays `python:3.12-slim` with no browser; an engine that needs one is not an instrument it may have |

No new source was promoted this session: the one-adapter slice went on making the addressing of the
existing lanes real, which is the precondition for adding any provider at all. The stack itself was
not re-checked on the Docker host this session — the image carrying this change is published by the
pipeline, and the next session's acceptance run is where it gets verified on the box.

## 2026-12-01 — the session of the add-on's own updater

This session's roadmap work is on the client side: the add-on now updates itself at launch, from the
repository this project publishes (see [The add-on updates itself at launch](self-update.md)). No
candidate was promoted, so no adapter was built and the one-adapter slice of the session is unused;
the table below is the bounded research slice, probed live from our network today.

Candidates checked this session:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| Official broadcaster free-VOD catalogue (broadcaster-published episodes) | Probed live from our network: the free-VOD page answers `200 text/html` (~10 KB), but it is a Next.js shell — the embedded `__NEXT_DATA__` is 992 bytes, holds no catalogue, and the served HTML carries zero `.m3u8`/`.mp4` addresses | **Parked** — nothing to parse in code and no browser-free address in the response as served; promoting it needs the catalogue API the page calls after hydration, which this slice did not locate |
| Pan-Asian platform's Korean-drama lane (app-first platform) | `302` to a plain client from our network, zero bytes served | **Parked** — signup/app gate; no anonymous listing, no resolver of its own |
| A broadcaster player/on-air route family | Two routes tried: the player path on the main domain answers `404`, the on-air root answers `302` with an empty body | **Parked** — carries the earlier region-gate reason; no browser-free route surfaced today |
| A second public instance of dotoritv's platform (instance-family twin) | Not re-probed: the last twin search surfaced no second public instance, and nothing new appeared | **Parked** — carried, reason unchanged; a second live base URL on the `dotoritv` module is more than a session's slice |

The stack was re-checked live, because it is the same machine the add-on talks to: `/v1/health` is
green with three enabled adapters (`dotoritv`, `nunoo`, `dramacool`), each with a `last_ok_at` on
today's poll slot and every breaker closed; 1543 items and 446 series in the one SQLite file; the
media router enabled with a pool of 240 and nothing banned. `/v1/new` over the last 24 hours answers
40 rows — 35 for `dotoritv`, 5 for `nunoo`, 0 for `dramacool`, which is the lag committed
for that lane and not a fault. Resolve was re-run on the newest row of each live lane: `dotoritv` hands
back the service's own media address, and a plain client sending the token gets `200` with a real HLS
manifest (280 bytes read); `nunoo` hands back its click-time address through the media router,
whose byte pull answers `502` — blocked as [its spike report](spike-nunoo.md) records, unchanged
today. `dramacool` was not resolved this session; its feed carried no rows in the window.

## 2026-12-01 — the session of documentation depth

Roadmap step 12: tutorials in English, Korean and Italian — install from the zip, Korean titles on
screen, playback through the service — plus a troubleshooting row about the service's own media address.
No candidate was promoted this session, so no adapter was built; this entry records what the research
slice checked from the Docker host, and says which verdicts are carried and which evidence is new.

Candidates checked this session:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| A second public instance of dotoritv's platform (instance-family twin) | The twin search ran live from the Docker host today and surfaced no second public instance: the instance lists that answer at all throttle or empty-answer a plain client | **Parked** — carried; there is nothing to probe until an instance surfaces, and last session's reason stands (a second live base URL on the `dotoritv` module is more than a session's slice) |
| Official broadcaster/studio channels that publish episodes themselves | Probed live today: every route of the distribution lane answers `302` — the signup region-gate, from our exit | **Parked** — carried; a plain HTTP client never gets past the gate, so the browser-free-resolver test still fails for the backend |
| A community-maintained catalogue of Korean content, new to this log | Probed live today: `HTTP 500` to a plain client from the Docker host — not reachable for the backend as it stands | **Parked** — fails "reachable live from the Docker host without a browser" today, and remains metadata-only: no resolver of its own, no poll slot |
| The nunoo's family front and its chain (re-check) | Re-probed live today: front root `302` → the browse lane `200` (41 KB served), program page `200`; the platform's backend host answers an anonymous client and prints the media address server-side — the field names an hls address, and the embed's own comment says most entries are in fact MP4 — while the pull CDN answers `403` from our exit and ffmpeg refuses | **Covered** — one platform, one adapter; the blocked playback status is unchanged, as its spike report reports |

The box was re-checked as far as healthiness goes — shared code was not touched. `/v1/health` is green
with three enabled adapters on staggered poll slots. `/v1/new` over the last 24 hours answers 35 rows
for `dotoritv` and 2 for `nunoo` (both stamped today under the day-granular rule);
`dramacool` answers 0, its newest row ~17 hours old, consistent with the lag committed for that lane,
so no action. Resolve on the newest rows: dotoritv hands back the service's own media address,
which answers `200` to a plain client when it is sent the token (the proxy covers that lane); `nunoo`
hands back a click-time address whose byte pull `502`s — no route reaches the edge, blocked as
reported; `dramacool` answers `501` with its recorded reason. The container carries no stored pages —
only its named volume — so everything above was parsed live, which is acceptance test 8's whole
point.

Screenshots: the existing OUR-UI asset stays, verified clean this session. A fresh capture of our UI
needs a hand at the box's front panel — JSON-RPC can take the screenshot but cannot walk the GUI to the
add-on — and a synthetic capture would be worse than none.

## 2026-12-01 — the session of the nunoo source

Roadmap step 9: the nunoo source — the rotating front of a Korean community platform —
got its spike and its adapter. The full chain and the three spike answers are in the
[spike report](spike-nunoo.md); this entry records only the research slice around it.

**Promoted and implemented (the one this session):** the nunoo source itself, as planned.
Its adapter (`nunoo`) reads browse lanes, program pages, the player embed and search live over
plain HTTP, and resolves the media address from the embed page at click time. Playback is **blocked**
on this network and reported as such: the platform's pull CDN refuses our exit, the media proxy's
pool exits are refused in the regions its hints favour, a Korean exit on a hosting network is
refused too (the denial names its country, KR), and three header stagings change nothing. The
option chosen is written in the spike report's section (b): the lane stays enabled for browse,
search and the novelty feed, `/v1/resolve` keeps minting the click-time address, and the media
router step owns the fix. The pages the parser handles are reproduced in code, in
`backend/tests/pages.py`.

Candidates checked this session:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The nunoo platform's own backend host, treated as a source in its own right (platform twin) | It is already hop 3 of the chain the adapter walks: it answers an anonymous plain HTTP client and prints the media address server-side. A "source" whose list you can only reach through a program page is the same database behind the rotating fronts | **Covered** — one platform, one adapter; the base URL of any front of the family is configuration, not a new module |
| A sibling rotating front of nunoo's family (mirror-family candidate) | The family rotates its front domain; the adapter's base URL is runtime configuration by design, so any front of the family that is up serves the same routes and the same chain. Re-probed live on 2026-12-01: browse 200, program page 200, embed printing the address, media edge 403 from our exit (reproduced in the tests) | **Covered** — joining this family is changing the configured base URL, not adding an adapter; no separate poll slot earned |
| Another public instance of dotoritv's platform (instance-family candidate) | Same platform as the dotoritv source, so the same request shape: server-rendered category grids, a player page that prints the media address, and the same CDN policy at the media edge. Nothing was probed this session beyond what dotoritv's spike already recorded | **Parked** — promotion would mean a second live base URL on the `dotoritv` module (a registry slot and a poll budget decision per the per-adapter budget rule), which is more than this session's one-adapter slice; next session |
| Official broadcaster/studio channels that publish episodes themselves | They publish into a large video platform whose player the backend cannot satisfy without a browser or a DRM stack: no browser-free resolver exists for the backend, and DRM stays client-side. The box already runs that platform's add-on for these channels | **Parked** — fails the "reachable and resolvable in code, browser-free" test for the backend; the lane stays served on the box by the platform's own add-on |
| Community-maintained catalogues and indexers of Korean content | They answer anonymously and parse in code, but they are catalogues: they point at players they do not control, so there is no stream URL for the backend to resolve at click time; one such lane already exists in the registry as `dramacool`, which does earn its slot with a real resolver | **Parked** — no browser-free playback path of their own; metadata-only sources do not earn a poll slot |

No other candidate was promoted this session, so none was built: the nunoo source is the
adapter of the session, and the rest of the table is parked with the reason stated, per the loop's
rules.

## How to read this log

- newest entry first; entries are dated by session;
- every claim needs evidence with it — a probe response, a route that answered, a page reproduced in
  the tests;
- **implement** means: spike report → adapter module → in-code pages → parser tests → acceptance tests 3,
  4 and 8 run;
- **parked** states why the candidate cannot pass as it stands, or what it would take;
- a base URL is always runtime configuration; the log names platforms and roles, the machine holds
  the hostnames.
