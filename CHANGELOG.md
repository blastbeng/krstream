# Changelog

English · [한국어](CHANGELOG.ko.md) · [Italiano](CHANGELOG.it.md)

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.37.23] - 2026-12-20

A handed route must be proved, the tunnel must learn from a tarpit, and the source's own alternatives enter the ladder.

### Fixed

- **Pool stability — only proved routes are handed to a player (§9.2b.1, §9.2b.2, §21.29).** A fresh resolve could name a ranked pool candidate nobody had proved for that host, so the player spent its opening seconds on a 5XX before the ladder reached a working route. The router now hands only an explicit operator proxy and entries with a recent success for that exact host (newest proof first, deterministic order); the click-time probe may still prove one route now, and the pool's per-host memory names the rest. A host proof disproved by a failure is dropped from the hand-off immediately.
- **Relay-VPN rung — a tarpit and a host refusal teach the ranking (§9.2b.1, §9.2b.2).** A tunnel that completed its handshake but carried no bytes was never noted as failed, so the same endpoint stayed first on every click; the relay now records the failed tunnelled fetch for that (endpoint, host). A media host's refusal is now recorded only against that endpoint for that host, never as a global ban that removes a working exit from every other source's ladder; the answer names up to five ranked tunnel proposals so a working exit stays in reach.
- **Rung (h) — alternative transports the source itself offers (§9.2b.1, §9.3).** `ResolvedStream` can carry alternative media addresses, and the ladder offers each one after the VPN rung in the source's order: another manifest flavour (HLS/DASH), another rendition, another mirror host, another player endpoint, IPv6, or another legitimate TLS name. One code path for every kind, no DRM branch, no fixed proxy, no per-source flag; a failed alternative is reported under its stable label and skipped next time. The dotoritv and nunoo adapters record the other edges/embeds they already saw while resolving.
- **Docs drift (§2.2):** the provider log in English, Korean and Italian opens with the current state of all five adapters — all enabled, kiwidisk a live indexer with playback blocked by its paid-login gate (501), viki enabled for browse/search/novelty and any unprotected stream, protected DRM refused with the designed message; the older dated entries stay as history.
- **Canonical addresses (§1/§9.2/§17):** `viki`'s published API address and `kiwidisk`'s canonical platform entry are documented as the two fixed-platform exceptions in configuration and architecture pages (en/ko/it), and `spec_lint.py` exempts only those constant assignment lines in those two modules. The exact contract amendment proposal is recorded in the session audit, because §9.2/§17 otherwise forbid a third-party base URL as a default in code.
- **Memory gap:** a new dated audit record states that both stores lacked audit entries for releases 0.36.5–0.36.16 and that earlier state must be re-derived from the tree and changelogs, not from memory.

### Tests

- `backend/tests/test_relay.py` pins the tarpit fetch failure note.
- `backend/tests/test_proxy_pool.py`, `backend/tests/test_proxy_router.py` and `backend/tests/test_api.py` pin the proved-only hand-off, deterministic order and rung (h) alternatives.
- `backend/tests/test_vpnsources.py` pins that a host refusal does not ban an endpoint globally.

## [0.37.22] - 2026-12-20

A route whose "success" is a few bytes of text is a failed route, not a proof.

### Fixed

- **An intercepting proxy's `200 OK` is no longer a route that carried media (§9.2b.1, §9.2b.3, §18).** Measured live on 2026-12-20: a free proxy that terminates TLS itself answers a media address with `200 OK`, `Content-Type: text/plain`, three bytes (`OK`) — and the relay counted that as a success, remembered the proxy as the sticky route for that host and named it first on the next click, where the player failed on `OK`. The relay and its resume path now treat a `2xx` whose body is an HTML or JSON page, or a small plain-text page for a media address, as a failed attempt: the route is noted as a failure, the pool's host memory is not poisoned with it, and the relay asks the next route. A playlist, subtitle or key served as `text/plain` is still media — its own address says so.
- **Docs:** the proxy-routing page in English, Korean and Italian states the rule.

### Tests

- `backend/tests/test_relay.py` pins the proxy page, the plain-text playlist and the same rule on the tunnel's answer.

## [0.37.21] - 2026-12-20

The first-run wizard the contract requires, and the remaining add-on settings.

### Added

- **First-run setup wizard (§11).** On a fresh install (no backend address stored yet), or when the `reset_wizard` switch is on, the add-on opens before any menu: welcome, language (`auto`/`en`/`ko`/`it`, applied immediately), remote host and port (the documented default `krstream.local:8787` or a full `https://` base URL, no path), then one optional-extras menu (API key or username + password with the §16.2 qualifiers, cache TTL, self-update). The connection is verified before finishing; a failure names what failed, keeps every field as typed and can be retried. It runs once and clears the reset switch; opened again it pre-fills every stored value. <!-- secret-check: allow -->
- **Add-on settings (§11):** `source_filter` (only the listed sources appear in Channels and the menus; empty shows every enabled source the backend reports), `device_id` (labels this box in the new-since cursor; changing it starts a fresh cursor), `verbose_logging` (debug lines in `kodi.log`, still redacted), `reset_wizard`.
- **Docs and strings:** the settings reference, quick start, install pages and navigation page in English, Korean and Italian describe the wizard and the new settings; new string ids in `en_gb`, `it_it` and `ko_kr`.

### Tests

- `addon/tests/test_wizard.py` and `addon/tests/test_plugin_settings.py` cover the wizard flow, the no-blank rule, prefill, the reset switch, the source filter, the device-id cursor and verbose logging.

## [0.37.20] - 2026-12-20

The resolve answer carries the attempt trace the API contract names.

### Added

- **`trace.attempts` on every resolve answer (§9.3, §9.2b.1).** `POST /v1/resolve` and `POST /v1/playback/failed` now answer with `trace: {attempts: [...]}`: the ways the player has already reported dead for this click, in order, each reduced to the rung it belonged to (and the egress country for a tunnel) with no route address or token in it (§9.2b.8). A fresh click answers an empty list; a rescued click carries the attempts that led to the other source; the exhausted answer returns the complete trace beside the source's own verdict. Three regression tests pin the shape.
- **Docs:** the proxy-routing page in English, Korean and Italian shows `trace` in the answer example and explains what it carries.

## [0.37.19] - 2026-12-19

The exhausted-click answer names the source's verdict without exposing a route address.

### Fixed

- **Refusal answers scrub route addresses (§9.2b.8, §9.2b.9).** `POST /v1/playback/failed` and a `503` from `POST /v1/resolve` could echo the route verdict recorded by the router — e.g. `pool <address>: HTTP 403 the source's own CDN says ...` — to the client. Both responses now pass the reason through the same address scrubber used by `/v1/stats` and the log line: a proxy IPv4 or `hostname:port` becomes `<route>`, while the source's own words are kept. Regression tests pin both answers.
- **Docs:** the proxy-routing page in English, Korean and Italian states that the refusal returned to the client follows the same no-address rule as `/v1/stats` and the backend log.

## [0.37.18] - 2026-12-19

The nuunoo adapter asks the player host for its embed page with the front's own Referer: the embed is header-conditioned and names the live pull zone only when asked that way.

### Fixed

- **The nuunoo embed hop carries the front's Referer (§9.2b, §18).** Measured live on 2026-12-19: the same player embed named a suspended pull zone when asked with no referer and the live pool when asked with the front's own referer. `NunooAdapter.resolve` now sends `Referer: <front>/` on the embed request and on every retry, derived from the address the finder resolved at that moment, never a constant; a regression test pins the header.
- **Docs:** the nuunoo spike report in English, Korean and Italian records the header-conditioned embed and the CDN's suspended-zone answer measured on this date. Both pull zones answered the CDN's "domain suspended or not configured" page from our exit and through proxies and in-container VPN exits in several countries — a source-side outage reported on the gate, not a route the ladder can manufacture around until the source's CDN returns.

## [0.37.17] - 2026-12-19

Health answers while the finder is still looking for a front, and a page past the end of an archive no longer sends the finder searching or opens the breaker.

### Fixed

- **Health and breaker reporting read the remembered address and never start a web discovery search (§9.2, §16.5).** `Poller.breaker_state` used `adapter.base_url`, which asked the finder for a front when none was remembered: while dramacool was being discovered, `/v1/health` waited for that search and the container's own healthcheck timed out. It now reads the already-known address (`SourceAdapter.known_base_url`); an unknown front is reported as no breaker.
- **A plain client error is an answer from a healthy host, not a moved front (§15.5).** A four-xx response other than 401/403/429 — e.g. a WordPress `?page=N` past the last page — was counted as a breaker failure and retired the remembered host, so every deeper page triggered another discovery cycle. `FetchError` now carries the status; only 5xx/401/403/429/network failures count for the breaker and retire the front, while the adapter still surfaces the error. Two regression tests pin the health path and both sides of the retirement rule.
- **Docs:** the architecture page in English, Korean and Italian now describes the health/breaker behaviour and what the HTTP client counts as a host failure.

## [0.37.16] - 2026-12-19

dramacool leaves a parked selection: the community catalogue lane is enabled and reads its live WordPress categories, listings, search, synopsis, poster URL, subtitle tracks and the source's player chain, resolving through the ladder.

### Added

- **dramacool is an enabled live adapter (§0B.3, §9.2, §9.2a, §20 step 15).** The 2026-12-19 live spike proved the family's current front serves a WordPress REST category list and a posts feed (one post per episode, with `slug`, `link`, `date_gmt` and `title.rendered`), series detail pages at `/drama-detail/<series-slug>/` with the source's synopsis under `Description:` and a poster URL in `og:image` / the cover image, and a live search endpoint. The adapter lives in `backend/krstream/adapters/dramacool.py`; its tests use inline literals only. The discovery rule now probes the live front, with markers `wp-json`, `category/korean-drama` and `drama-detail`.
- **Playback follows the source's player chain through the ladder (§9.2b, §18).** The episode page names the player iframe; the embed page carries the JSON `player-payload` naming its source endpoint; that endpoint answers the HLS URL and subtitle tracks. The embed, source endpoint, media host and subtitles require the Referer the source itself names; the HTTP client gained optional per-request headers (bypassing the cache for header-conditioned answers), and the adapter hands the accepted Referer to the client and the ladder. A retryable `503` ("source may be busy") is retried a bounded number of times before the adapter reports the episode unavailable.
- **Per-element metadata (§9.2a).** Synopsis and poster are scraped from the series detail page; a film's detail page persists the same metadata on its row; search opens a bounded first few distinct series for their poster and synopsis. Series posters are propagated to listing endpoints so `/v1/news`, `/v1/series`, episodes and search carry the source's artwork URL.
- **Repeated polls stay stable (§15.5).** An item's `payload_hash` is computed over its merged metadata and the source's relative time labels are kept as labels rather than publication hints, so an identical second poll creates no duplicates and reports no spurious updates.

### Changed

- **Default enabled set now includes dramacool.** `DEFAULT_ADAPTERS` is `dotoritv,nunoo,dramacool,viki,kiwidisk`, so a fresh deploy lists it in `/v1/sources` and in the add-on's Channels by its real name with no host edit; `KRSTREAM_ADAPTERS` remains an optional narrowing list.
- **Documentation in English, Korean and Italian** now describes dramacool as an enabled live community catalogue lane, including the source log entry for the 2026-12-19 re-spike, configuration reference, architecture and status tables.

## [0.37.15] - 2026-12-19

The public entry is named without the default HTTPS port, so relay addresses handed to a remote client carry no redundant `:443`.

### Fixed

- **A default port the reverse proxy reports is not spelled out in absolute URLs (§16.3).** When a trusted proxy forwarded `X-Forwarded-Proto: https` with `X-Forwarded-Port: 443`, the entry point was built as `https://<name>:443` and every relay base the backend handed out carried that port. `Caller.entry_point` now omits the scheme's default port (443 for https, 80 for http) and keeps a non-default one; two tests pin both sides.

## [0.37.14] - 2026-12-19

The background service now runs the code an on-start self-update just installed, instead of keeping the previous version until the next Kodi restart.

### Fixed

- **The playback service reloads the add-on's modules after an installed update (§11).** The service starts at Kodi's login before any menu is opened; when its release check replaces the add-on's files, the imported modules stay the previous version for the rest of the Kodi session while the plugin and menus already use the new one. After an installed update the service now drops the add-on's modules from `sys.modules` and imports the service again from the freshly written tree, then runs that version's playback follower. A reload that fails is logged and the already loaded service keeps running. Four tests pin the reload, its absence without an update and the failed-reload fallback.
- **Docs:** the self-update page in English, Korean and Italian now states the service runs the freshly written modules at once after an on-start update, and the logged example shows the `playback service running` line.

## [0.37.13] - 2026-12-18

A route Kodi could not open at all no longer ends the hand-over silently: the service asks the backend for the next way to play, as it does for a stream that ran out.

### Fixed

- **A route Kodi refused at the door is a dead route, not a user cancel (§11, §9.2b.1).** When a handed-over route could not be opened before any picture (measured on the box: a relay route whose URL answered HTTP 428), Kodi closed the player and raised the stopped callback with no error; the service read that before-the-first-picture stop as the viewer cancelling the open and deleted the hand-over note, so `/v1/playback/failed` was never asked and the next rung of the ladder was never offered. A hand-over that never showed a picture and whose player closed is now replaced like an ended stream, while a stop after a picture is still the user's decision. One regression test pins the refused open.
- **Docs:** the quick-start page in English, Korean and Italian no longer says the install has no public domain; it now names the optional reverse-proxy HTTPS entry and that the API key is the internet credential there (the LAN/VPN-only password stays as documented).

## [0.37.12] - 2026-12-18

A route that ends at the door is no longer taken for the user cancelling the open: the service asks the backend for the next way to play instead of dropping the playback silently.

### Fixed

- **A stream that ends before its first picture is a dead route, not a user stop (§11, §9.2b.1).** When the service handed over a replacement route and Kodi's player reported the end of that stream before any picture (measured on the box: a relay-proxy response that ran out six seconds after opening), the service read the ended callback as the user cancelling the open and deleted the hand-over note. The viewer was left with a stopped player and `/v1/playback/failed` was never asked. An ended stream before a picture is now treated like a route that did not play: the next way to play is proved and handed over, while a user stop (the stopped callback before a picture) still ends the hand-over quietly. One regression test pins both sides.

## [0.37.11] - 2026-12-18

A long episode list no longer rebuilds the program page once per episode: a nunoo poll parses each program page once, so the poll finishes in seconds and stops starving the API.

### Fixed

- **The page synopsis is read once per program page, not once per episode (§9.2a, §15.5).** `parse_episodes` called `parse_description(html)` inside its loop over episode rows, so a long-running programme (hundreds of episodes on one page) re-parsed the whole document for every entry. The metadata backfill walks up to 120 pages per poll, which left a poll thread at full CPU for minutes and slowed every API answer (`/v1/news` took 20–56 s while a poll was running). `parse_program` now builds the tree once and reads both the page synopsis and every episode from it, and `enrich` uses the same single parse. Measured on a live 612-episode page (650,218 bytes): one parse takes 0.10 s instead of tens of seconds. Two regression tests pin one document parse per page.

## [0.37.10] - 2026-12-18

The relay-VPN rung no longer kills a working tunnel over a non-fatal pushed option, and a failed dial leaves no OpenVPN client or temporary profile behind in the container.

### Fixed

- **A pushed option OpenVPN logs as an error is not a dead tunnel (§9.2b.4).** With `--route-nopull`, a server pushing `dhcp-option` or `redirect-gateway` makes OpenVPN log `Options error: ... ([PUSH-OPTIONS])` and still complete the handshake. That line was treated as fatal, so a profile that works was reported as `tunnel did not come up`. Only `Exiting due to fatal error`, `AUTH_FAILED` and an unopenable TUN/TAP device end the wait early now, together with the pidfile liveness check.
- **A daemon started by a failed dial is stopped and its files are removed (§9.2b.4, §9.2b.7).** The OpenVPN pidfile was recorded only after the route and rule commands succeeded, so a failure in the wait window, route or rule left the daemon alive holding a deleted log in the container's 16 MB `/tmp` until the filesystem filled. The pidfile is now recorded as soon as the daemon starts; teardown stops it (SIGTERM, then SIGKILL within a bounded wait, checked by pidfile and `/proc` command line), removes its pid and log files and deletes the private profile directory even when a failed write left a file behind.
- **Tunnel diagnostics survive a full `/tmp` (§9.2b.9).** An `OSError` detail now includes its system message (for example `No space left on device`) instead of only the exception class, and OpenVPN runs at verbosity 1 so a standing tunnel writes fewer lines to the small tmpfs.
- **Docs:** the egress-ladder document in English, Korean and Italian now states that a pushed option OpenVPN refuses is non-fatal and that teardown removes the daemon and its temporary profile.

## [0.37.9] - 2026-12-18

The relay-VPN rung now reaches and keeps a working tunnel: ranked endpoints are protocol-aware and readiness-checked, a failed exit is remembered per host, the click's default depth reaches the VPN ways after a full proxy plan, and the first tunnelled request gets its own budget.

### Fixed

- **The ladder reaches the relay-VPN ways after a full proxy plan (§9.2b.1, §9.2b.4).** `KRSTREAM_LADDER_DEPTH` defaulted to twelve while a click can carry ten proxy routes before the VPN rung, so the last tunnel endpoint was cut off. The default is now sixteen (`KRSTREAM_LADDER_DEPTH`), and the ordered VPN endpoints are offered after the pool.
- **A UDP VPN endpoint is no longer discarded by a TCP probe (§9.2b.2, §9.2b.3, §9.2b.4).** Reachability probed the remote with TCP even when the OpenVPN profile spoke UDP (the default when `proto` is omitted), refusing working exits before the handshake. Only TCP profiles are socket-checked; UDP is left to OpenVPN.
- **A tunnel counts only when OpenVPN reports ready (§9.2b.4, §9.2b.9).** The wait reads the OpenVPN log and requires `Initialization Sequence Completed` plus the interface, and fails immediately on fatal, options or authentication errors instead of spending the whole start window. The log is deleted with the tunnel.
- **A failed pinned tunnel dial is recorded against the endpoint and the media host (§9.2b.2, §9.2b.4).** The relay now passes the host into the pinned dial, so an unreachable exit sinks for that host instead of being proposed first again on the next click; a recently failed endpoint also loses priority in the pool ranking for 30 minutes.
- **The first request through a tunnel gets a tunnel budget (§9.2b.5, §9.2b.6).** VPN fetches now use up to 8 s per attempt and a 12 s open budget rather than the proxy's 4 s and 9 s, turning a slow free exit into the next method less often while staying below Kodi's probe window.
- **Docs:** the egress-ladder document in English, Korean and Italian now states the sixteen-route default and the VPN reachability, readiness and budget rules.

## [0.37.8] - 2026-12-18

Playback no longer stops on its own in the middle of a stream: the relay's capability outlives a long film, the opened body gets the streaming timeout, a resumed body keeps its headers, and a full response that advertises byte ranges is read over two connections.

### Fixed

- **A long stream keeps its relay capability (§9.2b.5, §11).** A relay token had a fixed mint window, so a film longer than it failed at the next manifest or segment request and stopped. Every request that uses a live token now slides its expiry forward; an idle token still expires on its original time.
- **The relay's upstream body no longer inherits the open's short timeout (§9.2b.5).** The headers are bounded so a dead route refuses fast, but the same socket kept that few-second timeout while the body arrived, turning an ordinary pause between packets into a mid-stream abort. Once the route is open, the body gets the streaming timeout.
- **A resumed body keeps the grant's headers (§9.2b.5).** When a proxy died mid-segment and the relay asked the next route from the same byte offset, it sent the client's request headers instead of the grant's `Referer`/user-agent/cookie; the next route now receives the same metadata the stream needs.
- **A large full response that advertises byte ranges is windowed like a 206 (§9.2b.5).** The two-connection fan-out only engaged on a `206`; a source answering the whole object with `200` and `Accept-Ranges: bytes` stayed on one throttled connection and starved. It is now read in ranged windows in object order, within the same per-host budget.
- **A stream that reported direct starving still gets the relay rung (§9.2b.1).** The failure filter removed `direct` from the plan before the relay checked whether our own egress answered, so the relay disappeared with the failed direct. Own egress is now judged from the unfiltered plan, and the relay is offered next.
- **VPN discovery no longer tears down a tunnel between HLS segments (§9.2b.4, §9.2b.6).** The busy check only counted an active relay body, which goes idle between segments. A recent tunnel use now protects it for a grace window, while an actually active stream still holds its slot.
- **The add-on gives a relay replacement its own probe budget (§11).** The replacement probe used a fixed 8 s timeout even for relay methods; it now uses the method's own longer window, so a slow-but-working relay route is not declared dead.

## [0.37.7] - 2026-12-17

kiwidisk left stub state: it now reads the live public catalogue (navigation, browse, search, the source's own synopsis and poster URL) as an enabled adapter, and reports its signed-in paid playback gate plainly through `resolve` instead of faking a URL.

### Added

- **kiwidisk is an enabled live indexer (§0B.4, §9.2, §9.2a, §20 step 17).** The 2026-12-17 live spike proved what the public service serves an anonymous HTTP client: server-rendered TV and movie submenus on `/content/today` become the categories with nothing hardcoded; browse and search cards carry title, episode marker, date and poster URL; the view page prints the source's synopsis inside `intro-content`, and the poster is an artwork URL the source host serves with no Referer or cookie, so it is hotlinkable and handed to Kodi absolute and as-is. The adapter lives in `backend/krstream/adapters/kiwidisk.py`; its tests use inline literals only.
- **Playback is reported blocked by the source's own gate (§0B.4, §18).** The player is opened by a POST to `/content/downplay_check`; anonymous it answers `{"code":-2,"msg":"로그인이 필요합니다."}` (login required) and a media address is released only through a second POST inside a signed-in paid session. Because the adapter is GET-only and a relay, proxy or VPN changes only the request's origin, `POST /v1/resolve` answers 501 naming the login/paid blocker — never a fabricated URL and never a silent empty answer. Account credentials, if an operator owns a paid account, live only in the on-host secret (`KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD`, mode 600).

### Changed

- **Default enabled set now includes kiwidisk.** `DEFAULT_ADAPTERS` is `dotoritv,nunoo,viki,kiwidisk`, so a fresh deploy lists it in `/v1/sources` and in the add-on's Channels by its real name with no host edit; `KRSTREAM_ADAPTERS` remains an optional narrowing list. Korean category labels from the live navigation classify into the TV-show menu in `models.py`.
- **Documentation in English, Korean and Italian** now describes kiwidisk as an enabled live catalogue indexer with the honest playback blocker, including the source log entry, configuration reference, architecture, FAQ and troubleshooting.

## [0.37.6] - 2026-12-15

The health answer read the whole catalogue on every probe, the log printed which proxy carried a stream, and the hand-over note kept the click's credentials on disk.

### Fixed

- **The catalogue counters behind `/v1/health` are answered from an index (§9.2b.8, §9.2).** The
  grouping by source over every item is what the health answer is built on, and `items` carried no
  index for it: measured on the box at 0.51 s over 65k rows, on a host whose load average sits near 3
  from the household's other stacks. A covering index on `(source, series_id)` brings the same numbers
  back in 0.18 s, and the image's own probe now leaves room for a loaded host — three failures in a
  row are still required, but a single slow answer no longer gets a backend that is answering fine
  killed by the host's watchdog and reported as a restart.
- **The log and the message name the rung, never the exit (§11, §9.2b.8, §13.3).** `kodi.log` printed
  the label the service mints to tell one route from the next, so a gameplay could read
  `relay-proxy:sticky <address>` — a proxy address is runtime data (§13.3), and a log is a file users
  paste into a support thread. The add-on now reduces a label to its kind (`direct`, `relay`,
  `relay-proxy:pool`, `relay-vpn:KR`) for both the log and the "every route failed" message; the label
  the service is told about is unchanged, so a dead route is still counted as dead.
- **The hand-over note keeps only what the service reads (§9.2b.5, §13.1).** The note written between
  the plugin and its service held the whole method behind a route — a relay token, the relay base, the
  source's headers and a session cookie — in a world-readable file, where it outlived the click it
  belonged to. It now carries the item, the address Kodi was handed, the route's name and the dead
  ones, is written readable by its owner alone, and a fresh note replaces the old atomically as before.

## [0.37.5] - 2026-12-15

A call arriving through the public entry was still being treated as LAN traffic when the proxy named a household address, which opened the web interface and the password credential to the internet.

### Security

- **A request that arrived through the named proxy is public, whatever its chain names (§16.2, §16.4).**
  The provenance rule read the last address of `X-Forwarded-For` and granted LAN rights when it was
  private. Through the operator's proxy that is always the case for a household client — and for a
  public client whose NAT address the proxy appends, the rule could be steered the same way. Measured
  live: `/v1/health` through the public name reported `proxied: true` and `public: false`, `/web/login`
  answered `200` with a form, and a password would have been accepted. The rule now decides on the
  arrival path: the proxy is the internet door, so everything it forwards is public, and LAN/VPN rights
  come only from a direct private or loopback connection — which is what "a direct connection" always
  meant. The two tests that had encoded the old behaviour as an expectation now assert the opposite,
  and the configuration reference says it in the three languages.

### Fixed

- **The Viki player page is asked of the web client, not of the API (§14).** See 0.37.4: the page path
  was joined onto the API base the finder resolved, so a click answered `502` instead of the designed
  `501`.

## [0.37.4] - 2026-12-15

The player page was being asked of the API host, which answers 400: the lane now names the page where it actually lives.

### Fixed

- **The Viki player page is read from the web client, not from the API (§14, §9.2b.1).** The adapter's
  base is the API the catalogue comes from, and the page path was being joined onto it, so every click
  answered `502` (the API host rejects a page path with `400`) instead of the designed refusal. The page
  is now resolved against the web client's own address; the click on an episode reaches the page, reads
  the stream it embeds, finds the protection and answers the same designed `501` the release before it
  introduced. The regression test now pins the page's host to the web client's and asserts it is not the
  finder's base, so the mistake cannot come back as an expectation.

## [0.37.3] - 2026-12-15

A lane that could not say what protected its streams now says it, because the source's own player page answers what it would play and the stream itself names its key system.

### Changed

- **The browse lane resolves through the source's own player page (§9.2b.1, §14).** The page an episode
  has on the provider's own web client embeds the stream it would play, JSON-escaped, together with the
  subtitle tracks it ships; one request, the same shape the rest of the lane already makes, read on
  every click and never stored. The adapter answers that stream with the page's own `Referer` and
  `Origin`, and hands the subtitle tracks to the client as data (§11, subtitles).
- **A protected stream is refused with the protection named (§10.3, §14.3, §13.2b.4).** `resolve` used
  to answer `501` saying playback "stays with the community add-on on the box" — a claim this project
  never made and that the source does not support. The manifest is now read (master, then its first
  variant): HLS carries `METHOD=SAMPLE-AES` with Apple's key delivery, which is FairPlay, and the same
  provider's DASH manifest names PlayReady and Widevine. The segments are encrypted, and the licence
  address is issued only to a request signed with the pair of the provider's app client, which no
  browser surface publishes. No route rung changes whether a signature can be produced, and this
  service holds no key, so the refusal names the protection instead of pretending. The evidence and the
  decision are in the source log.
- **The add-on shows a designed state for that answer.** A `501` from `/v1/resolve` is now string
  `#30121` in en/ko/it ("listed for browsing only…") instead of the generic HTTP error carrying a raw
  status number.

### Fixed

- **Documentation drift in the lane's own pages (§2.2, §2.5).** The viki sections still described a host
  secret (`VIKI_APP_ID`) as the first place the client identifier could come from, while the code has no
  operator path for it (§13.2b.4), and still said playback "stays out of this project". Both are
  corrected in the three languages, and the read of the source is recorded in the provider log.

## [0.37.2] - 2026-12-11

A player that says it is playing while its clock still reads zero is opening, not stalled, so a slow CDN index no longer costs the route that would have played.

### Fixed

- **The stall clock starts with the picture, not with `isPlaying()` (§9.2b.1, §11, §18).** Measured on
  the box: Kodi answered `isPlaying` `true` about two seconds after `VideoPlayer::OpenFile` while
  `ffmpeg` needed roughly thirty seconds to read the CDN's MP4 index — `HTTP 206` headers in `0.2 s`,
  the first frame at `28 s`. The service counted that open as a stalled position, swapped the direct
  route at `25 s`, and the swap itself closed the player: Kodi logged `Open - Error, could not open
  file` for the route it had just killed, and the chain of relay and proxy routes that followed
  never played. A route whose position has not moved is now judged only by the start window
  (`90 s`, reason `route did not play`); the stall and starvation windows apply once a picture has
  actually advanced. A zero clock that never starts is still replaced — by the window designed for
  an open, not by the one designed for a dead stream.

## [0.37.1] - 2026-12-11

The proxy pool no longer goes quiet after a good day, so a route that died overnight stops holding the place a live one should have.

### Fixed

- **A proof expires now (§9.2b.2, §9.2b.3, §9.2b.4).** The discovery cycle only ever asked candidates
  that had never answered once, so on the box a pool of `240` addresses with `167` ranked as usable
  re-checked **nothing**: `checked: 0` on every cycle, `retired: 0` for fourteen hours, and every
  candidate that had succeeded once kept the ranking's reward for that success long after the
  address was gone. The pool now re-checks a candidate whose last success is older than
  `KRSTREAM_PROXY_REVERIFY_HOURS` (six by default) — stalest first, inside the batch a cycle already
  pays for — so dead routes return to the ban/retire/delete path instead of being handed to a click.
  A success still buys the window; a failure does not: a route that refuses today is asked again on
  the next cycle, not left alone for six hours on the strength of yesterday.
- **The VPN pool follows the same rule.** It carried the identical filter (`successes == 0`), and
  with `23` of `24` discovered endpoints proven at some point, it would never have dialled any of
  them again — a lane that could not recover from a single bad night. One rule, written once and
  used by both pools.

## [0.37.0] - 2026-12-09

A throttled edge no longer starves a stream that needs more than one connection's worth of bandwidth, and a row without a source description no longer invents one.

### Added

- **The relay reads one object over two upstream connections when one is not enough (§9.2b.5, §9.2b.6, §18).** Measured on the box: a primary's media edge answered a single connection at
  `204,567 B/s` (`1.63 Mbit/s`) while the stream itself declares `1,710,286 bit/s`, and it allowed
  exactly two concurrent ranged requests — further ones came back `428`. A player therefore
  stalled a few seconds in while a decoder slower than real time appeared to "play". The relay now
  opens a second ranged connection for the same object, keeps the windows in object order, and
  hands the player one continuous body: in memory only, bounded windows, nothing written to disk.
  The extra fetch is drawn from the same per-upstream-host budget, so a second viewer loses the
  fan-out rather than the stream; a busy edge is retried instead of failing the route; a manifest,
  a small object and a tunnel keep the single connection.

### Fixed

- **No description published means no plot (§9.2a.1, §9.2a.4, §11).** The add-on filled an empty
  plot with menu context — the series title, the upload hint, the other sources carrying the same
  item — which is a fabricated description where the source published none. The plot now carries
  the source text and nothing else, empty when the source is silent; the context moves to the
  second line, where the row already shows its source.

## [0.36.22] - 2026-12-09

A front that forwards its own pages to another domain is no longer mistaken for the source serving today, so a family rotation is followed instead of stranding the lane.

### Fixed

- **A redirecting front is not the host that serves today (§4.1, §4.3, §9).** Measured on the box:
  a primary's front handed every path — the browse grid and every programme page — to another
  domain of the same family with a `301`, and the programme page came back as that domain's home
  page. The finder kept proving the old front anyway, because the marker it looks for was read off
  the *redirect's target*, so the address stayed fresh for six hours, `/v1/news` stopped carrying
  the source and `/v1/resolve` answered "the page carries no player embed". The page test now reads
  the address the answer finally came from: when a probe lands on another host that carries the
  platform's marker, that host is the source. The new domain serves the programme page itself —
  checked live, HTTP `200`.
- **The adapter asks the host that answered (§9.2b, §18).** Every page an adapter reads is also a
  report on where the source lives: when a front forwards a page to another host, the finder proves
  and keeps that host, and the same path is read there once, so the poll, the browse and the click
  follow the move inside the request instead of failing until the next cycle. A redirect to a
  stranger (a consent or ad domain) carries no marker, is not adopted, and leaves the lane on its
  front.

## [0.36.21] - 2026-12-09

The same fix as 0.36.20 — a slow-but-working route no longer bans itself out of the ladder — with the formatting CI requires. 0.36.20 was never released: CI refused the tree at the format check.

### Fixed

- **Formatting only.** No behaviour changes; the entries below describe the content this release carries.

## [0.36.20] - 2026-12-09

A slow-but-working route no longer bans itself out of the ladder, and the click's own patience now matches what a free proxy that carries our media actually needs.

### Fixed

- **Our clock is not the route's answer (§9.2b.2, §9.2b.1, §18).** Measured on the box: the only
  address with proof against `e6.dotoritv.com` had thirty-two successes, answered a master playlist
  in 7.9 s and the variant in 9.9 s — and two click-time probes, each counting a six-second timeout
  as a strike, host-banned it for twenty minutes. The click was then handed eight addresses nobody
  had checked and died on eight 502s while the working route sat in the pool. An attempt that ran out
  of *our* time now still counts in the checks and the ratio but never in the consecutive failures,
  so it never bans the route or the host memory; a refusal, a reset or a name that does not resolve
  still does.
- **The hand-off budget matches the route (§9.2b.2).** A free proxy that carries dotoritv's media
  takes eight to ten seconds to the first byte, so the eight-second probe proved nothing. The
  hand-off probe and the confirmation hops now get twelve seconds, the click's total window grew
  from 35 s to 40 s, and the probe timeout is its own setting (`KRSTREAM_PROXY_ATTEMPT_TIMEOUT_SECONDS`,
  default 12) instead of borrowing the discovery probe's six.

## [0.36.19] - 2026-12-09

The seconds Kodi spends opening a stream no longer count against the route, so a working route is not swapped half a second after its first frame.

### Fixed

- **The open is not the stream (§9.2b.1, §4.6).** Measured on the box: a click on a primary opened
  its direct route, Kodi buffered for twenty-six seconds, and the tick that first saw the player
  playing arrived with a negative clock while the stall window had already been spent by the
  buffering. The service declared the route dead half a second after its first frame, handed the
  player a relay route, that route answered 502 and the film never played. The stall clock and the
  starvation window now start with the first tick that reports playback; a clock that stays unknown
  *after* the picture is still a stopped route, so a dead stream cannot hide behind the new grace.

## [0.36.18] - 2026-12-07

A dead rung costs seconds, a stream that dies mid-segment continues on the next route, and a slow start is no longer mistaken for a starving one.

### Fixed

- **A rung that cannot answer is refused inside the player's own window (§9.2b.1, §9.2b.6).** On the box,
  a click whose whole ladder refused walked its twelve rungs over several minutes: the relay's open
  budget (16 s) was longer than the twelve seconds the add-on gives a route to prove itself, so every
  dead rung was answered as a route that had not yet been refused. One attempt now gets four seconds
  and two attempts fit in nine — under the client's proof — so a spent ladder costs seconds and the
  next rung is asked for while the user is still waiting.
- **A body that stops between two chunks continues instead of ending the stream (§9.2b.1, §9.2b.5).**
  Measured: a free proxy died after ~20 s of a route that was playing, and the relay closed the
  player's response although the ladder had routes left. The relay now counts the bytes already
  handed over and re-asks the same upstream from that offset on the next route — a ranged read, with a
  200 replay skipped to the same offset — so the player's stream is never restarted; the dying route
  is recorded against the host, and a tunnel grant is never resumed elsewhere because its kill-switch
  forbids leaving from another address (`MAX_STREAM_RESUMES` bounds the walk).
- **A slow start is not starvation (§11).** The playback service began its delivered-media window at
  the open, so a proxied route that needed twenty seconds for its first frame was called starving at
  the forty-second mark — the log said "19.9 s of picture in 40 s" while the stream was playing at
  rate 1 — and was swapped away. The window now starts with the picture, so only a route that actually
  crawls is replaced.

## [0.36.17] - 2026-12-07

The client keeps walking the ladder until the backend ends it, so its last rung is reachable from Kodi too.

### Fixed

- **The swap chain no longer stops at six (§9.2b.1, §11).** On the box, a source whose media host refused
  every exit produced routes that each played for a moment and then stalled; the playback service ended
  the click after six swaps while `/v1/playback/failed` still answered with proven routes, so a title
  that source carries failed on the client behind a backend whose ladder was not spent. The service now
  stops only on the backend's exhausted verdict or on an answer that brings no route it has not already
  refused; the swap counter stays a diagnostic, and `MAX_ROUTES` is a runaway guard for a broken answer,
  far above one click's depth plus the carriers a rescue may open. The per-swap probe budget that broke
  the walk at 24 seconds is gone for the same reason; each route is still proved with the short range
  request before the player is asked to open it.

## [0.36.16] - 2026-12-07

The ladder escalates instead of rotating the pool, so its last rung can carry a click.

### Fixed

- **A click has a depth (§9.2b.1).** On a lane whose media host refuses every exit — the provider's own
  pull zone answering its suspension page — `/v1/playback/failed` kept handing the player a fresh
  unproven pool address: three methods, then eight, then seven, none of them playable. That is one
  answer repeated, not an escalation, and it kept rung (i) — the same title on another enabled source
  — from ever being asked, so a title only that source carries could wait for ever and a twin-carrying
  title never reached its carrier. A click is now handed at most `KRSTREAM_LADDER_DEPTH` distinct
  routes (default 12, `0` for no limit), counted from the routes already reported dead for that item;
  past it the answer moves to the carrier, then to the trace of what was tried. The depth belongs to
  the click and the short route-memory window, not to the pool: the next click starts again from the
  full ladder.
- **Docs:** the ladder depth is documented in [media routing](docs/en/proxy-routing.md), the nuunuu
  suspension measurement and dotoritv's empty description in [sources](docs/en/sources.md), all in
  en/ko/it; `.env.example` carries the new knob.

## [0.36.15] - 2026-12-07

The ladder's new evidence is wrapped the way the pipeline expects, so `ci` is green again.

### Fixed

- **`ci` passes on the diagnostic tests.** The two tests added in 0.36.13 and 0.36.14 were wrapped
  the way the file reads, which `ruff format --check` rejects — `ruff check` alone said nothing, so
  the red only appeared in the pipeline, on the same commit the 0.36.13 Release was cut from. The
  wrapping now matches the formatter; formatting, lint, the unit and parser suites, spec-lint, the
  trilingual and version checks all pass together.

## [0.36.14] - 2026-12-07

The spent ladder's verdict keeps its words and loses the address.

### Fixed

- **`/v1/stats` never carries a route address (§9.2b.8).** The `exhausted` block added in 0.36.13
  kept the router's own wording for the rung that answered — `pool 203.0.113.9:8080: HTTP 403 …` —
  and that wording contains the proxy's address. The diagnostic now keeps the source's answer and
  replaces every address with `<route>`: an operator reads "HTTP 403 the source's own CDN says its
  domain is suspended" without learning which exit said it, in the counters and in the log line
  alike.

## [0.36.13] - 2026-12-07

A spent ladder is diagnosed, and a route that just failed is not handed back first.

### Fixed

- **An exhausted click leaves evidence (§9.2b.9).** A click whose ladder ran out used to leave
  nothing behind but a refusal body the player throws away: the operator's log said nothing, and the
  only trace of *why* the last rung failed — a 403, a timeout, an origin whose CDN is switched off —
  was lost with the response. `/v1/stats` now carries an `exhausted` block: how many clicks ran out,
  a counter for each rung that was tried, and the last one with the source, the item, the media host,
  how many ways were tried, the rungs they belonged to and the source's own answer. The log writes
  the same line once per spent click. A rung is a class, never an address, and no token appears
  (§9.2b.8): `direct`, `relay`, `relay-proxy:pool`, `relay-vpn:KR`.
- **A proxy our own fetch has just seen fail loses the sticky slot (§9.2b.2).** "Proven for this
  host" now means proven *and not since disproven*. A proxy that carried a stream and then answered
  `502` mid-stream stayed the route handed back first, so the next click paid its opening seconds on
  a route the backend had already seen fail. It stays a candidate the pool ranks in — it simply is
  not sticky until a success replaces the failure, which one good fetch does.

## [0.36.12] - 2026-12-07

A CDN page is named, never treated as the end of the ladder.

### Fixed

- **One "domain suspended" page no longer stops the ladder.** When a media edge answered with its
  own "Domain suspended or not configured" landing page, the router recorded it as an account-level
  fact and skipped every remaining rung for that host — pool, relay and VPN included — so a click
  answered `503` after one request. That page is not the same answer from every region: the same
  host can serve one country and land another on that page, which is exactly what the egress ladder
  (§9.2b) exists for. The page is still named in the verdict and in the click's refusal, but the
  ladder keeps escalating — direct, relay, pool, VPN, then the same title on another enabled source
  — and only an exhausted ladder reports the host blocked (§18). No route is remembered as "the
  source is off": the next click asks again, because a source that switches its media back on is
  reachable without a restart.

## [0.36.11] - 2026-12-07

A catalogue page no longer needs a scratch filesystem the container does not have.

### Fixed

- **Ordering the catalogue no longer dies on a full scratch directory.** The service runs from a
  read-only root with a deliberately tiny tmpfs on `/tmp` (§15.4). Once the catalogue outgrew it,
  `/v1/series` answered `500` with `database or disk is full` while the same query run directly
  still worked: SQLite had spilled its grouped sort into `/tmp`, and there was no room left there.
  Temp b-trees now live in memory (`PRAGMA temp_store = MEMORY`), so no menu can depend on a
  scratch filesystem this deployment does not provide. The ladder, the relay and media routing are
  untouched, and no media byte was ever involved.

## [0.36.10] - 2026-12-07

The tunnel pool keeps regions, and a grant's exit is the exit the relay dials.

### Fixed

- **A full pool stops being a pool of one region.** The cap kept whichever endpoints answered
  soonest — Japan and Korea for our exit — so a media host that refuses those regions had no tunnel
  to offer although the catalogue listed exits in the regions it serves. When the pool is full, an
  endpoint from a country it does not carry yet now displaces the worst of the most represented
  country; an endpoint already proved for one of our hosts is never the one displaced.
- **A tunnel standing from a previous click no longer stands in for the promised exit.** A grant
  that names an endpoint is dialled by the relay even when another tunnel is up, so the egress the
  answer reported is the egress that carries the bytes; a grant that named none (an operator's
  profile, or a tunnel already standing when nothing could be ranked) still uses what is there.

## [0.36.9] - 2026-12-07

The tunnel rung is a pool of exits, not one tunnel, and what a refused exit taught ranks the next one.

### Fixed

- **Every ranked endpoint is its own way to play.** A media host answers a tunnel exit in some regions
  and refuses it in others, so one `relay-vpn` way was a coin toss: the first exit stood for the whole
  rung and the player had nothing left when it was refused. Each candidate the pool ranked for the
  clicked host is now a way of its own, in the pool's order, carrying the country it leaves from as
  `egress` data — the address stays in the capability, and the label is the country plus a digest.
- **The grant dials the endpoint it promised.** The relay no longer takes whatever tunnel happened to
  stand: it dials exactly the endpoint its own capability named, so the egress the answer reported is
  the egress that carries the bytes.
- **A refused exit teaches the pool per host.** A 403 from the media host through a tunnel is the same
  lesson as a dead handshake: it is recorded against that (endpoint, host), the source's own answer is
  returned rather than an invented error, and the next answer ranks a country the host answers first.

## [0.36.8] - 2026-12-07

A candidate that cannot come up no longer takes the whole window, and the handshake no longer
takes the stream's time.

### Fixed

- **One dead candidate leaves the rest of the window to the next one.** A tunnel start was bounded
  by the click's whole budget, so the first ranked candidate — reachable at the socket, never
  finishing its handshake — consumed every second and answered "no tunnel" although the next
  candidate would have come up in five. Each candidate now gets its own slice, the ladder passes
  over the one that does not make it, and what a click learned about an endpoint sinks it in the
  pool's ranking for the next one.
- **The first segment is not charged for the handshake.** The relay's upstream window used to start
  before the tunnel was dialled, leaving the media fetch whatever the handshake had not eaten. It
  now starts once the tunnel carries.

## [0.36.7] - 2026-12-07

An endpoint that is not there no longer eats the window meant for one that is.

### Fixed

- **A dead VPN endpoint is skipped before a handshake, not after the window.** The pool ranks
  candidates by what it has proved, and an unproved one is a guess; a candidate whose address does
  not answer a socket spent the player's whole start window on a client that could never come up,
  so the tunnel rung failed even when the next candidate would have worked. Each discovered profile
  now has its published address and port tried first, cheaply, and one that refuses is passed over
  inside the same window; a profile whose remote line cannot be read is still dialled, because the
  client may know a shape the parser does not.

## [0.36.6] - 2026-12-07

The tunnel is brought up when the player asks for the stream, not while the answer is written.

### Fixed

- **The VPN rung no longer spends the click's answer on a handshake.** Even with a device the client
  will open, a public endpoint takes around five seconds to come up — the whole window a click may
  spend before naming its first method. Dialling during the answer therefore never fit, so the last
  rung was always absent. The resolve answer now names the rung from the profiles the service holds
  and the relay brings the tunnel up for the first segment, inside the player's own start window and
  behind the kill-switch; a rung with no profile to dial stays absent instead of appearing as an
  error.

## [0.36.5] - 2026-12-07

The last way around a regional refusal now comes up instead of timing out.

### Fixed

- **The tunnel the ladder starts is one the client will open.** The service names its own network
  interface, and the VPN client infers the device type from a name that begins with ``tun`` or
  ``tap``. ``krstream-vpn`` begins with neither, so the client refused to open it and every dial
  spent its whole start window before reporting no tunnel — the rung that can manufacture a route
  when no proxy answers was never offered, and the pool could not prove a single endpoint. The
  dial now names the device type explicitly, the interface comes up with the address its endpoint
  pushes, and only marked relay fetches use it.

## [0.36.4] - 2026-12-07

One programme is one series, however the source spaces its title.

### Fixed

- **Spacing no longer splits a title in two.** Korean programme names reach the service both with and
  without the gap the broadcaster prints, so ``아는 형님`` and ``아는형님`` were indexed as two series
  with their episodes split between them: the same show appeared twice in News, Channels and Search,
  each copy holding part of the run. A series is now identified without the spaces (the display title
  keeps the source's own text untouched), and the click that resolves a title matches the same way, so
  the cross-source choice no longer offers a duplicate of the source the user is already in. Existing
  rows are reconciled once at start-up: members that answer to the same identity are merged into the
  oldest row, the metadata a member carried is kept, and its episodes move to the survivor. The pass is
  idempotent — running it again changes nothing.

## [0.36.3] - 2026-12-07

The deployment's streaming requirement is written down where an operator looks for it.

### Fixed

- **The reverse proxy must forward `/v1/relay` unbuffered, and the documentation now says so.** The
  service hands the player a capability address whose response stays open for the whole playback
  and arrives in chunks; a proxy left at its defaults buffers it. Nothing in the service can change
  that from its side, so the requirement — response buffering off, no temporary file, generous read
  and send timeouts, no response-size cap — is now stated in the configuration reference in
  English, Korean and Italian, together with the reminder that it remains a plain pass-through and
  never a security rule.

## [0.36.2] - 2026-12-07

A source whose CDN says its domain is switched off now reaches the carrier on the first click.

### Fixed

- **The suspension is read once, not once per route.** The click's own probe reads the source's
  ``domain suspended or not configured`` page before any route is offered; the answer then went on
  to name the relay and the pool anyway, so the player spent its start window on eight routes that
  could only read the same page. A suspension the probe has just seen now ends the source's ladder
  immediately and the click is answered by the same title on another enabled source, with no route
  to fail through first.

## [0.36.1] - 2026-12-07

The last rung now finds the source that can actually play a title, instead of an empty shell of it.

### Fixed

- **A carrier is a series with something to play.** When a source relabels a programme, its
  episodes move to the new series row and the old one is left empty. The cross-provider list and
  the ladder's last rung read that empty row first, so "where else is this title?" offered a series
  that opens on nothing, and a click whose own source could not play it was refused even though
  another enabled source carried the very same programme with episodes. Only a series with
  episodes is offered now, and when one source holds a title under two spellings the row that
  carries the media is the one named.
- **The empty shell is removed.** When the last episode of a series moves to the row the source
  now files it under, the vacated series row is deleted instead of accumulating; it returns with
  content if the source relabels the programme again.

## [0.36.0] - 2026-12-07

A click whose source cannot play it is now answered with the same title from another enabled
source, instead of a message.

### Added

- **The last rung of the ladder is real.** When a source's own ways to play are spent — a CDN whose
  domain is switched off cannot be repaired by any proxy or tunnel — the service looks for the same
  series on another enabled source and answers the same click with the counterpart episode there:
  the same episode number when both number it, else the one released the same day, else that
  series' newest. The answer names the source that plays, the add-on says "playing from …" and
  continues from that source's own first route. A click already rescued once is never handed back to
  the source that failed, so two dead lanes cannot ping-pong.

## [0.35.3] - 2026-12-07

A click's tunnel window now bounds every command of the dial, not just the gaps between endpoints.

### Fixed

- **The whole start sequence fits the click's window.** The budget was checked only before each
  endpoint, so one start could still run several commands at the full start timeout and a click that
  had been given a few seconds waited minutes for an answer it should never have waited for. Every
  start command is now handed what is left of the window, and a spent window stops the dial where it
  stands; teardown keeps a short fixed floor so whatever was half-built is still removed.

## [0.35.2] - 2026-12-07

A background tunnel proof no longer freezes the service while it runs.

### Fixed

- **Health and the click read a snapshot instead of the dial's lock.** The VPN egress held one
  lock across a whole dial — up to the start timeout per endpoint — so `/v1/health` missed its
  five-second check and `/v1/resolve` could wait minutes behind a discovery cycle that was probing
  dead endpoints. Tunnel state is now a snapshot under its own guard, never held across a command,
  a socket or a filesystem walk, while a second lock serialises starts and stops.
- **A click's tunnel rung now has a window.** Bringing a tunnel up for a click may queue behind a
  running dial and spend dial time only within a few seconds; a tunnel that does not fit is a rung
  absent from that answer, never a held request, and the background cycle proves an endpoint for the
  next click.
- **A tunnel that dropped between the resolve and the first segment is re-dialled once**, bounded by
  the player's own start window and for that media host, instead of handing the player a dead rung.

## [0.35.1] - 2026-12-07

The chronology the grid carries in its cover path now applies to the catalogue that was indexed
before it was read, so the shelf is ordered correctly from the first start.

### Fixed

- **Rows stored before `posted_at` existed get their month from the poster URL they already hold.**
  The value is derived from the upload bucket in the stored path — no network, no new fact — so
  series and episodes are ordered by release from the first start instead of following the walk
  until each page is read again. A row with a value is never touched, and a path that names no real
  month is left without one.

## [0.35.0] - 2026-12-07

Both primaries' catalogues are walked down to their archive, and a lane whose grid prints no release
date is ordered by the chronology its own page carries.

### Fixed

- **A deep archive is now reached.** One poll's page budget is spent on a single lane until that lane
  ends, instead of one page across every lane, and each lane's position — cursor, measured last page,
  rank offset, sweep deadline — is stored beside the catalogue so a restart or a deploy resumes the
  walk instead of starting page 2 again. A lane hundreds of pages deep advanced less than one page per
  poll and its deeper catalogue was never read.
- **A programme's whole run is listed.** The program page is read once for the synopsis and the
  episodes, and an entry whose title carries no date (`제14회`) is kept with the source's own episode
  number instead of being dropped — a fourteen-episode programme no longer appears as one entry.
- **Series and episodes are ordered by release, newest first.** Where the grid prints no date, the
  month the source's own cover path names (`/uploads/movie/YYMM/`) is used as chronology; only an
  element with neither falls back to the moment it was first seen. Episodes in the same month order
  by their printed number.

### Changed

- The metadata pass and the deep walk share one read per programme page, so the catalogue fills with
  requests the poll was already making.
- A series left with no rows after an episode list is regrouped under its card is no longer listed.

## [0.34.4] - 2026-12-06

A media edge whose own domain is switched off now fails a click in about a second instead of
walking the pool for minutes.

### Fixed

- **A dead CDN domain no longer costs a click the whole ladder.** When the source's media edge
  answers its own "domain suspended or not configured" page, the verdict is remembered for that host
  for a few minutes, the pool is not swept for it (every address would read the same page), no way to
  play is invented, and `/v1/resolve` refuses at once with that reason in the detail.
- **An attempt can no longer outlast the request budget.** Each route's timeout is capped by what is
  left of the caller's deadline, so a host that answers nothing fails fast instead of turning one
  click into the sum of every route's timeout.

## [0.34.3] - 2026-12-06

A media edge that has switched its own domain off is reported as the source's fact, not as a pool
that found nothing.

### Changed

- **A suspended CDN domain reads as what it is.** When the source's media host answers with the
  edge's own "domain suspended or not configured" page, the click's refusal now quotes that verdict.
  No proxy, relay or tunnel can change an account-level suspension, and the operator now reads the
  difference between a blocked lane and a source whose media account is off (§9.2b.9). Every other
  answer behaves exactly as before.

## [0.34.2] - 2026-12-06

The news feed keeps release chronology now that the deep archive is read too: a row the source dated
is never placed below one it did not.

### Fixed

- **An archive read today looked like today's release.** `/v1/news` ordered by publish time and fell
  back to the discovery instant when the source published none. That was harmless while only page 1
  was polled; after the paginated walk a source whose grid carries no dates (nuunuu) landed thousands
  of old programmes in the feed, all stamped with the moment the walk reached them. A dated row now
  always outranks an undated one and undated rows follow, ordered by discovery; the newest release is
  again what the first page shows. Nothing is hidden: undated rows stay reachable by pagination.

## [0.34.1] - 2026-12-06

An empty section no longer looks like a moved front, so a source with lanes it publishes empty stops
sending the finder back to the web on every poll.

### Fixed

- **One empty lane retired the address.** dotoritv's own navigation lists sections that currently
  carry no cards (`auto`, `education`, `kids`, `etc`), and a page that answers without cards was
  taken as proof that the front had moved: four fresh discoveries per poll, each a web search,
  competing with the poll budget. A single empty listing is now recorded as that lane's own failure;
  the address is retired only by a poll in which **every** lane came back without cards while the
  pages still answered — which is what a front serving a shell actually looks like. A failed fetch
  still retires the front immediately, as before.

## [0.34.0] - 2026-12-06

The browse grids are read past their first page, so both primaries land their whole catalogue instead
of only the newest slice, and every listing is ordered by release chronology, newest first.

### Fixed

- **Discovery stopped at page 1 of every lane.** dotoritv's categories are grids of 180 cards that
  continue over `?page=N`, and nuunuu's lists page 30 programmes at a time, but the poller fetched only
  the first page — which is why the add-on showed fewer items and series than the sources hold. An
  adapter now declares that it paginates and how many extra pages one poll may ask for. Page 1 of
  every lane is still read on every poll, and the deeper pages are walked across polls, round-robin
  across the categories and resuming where the previous poll stopped. A walk ends on an empty page, on
  a repeated first card (the source clamped the request) or after two consecutive failures, then
  restarts from page 2 a few hours later — page 1 keeps freshness exact in the meantime. The cursor
  lives in memory and the upserts are idempotent, so a restart simply
  walks again without duplicating a row; a failed deeper page is never charged to the lane that
  answered page 1.
- **Listings were ordered by discovery, not by release.** `/v1/news`, `/v1/new`, `/v1/search`, an
  episode list and `/v1/series` now sort newest release first, with the row id as the tie-break; one
  poll writes one timestamp, so elements found together keep the source's own order. A series is
  dated by its newest episode, never by the last poll that touched it.

### Changed

- **The universal `all` lane cannot relabel a classified series.** A series already placed under a
  section by that section's lane keeps its category when the all-lane sees it again in another block,
  so polling order cannot move the same show between categories.

## [0.33.0] - 2026-12-06

The VPN rung now has a pool of its own: endpoints discovered from public catalogues at runtime, proved
on our own content and ranked by the same rule as the proxy pool, instead of a rung that only worked
when the operator had put a profile in the secrets directory.

### Added

- **The pool of discovered endpoints.** Migration `0013` adds `vpn_endpoints` and `vpn_hosts`. An
  endpoint is a row with its protocol, the country it exits in, the client profile its publisher
  serves to any browser, the provenance it came from and the instant it was last proved — runtime
  data in the on-host database, exactly like a discovered hostname, never a value in the tree. A
  profile that asks for an account is not admitted: that credential is the operator's own lane.
- **A discovery cycle fills it.** It reads each configured catalogue (one GET per cycle), decodes the
  rows, admits what is new and dials a few of them **one at a time**, tearing the tunnel down before
  it returns. The proof is the same small range request for our content that the proxy pool uses, so
  both pools are judged by one yardstick, and the rate it measured is kept with the success. It runs
  on its own interval inside the poll budget, has `--vpn-discover-once` for a single run, and reports
  through `/v1/stats` and `/v1/health` as counters only — pool size, usable, countries, how many
  carried our content — never an endpoint, a profile or a key.
- **The ranking, per host.** A discovered endpoint is chosen by the pool's one rule: what already
  carried this media host first, then a country the host answers, then fastest and least loaded. The
  operator's own profiles are always dialled before a discovered one, and a discovered profile is
  written to a private file (mode 600, in a 700 directory) only for the length of the dial and
  removed with that directory afterwards.

### Changed

- **A click's tunnel is picked for the host it is about.** `ensure()` now takes the media host, so
  the endpoint that last carried *that* host is dialled instead of whichever came first. A tunnel
  already standing is replaced only when the pool holds a proof that a different endpoint carried
  this exact host; an operator's own profile is never second-guessed.
- **Both discovery cycles keep the throughput their proof measured.** The proxy cycle measured the
  rate a route kept up at and threw it away; it now travels with the success, as it already does for
  the proxy pool's own ranking.
- **A full proxy pool can admit a fresh candidate again.** At its cap it may now evict an entry that
  only ever answered the neutral tracer — no per-host proof, nothing learned — while an entry that
  carried our content is never the victim. A host row written only by failures proves nothing and
  protects nothing.

### Fixed

- **A discovery probe never pulls the tunnel out from under a stream.** The cycle now sees whether a
  relayed playback holds a slot and, if one does, leaves the tunnel alone and keeps the endpoints for
  the next pass: a click outranks a probe, and the stream is not aborted for a background check.

## [0.32.2] - 2026-12-05

The two primaries are now called by the names the contract lists, and nothing about them was renamed
as a side effect: only the labels the client shows.

### Changed

- **The registry names the two primaries `dotoritv` and `nuunuu`.** The display names are the names
  §9.1 lists; the front each source answers on today keeps travelling in the address field beside
  the label, so a rotation is still visible without renaming a row. The add-on hardcodes no labels
  and keeps no provider list, so Channels, News, Search and the cross-provider dialog now read
  `dotoritv` and `nuunuu` with no client change: they render what `/v1/sources` reports. Internal
  slugs, the tests' identifiers and the spike-report file names are untouched.

## [0.32.1] - 2026-12-05

The two access rules now leave a trace in the log, which is what the design always said they would.

### Fixed

- **A refusal by the public entry is logged, redacted.** Both rules — a `/web` path arriving through
  the public entry answered `404`, and a username+password arriving there refused before the secret
  is touched — named the reason in the answer and moved a health counter, but nothing was written to
  the log, because the API never logged them and access logging is off by default. Each refusal now
  writes one line naming the route and the reason, never a credential or an account.

## [0.32.0] - 2026-12-05

The pool remembers the one thing a player actually needs from a proxy — the rate it kept up at — and
ranks on it, so the route handed to a stream is one that can feed it.

### Added

- **A candidate's measured throughput is stored.** `proxies.capacity_bps` (migration `0012`) keeps the
  sustained rate last measured through each address, the dimension the design has always listed for
  the pool and the schema lacked. The ranking keeps its order — the route proven for this exact host
  first, then an answering country, then throughput and latency — with throughput now inside its own
  tier instead of being measured and discarded.

### Changed

- **The click-time proof keeps its own verdict.** A route that delivers a real chunk of the stream
  must have kept up while it arrived, on the full read as well as on an answer that ends early. The
  proof already measured that rate and threw the number away, which is how a proxy that answers a
  probe with a burst and then trickles stayed ranked first and starved the player minutes later.
  What was measured now decides the proof, and travels to the pool with the success.
- **The pool's own columns are written down.** `save_proxies` now writes `scheme` (added in `0011`)
  and `capacity_bps` (this one): a SOCKS-only candidate came back from the database dialled as HTTP,
  and a restart lost the throughput a proof had measured. Discovered with the address, kept with it.

### Fixed

- **A route that only answers fast is no longer a route.** On the box, dotoritv playback reached a
  candidate that had never carried more than a burst, and the picture froze inside a minute; the
  candidates that sustain real time were already in the pool, unremembered. The first method named
  for a host is now chosen with their measured rate in mind.

## [0.31.9] - 2026-12-04

The installer directory lists again, in the three languages the project publishes, and the provider
page is titled what it is.

### Restored

- **`/repo/`, `/ko/repo/` and `/it/repo/`.** Each listing prints the release version, the sha256 and
  the direct URL of the same zip (contract §7.12, §7.15). The version is read from the zip's own
  manifest, so the directory still holds nothing but the zip, its checksum and the listing pages:
  no `addons.xml`, no second zip, no archived version. `/repo/` stays the install URL — the zip is
  beside the English listing, and the other two pages link it and each other.

### Changed

- **The provider page is a source log, not a research loop.** It now says the set is closed at the
  five in-scope sources and that a dated entry is a re-run of one of them; the older entries stay as
  the history of how the set was chosen (§0A.4, §23).
- **The adapter registry stamps every shipped adapter.** Startup writes each adapter's shipped flag
  into its registry row, so a row left from a run where a lane still ran cannot read as enabled
  (§9.2). The answers of the API do not change.

### Not changed

- **dramacool stays parked.** Re-measured from the Docker host on 2026-12-04: one front of the family
  serves the catalogue, but its player answers `No source found` with an upstream
  `sslv3 alert handshake failure` for every series sampled, so the lane cannot play from here and
  stays `enabled=False` until its player answers a source (§18, step 15).

## [0.31.8] - 2026-12-04

The two primaries are named the way the project names them: `dotoritv.com` and `nooo42.tv`, with
the address the finder resolved shown beside the label. A short family label beside a rotating
front reads as if the source had been renamed when the domain moves; the public name does not.

### Changed

- **A source's public name, everywhere.** `/v1/sources`, News, Search, Channels and the
  cross-provider dialog show `dotoritv.com` and `nooo42.tv` instead of the shortened slugs. The
  current front domain stays in the address field, so a rotation is visible without renaming a row,
  and the add-on still renders what the backend reports — it hardcodes no label of its own.

## [0.31.7] - 2026-12-04

A nooo42 click that could only offer dead proxies while the item played fine one page load later:
the player is chosen by the program page, so a player whose media no longer exists is replaced by
asking the page again — and a click with no route left asks the source for another player before it
is refused.

### Fixed

- **A dead player is replaced, not repeated.** The platform names a different player on every load
  of a program page, and one of them regularly points at a pull zone that has been suspended. The
  adapter used to ask the same embed again, which only returned the same dead address; it now asks
  the program page again, probes the media each player names, and keeps the first address that
  answers, bounded to three players per click.
- **The ladder escalates to another player before giving up.** When every route for the address at
  hand is exhausted, the item is asked of the source once more; a different media address is rung
  (h) — another player endpoint of the same item — and is probed like any other way to play. A click
  is refused only after that.

## [0.31.6] - 2026-12-04

A click that put "Playback failed" on screen over a stream that started a moment later, a stop that
reopened the film at the first minute, and sources still named after the domain they answered on.

### Changed

- **Sources named by family, not by front.** Channels, News, Search and the source status screen
  list the two primaries as `dotoritv` and `nooo42`. The address the finder resolves today travels
  beside the name, so a rotation stays visible without renaming the row.

### Fixed

- **The click answers Kodi inside Kodi's patience.** A route is still proved before it reaches the
  player, but the proof runs under a twelve-second budget and anything left when it runs out is
  handed over unprobed: a plugin still probing when Kodi gave up was the "Playback failed" dialog
  over a stream that started seconds later.
- **A slow relay is not a dead route.** A probe that times out no longer counts as a refusal — only
  a refused status, a refused connection or an error page does — and relay routes get a longer
  window than a direct one, because a relay may spend its own budget before the first byte.
- **Stop stays stopped.** A stop callback that arrives together with a close-time error is the
  user's decision, not a route failure, so playback is not reopened behind their back; and the
  player's previous verdict is cleared whenever a new route is handed over, so the next stream no
  longer reads as a dead open and restarts at the first minute.
- **One message instead of a dialog loop.** Every replacement route is proved before the player is
  asked to open it, a swap chain is capped at six, and the hand-over note is followed only while
  the player really holds our item. A dead route now costs no dialog, and an exhausted ladder
  costs a single message naming what was tried.
- **The resume point survives a chain of swaps**, so a replaced route continues where the old one
  died instead of starting the film again.

## [0.31.5] - 2026-12-04

A playback that could not start because a free proxy had stopped answering, and a menu line that
counted to one. The relay now refuses a stalled route before the player gives up on it, and a title
carried by a single other source names that source instead of saying "1 other sources".

### Fixed

- **A stalled relay route is refused before Kodi gives up.** A player abandons a URL it cannot read
  within twenty seconds, while the relay waited thirty for a dead free proxy: the user saw a failed
  playback instead of the next route. Each upstream attempt now gets a short budget and the whole
  open a deadline below the player's, so a stalled route turns into a fast refusal that the add-on
  reads as "next method".
- **One carrier is named, not counted.** A row whose title another source also carries now says
  "Also on <source>" when there is one, and keeps the count for more, in English, Korean and Italian.

## [0.31.4] - 2026-12-04

A relayed HLS stream opened in Kodi and never started: the player asked for the manifest as a byte
range, the relay passed that request on, and a media edge that binds a session to its playlist
answered 403. The relay now fetches a playlist whole and keeps the range for the segments, where it
belongs.

### Fixed

- **A relayed manifest is fetched whole.** Kodi's demuxer sends `Range: bytes=0-` on the manifest;
  forwarding it made the source refuse a playlist it otherwise serves. Segments still carry the
  client's range, so seeking and progressive reads are unchanged.

## [0.31.3] - 2026-12-04

The menus rebuilt in 0.31.2 were organised right but read wrong on the box: the default skin silently
replaced each row with its bare title, so the source, the section count and the date this session put
in the quiet second line never reached the screen. That is fixed, and the screen now says what it
knows.

### Fixed

- **The context is visible again.** Kodi draws a video tag's title in place of the list label the
  moment the tag is attached, so a second line set on the item was lost and every row read as its
  bare title. The composed line — title plus its quieter context — now travels as the title itself,
  dimmed, and was verified on the box in the default skin.
- **A single section is "1 category".** Counts read "1 category" and "1 episode", not "1 categories"
  and "1 episodes".

### Added

- **Search again.** The result screen opens with a Search again row, so a search never leaves the
  user without the way to type another one.

### Changed

- **Settings in the order they matter.** Connection first, then Authentication. The two methods now
  carry their reach where they are chosen — API key, LAN and internet; username and password, LAN
  only — and the method field explains where each is accepted, in all three languages.

## [0.31.2] - 2026-12-04

The menus are rebuilt around what a viewer wants first — the content — and every screen says what it
is without a prefix glued to a title. Behind them, the media ladder learned the protocol half of a
route: most of the free pool speaks SOCKS, and until now only an HTTP proxy could carry a byte.

### Changed

- **A content-first menu.** The first screen is News, Films and TV Shows, with Channels, Search and
  Settings after them. Films and TV Shows are shown only while an enabled source lists that kind,
  read from the sources' live sections, so no door opens an empty room.
- **A quieter second line instead of a prefix.** A row that needs context — the source it came from,
  how many sections a source has, how many episodes a series has — now carries it on a second line.
  Titles stay exactly what the source published, and an aggregated screen stays readable.
- **Categories across sources are grouped.** From an aggregate menu the screen is one row per source
  with its section count, and choosing it opens that source's own list, instead of every source's
  sections in one flat list. Inside a source the sections are listed directly, saving a click.
- **Provider rows under a type keep their menu.** Choosing a provider under Films, TV Shows or an
  aggregate view now opens that provider's own Recently added · Categories · Popular, instead of
  jumping straight to a list.
- **A large source is paged.** Series and film lists end with a Next page row after a full page, and
  the backend orders them stably, so a page never repeats what the previous one showed.
- **A film is not one episode.** The second line shows an episode count only when there is more than
  one, and a trailing year in a source's title is shown as the year instead of being kept in the name.

### Fixed

- **`/v1/series` accepts `offset`.** The API contract lists pagination; the endpoint ignored it, so
  the add-on's next page could not be asked for. The order now has a stable tiebreaker.
- **A SOCKS proxy is a route.** The pool's candidates are dialled in the protocol their list
  publishes — SOCKS5, SOCKS4/4a, HTTP CONNECT — by a connector inside the container, and the
  protocol is stored with the address (new migration) instead of every candidate being dialled as an
  HTTP proxy and answering nothing. The relay and the router carry the scheme end to end; a SOCKS
  route is consumed by the relay and never handed to a player's proxy settings, which speak HTTP only.

## [0.31.1] - 2026-12-04

A route that fails is now a route the player stops asking for. The dotoritv click that said "unable
to play" and only started half a minute later was two bugs meeting: the player reported every relay
route under the same name, so the backend never learned which one had died, and the first way it was
handed was our own egress, which that media host refuses.

### Fixed

- **A dead route is named as itself.** The player echoed "relay-proxy" for every proxy route instead
  of the label the backend minted, so the backend could not count any of them as tried and handed the
  same one back every ten seconds. The label is now reported untouched, the ladder advances, and the
  retry loop ends at the last rung with the designed message.
- **Our own relay is not offered to a host that refused this network.** The probe already records the
  refusal per host; the resolve answer now honours it instead of spending the player's start window
  on a guaranteed 403 before the proxy route that works gets its turn.
- **The relay's caps match how an HLS player reads.** Total 6, per client 4, per upstream host 4: a
  player opens the variant and several segment fetches at once, and the old 2 per client refused the
  player's own healthy reads, which the demuxer reported as a dead stream.

## [0.31.0] - 2026-12-04

Playback stops only when the user stops it, and the menus now explain themselves: every row carries
an icon and a line of context, each level repeats the same structure, and no screen is an empty list
without a way forward.

### Added

- **A menu drawn with its own icons.** News, Channels, Search and Settings, the sources, the types,
  the three views, categories, the filter, the next page and the retry row all ship a bundled
  picture: the navigation is readable at a glance before a single label is. Catalogue elements keep
  their own art — or none at all — because a poster is the source's URL and never one of ours.
- **A designed empty state.** A category, a series list, an episode list or a query with nothing in
  it now shows the reason on the screen, in the chosen language, with a **Try again** row that
  reopens exactly that screen. A backend unreachable and a refused credential still report the
  setting to check and keep every stored value as typed.
- **A one-line description on every navigation row**, so the first screen says what each door leads
  to instead of asking a new user to guess.

### Changed

- **One structure from top to bottom.** Channels opens with the aggregate entry, then every enabled
  source by its real name, then the read-only source status; a type opens with its three views and,
  in the aggregate, one row per provider; a global row asks which source to play from and says for
  each one whether it will play the item or open that source's episode list.
- **The "new since last visit" filter is reversible.** While it is on, the same first row reads
  **Show the whole feed** and returns to the complete list; the filtered feed is no longer a
  one-way screen.
- **Source status rows are read, not clicked.** They no longer link to themselves, so a status line
  cannot open the same screen again or be handed to the player as an empty stream.

### Fixed

- **A dead proxy no longer ends the stream.** When the route under a live playback stopped
  answering, the relay handed the player a `502` and Kodi showed its playback error. The relay now
  asks the same ladder for another route before it answers — a segment goes out through the next
  proxy (or the direct path, or the tunnel) and the player never sees the failure. The route that
  answered becomes the grant's route, so the following segments skip the dead one, and the source's
  own answer (a real `404`) is still passed through untouched.
- **Stop is final.** Once a picture has been on screen, a player that closes is the user pressing
  stop or the stream ending. The service used to read every closed player as a dead route and open
  the next one, which is why a stopped film started again from minute zero. Only an error callback
  earns a replacement now; a pause is still recognised because the player keeps holding the item.
- **A replacement resumes where the old route stopped.** When a route does fail under the player,
  the next one is opened and seeked to the position the previous one reached — a route swap is no
  longer visible as a restart.
- **A frozen clock is a dead route.** After playback started, a player that reports no position is
  a lost stream; the stall watch now replaces it instead of resetting the timer forever, which is
  what left a `502`-stuck stream frozen on screen.
- **The click probe refuses what the player would refuse.** A timeout, a refused status or a `200`
  that is really an HTML/JSON error page is no longer handed to Kodi as if it were media, so the
  "unable to play" dialog is avoided where the add-on can still choose another way.

## [0.30.9] - 2026-12-03

A route Kodi cannot open is now replaced like a route that stops, so a relay or proxy that refuses
the stream at the door no longer leaves the player idle behind a spinner.

### Fixed

- **A failed open is a verdict, not a pause.** After Kodi refused a relay URL, the player object
  survived and kept answering speed 0 — which the watch read as a pause, so no next way to play was
  ever asked for. Before the first picture nothing can be paused: the pause shortcut now applies
  only once the stream has actually played.
- **The player list names a dead open in twenty seconds.** `Player.GetActivePlayers` is empty when
  Kodi could not open the item, and shows a player while the stream is still buffering, so the
  service uses it to replace a route that never came up instead of waiting out the whole start
  window. A route that is still opening is left alone.
- **The troubleshooting page says so in all three languages.**

## [0.30.8] - 2026-12-03

The second primary plays again: the media CDN's referer allowlist is per pull zone, and the adapter
now proves which of the two the zone accepts instead of assuming the player one.

### Fixed

- **nunoo's referer is decided by the edge, not assumed.** Each pull zone of the CDN allowlists its
  own origin, while the player host is accepted by some zones and refused with `403` by others, so
  the referer the adapter derived from the player page was wrong for half the pool and every relay
  candidate answered `403`. Resolve now presents the media origin first, falls back to the player
  origin when the probe refuses it, and both are read from what the source printed on that click.
- **The spike report says so in all three languages.** (b) records that the allowlist is per pull
  zone, with the two zones measured on 2026-12-03.

## [0.30.7] - 2026-12-03

A relay slot comes back even when the client leaves while the upstream is still opening, so a slow
proxy can no longer wedge every later rung behind "relay busy".

### Fixed

- **The relay's concurrency slot is released on cancellation.** A player that gave up while the
  relay was still opening the upstream left the lease counted, and once the per-host cap was
  reached every later candidate answered `429 relay busy` — a probe that timed out looked like a
  dead pool. The task now releases the slot on any interruption, and the streamed response carries
  a completion task that releases it on disconnect; releasing twice is a no-op (§9.2b.6).

## [0.30.6] - 2026-12-03

A relay reference now ends the way the upstream path does, so a player recognises the segment, and
an existing data volume is handed to the runtime user before the service starts.

### Fixed

- **HLS segments served through `/v1/relay` are accepted by ffmpeg and inputstream.adaptive.** The
  encoded sub-path carried no extension, and ffmpeg's HLS demuxer answered `… is not in
  allowed_extensions` for every segment, so a relayed lane looked dead. The reference now appends
  the upstream path's own suffix (`.ts`, `.m4s`, `.mp4`, `.m3u8`, `.vtt`, `.key`, …), which the
  relay removes before decoding; base64url contains no dot, so the two can never be confused.
  DRM licence and subtitle references get the same treatment
  (`test_a_relay_reference_keeps_the_suffix_the_player_needs`).
- **`scripts/deploy.sh` hands an existing data volume to the runtime user.** The runtime is root
  with every capability dropped but `NET_ADMIN`, so it cannot write a volume owned by the uid the
  previous image ran as; the database opened read-only and the container restarted. A throwaway
  helper container over our own volume fixes the ownership on every deploy, and a fresh volume is
  already root-owned.

### Verified

- Backend suite 403 passed, add-on suite 182 passed, `ruff` clean, `spec-lint` clean, secret check
  clean, trilingual docs check clean, version 0.30.6 in 6 places.

## [0.30.5] - 2026-12-03

The ladder is now a relay engine: media can leave this service through its own address, a proved
third-party proxy or the VPN client inside the container, and the client only ever receives a
short-lived capability.

### Added

- **`/v1/relay/{token}` — the single media surface (§9.2b).** A resolve mints an unguessable,
  single-item, single-method, client-bound token that expires in minutes; the relay streams with
  Range support, bounded 64 KiB chunks and no disk write, rewrites every HLS/DASH segment, key,
  initialisation map and subtitle URI back through its own sub-paths, forwards licence requests
  byte-for-byte, passes the source's status through, and aborts the upstream when the client
  disconnects. Hard caps on total, per-client and per-host concurrency answer `503` instead of
  queueing, which the client turns into the next rung.
- **The in-container VPN rung (§9.2b.4).** The image ships WireGuard and OpenVPN clients; the
  backend owns one tunnel at a time in a policy-routed context (`SO_MARK`), only the relay's
  upstream sockets traverse it, a dropped tunnel aborts the stream instead of leaking, and the
  host's interfaces, routes and resolver are never touched. `docker-compose.yml` now grants exactly
  `cap_add: NET_ADMIN` and `devices: /dev/net/tun`, nothing else.
- **Ordered ladder in `/v1/resolve` and `/v1/playback/failed`:** direct → direct with metadata →
  relay from our own address → relay through a proved pool proxy → relay through the VPN, with the
  attempt trace carried to the client and health/stats exposing rung availability and counters,
  never an endpoint or a token.

### Changed

- **The add-on carries no proxy and no VPN code.** The client-side proxy module is gone; every
  non-direct route is a relay capability, so a blocked segment host is reached exactly like a
  blocked manifest and the client stays stdlib-only.
- Docs, READMEs (en/ko/it), `.env.example`, architecture and ladder diagrams now describe the
  backend as a directory *and* a relay, explain the VPN isolation and state plainly that nothing is
  stored.

### Verified

- Backend suite 402 passed, add-on suite 182 passed, `ruff` clean, `spec-lint` clean (including the
  new relay/VPN rules), secret check clean, trilingual docs check clean, version 0.30.5 in 6
  places, `mkdocs build --strict` clean.

## [0.30.4] - 2026-12-03

The origin's refusal is remembered even when a proxy answers the playlist and drops the segment, so a
blocked lane keeps saying who refused it.

### Fixed

- **`/v1/resolve` no longer loses the source's verdict when a pool route half-answers.** A free proxy
  that returns the playlist and then fails the segment used to leave no route *and* no recorded
  refusal, so the `503` fell back to the generic sentence. The origin's own answer is now filed the
  moment the origin gives it, and only the origin answering again clears it
  (`test_the_origins_refusal_survives_a_proxy_that_answers_only_the_playlist`,
  `test_a_pool_route_that_answers_does_not_erase_the_origins_refusal`).
- **Test name corrected in 0.30.3's entry** to the test that exists:
  `test_a_pool_route_that_answers_does_not_erase_the_origins_refusal`.

### Verified

- Backend suite 376 passed, add-on suite 200 passed, `ruff` clean, `spec-lint` clean, secret check
  clean. Verified on the test box in the same session as `0.30.3`'s gate run; the two dates share one
  audit entry.

## [0.30.3] - 2026-12-03

A click that finds nothing to play says why, in the source's own words, and the proxy's identity is
documented where it is configured.

### Changed

- **The `503` from `/v1/resolve` now names the refusal the source gave.** When the last probe found
  no route, the answer carries the origin's own verdict (`direct: HTTP 403`, `direct: timeout`)
  instead of a generic sentence, so a media lane the CDN will not serve reads differently from a pool
  that has not found a route yet. Covered by
  `test_a_refusal_is_remembered_as_the_sources_own_answer`,
  `test_a_pool_route_that_answers_does_not_erase_the_origins_refusal` and
  `test_a_refusal_the_source_gave_is_named_in_the_clicks_answer`.
- **The configuration docs describe the reverse proxy as it is (en/ko/it).** The optional TLS
  terminator is documented as a plain pass-through, and the Docker peer rule is written down: a
  proxy reaching the published port appears as the bridge gateway, so its forwarded headers are
  ignored and the request is public until the proxy is attached to the backend's network and named
  in `KRSTREAM_TRUSTED_PROXIES` (§16.3). Troubleshooting now explains the refusal in the `503`.
- **Verified on the test box:** the self-update moved the add-on 0.29.9 → 0.30.2 on Kodi start, the
  add-on browsed News (52 items) from the live backend, `/web` stayed `200` on the LAN and `404`
  through the public entry, and `/v1/health` through the proxy reported `proxied: true` over `https`.

### Known limitation

- **Playback from this network is blocked by the sources' CDNs on this date.** Both primaries list
  live and resolve to their own media addresses, but `e1..e9.dotoritv.com` answer `403` (Nimble) and
  `noonoo-e128.b-cdn.net` answers `403` (Bunny) to this exit, to public fetchers and to a Korean
  hosting exit; the free-proxy pool could not carry either. This is the blocked-lane case of
  `§18`/`§21`, recorded with evidence in the project memory, not a green resolve.

## [0.30.2] - 2026-12-03

The description fill follows the order a user reads: the feed and the top of a category are
described before the archive.

### Changed

- **The missing-description queue is ordered by the newest element first.** A source whose browse
  grid prints no synopsis fills its catalogue from the programme pages; the queue is now ordered by
  the newest item each series carries, so News and the top of every category are described in the
  first cycle instead of by a tie-break inside the whole catalogue.
- **The per-poll fill is 120 rather than 20,** still bounded and still one page per element that has
  none: the catalogue fills within a handful of cycles and a normal poll asks the source for no
  programme page at all (§15.5). Covered by
  `test_the_newest_element_is_described_first`.

## [0.30.1] - 2026-12-03

Both primaries play from this network again, and a click asks the source for the key it can use
right now.

### Fixed

- **dotoritv: the navigation key is read at click time, and the player route carries `&T=1`.** The
  key the poll stored is bound to the session: the player page answered 200 and named no media.
  Resolve now reads the item's category grid once at click time and takes the anchor carrying the
  same video id, then asks the player page again — uncached, at most three times — because the page
  names one of several equivalent edges per request: a dead edge costs a retry, not the item. The
  stored key stays as the fallback for an item the grid no longer lists.
- **nunoo: the media edge's allowlist is the embed page's origin.** The referer is derived from the
  embed URL just read, never a constant, so the edge that serves the file accepts the request and a
  rotation of the embed host carries over by itself. A suspended edge is answered by asking the
  embed page again.
- **`/v1/stats` labels a source by whether the process builds it,** not by a stored counter, so rows
  of a lane that is not polled can never be read as live (§9.2).

### Changed

- **The two primary spike reports record what the gate corrected** — the session-bound key and the
  per-request edge for dotoritv, the embed-origin referer and the suspended edge for nunoo — in
  English, Korean and Italian.

## [0.30.0] - 2026-12-03

Every element carries the description and the image address its source publishes, and the two access
rules the public entry depends on are decided by the backend itself.

### Added

- **Each element's description and poster (§9.2a).** `/v1/news`, `/v1/series`, an episode list,
  `/v1/new` and `/v1/search` now return `description` — the synopsis the source page publishes,
  scraped from the page the adapter already reads — and `poster`, the absolute image URL the source
  page uses. A source that publishes neither yields `""` and `null`; nothing is generated,
  translated or replaced by the title. The add-on renders the description as the row's plot and the
  poster as its art, and leaves Kodi's own icon when there is none. The backend stores addresses,
  never bytes: no image file, no cache, no image endpoint. Migration `0010_item_metadata.sql` adds
  `series.description`, `series.metadata_at` and `items.description`.
- **The source's own synopsis is read where only the programme page carries it.** The NunooTV-style
  lane's browse grid prints no synopsis, so its `describe()` reads the page's `og:description` and
  the poller fills a bounded number of elements per cycle — twenty by default — recording every
  answer, including "this page has none", so a programme is not asked again on each poll.
- **The access rules are enforced by the backend (§16.2, §16.4).** An API key is accepted on every
  path. A username and password is accepted only from a private or loopback peer on a direct
  connection, and a request that arrived through the public entry is refused before the secret is
  verified, with a message that names the API key. A `/web` path reached from the public entry is
  answered `404` by a check that runs before any handler: no form, no redirect, no cookie.
  `/v1/health` reports the entry point the request arrived on and, as counters only, how many
  password attempts and `/web` requests the two rules refused.

### Changed

- **Forwarded headers are believed only from `KRSTREAM_TRUSTED_PROXIES`.** A named proxy that
  forwards no client address now yields a public request rather than a LAN one: an unknown origin
  never gets LAN rights. The pages that print an address for the user derive it from the same
  decision, so an untrusted forwarded header can no longer change what the interface says.
- **Viki's client identifier has no operator path.** The lane reads the pair from the provider's own
  public client and proves it with a signed request; a host variable or a secrets file named like it
  is ignored, so nothing about the pair can live in `.env`, a compose file or a setting (§13.2b.4).
- **The Docker host never builds.** `docker-compose.yml` has no `build` section and
  `scripts/deploy.sh` only pulls the published image; `--skip-build` now means "do not pull".

### Fixed

- **A trusted proxy that forgets `X-Forwarded-For` no longer turns its clients into LAN callers.**
  The request counts as proxied and its origin is unknown, which is public. Covered by
  `test_a_trusted_proxy_that_forgets_the_client_header_buys_no_lan_rights`.
- **A forged `X-Forwarded-For` can no longer widen the LAN rule.** The address believed is the last
  one the chain names that is not one of our own proxies: a proxy appends the client it saw to
  whatever the client sent, so an internet caller that pre-fills a private address is still read as
  the public address the proxy appended.
- **An IPv6 `Host` header is printed correctly** instead of being split on its first colon.

## [0.29.9] - 2026-12-03

Health answers even when a lane has proved its own client identifier.

### Fixed

- **`GET /v1/health` no longer fails when a credential was proved.** The report reads
  `credentials[].error` to decide whether to mark the service degraded; a proved credential carries
  no such key, and the lookup raised instead of answering. The bug had stayed invisible while the
  Viki lane was off, because no credential was ever reported. Found on the test box during the
  0.29.8 deploy, fixed with a regression test that exercises the ordinary path:
  `test_health_answers_when_a_lane_proved_its_own_client_id`.

## [0.29.8] - 2026-12-03

The Viki lane joins the default build, with nothing secret on the host.

### Added

- **`viki` is enabled by default**, beside the two primaries: `KRSTREAM_ADAPTERS` now defaults to
  `dotoritv,nunoo,viki`. Browse, search and the novelty feed work out of the box, and the lane
  appears in `Channels` under its own name as soon as its first poll lands.

### Changed

- **The Viki client identifier is read from the provider, never configured.** The lane reads the
  identifiers the provider's own public web client ships, proves each one with a real API request,
  and caches the first accepted one in SQLite with its provenance and a 12-hour TTL. `VIKI_APP_ID`
  (or a `viki_app_id` file in the secrets directory) still wins when an operator sets one; when
  nothing is accepted the lane reports itself degraded in `/v1/health` with the reason. No value is
  compiled into the image, and none belongs in `.env`.
- **A Korean query with no hits answers an empty list, not an error**: the Viki search path treats
  the provider's empty answer as a result, so the client shows "no results" instead of a failure.

### Notes

- `dramacool` and `kiwidisk` can still be named in `KRSTREAM_ADAPTERS`, but both register disabled
  and send no request: re-measured on 2026-12-03, dramacool's public fronts answer as shells and no
  public search proves a front the finder can use, and kiwidisk is a paid tier with nothing behind
  it. The evidence is in `docs/en/providers.md` and `docs/en/sources.md`.

## [0.29.7] - 2026-12-03

Every notice the add-on shows wears the add-on's own face.

### Changed

- **All of the add-on's notifications carry the shipped `icon.png`**, not only the self-update one:
  menu errors, an empty result, a cancelled search, an unreachable backend — each of them now shows
  the image beside `addon.xml` instead of the skin's generic information icon. One helper decides
  it, read from the running add-on's own directory, and Kodi's information icon is used only when
  that image is missing.

## [0.29.6] - 2026-12-03

The update notice is recognisable as krstream, not as a generic system message.

### Changed

- **The self-update notification carries the add-on's own icon.** It shows the shipped `icon.png`
  — the same image Kodi uses for krstream — instead of the skin's generic information icon, so the
  one line saying which version is now running is identifiable at a glance. The path is read from
  the running add-on's own directory; only if that image is missing does the notice fall back to
  Kodi's information icon, and a refused notification still never undoes an install.

## [0.29.5] - 2026-12-03

The add-on no longer updates itself in silence: it says which version is now running.

### Added

- **One notification after every self-update: `krstream updated to version X.Y.Z`.** It is shown
  by the install itself, so it appears whichever trigger ran the check — Kodi's start through the
  add-on's service, or the add-on's own menu — and never twice. The text is localised like the rest
  of the client: the language setting wins, `auto` follows Kodi's language, and a Kodi language we
  do not ship reads in English. A notification Kodi refuses is logged and never undoes an install
  that already succeeded.

## [0.29.4] - 2026-12-03

The media edge's own rule was measured instead of assumed, and both primaries now play from this
network: one direct, one through a proved pool route.

### Fixed

- **The second primary's media edge is served, not refused.** Measured on the test box on
  2026-12-03 against the live CDN: no referer → `403`, the player host as referer → `403`, the media
  edge's own origin as referer → `200 video/mp4` (425,766,194 bytes). Resolve now derives that
  referer from the address the source printed — never a constant — and hands it to the player and to
  the router's probe, so the item plays with no cookie, no session and no proxy. `ffmpeg` played
  30.04 s of it in real time, direct (722 frames). The earlier "region block" reading came from the
  country named inside the refusal; it was wrong, and the spike report is corrected in this commit.
- **The proxy pool now proves the proxies it admits.** Proxy lists are far longer than the pool, and
  every cycle used to evict candidates that had never been asked, so nothing ever reached a proof. A
  never-asked candidate is no longer the eviction victim and the cycle's admissions are verified
  first: the pool now accumulates routes that actually served our media. On the test box the first
  primary then played 30.02 s through a proved pool proxy (900 frames).
- **A media address that does not answer is asked again**, a bounded number of times, because the
  second primary's platform names one of several equivalent edges at random.

## [0.29.3] - 2026-12-03

The click's probe now has a budget, so an honest refusal arrives while the player is still waiting
for it.

### Fixed

- **The click-time probe no longer spends the player's whole timeout.** Measured on the test box
  with 0.29.2: a refusal took 30-37 s and the slowest took 54 s, against the add-on's 60 s wait, so a
  slower day would have shown "backend unreachable" instead of "no route right now". The ladder and
  the sweep now share one 35-second budget (`HANDOFF_TOTAL_SECONDS`), and whatever they do not prove
  inside it is a refusal.

## [0.29.2] - 2026-12-03

A click is answered with a route that was proved, or with an honest refusal — never with a list of
addresses the service has just failed to prove.

### Fixed

- **A dead route is no longer named as a way to play.** Observed on the test box on 2026-12-03: the
  primaries' media edges refused this network directly and all eight pool addresses `/v1/resolve`
  named were already dead, so the player waited out eight timeouts before showing the same error.
  When the click-time probe proves nothing, `/v1/resolve` now answers `503` with `Retry-After: 60`,
  and the pool's own discovery keeps looking for a route in the background. A route that answered is
  still named first, exactly as before.

## [0.29.1] - 2026-12-03

A route that stalls no longer costs the click, and both primary sources boot by default.

### Fixed

- **A refusal whose body never arrives is a failed route, not a failed request.** When a media route
  answered with an error status and then timed out while sending the body, the error escaped the
  router: `/v1/resolve` answered `500` instead of walking on to the next route. The body read is now
  part of the route's verdict, so a slow or trickling proxy is counted and the ladder continues. A
  regression test holds it: a route answering `503` with a stalling body, and the next route carrying
  the stream.
- **A play that failed on one route is retried on the next.** Observed on the test box on
  2026-12-03: the first resolve hit a stalling pool proxy and answered `500`; the retry through the
  next route answered `200`.

### Changed

- **Both primary lanes boot by default.** `KRSTREAM_ADAPTERS` now defaults to `dotoritv,nunoo`, and
  `.env.example` says so. Before, the documented default enabled only `dotoritv`, so a fresh install
  was missing one of the two first-class sources. `viki` remains an opt-in secondary lane and
  registers itself degraded until a client credential is on the host.

## [0.29.0] - 2026-12-03

`krstream-installer.zip` installs krstream: one zip, one add-on.

### Changed

- **The artifact is the add-on.** `krstream-installer.zip` now contains exactly one
  `plugin.video.krstream` tree with the add-on's own manifest, so **Install from zip file** installs
  krstream — one entry in Kodi's add-on list, no second add-on, nothing fetched. The temporary
  `plugin.video.krstream.installer` add-on of 0.28.0 is gone, together with its bootstrap and its
  "installed once" flag.
- **Opening the add-on is opening the add-on.** There is no hand-over step and no installer entry to
  open, which removes the case where the installer opened an empty window.
- **`/repo/` is a plain file directory:** `krstream-installer.zip`, its `.sha256` and one
  autoindex-shaped page — name, last modified, size — where the file name is the link. The prose,
  the "Direct link" line and the `/ko/repo/` and `/it/repo/` copies are gone.

### Fixed

- **Installing on Windows** no longer has to replace a folder Kodi already has loaded: the zip
  installs the add-on into its own empty folder, the only step Windows ever refused.

## [0.28.0] - 2026-12-03

The installer installs on Windows, and the browsable directory is just a directory.

### Changed

- **The installer is an add-on with an id of its own** (`plugin.video.krstream.installer`). Kodi
  installs it into its own folder, so installing `krstream-installer.zip` never has to replace the
  folder of a running `plugin.video.krstream` add-on — the step Windows refuses while those files
  are loaded. The bundled add-on is written beside the installer, into `plugin.video.krstream`,
  which is also the folder the add-on's own updater writes to.
- **`/repo/` is a plain file directory.** It holds `krstream-installer.zip`, its `.sha256` and one
  autoindex-shaped page — name, last modified, size — where the file name is the link. The prose,
  the separate "Direct link" line and the `/ko/repo/` and `/it/repo/` copies are gone.
- **The zip is a conventional directory tree:** one explicit entry per folder and MS-DOS
  attributes, so Kodi on Windows and desktop extractors unpack the same tree Kodi reads elsewhere.
- **Installers published before this version stay readable.** The updater accepts both the old and
  the new installer id, so an installed 0.27 add-on can update itself from a 0.28 release.

### Fixed

- Opening the installer after it has already run hands the click to the real add-on, instead of
  drawing the payload's menu under the installer's id.

## [0.27.4] - 2026-12-03

The add-on can update from the documentation site when GitHub will not answer.

### Added

- **The installer mirror is a real fallback for the updater.** When the Release asset cannot be
  read, the add-on downloads the byte-identical `krstream-installer.zip` and its `.sha256` from
  `https://blastbeng.github.io/krstream/repo/` and validates them exactly as before. A package that
  arrives but fails validation is never retried from the mirror: same bytes, same answer.
- **Localized installer directory pages.** `/repo/` now has its Korean and Italian counterparts at
  `/ko/repo/` and `/it/repo/`, and every page prints the release version, the sha256 and the direct
  URL, as the contract requires.

### Fixed

- **The browsable directory no longer publishes `version.txt`.** That directory may hold only the
  zip, its `.sha256` and the listing pages; the version is printed on the pages and stays a Release
  asset for the update check.

## [0.27.3] - 2026-12-02

The one installer zip is also reachable from Kodi's own file browser.

### Added

- **A browsable installer directory on the documentation site:**
  `https://blastbeng.github.io/krstream/repo/`. Kodi's **Install from zip file** can walk an HTTPS
  directory, so `krstream-installer.zip`, its `.sha256` and `version.txt` are mirrored there from the
  newest Release — after the checksum is verified — under a plain page of links. The bytes on Pages
  are the bytes of the Release: nothing is rebuilt and nothing is signed a second time.
- The Pages workflow also runs when a Release is published, so the directory follows every release
  without a manual step.

### Changed

- **Spec amendment (§7.4, §11, §17, §23).** Pages may host the single Kodi artifact as a browsable
  directory that Kodi can install from. Pages still publishes no Kodi repository index, no
  `addons.xml`, no second zip and no update path: the add-on keeps updating itself from the GitHub
  Release, and the directory holds nothing Kodi subscribes to. Reason: the artifact has to be
  installable from Kodi's own file browser at a stable address, and that is the only HTTP location we
  publish; mirroring the CI-built file keeps one artifact and one build.
- The install pages explain the directory in English, Korean and Italian, including the file manager
  source and the fact that updates still come from the add-on's own updater.

## [0.27.2] - 2026-12-02

A route that Kodi cannot open is replaced in seconds, not after a minute and a half.

### Fixed

- **A route handed over by the service itself that never opens now falls through at once.** Kodi
  closes the player at the demuxer within a second, but the service waited out the whole 90-second
  start window before asking for the next method: with the pool's routes dead, a click spent minutes
  walking them. A player stop with no picture ever seen now counts as that route's verdict after a
  few seconds, and the player's verdict is cleared before the next route is handed over, so one
  route's failure is never read against the next one.
- A regression test covers the sequence: a dead first route is replaced, and a replacement that never
  opens is replaced again without waiting for the start window.

## [0.27.1] - 2026-12-02

A player Kodi closes on its own is a dead route, not the user leaving.

### Fixed

- **A route that cannot open the media now falls through to the next one.** Kodi drops the player at
  once when the demuxer cannot start (`OpenDemuxStream - Error creating demuxer`), and the service
  read that as the user stopping playback: the hand-over was forgotten and the stream ended in
  silence. A stop is now only taken as the user's when the picture actually moved first, so the
  client asks `/v1/playback/failed` for the next method and, when every method fails, says which
  routes it tried.
- A regression test covers the case: a hand-over whose player closes before any position arrives is
  replaced, never discarded.

## [0.27.0] - 2026-12-02

The installer carries the add-on instead of downloading it, and the release publishes that one file.

### Changed

- **`krstream-installer.zip` now bundles the version-matched `plugin.video.krstream` payload.** The
  installer is still a Kodi add-on with krstream's own id, and the complete add-on travels inside it
  at `resources/payload/`, so installing it fetches nothing from the network.
- **The installer installs once and then no-ops.** On its first start it validates the bundled
  manifest (same id, same version), refuses zip entries that escape the add-on directory, writes the
  payload in place, drops stale bytecode, asks Kodi to rescan local add-ons and enables the add-on.
  A persisted flag makes every later start a no-op.
- **The self-updater downloads the release's installer and extracts only the payload.** It still
  verifies the published sha256 and requires the bundled manifest to name krstream with a strictly
  newer version; the installer itself is never installed over the add-on.
- **Pages publishes no zip and no file source.** The documentation site is documentation only; the
  add-on is downloaded from the Release asset `krstream-installer.zip` and installed with Kodi's
  **Install from zip file**.
- **The Release attaches exactly one Kodi artifact:** `krstream-installer.zip`, its `.sha256` and
  `version.txt`. The versioned add-on zip and its `plugin.video.krstream.zip` alias are gone.
- `spec_lint.py` now fails on a second Kodi artifact, on a Pages zip source and on a release job that
  does not build the installer, so this shape cannot drift back.
- Documentation in en/ko/it describes the bundled install, the payload-only self-update and the
  Release-only download path.

## [0.26.0] - 2026-12-02

One installer zip, and an add-on that updates itself at Kodi's start and at every open.

### Changed

- **The Pages `/repo` path publishes exactly one file: `krstream-installer.zip`.** It is a small
  bootstrap add-on with krstream's own id; on first run it downloads the current release from the
  newest GitHub release, verifies its sha256 and replaces itself with the full add-on.
- **The add-on checks the newest published release when Kodi starts and every time the top-level
  menu is opened.** The service runs at `login|startup`, so Kodi's start is covered without opening
  the add-on; the menu triggers the same check on every open. The six-hour throttle is gone.
- `version.txt`, `plugin.video.krstream.zip` and `plugin.video.krstream.zip.sha256` are read from
  `releases/latest/download`, so there is no API call and no token.
- Every release attaches the versioned zip, a byte-identical `plugin.video.krstream.zip` alias, both
  checksums, `version.txt` and `krstream-installer.zip`; CI builds all of them.
- A failed check is logged and otherwise silent; a notification appears only when an update was
  actually installed. The bootstrap shows one message when GitHub cannot be reached.
- Documentation in en/ko/it replaces "install from the repository" with "install with the
  installer"; the self-update page describes the new checks and the failure modes.

### Removed

- `addon/repository.krstream`, `scripts/build_kodi_repo.py`, the `addons.xml` / `.md5` / `.gz`
  generation and the repository tests. A box that still has the old repository add-on must uninstall
  it once, as the installer page explains.

## [0.25.8] - 2026-12-02

A rate limit is an answer, not a hiccup: the client stops asking the moment a host says "slow down".

### Fixed

- **HTTP 429 is no longer retried inside the same call.** The client treated a rate limit as a
  transient failure and asked again twice with a short pause; each retry re-armed the refusal and
  left the search endpoint empty for the requests that followed, which is exactly how the finder
  lost the primaries' address while the address itself was answering. A 429 now returns to the
  caller at once and counts against the per-host breaker, so the next request waits instead of
  burning the budget.

## [0.25.7] - 2026-12-02

A front that failed once is retired, not erased: a refused search can no longer strand a live source.

### Fixed

- **A transient fetch failure no longer deletes the only lead to a source.** The discovery chain
  dropped the remembered address on every failed fetch, so the next poll depended on a web search.
  When the search engines rate-limited our address (HTTP 429), a source that was still answering
  became unreachable until the engines recovered. A failed fetch now **retires** the address: the
  row stays in `source_hosts` as a lead, the next request re-proves it with one live page test
  before any search, and only a lead that no longer proves sends the resolver back to the web.
- The add-on's "All sources" and per-source menus are unchanged; no client release is needed.

### Changed

- `/v1/health` reports where an address came from as `discovered`, `database`, `lead` or `platform`.
  A `lead` is a retired front that is about to be proved again, never a live address.

## [0.25.6] - 2026-12-02

Channels now leads with an aggregate entry, and a menu reached through one source stays inside it.

### Changed

- **Channels is `All sources · one row per source · Source status`.** The aggregate entry opens the
  same types and views across every enabled source; each source row opens that source's own menu.
  Adapter health moved from behind Settings to the last row of Channels, where troubleshooting
  starts, with the last error added.
- **A per-source menu no longer offers the other providers.** Inside `dotoritv.com` the views are
  `dotoritv.com`'s; the provider rows appear only under the aggregate entry, which is where a
  provider can be chosen. `Recently added`, `Categories` and `Popular` carry the source through.
- **A title several sources carry appears once in a mixed listing.** Two rows that would open the
  same source chooser (same title, same set of sources) are collapsed to one row.
- Episode rows are titled from the series the chooser carried, not from the episode that was
  clicked, and a film's single row is no longer prefixed with its own title twice.
- A source the service no longer feeds keeps its rows in the catalogue but is filtered out of
  News, Search, series, categories and the "also found on" list: a menu never offers a route the
  service cannot resolve.

### Fixed

- A series or episode the catalogue no longer has (HTTP 404) is reported as an empty result, not
  as a backend fault, and a cancelled search no longer opens an empty screen behind the keyboard.

## [0.25.5] - 2026-12-02

The proxy borrowed from Kodi's own settings goes back when playback is over, whatever ended it.

### Fixed

- **A borrowed proxy no longer stays as the box's global proxy.** The hand-over borrows Kodi's
  HTTP proxy settings for the stream, and they were only put back at the next Kodi start: after a
  user stop, an exhausted fallback or a finished stream, everything else on the box kept going out
  through a route that had just failed. The service now restores them the moment the hand-over is
  forgotten, and the snapshot it saved makes the restore exact.

## [0.25.4] - 2026-12-02

The pool proves a route on a real piece of the stream, so a proxy that rate-limits after a few
kilobytes is no longer handed to the player.

### Fixed

- **A proxy that answers and then trickles is no longer proved.** The click-time probe read four
  kilobytes of the answer, which every rate-limited proxy can deliver; it now reads up to **256 KB**
  of the media through the same route and requires at least **128 KB**, or a body that ends on its
  own at **32 KB/s** — the rate below which nothing plays. A route that cannot sustain a stream is
  never named to the player.
- The sweep's per-attempt timeout grows to six seconds so a real proof fits inside it, and every
  failed proof is still counted against the pool.

## [0.25.3] - 2026-12-02

A route that never brings the picture up is now replaced instead of leaving the user with a spinner
and no playback.

### Fixed

- **A proxy that never starts delivering is replaced.** Kodi keeps the player open while it buffers
  and reports "not playing" until audio and video actually start; the service read that as the end of
  the playback and dropped its note, so a route that never came up left the user stuck with nothing
  watching it. A player that is open but not playing for **10 seconds** is now a dead route: the next
  way to play is asked for and handed over.
- **A player that closes itself far from the end is a dead route**, not a user stop; only a close
  that arrives right after the picture moved is left alone as the user's decision.

## [0.25.2] - 2026-12-02

A route that only trickles picture is now recognised for what it is — a rate-limited proxy — and
replaced, instead of leaving the user with a stream that crawls.

### Fixed

- **A proxy that rate-limits after a while is no longer kept.** The playback service judged a route
  by a frozen picture only, so a proxy that held the player up while delivering a second of video
  every few seconds stayed in place for the whole episode. A route now has to deliver at least half
  of real time over a **40-second window**; a starving route is replaced exactly like a dead one,
  reported to the backend and counted against the pool, and the next way to play is handed over.
- **A pause is not a dead route.** The service reads the player's speed and stops measuring while
  the stream is paused; the window starts again when playback resumes.
- The starvation verdict is logged with the numbers behind it (`route delivered 2.0s of picture in
  40s`), so a slow route can be recognised in `kodi.log` without guessing.

## [0.25.1] - 2026-12-02

A click waits long enough for the backend to prove a route, so a playable stream is no longer lost
to a client-side timeout.

### Fixed

- **A click no longer fails with "unreachable: timed out" while the backend is still proving the
  route.** The add-on stopped waiting after 15 seconds, but answering a click legitimately takes
  longer: the backend probes the stream directly and, when nothing is proven, sweeps the pool. The
  wait is now 60 seconds by default, and a shorter value is a deliberate setting rather than a bug.
- **A catalogue read that gets no answer at all is retried once**, so a dropped connection does not
  empty a menu; a click is never retried, because the player already holds the next way to play.

### Added

- `request_timeout` and `request_retries` in the add-on settings, with help text in English, Korean
  and Italian, documented in the configuration reference and the install guide.

## [0.25.0] - 2026-12-02

A click is answered to Kodi, and a stream that stops carrying the picture is repaired by the
add-on's own service.

### Fixed

- **The "Playback failed" dialog over a playing stream is gone.** The add-on started the player
  itself and never answered Kodi's request, so Kodi reported the item as failed and drew its dialog
  on top of the video; pressing OK stopped the stream. The hand-over is now answered with
  `setResolvedUrl`, which is the answer Kodi asked for.
- **A route that stops carrying the stream mid-playback is replaced without a prompt.** Kodi stops
  a plugin's script the moment the item is resolved, so the add-on now ships a background service
  (`xbmc.service`) that follows the playback: a position that stops moving for 25 seconds, or a
  stream that ends far from its own end, is a route that died. The service asks the backend for the
  next way to play and hands it to the player; a stop the user asked for is left alone.
- **A dead address is never handed back under another name.** The next way to play used to be
  excluded by route label only, so the same proxy could return under a second label and the
  fallback looped on it. Reported addresses are now excluded by address as well.
- A route that never starts is replaced by the service after its start window, instead of leaving
  the user with a black screen.

### Changed

- Playback item construction (headers, DRM properties, subtitles) lives in `krstream.playback`, so
  the plugin and the service hand Kodi exactly the same item.

## [0.24.4] - 2026-12-02

The signed lifetime of an older-gallery address is read where the edge actually puts it.

### Fixed

- 0.24.3 announced an `expires_at` for signed media addresses but looked for `validminutes` in the
  plain URL, while the edge encodes it inside `wmsAuthSign`. The parameter is decoded now, so a
  signed address reports the minute it stops working instead of `expires_at: null`.

## [0.24.3] - 2026-12-02

Third of `dotoritv`'s catalogue is playable again: the older gallery sections link their own video
page instead of handing out a navigation key.

### Fixed

- A card with no `data-target` was stored with the page `/video/` and every resolve on it answered
  `has no navigation key` — 300 stored rows, all 180 items the last poll created. The parser now
  keeps the page the card links, `play_path` resolves that page at click time for such an item, and
  the player page is parsed as it is (the media source is server-rendered there). Only an item with
  neither a key nor a page refuses.
- A media address signed by the edge (`wmsAuthSign=…&validminutes=20`) now reports its expiry in
  `expires_at`, so the client is not handed a route that stops working silently.

## [0.24.2] - 2026-12-02

`deploy.sh` can no longer start the stack on defaults by accident.

### Fixed

- When only the generated `./.env` was present, the script read it as the secrets file, wrote a
  configuration that pointed at itself and started the container with none of the operator's
  variables (one adapter instead of two, no on-host address). It now follows the path the generated
  file names, and refuses with a clear message when that path leads back to itself.

## [0.24.1] - 2026-12-02

`deploy.sh` accepts the registry path the release now names.

### Fixed

- The image-reference guard used a character class busybox ash reads differently, so
  `ghcr.io/blastbeng/krstream-backend:latest` was refused as "not an image name with a tag" on the
  host while the same check passed under bash. The dash is last in the class now, both shells agree,
  and the guard is exercised on both the registry path and a digest pin.

## [0.24.0] - 2026-12-02

The build gate the contract requires now exists, the image is published where the contract names it,
and no session record lives in the tree.

### Added

- `scripts/spec_lint.py`, wired into CI as its own `spec-lint` job. It fails the build on a per-source
  address in configuration, a third-party address compiled into an adapter, a hardcoded category
  list, a DRM branch in listing/parsing/storage/routing, a captured response or a session document in
  the tree, a single-tag or non-GHCR image publish, a stack not running `:latest`, an add-on import
  outside the standard library, and an enabled adapter with no spike or research entry.

### Changed

- The backend image is published to `ghcr.io/blastbeng/krstream-backend`, the registry the contract
  names, with the workflow's own `GITHUB_TOKEN`; the Docker Hub credentials leave the repository. A
  release still publishes exactly `:<version>` and `:latest` from one build, the same digest.
- `.env.example` no longer pins the user agent to an old version; unset, the service sends its own.
- A release attaches the add-on zip, its sha256 and the Kodi repository index, and its notes name the
  image, the version tag, `latest` and the digest that CI published.

### Removed

- The committed session audit documents under `docs/en|ko|it/notes/`. The contract keeps every
  session record in the project memory, never in the repository.

### Fixed

- The `dramacool` lane boots parked: a lane that lists but cannot play, whose feed carried no rows in
  the poll window, is unfinished work. The module and its tests stay in the tree and it runs when an
  operator names it.

## [0.23.2] - 2026-12-02

Every published image now carries exactly the two tags the release policy names.

### Changed

- The image workflow publishes `:<version>` and `:latest` from one build, the same digest, and
  refuses to publish anything else: the older floating `{major}.{minor}` and `{major}` tags are
  gone, and the guard fails the job if the tag list ever grows.
- A push to the default branch compiles the image and publishes nothing. Only a version tag (or an
  explicit dispatch) publishes, so `latest` can only ever be the newest release and never a random
  commit.

## [0.23.1] - 2026-12-02

The web interface now names the address it was reached on, and works behind a reverse proxy.

### Added

- `KRSTREAM_PUBLIC_URL`: the address clients type when a reverse proxy answers for the backend
  (scheme and host only). Empty — the default — keeps deriving it from the request.
- The sign-in and registration pages print the address they were opened on, so a user on the LAN, a
  VPN or a proxied name copies the address that actually works into the add-on.

### Changed

- The dashboard's "backend address" honours `X-Forwarded-Proto`, `X-Forwarded-Host`,
  `X-Forwarded-Port` and the standard `Forwarded` header, so a TLS proxy publishes `https://…`
  instead of the container's internal `http://…`.
- Troubleshooting gains a section on reaching the interface from another device: the local, LAN, VPN
  and reverse-proxy paths, the `curl` check that separates a routing problem from a service problem,
  and the VPN `AllowedIPs` case where a LAN address stops answering.

## [0.23.0] - 2026-12-02

Every client now authenticates. The shared bearer token and the LAN exemption are gone; an account
behind an API key or a username and password is the only way in, and a small web interface creates
and approves those accounts.

### Added

- **A registration and approval web interface** at `/web`: sign in, register, read the values a Kodi
  box needs, create or revoke an API key, change the password, and — for administrators — approve,
  disable or enable or delete accounts. The pages are server-rendered strings with no JavaScript, no
  template engine and no new dependency; sessions are HttpOnly/SameSite cookies and every
  state-changing form carries a double-submit CSRF token.
- **Two authentication methods on every `/v1` route, health included:** an API key (`X-Api-Key` or
  `Authorization: Bearer`) and HTTP Basic (`username:password`). Both resolve to the same account and
  the same approval state.
- **A first administrator created once from the on-host environment** (`KRSTREAM_ADMIN_USERNAME`,
  `KRSTREAM_ADMIN_PASSWORD`, default `admin`/`admin`); later boots never rewrite an existing account.
- Schema migration `0008_users.sql`: accounts, optional per-account API keys and browser sessions.

### Changed

- `KRSTREAM_API_TOKEN` and `KRSTREAM_LAN_OPEN_ACCESS` are no longer read. A private address is not a
  credential; LAN, VPN and internet clients authenticate identically. `deploy.sh` and the container
  health check authenticate with the bootstrap administrator.
- The add-on settings gain an **Authentication** section: method, API key, username, password. The
  API key is sent as `X-Api-Key`; the password as HTTP Basic. A stored 0.22 `api_token` is read once
  as a migration fallback.
- Documentation in English, Korean and Italian: a new accounts page, and every configuration, quick
  start, install and troubleshooting reference updated to the account model.

### Security

- Passwords are stored as PBKDF2-HMAC-SHA256 derivations with per-account salts; API keys as SHA-256
  digests and shown only once. Pending, disabled and deleted accounts are refused with an explicit
  `403` reason instead of leaking whether a password was correct.

## [0.22.1] - 2026-12-02

Three corrections found while the 0.22.0 menus ran on the box: how the cross-provider chooser
recognises a title, what the health report calls a failure, and one lane parked until its credential
exists.

### Fixed

- **A year in a title no longer hides the other source.** The chooser compared titles verbatim, so
  `nooo42.tv`'s "파이널 테이블 (2026)" and `dotoritv.com`'s "파이널 테이블" were two shows and the row
  carried no `also_on` entry. Titles are now compared by `match_key()`: case, spacing and a trailing
  year fold away; a year that is the whole name stays, and a different season is still a different
  show. It is a comparison only — the id a series is stored under does not move.
- **`/v1/health` reports the lane, not every page it walked.** A source that served fifteen sections
  and answered seven with an empty grid was reported `degraded`, and its front was forgotten seven
  times per poll. A poll that served at least one section is a healthy lane now: the pages that
  failed stay in the poll result and in the log, and only a poll that served nothing is recorded as
  the lane's error.

### Changed

- **The `viki` lane is off until the host carries its client identifier.** No identifier is committed
  (§13), so the lane asks the host for `VIKI_APP_ID` and reports itself degraded while it is absent;
  on the test box it is disabled (`KRSTREAM_ADAPTERS=dotoritv,nunoo`) with the reason in the session
  note, per §21.3, instead of staying enabled while it cannot serve. Setting `VIKI_APP_ID` and adding
  `viki` back to `KRSTREAM_ADAPTERS` re-enables it.

## [0.22.0] - 2026-12-02

The menus were still a flat list of everything the service could do, and the sections they listed were
the ones the adapters had been written with. Both were spec drift: the contract asks for four doors and
for categories that are whatever the source publishes today. This release delivers roadmap step 13 —
the navigation of §11 end to end — and closes two leaks found while auditing the tree for it.

### Added

- **The four doors.** The add-on opens on **News · Channels · Search · Settings** and nothing else.
  `Channels` lists the sources by the name the backend reports; each one opens
  **All · Movies · TV Shows · any other section the source exposes live**, and Movies and TV Shows open
  **Recently added · Categories · Popular · one row per provider**, so the aggregated view and the
  per-provider view sit on the same level. `Source status` is the last row of `Channels` and carries
  the backend's own health.
- **Choosing the source.** A title taken from News, Search or an aggregated view now first shows the
  sources that carry it, one row per source labelled with its real name; picking one resolves that
  source's route only. Inside a provider view the source is already chosen, so a click plays.
- `/v1/news`, `/v1/series` and `/v1/search` annotate every row with `also_on`: the other sources that
  list the same title, with the series id to open there. `/v1/categories` groups the live sections per
  source; `/v1/series` takes `kind=` and `sort=`.
- `KRSTREAM_LAN_OPEN_ACCESS` (default `true`): a caller that reaches the service directly from a
  household address (loopback, `10/8`, `172.16/12`, `192.168/16`, IPv6 unique-local) needs no token,
  which is what the Kodi box in the lounge needed all along. A call carrying `X-Forwarded-For`,
  `X-Real-IP` or `Forwarded` is never treated as local — behind a reverse proxy every caller looks
  private — and a public address still needs the token. Set it to `false` to demand the token from
  everyone again.

### Changed

- **Categories are read live on every poll**, from the source's own navigation, into a new `categories`
  table that is rewritten each time: a section the source added appears, a section it renamed is
  renamed, a section it dropped stops being offered, with no code change and no client release. When
  the live read fails, the last stored list keeps the catalogue served and the error is reported.
- The adapter interface grew `fetch_categories()`, `lanes()` and `listing_path(Category)`, so a source
  whose sections are a page and a source whose sections are fixed API lanes use the same path.

### Security

- The Viki client constants that were committed as adapter defaults are gone from the tree. The lane
  asks `krstream.credentials` at runtime: the host secret first (`VIKI_APP_ID` or a `viki_app_id` file
  in the secrets directory), then a value read from the provider's live public client and proved with
  a signed request, cached in SQLite with a TTL and its provenance; with neither, the lane reports
  itself degraded in `/v1/health` instead of signing with a compiled-in value. The docs in three
  languages were rewritten to say so.

### Fixed

- The architecture page described an adapter contract and a three-table database the code no longer
  had; the interface, the table list and the poll description now match the tree.
- A container whose `KRSTREAM_API_TOKEN` is shorter than sixteen characters refuses to boot with
  `exit 2` and restarts forever. That refusal is correct — the operator's edited token was six
  characters — and this release was verified on a stack with a fresh 48-character token in the
  on-host secret file, mode 600.

## [0.21.13] - 2026-12-02

Closing the 0.21.12 audit on the box found Kodi holding a third-party proxy the add-on believed it had
given back. Kodi keeps its `network.*` settings only when it shuts down, so a session that ended while
a stream was borrowing the route persisted it, and the next session took that borrowed route for the
box's own value and restored it faithfully. The restore now reads every setting back and keeps the
debt on file when Kodi did not take it, so a route is never reported as given back while it is still
in force.

### Fixed

- `KodiProxy.restore()` verifies each of the four settings through a read-back; when Kodi keeps the
  borrowed value the snapshot stays, the next run retries, and the log says which setting is stuck
  instead of claiming the box was restored.
- `KodiProxy.apply()` does the same read-back before it lends the route to the player: a write Kodi
  accepts and drops is not a borrow, and the environment is not left pointing at a route either.

## [0.21.12] - 2026-12-02

The deploy script accepted only `<image>:<tag>`, so the digest the release names could not be the
thing the host ran: the operator pinned a tag and hoped it still pointed at the CI artifact. It now
takes `<image>@sha256:<digest>` as well, and rejects a digest that is not sixty-four hexadecimal
characters. `shellcheck` runs on it in CI, which is what the pipeline always claimed.

### Fixed

- `scripts/deploy.sh` accepts a digest reference for `KRSTREAM_IMAGE`, so the deployed container can
  be the exact artifact a release published; a malformed digest fails before anything is pulled, and
  `--build` still refuses a digest because a local build cannot produce one.
- `ci.yml` runs `shellcheck` on the deploy script, as §8 lists; the one informational finding is
  annotated at its line.

## [0.21.11] - 2026-12-02

Verifying 0.21.10 on the box showed the source's media edge answering direct with `403` while the
answer still offered direct second and the router's refusal memory stayed empty. The reason sat below
the ladder: the HTTP client raises on `4xx`, so the transport reported a refusal as a transport
failure and the router never saw the status. A refusal is now an answer — `403`/`451` reach the
ladder, direct is skipped for that host for fifteen minutes, and a route is named once even when the
plan carried the same address under another label.

### Fixed

- `mediaproxy`'s default transport returns a `MediaResponse` for a `4xx`/`5xx` answer instead of
  raising, so the router's refusal learning (403/451) actually runs. A connection error is still a
  `MediaProxyError`.
- `ways_to_play()` names the proved route once: the plan no longer repeats the same address under a
  second label, so a fallback list never offers the player the same failing way twice.

### Verified

- Offline: backend suite 290 passed, add-on suite 128 passed, `ruff check` and `ruff format` clean,
  the version checker, the three-language check and the strict documentation build green.

## [0.21.10] - 2026-12-02

Verifying 0.21.9 on the box found the hole the proof-first change had not closed: resolve still named
direct first for a source whose media edge presents a certificate this box cannot verify, and the
answer carried no `tls` block, so the add-on refused every method while a pool proxy served the
manifest. What the probe learns now changes the answer, not only the pool: direct proved refused is
not named, a proved certificate relaxation travels with every method, and the route that just
answered is the first way to play.

### Fixed

- `ways_to_play()` probes through `ProxyRouter.handoff()` before it builds the plan, so a proved 403
  removes direct for the refusal window and a proved certificate relaxation lands in every method's
  `tls` — which the add-on already turns into `verifypeer=false` for the player.
- `ProxyRouter` remembers the proved route for `PROVEN_SECONDS` (two minutes) and drops it when the
  player reports the same address failed, so browsing a series does not probe on every click and a
  route that just died is not named again.

### Verified

- Offline: backend suite 288 passed, add-on suite 128 passed, `ruff check` and `ruff format` clean,
  the version checker, the three-language check and the strict documentation build green.

## [0.21.9] - 2026-12-02

The first proxy a client is told to use is one this service has just proved. On the box, resolve
named a proxy whose last success for that host came from an earlier session: it had died since, and
the click paid the player's whole timeout before the next method was tried. A host's memory is now
trusted for fifteen minutes; past that, the hand-off spends one bounded eight-second probe of the
manifest through the ladder, records the verdict exactly as it records the player's, and names the
route that answered.

### Fixed

- `ProxyRouter.handoff()` replaces the unproved guess: direct and the operator's proxy are named as
  they are, a sticky route only with a success from the last fifteen minutes, anything else only
  after a probe proved it. A host whose probe proved nothing is spared another probe for two
  minutes, and the background discovery is what refills the pool for it.
- `ProxyPool.sticky()` takes a `max_age_seconds` window, so a proof from an hour ago is no longer
  reported as a live route.

### Added

- `scripts/bump_version.py` writes the version into the four technical places, and
  `scripts/check_versions.py` — run by CI — fails when the two manifests, both `__init__.py` files,
  the three changelogs or the release tag disagree. `scripts/check_docs.py`, also run by CI, fails
  when a document has no Korean and Italian counterpart. Both rules now have the job they describe.

### Verified

- Offline: backend suite 285 passed, add-on suite 128 passed, `ruff check` and `ruff format` clean,
  the version checker green over seven places, docs built in strict mode.

## [0.21.8] - 2026-12-02

The watch that decides whether a handed-off route played is longer. Measured on the box, a stream
through a proxy opens in ten to twenty seconds; the five-second window called a working route dead,
asked for the next one, and reported the good proxy as failed. It now waits twenty seconds, so a
route that plays is reported as playing.

### Fixed

- `PLAYBACK_WATCH_SECONDS` is 20 s, with the measurement that justifies it in the constant's comment
  and a test that keeps it at fifteen or more.

### Verified

- Offline: backend suite 281 passed, add-on suite 128 passed, ruff, secret check and docs build
  clean, version 0.21.8 in all four places.

## [0.21.7] - 2026-12-02

Kodi's `Player.play` takes the address and the list item beside it. Handing it the item alone raised
`TypeError: Failed to convert to input type to either a std::string or a p.PlayList` and the click
ended there; the add-on passes both now, so the route it chose actually starts.

### Fixed

- Playback started from the add-on now calls `player.play(item.getPath(), item)`; the address
  carries the headers the method was given, and the item carries the DRM properties when there are.

### Verified

- Offline: backend suite 281 passed, add-on suite 127 passed, ruff, secret check and docs build
  clean, version 0.21.7 in all four places.

## [0.21.6] - 2026-12-02

A route is asked before the player is handed it. One 2 KB range request, with the same headers and
through the same proxy the answer named, catches a source refusing this network, so the click moves
to the next method instead of opening a stream that dies. Playback also starts from the add-on
itself now: Kodi ends a plugin process as soon as a resolved item fails, and a script that has ended
cannot hand over the next route.

### Added

- `probe.py` in the add-on: one small request per route, proxy-aware and honouring the relaxed
  certificate the service reports, asked before the player is involved. A refusal moves on; a slow
  answer does not count as one.

### Changed

- The add-on starts playback through Kodi's player instead of resolving the item for it, so the
  script stays alive for the watch and the fallback. `setResolvedUrl` remains for a Kodi without a
  player object.

### Verified

- Offline: backend suite 281 passed, add-on suite 127 passed, ruff, secret check and docs build
  clean, version 0.21.6 in all four places.

## [0.21.5] - 2026-12-02

A direct route the source refuses no longer ends the click: the add-on watches that attempt too and
falls through to the next method. Where the service proved a media host presents a certificate this
box will not accept, the resolve answer says so and the player skips that one check. A build that
cannot start now says why on screen instead of leaving only a traceback in the log.

### Added

- `tls: {"verify": false}` on a resolve method when the probes could not verify that media host's
  certificate, and the add-on hands Kodi `verifypeer=false` for that address alone.
- The entry point explains a start-up failure in a dialog (en/ko/it) that names the current release
  address, then exits: a build that fails while importing never reaches its own updater.

### Fixed

- A direct method that does not start now falls through to the next route instead of ending the
  click; only routes the service named are reported back to the pool.
- The Windows `cannot import name 'UTC'` failure is in troubleshooting (en/ko/it) with the one-time
  manual reinstall it needs, because the affected builds cannot update themselves.

### Verified

- Offline: backend suite 281 passed, add-on suite 116 passed, ruff, secret check and docs build
  clean, version 0.21.5 in all four places.

## [0.21.4] - 2026-12-02

The News menu now shows what its name promises. "Latest additions" lists the newest media of every
provider, a page at a time, and "New since last visit" is a separate entry driven by the saved cursor:
browsing the latest no longer hides itself behind the filter. A page that is not the last ends with a
"Next page" row carrying the offset.

### Added

- Two News entries — "Latest additions" (the whole catalogue, newest first, paginated) and "New since
  last visit" (the cursor filter) — with strings in en/ko/it and a next-page row.

### Changed

- The latest list no longer narrows itself with the cursor; the filter has its own action, and both
  still move the cursor forward.

### Fixed

- The add-on imported `datetime.UTC`, which Kodi's bundled Python on Windows does not have: the
  plugin failed at import with `cannot import name 'UTC'` before any menu appeared. Every add-on
  module uses `timezone.utc` now, and a test keeps `datetime.UTC` out of the runtime.
- The published Kodi repository folder carries `icon.png` beside each zip. Kodi resolves the
  `<icon>` the manifest names against that folder, so its absence was a 404 in the log and a blank
  tile in the repository listing.

### Verified

- Offline: backend suite 279 passed, add-on suite 113 passed, ruff and docs clean, version 0.21.4.

## [0.21.3] - 2026-12-02

The service now answers the two questions the contract names. `GET /v1/news` walks the newest media of
every provider a page at a time and groups the page by source; `GET /v1/sources` names the enabled
sources with the address each answers on right now and where it came from. The add-on's News entry
reads `/v1/news` — the saved cursor still turns it into "new since last visit" — and a source's
display name comes from the backend instead of a label written into the client.

### Added

- `GET /v1/news?limit=&offset=&since=` — the newest media across every provider, newest first,
  paginated, with `items` flat and `sources` grouped under the backend's display name.
- `GET /v1/sources` — the enabled sources by real name, with the address each answers on and its
  origin (`primary` / `research` / `api`).
- Every adapter declares `display_name` and `origin`; `/v1/health` reports them with the address it
  already listed.

### Changed

- The add-on's News menu calls `/v1/news`, and its first visit shows the newest catalogue instead of an
  empty window; the cursor still narrows the same feed.

### Verified

- Offline, on the development box: backend suite 279 passed, add-on suite 110 passed, `ruff check` and
  `ruff format --check` clean, `mkdocs build --strict` clean, `scripts/check_no_secrets.py --all`
  clean, version 0.21.3 consistent across `addon.xml`, the repository add-on and both `__init__.py`.

## [0.21.2] - 2026-12-02

The last way this service could carry media is gone. The mode that answered a client with an address
of the service itself, the `/v1/media` endpoint behind it and the per-source routing switch are
removed: a resolve now only ever names the source's own address plus the route that may reach it, and
the module that used to relay bytes is the probe transport the route ladder needs. The Kodi add-on
also stops requiring `script.module.requests` — it speaks HTTP through the standard library, so a zip
install on a clean Kodi needs no third-party module at all — and a player whose route dies no longer
stops at the first refusal: it takes the next way the service named, asks for another when the answer
had none left, and reports what was tried only when nothing is left to try.

### Added

- `POST /v1/playback/failed` answers the next way to play the same item, after the player reports the
  route it was handed dead, and says `exhausted` with the list of attempts when none is left.
- `/v1/resolve` carries an ordered `methods` list — one shape for DRM and non-DRM alike — and repeats
  the first method at the top level for a client that has not been updated yet.
- The add-on follows that list: the next route is handed to the player without a prompt, a later
  attempt asks `playback/failed` for what the answer did not list, and the single error message names
  every route tried, in en/ko/it.
- `backend/tests/pages.py` builds the pages the parsers are tested on, so CI stays offline without a
  single stored page in the tree.

### Changed

- The route ladder is built for every enabled lane; which source needs a proxy is decided by probes,
  never by a per-source setting (`KRSTREAM_MEDIA_PROXY_SOURCES` is gone).
- The add-on's HTTP client and its self-update fetch use `urllib` through one small transport, with no
  external module to install; `addon.xml` declares no mandatory dependency beyond `xbmc.python`.
- `docs/*/architecture.md`, `configuration.md`, `proxy-routing.md`, `troubleshooting.md`, the FAQ, both
  spike reports and the provider research log describe the probe-only transport, the ordered methods
  and the fallback, in all three languages.

### Removed

- `/v1/media`, the manifest rewriting and byte passthrough behind it, and
  `KRSTREAM_MEDIA_PROXY_MODE`. A service that must not be a proxy no longer has a switch that makes
  it one.
- `script.module.requests` from the add-on's dependencies.
- Every committed capture and the `fixtures/` directory: what the pages used to prove is recorded in
  the spike reports and the provider research log, and reproduced in code by the tests.

### Verified

- Offline, on the development box: backend suite 276 passed, add-on suite 110 passed, `ruff check`
  and `ruff format --check` clean, `mkdocs build --strict` clean, `scripts/check_no_secrets.py --all`
  clean, version 0.21.2 consistent across `addon.xml`, the repository add-on and the backend.
- The session audit for this release — clauses checked, drift found, items still open — is kept with
  the project's semantic memory rather than as a file in the tree, and the Kodi-box acceptance run is
  its first open item.

## [0.21.1] - 2026-12-01

A route was named, applied, and still the media would not open: Kodi uses two network stacks for one
stream, and only one of them had been told where to go. Its own HTTP layer reads the global proxy
settings — that is how the playlists came back through the proxy resolve named — while the player is
ffmpeg, which ignores those settings and reads `http_proxy` from the process environment. The add-on
now borrows the route in both places and gives both back from the same snapshot, which is what turns
a resolving lane into a playing one on the box.

### Fixed

- The player is told the route too. `kodiproxy` writes `http_proxy` and `https_proxy` for the process
  alongside Kodi's four global proxy settings, snapshots the environment the same way it snapshots
  the settings, and restores both — an unset variable is unset again — at the next run of the add-on.
- The add-on's own API client and its self-update catalogue fetch ignore the borrowed route
  (`trust_env = False`), so a stream's proxy never becomes the route the client browses or updates
  through.

### Changed

- `docs/*/configuration.md`, `docs/*/troubleshooting.md` and the playback tutorial, in all three
  languages, describe the two stacks, name `http_proxy` as what the player reads, and carry the
  diagnostic pair that identifies the case: a resolve that names a route, followed by
  `OpenDemuxStream - Error creating demuxer`.

### Verified

- Box, Kodi 21.3, add-on 0.21.1 installed from the zip: a same-day `dotoritv` episode (`미스틱`,
  `a497782`) resolved to a pool proxy, was handed to the player with that route, and played — demuxer
  created, video and audio threads up, `speed` 1 with the position advancing through 24 s of measured
  playback well past the first minute.
- Box, the other side of the same measurement: the identical media URL played on its own fails with
  `OpenDemuxStream - Error creating demuxer`, and the same address answers `403` to a plain client
  from the box and `200` through the proxy resolve named.
- Box, restore: after the next run of the add-on Kodi's settings read back `false` / `""` / `8080`,
  the snapshot is gone from the profile, and the bare URL fails again — nothing stayed borrowed.
- Box, menus unchanged by the fix: `Sources` lists the three enabled lanes, and a source's category
  lists 185 series with their Korean titles rendering in Kodi.

## [0.21.0] - 2026-12-01

A lane was refused because it answered nothing it claimed to answer, and the rule that refuses it is
now the same rule every lane proves itself with: a front is the source only when the page carries the
markup the adapter parses there, never because it prints the name of the lane. The lane's own front
survives the stronger rule; the shell that had been mistaken for it does not.

That left the honest half of the work. With the shell refused, the finder went looking for the lane's
real front and did not find it: the engines this service can ask without a key answered with shells,
dead twins and lookalike blogs, and Brave — the one endpoint that indexes this family properly —
refused our address with `429` for the whole session. The front itself answered our adapter with its
25 cards throughout. A lane cannot stay live in a service that cannot address it, so the community
catalogue lane is **disabled in the stack configuration**, with its return condition written in the
research log: it goes back on as soon as a search answer names a front that honours its Korean-drama
route. Nothing was deleted — adapter, captures and tests stay in the tree.

### Fixed

- A discovery marker must prove content, not the lane's name. A front that answers every path with one
  and the same shell carries the lane's slug in its own URL, so the slug alone could never tell a list
  from a shell; the community lane's rule now asks for the lane and the card markup the adapter parses
  there. Both answers are committed sanitized as fixtures, so the two shapes are tested offline.
- A listing that answers *without* the lane now forgets the front, the way a failed fetch does: a
  front serving `200` and no cards is a moved front, not an outage. Forgetting drops the remembered
  row in the SQLite file too, so a restart cannot hand the dead front back.
- `/v1/health` no longer turns into a `500` when a lane has no address yet: it reports that lane as
  `degraded` with the answers it tried in `last_error`, and the healthcheck stays honest instead of
  blocking every deploy.

### Changed

- The community catalogue lane is disabled in the deployed stack (`KRSTREAM_ADAPTERS`); its adapter,
  fixtures and parser tests remain, and `docs/*/providers.md` records the evidence for the verdict and
  the condition that re-enables it.

### Verified

- Box, three lanes still feeding: `/v1/new` returned same-day episodes for `dotoritv` (uploaded the
  same afternoon), `nunoo` and `viki` — acceptance test 3 for every enabled lane.
- Box, acceptance test 8: with the committed fixtures renamed out of reach, all three lanes polled
  live in the container (660 / 60 / 121 items seen, zero errors), and the image carries no fixtures at
  all, so nothing can be read from them at runtime.
- Box, Kodi 21.3: `Settings.SetSettingValue` answers `true` and reads back for
  `network.usehttpproxy`, `network.httpproxyserver`, `network.httpproxyport` and
  `network.httpproxytype` — the mechanism `kodiproxy` borrows — and the box's own values were restored
  afterwards.
- Box, playback route: `/v1/resolve` named a pool proxy for a same-day `dotoritv` episode, the media
  host refused the plain client with `403` and answered `200` with a real manifest through the named
  proxy, from the Docker host.

## [0.20.0] - 2026-12-01

The service stopped carrying media. `POST /v1/resolve` now answers with the source's own address and,
beside it, the proxy route that can reach it; the player fetches the stream itself through that route,
so a play costs krstream one small request instead of a whole session of segments. The old behaviour
is still there as `KRSTREAM_MEDIA_PROXY_MODE=service`, for a client that cannot be told a proxy.

The change was forced by a measurement, not by taste: 72 public proxies from the shipped lists were
asked two ways, and a plain playable URL that prefixes a proxy — `http://<proxy>/<source url>` — was
answered by exactly one candidate out of 72, while the same routes answered as real forward proxies 15
times. There is no URL that carries the proxy for the player, so the player has to be told the proxy.
The matrix is committed as `fixtures/media/2026-12-01/proxy-form-matrix.txt`.

### Added

- `proxy` and `via` in the `/v1/resolve` payload: `proxy` is `{host, port, type}` for a proxied lane
  and `null` otherwise, `via` says which route was chosen (`direct`, `proxy:sticky`, `proxy:static`,
  `proxy:pool`, `service`).
- `ProxyRouter.named_route()`: the route to hand a client — sticky first, then the operator's proxy,
  then the best pool candidate — with `Route.hint()` as the client-shaped form.
- `POST /v1/proxy_outcome` (`{host, proxy, ok, source?, reason?}`): the player's verdict on a route.
  It feeds the same pool memory the ladder uses, so a route reported to work becomes sticky for that
  host and one reported to fail is counted against it. An address the service never named is answered
  `recorded: false`, never added on a client's word.
- `KRSTREAM_MEDIA_PROXY_MODE` (`client` by default, `service` for the carried path), validated at boot.
- Four more default proxy lists, each checked live before it joined: the TheSpeedX plain list and the
  geonode `CA`, `BR` and `IN` rows, which bring the shipped defaults to nine endpoints.
- The add-on's `krstream/kodiproxy.py`: borrows Kodi's global HTTP proxy for the click, keeps the first
  snapshot of the session, and gives the box its own settings back at the next start of the add-on.
  Kodi 21 has no per-stream proxy setting, so the global one is the only place a route can be named.
- A `use_proxy` boolean in the add-on, on by default, for a household that would rather always play
  direct. Strings in `en`/`ko`/`it`.
- The add-on reports the outcome of a handed-off route (`ok` when the player started within the watch
  window, a failure with a reason when it did not), so the pool learns without the media passing here.
- `272` backend tests and `94` add-on tests, including the hand-off payload, the sticky route being
  what a second hand-off names, the service-mode fallback, the anonymised outcome report, the borrowed
  Kodi settings and their restoration, and the proxy-list defaults.

### Changed

- `ResolvedStream` carries `proxy` and `via`; nothing about the source's address is rewritten in the
  hand-off, and no credential is added to the payload.
- `docs/en|ko|it/proxy-routing.md` and `configuration.md` describe the hand-off, the mode knob and the
  outcome report instead of a service that always fetches the media.
- `.env.example` names `KRSTREAM_MEDIA_PROXY_SOURCES=dotoritv` in its example (it still said
  `primary`, a name the code no longer knows).

### Verified

- `272` backend tests and `94` add-on tests pass; `ruff check` and `ruff format --check` clean; the
  private-data scan over the tree is clean.
- Every default proxy list answered from our network when it was added; the three that 404 or 403
  during the sweep (two raw mirrors and one proxyscrape version) were not added.
- Not verified on a Kodi box this session: `Settings.SetSettingValue` was checked against the payload
  shape and the harness, and end-to-end streaming through a public proxy from Kodi could not be run —
  no SSH route to the Docker host was available. The next session's acceptance run is where the
  LibreELEC and Android boxes are checked.

## [0.19.0] - 2026-12-01

No source address is configuration any more. Every `*_BASE_URL` variable left the service —
`KRSTREAM_DOTORITV_BASE_URL`, `KRSTREAM_NUNOO_BASE_URL`, `KRSTREAM_DRAMACOOL_BASE_URL`,
`KRSTREAM_VIKI_BASE_URL`, `KRSTREAM_KIWIDISK_BASE_URL` — and every adapter now finds its own
address on the public web at runtime, the way a viewer does, so a rotating family is not an outage and
a new front needs no edit and no restart. `KRSTREAM_SOURCE_HOST_TTL_MINUTES` replaces them: it says
how long a proved address is trusted (six hours by default, fifteen minutes at the floor).

The sources are also called by their own names. The borrowed stage names are gone from the code, the
database, the environment and the docs: `dotoritv` (the YouPHPTube lane), `nunoo` (the rotating
mirror family), `dramacool` (the catalogue lane), `viki` (browse and search only) and `kiwidisk`
(parked). Migration `0004_rename_sources.sql` renames in place, so an existing catalogue keeps its
rows, its series, its first-seen timestamps and its polling history instead of being re-polled.

Discovery itself was probed live from our network before it was trusted, and the probing changed it.
Brave answers `429` on a shared address, Bing answers `200` but hides every result URL inside a base64
redirect of its own, Naver answers `200` with a full Korean result page, and Mojeek answers `200` with
a JavaScript challenge whose only links are its own social accounts — which is how the first live run
produced junk candidates. So the search is now asked in order across four keyless engines, the
redirect-wrapped answers are decoded, one hop into the result pages is allowed (a Korean address list
names the front, a search answer does not), and a search that found nothing is not repeated on every
poll.

### Added

- `krstream/discovery.py`: one rule per lane — the queries to run and the marker that proves a
  candidate (a YouPHPTube footer on `/`, the browse grid on `/all/program_list.php`, the Korean-drama
  genre page) — candidate ranking with the family's own name first, a blocklist of hosts that are
  never a source, proof by fetching the probe path over HTTPS then HTTP, a hop into the top result
  pages, base64 redirect decoding, a per-lane back-off after a fruitless search, and the proved
  address remembered in the database.
- Migration `0005_source_hosts.sql`: the `source_hosts` table, so a restart reuses the address it
  already proved instead of paying for another search.
- `/v1/health` reports `sources`: per lane, the address in use, where it came from (`discovery`,
  `database` or `platform`), when it was last proved, the queries and probe of its rule, plus the
  discovery statistics. It never triggers a search — a health check stays cheap and offline.
- `KRSTREAM_SOURCE_HOST_TTL_MINUTES`, floored at `15`, defaulting to `360`.
- `backend/tests/test_discovery.py`: ranking, marker rejection, impersonators, the HTTP fallback, the
  cache and its expiry, reuse across a restart, invalidation, refused searches, the redirect
  decoding, the hop and its budget, and the back-off after a fruitless search.
- Two tests on `/v1/health` that hold the new `sources` payload: a lane that has never been addressed,
  one addressed by discovery today, and one read back from the file.

### Changed

- `SourceAdapter.base_url` is a property over a host resolver instead of a stored string;
  `platform_url` marks the two lanes with one canonical address (the Viki API, the parked kiwidisk
  stub). A failed fetch forgets the front, so the next request discovers again.
- Adapter modules, fixtures, tests, registry entries, database rows and every doc page carry the
  sources' own names.
- The spike reports are `docs/en/spike-dotoritv.md` and `docs/en/spike-nunoo.md` (and their `ko`/`it`
  counterparts), with the navigation updated.

### Removed

- Every `*_BASE_URL` setting, from the service, `.env.example`, `scripts/deploy.sh`, CI and the docs.
  The boot no longer refuses to start because an adapter has no address: an address that cannot be
  discovered is reported on `/v1/health` and retried, not guessed.

### Verified

- `262` backend tests and `79` add-on tests pass; `ruff check` and `ruff format --check` clean; the
  private-data scan over the tree is clean.
- Discovery run live from our network with the shipped rules: all three lanes proved a front — the
  YouPHPTube instance on `/`, the rotating family on `/all/program_list.php`, the catalogue lane on
  its Korean-drama page — each address coming out of a search and none out of configuration. The
  family's front had moved since the previous session recorded it.
- Not verified on the Docker host this session: the image carrying this change is published by the
  pipeline, and the next session's acceptance run is where the stack is checked again.

## [0.18.1] - 2026-12-01

The settings screen is back on a fresh install. 0.18.0 shipped `resources/settings.xml` as categories
hanging directly under `<settings version="2">`, with `type="text"`, `default` as an attribute and
`format="url"` on the edit control. Kodi 21 reads a settings file as `section` → `category` → `group` →
`setting`, knows only `boolean`/`integer`/`number`/`string` as add-on types, accepts
`string`/`integer`/`number`/`ip`/`md5`/`urlencoded` as an edit format, and takes the default from a
`<default>` element; a setting it cannot read is dropped without stopping, so the add-on loaded no
settings at all — no Configure screen, and every lookup logged
`requested setting (backend_url) was not found`. With the section and readable settings, a fresh install of
the published zip on Kodi 21.3 on the target box — no settings file in
`userdata/addon_data/plugin.video.krstream/` — opens the settings window: four tabs, the backend field, the
masked token field, both spinners at their defaults and the language list with its four options. With
nothing configured the add-on lists its menu and says the endpoint is unset, and a settings file written in
Kodi's own format is read back as live categories and a Korean search, with no lookup warning in the log.
Typing into the settings dialog is Kodi's own path and JSON-RPC does not reach it (its text lands in a
keyboard the add-on opens itself, where Korean input did arrive), so the shape of the file is what the new
test holds.

The published repository path is browsable again. GitHub Pages answers `PROPFIND` with `405`, so Kodi
read `/repo/index.html` as an Apache-style directory index and kept only anchors whose text equals
their target; the page linked file names at `<add-on>/<zip>`, so every entry was discarded and the
source looked empty on Android and Android TV. The listing now carries one anchor per entry, folders
with a trailing slash and a page of the same shape inside each add-on folder. Verified on Kodi 21.3 on
the target box, reading the deployed page: the source lists the two add-on folders plus `addons.xml`
and `addons.xml.md5`, and each folder lists its zip.

### Fixed

- `resources/settings.xml` in the shape Kodi 21 reads: one `<section>` holding the four categories, a
  `<level>` and a `<default>` element per setting, `type="string"` where it said `text`, `format="string"`
  on the edit controls, and `backend_url` / `api_token` defaulting to empty with `<allowempty>true</allowempty>`
  so a fresh install opens the settings screen instead of silently loading nothing.
- `addon/tests/test_settings_xml.py`: the file is now held to Kodi's own rules — sections first, unique
  ids, a known type and control format per setting, a `<default>` element of the right kind, numeric
  labels that all three catalogues ship, and every id the code reads declared here.
- `configuration.md` and `troubleshooting.md` in all three languages: the settings table lists the ids
  that exist (`page_size`, `self_update`, not the two that were never shipped), and the troubleshooting
  table names the no-Configure symptom, its cause and the release that fixes it.
- `scripts/build_kodi_repo.py`: the repository index is built to the rule Kodi's directory reader
  applies (text equals target, folders end with `/`), each add-on folder gets its own listing page, and
  a rebuild into the same tree drops the previous release's zip instead of leaving it beside the new one.
- `addon/tests/test_kodi_repo.py`: the index is now checked with a copy of Kodi's own anchor rules —
  the root lists exactly the two add-on folders plus `addons.xml` and `addons.xml.md5`, each folder
  lists exactly its zip — alongside the existing test that every link points at a file that exists.
- `install-from-repository.md` in all three languages: the source must be added as `<None>` with the
  full address ending in `/`, which is what Kodi glues each link to — without the slash the same four
  entries appear but cannot be opened; the troubleshooting section names the symptoms (nothing listed,
  no add-on folder, folders that do not open, a box still showing the old page) and the fix.
- `addon/tests/conftest.py`: the answer to the launch update check now comes from the harness, so a
  test that walks a menu does not ask the published repository what is current and does not unpack an
  answer into the working tree. The suite reports the same 79 results with the network open and shut.

## [0.18.0] - 2026-12-01

The add-on updates itself at launch. Everything below was measured on Kodi 21.3 on the target box
during this session's spike — including the parts of Kodi's own installer that do not work from a
plugin — so the mechanism is the one the box showed, not the one the documentation promises.

### Added

- `selfupdate`: when the add-on is opened and the published catalogue lists a newer version, it
  downloads that zip over HTTPS, replaces its own files, clears stale bytecode and asks Kodi to rescan
  local add-ons; the running Kodi reports the new version about a second later. At most one request per
  six hours, no dialog, no Kodi setting touched, one notification on success. A package that does not
  validate (a path outside the add-on, another add-on's tree, a version that disagrees with the
  catalogue) is refused, and files already replaced are restored if a write fails. The check runs after
  the menu is drawn, so it can never cost a menu; a failure is logged and not retried for six hours.
- A new **Updates** settings category with `self_update` (default on), and strings 30044-30048 in
  English, Korean and Italian.
- `docs/{en,ko,it}/self-update.md`: what the lane does, the measurements behind it, what it will not
  do, how to turn it off, and the log lines it leaves.
- The session's provider research entry in all three languages: three candidate lanes probed live from
  our network with the evidence, all parked with the reason, and the running stack re-checked (health,
  24-hour novelty counts, one resolve per primary). No candidate was promoted, so no adapter was built.

### Changed

- `install-from-repository.md` in all three languages says which updates arrive by themselves and which
  still depend on Kodi's own updater, and links the new page.

## [0.17.0] - 2026-12-01

The two things asked of this session: where to sponsor the project, and a language setting of the
add-on's own.

### Added

- Sponsor links: `.github/FUNDING.yml` for the place GitHub offers anyway, and a "Sponsor this
  project" section in the three READMEs and on the three Pages overviews, pointing at the GitHub
  sponsor page and PayPal; the site footer icons point at the same two.
- The add-on speaks its own language: a `language` setting (default `auto`) in a new Interface
  category. `auto` follows the Kodi interface language and `en`, `ko`, `it` pin it; a Kodi language
  outside the three shipped reads in English, and so does anything a catalogue is missing. Kodi
  draws the settings screen itself, in Kodi's language — everything the add-on draws (menus, labels,
  dialogs, notifications) follows the setting. Tested, rule included.

## [0.16.0] - 2026-12-01

Roadmap step 12: documentation depth — the tutorials the setup guides promised, in three languages, and
the research log's second entry. The code is untouched, so the acceptance checks re-run today are
re-readings of the live machine, reported as measured.

### Added

- Tutorials in English, Korean and Italian (`docs/{en,ko,it}/`), one page each per language and a nav
  group for each language on the documentation site: install the add-on from the zip and point it at
  the service, Korean titles on screen, playback through the service.
- `scripts/kodi-skin-font.sh` has a prose home at last: the font page explains what the script does,
  why the skin's full-Unicode fontset is the fix, and why a Hangul-only font or an OpenType file is not.
- The provider research log's second entry (`docs/{en,ko,it}/providers.md`): the instance-family twin
  search that surfaced nothing today, the official-channel candidate re-probed live (every route answers
  `302` — the signup region-gate from our exit), the community catalogue candidate re-probed live
  (`HTTP 500` to a plain client), and nunoo's family chain re-measured (browse `200`,
  program page `200`, the embed prints the media address server-side, the pull CDN `403` from our exit).
  Nothing promoted, so nothing built, per the loop's rules.

### Changed

- The add-on manifest and the repository manifest ride the release version, as they have since the
  first release that shipped a zip — so the zip attached to this release is named for it.
- One troubleshooting row in each language, for the nuance measured on the live machine: when a lane
  runs through the service, the address `/v1/resolve` hands back is the service's own `/v1` address,
  behind the same shared token as the rest of the API — the add-on sends it; a hand-typed `curl` has to
  remember to.

### Verified

- Live on the Docker host, shared code untouched: `/v1/health` green with three enabled adapters on
  staggered poll slots; `/v1/new` over the last 24 h answers 35 rows for dotoritv and 2 for the
  second (both stamped today under the day-granular rule); `dramacool` answers 0 — its newest row is
  ~17 h old, consistent with the lag committed for that lane, so no action.
- Resolve on the newest rows: dotoritv hands back the service's own media address, which
  answers `200` to a plain HTTP client when sent the token (the proxy covers that lane); the second
  primary hands back a click-time address whose byte pull `502`s — no route reaches the edge, blocked
  as reported; `dramacool` answers `501` with its recorded reason.
- The container carries no fixtures directory — only its named volume — so everything that answered
  today was parsed live (the spirit of acceptance test 8).
- `mkdocs build --strict` clean, secret scan clean (179 files), `ruff` clean; 237 backend tests and 43
  add-on tests green offline.
- The screenshot stays the OUR-UI one, verified visually this session. The box's capture pipeline works
  — JSON-RPC screenshots land where they should — but the GUI cannot be walked remotely to our add-on,
  so no synthetic captures are published.

## [0.15.0] - 2026-12-01

The nunoo source joins the service as a first-class lane. It was probed from scratch —
listing, episode list, search, player, playback from our network — before any code depended on it,
and the answers are in its own spike report; the research loop that framed it is written down too.

### Added

- `nunoo` adapter (`backend/krstream/adapters/nunoo.py`): browse and category pages, episode
  lists, search — Korean input included — and the novelty feed, parsed live from server-rendered
  HTML. The front domain belongs to a family that rotates it, so the base URL is runtime
  configuration (`KRSTREAM_NUNOO_BASE_URL`) and the platform's backend host is learned from the
  pages themselves. The source answers an anonymous client: no account, no cookie, no key.
- Playback is **reported blocked** on this network, with the measurements and the option chosen in
  the spike report: the platform's pull CDN refuses our exit and the media router's pool exits as
  well, a Korean exit on a hosting network included, so no route we can reach carries the stream.
  The lane stays enabled for browse, search and the novelty feed, and the resolver keeps answering
  at click time — nothing is baked at build.
- Day-granular stamps: the source writes full dates in its titles, and the adapter parses them as
  midnight UTC — the novelty feed treats them with that honesty.
- Committed sanitized fixtures (`fixtures/nunoo/2026-12-01/`) and thirteen parser tests that run
  offline in CI against them.
- The spike report for the nunoo source in English, Korean and Italian
  (`docs/{en,ko,it}/spike-nunoo.md`), and the first entries of the provider research log
  (`docs/{en,ko,it}/providers.md`): the candidates checked this session, the evidence for each and
  the verdicts — the platform's backend host and the family's sibling front are covered by this one
  adapter, while dotoritv's instance-family twin and the community indexers are parked with
  reasons.

### Changed

- The adapter registry publishes five lanes: `dotoritv`, `nunoo`, `viki`, `dramacool` and the
  disabled `kiwidisk` stub. Enabling `nunoo` on a host is one env line — its base URL — and the
  existing `KRSTREAM_MEDIA_PROXY_SOURCES` entry covers its media.
- The READMEs and the docs site in all three languages draw the second source in the diagram and
  list it in the sources tables; the roadmap numbering follows reality now (9 is this release,
  secondary → 10, kiwidisk → 11, documentation → 12, the media router → 13).

## [0.14.1] - 2026-12-01

The router from 0.14.0 answered the network, not the media edge's certificate: a run could walk every
route and come back with `502 no route carried the stream` while the detail line said
`certificate has expired` on each of them, and the pool paid for failures that were nobody's fault.
This release makes the ladder cheaper, honest about certificates, and careful with the one route a
media session is bound to.

### Added

- `KRSTREAM_MEDIA_TLS_VERIFY` (`auto` by default): the media lane gets a certificate policy of its
  own. `auto` verifies first, and when a route fails *because of the certificate* it records nothing
  against that proxy, remembers the host as TLS-relaxed for six hours, and restarts the ladder once
  without verification. `strict` never relaxes and reports the failure; `off` never verifies. The API
  and the catalogue fetches always verify — this touches media traffic only.
  (`backend/krstream/mediaproxy.py`, `backend/krstream/proxyrouter.py`, `backend/krstream/config.py`)
- `KRSTREAM_PROXY_PARALLEL` (default 3, 1–8): the pool is now fetched in hedged windows. Direct, the
  operator's proxy and the sticky route stay one at a time, in order, so a healthy request still costs
  exactly one attempt; only pool candidates race, best-ranked first, and the first answer closes the
  window. The losing attempts are closed, not abandoned, and are not blamed.
- A **sticky retry**: the route that owns a media session gets a second attempt before it is given up,
  and that attempt does not count against it.

### Fixed

- A media session bound to one exit address kept failing on every segment after a single stall: the
  segment was then asked from exits that never opened that session and answered `403`. The sticky
  retry keeps the session on the route that owns it.
- A route that failed on the certificate was counted as a dead proxy; the pool could empty itself for
  a problem no proxy caused.
- A whole TLS pass could be spent inside the request's deadline, so the relaxed pass never ran. Each
  pass now has its own budget and a certificate failure restarts the ladder immediately.

### Verified

- Live on the Docker host, deployed with `./scripts/deploy.sh --no-pull --build`: pool of 240 usable
  proxies, 0 banned; `/v1/resolve` hands back the service's own `/v1/media/...` address; the master
  and chunk playlists answer `200`; **6/6 segments** and **10/10 repeats** on the same session; and
  `ffmpeg -t 20` decodes 600 frames through the passthrough (acceptance test 4).
- Operator blacklist, live: an address named in `KRSTREAM_PROXY_BLACKLIST` was dropped from the pool
  (`usable` 240 → 239, sticky routes cleared), and the same episode re-resolved through a different
  route and still played 20 s in ffmpeg.
- `deploy.sh` run twice on the same host: second run applies no migration, recreates nothing that
  changed, and lands the same state (acceptance test 1).
- 224 backend tests and 43 add-on tests green offline, `ruff` clean, secret scan clean, `mkdocs build
  --strict` clean; the suite now covers certificate retry, remembered relaxed hosts, `strict` and
  `off`, the hedge (best-ranked answer wins, the unused answer is closed), `parallel=1` order, and the
  sticky retry.

## [0.14.0] - 2026-11-30

Roadmap step 12: the media router. A lane that lists but cannot play is not finished work, and the
dotoritv media edge answers some regions and refuses others. This release adds the mechanism that
makes every direct stream reachable from this network: a route ladder in front of the passthrough and
a pool of public proxies the service discovers, verifies, ranks, bans, blacklists and deletes on its
own. Nothing is baked at build time; a proxy is a runtime candidate, not a configuration constant.

### Added

- `backend/krstream/proxypool.py`: candidates and their reputation — per proxy and per (proxy, host).
  Ranking prefers a proxy that already worked for the host, then an exit in an answering region, then
  record and latency. Removal is graduated: a short ban while it fails, a retirement when it never
  answers, a blacklist entry with a TTL (24 hours by default) so a list cannot re-admit it every
  cycle, and deletion only on evidence — a retired entry older than six hours, or six checks with a
  success rate at or below 10 % and no answer for two days. A proxy that worked this morning and
  fails this afternoon is banned, not deleted.
- `backend/krstream/proxysources.py`: the discovery cycle. Five public keyless lists by default,
  both plain and JSON shapes, an SSRF guard that admits only routable IPv4 and real ports, and
  concurrent verification through a neutral endpoint that reports the proxy's exit country. A list
  that is down lowers the cycle's tally; it never stops the poll loop or the API.
- `backend/krstream/proxyrouter.py`: the ladder — direct, the operator's static proxy, the sticky
  route for the host, then the ranked pool — with a deadline per request, an attempt cap, a
  per-request exclusion set so no route is tried twice, and a loud `502` listing what was tried when
  nothing answers.
- `backend/krstream/migrations/0002_proxies.sql`, `0003_proxy_blacklist.sql`: the pool, the per-host
  memory, the discovery state and the blacklist, additive and idempotent like every other migration.
- `backend/tests/test_proxy_pool.py`, `test_proxy_sources.py`, `test_proxy_router.py`: 38 offline
  tests on injected transports and documentation addresses, including the TTL, the operator
  blacklist, the deadness judgement, the ladder fallback and the loud failure.
- `docs/en/proxy-routing.md` and its Korean and Italian translations: which proxies are usable
  (measured, not assumed), where they come from, how they are removed, every variable, and a
  troubleshooting table. The page is in the site navigation in all three languages.
- `fixtures/media/2026-11-30/proxy-answer.txt`: sanitized evidence — the direct `403`, the same URL
  through a proxy `200`, the five lists, and the checks that followed (no cookie, no account).

### Changed

- `backend/krstream/config.py`: `KRSTREAM_MEDIA_ROUTER`, the discovery cadence, list URLs, pool size,
  verify batch, probe URL and timeout, attempt and deadline budgets, ban thresholds, the blacklist
  TTL and `KRSTREAM_PROXY_BLACKLIST` — all optional, all validated at boot.
- `backend/krstream/mediaproxy.py`, `api.py`, `__main__.py`: the passthrough delegates to the router
  when one exists, `/v1/health` and `/v1/stats` report the pool (usable, banned, blacklisted,
  discovery state), and a scheduled `proxy-discovery` job runs the cycle; `--discover-once` runs one
  by hand.
- `backend/krstream/db.py`, `storage.py`: proxy, host-memory, discovery and blacklist persistence
  behind the same single connection and lock.

### Verified

- 213 backend tests pass offline; `ruff check` and `ruff format --check` are clean.
- On the development box, a live cycle read the five lists (~1 700 distinct candidates), verified a
  batch and kept the pool at its 240 cap; a real media request returned `HTTP 200` with an
  `#EXTM3U` body through the pool after the direct attempt was refused with `403`.
- The pass-through still never handles DRM, never caches, and never serves a stored file in place of
  a stream.

## [0.13.0] - 2026-11-30

Roadmap step 10: kiwidisk. The lane stays parked — that is what it was always meant to be, and this
release changes nothing about how it behaves for anybody who does not name it. What arrives is the
adapter interface implemented by a module, a stub that reads the two credential variables named by
the configuration, and a refusal that is said out loud instead of an empty list that looks like a
result. It is not sold as working, and it will not be, without an account the operator owns.

### Added

- `backend/krstream/adapters/kiwidisk.py`: the lane. It makes no request — an injected fetch is
  stored and never called — it boots disabled, and every capability the API can ask for answers the
  same plain reason. The one method that answers is the credential reader, and it answers *about*
  credentials: which variables are set, never what they hold.
- `backend/tests/test_kiwidisk_adapter.py`: 9 tests, all offline — interface completeness, registry
  membership, the default set without it, every refusal, a poll that asks the network nothing,
  credentials read from the environment and reported without their values.

### Changed

- `backend/krstream/adapters/__init__.py`, `backend/krstream/config.py`: the lane is in the registry
  and in `KNOWN_ADAPTERS`, so naming it is possible; the default build list is now the adapters that
  ship enabled, so the parked one is only ever built when somebody asks for it; naming it at boot
  asks for `KRSTREAM_KIWIDISK_BASE_URL`, like every other lane asks for its address.
- `backend/krstream/__main__.py`, `backend/krstream/poller.py`: boot registers every adapter with its
  own `enabled` flag, schedules only the enabled ones, and the poll loop skips a disabled adapter —
  so a lane named on purpose is registered disabled, is not scheduled, and reports itself as not
  running in `/v1/health`.
- `backend/tests/test_adapters.py`, `backend/tests/test_config.py`: the registry now knows four lanes
  and keeps the parked one out of the default set; the unknown-adapter test moved to a name that is
  genuinely unknown; the credential variables have a test of their own.
- Documentation in English, Korean and Italian: the sources pages say in one paragraph what the stub
  does and what it does not do, the configuration pages say that the credential variables are read
  and that nothing leaves the machine with them, and the three READMEs mark step 10 done.
- Version to 0.13.0 across backend, add-on, repository add-on and the environment template.

### Verified

- 167 backend tests and 43 add-on tests pass, all offline; the new ones cover the registry, the
  default set, the refusals, a poll that touches no network, the credential read from the
  environment, and a password that never reaches a log line.
- `ruff check` and `ruff format --check` are clean; the secret scan covers 144 files;
  `mkdocs build --strict` builds; `scripts/build_addon.py` packages the 0.13.0 zip.
- Nothing about the running stack changed for a configuration that does not name the lane: the stub is
  built only when an operator asks for it, and its behaviour was verified offline.
- Not run in this session: Kodi playback on the two boxes. The lane has no playback, and the add-on
  says so.

## [0.12.0] - 2026-11-30

Every stream of the add-on had the same symptom on this network: browsing worked, playback was
refused the moment the player asked for the media. The cause is the media host of the dotoritv source,
which answers some regions and refuses others: the identical media address is served to a plain HTTP
client in North America, Brazil and India and refused from Europe and most of Asia, whatever the
client sends. This release adds the media proxy — the operator's two environment lines — so a direct,
non-DRM stream can be routed through an address the media host answers, and it closes the three spike
questions with that evidence.

### Added

- `backend/krstream/mediaproxy.py`: the media lane. The request leaves through an `http(s)` proxy the
  operator configures, carrying the honest user agent and the headers the source's own player sends
  (its player page as `Referer`, the site as `Origin`); a playlist coming back is rewritten so every
  address in it — segment lines, `URI="…"` attributes, absolute addresses — points at this service;
  byte ranges are passed through untouched. It is not an open proxy: it only serves media addresses
  this service minted itself, remembered from resolve time.
- `POST /v1/resolve` now answers with its own address (`GET|HEAD /v1/media/<host>/<path>`) for a lane
  the operator names, so the add-on needs no change: it already hands the payload headers to the
  player, and `Authorization: Bearer <token>` is added there so the player can authenticate back.
- `.env.example`: `KRSTREAM_MEDIA_PROXY_URL` and `KRSTREAM_MEDIA_PROXY_SOURCES`, placeholders and
  comments only, both unset by default — with them unset nothing changes for anybody.
- `fixtures/dotoritv/2026-11-29/media-geo-matrix.txt` and `playlist.m3u8`: the same media address asked
  from many networks at once — a record of observations and a test input, not a source of truth.
- `backend/tests/test_media_proxy.py`: 30 tests, all offline — addressing, the rewrite, the header
  allowlist, config accept/refuse, honest identification through the proxy, resolve payloads with and
  without a proxy, streaming, ranges, HEAD, a 403 that stays a 403, a dead proxy, a host never minted.
- `addon/tests/test_plugin.py`: proof that no add-on change was needed — a proxied address is played
  from the backend with the token it asked for.

### Changed

- `backend/krstream/config.py`: the two variables, a scheme allowlist (`http`/`https`), no SOCKS, no
  placeholder values, and a proxy naming a lane that is not enabled stops the boot.
- Documentation in English, Korean and Italian: the configuration guide gains a Media proxy section and
  the new endpoint, the sources pages and the spike report state the region policy and what it means,
  the troubleshooting pages gain the "browsing works, playback fails at once" case, the architecture
  pages name the module and restate the boundary — direct streams are the only thing this service
  proxies, DRM never.

### Verified

- 154 backend tests and 43 add-on tests pass, all offline; `ruff check` and `ruff format --check` are
  clean; the secret scan covers 142 files; `mkdocs build --strict` builds.
- Live on the Docker host, code rsynced from this commit, `deploy.sh --build` run twice: the second run
  converged to the same state with no duplicate rows, `/v1/health` green.
- Live, on the Docker host and on the development box, the media address fetched from our own exit:
  refused on every edge node and on both DNS paths tested. Live, the same address asked from allowed
  networks answers 200 with the playlist — North America, Brazil, India — and refused from Europe,
  most of Asia and the content's own country.
- The proxy path end to end is proven against a stubbed upstream in tests (through the proxy, rewritten,
  ranged, guarded); on this network the only exits available today sit in refused regions, so the last
  mile — an exit in an answered region — is the operator's, and nothing in this release works without it.

## [0.11.0] - 2026-11-30

Roadmap step 9: the catalogue lane is a live adapter, not a plan. The source chosen for it is a
community site that hosts Korean content abroad and that answers an anonymous plain HTTP client — no
account of yours, no cookie, no key — so browse, search and the novelty feed are all read live. The
captures committed under `fixtures/dramacool/` are test inputs: at runtime the service talks to the
source itself.

### Added

- `backend/krstream/adapters/dramacool.py`: the lane. It answers in two shapes and the adapter uses each
  only where it is the documented door — browser pages are server-rendered HTML (genre lanes, series
  pages, episode pages), the source's own API is JSON (its feed, its taxonomy, its search endpoint). A
  series name is looked up in the source's own taxonomy, one request for the terms a response points at.
  The browse grid carries no date at all, so no row invents one: the rows the novelty feed can date
  absolutely are the ones the source's own feed stamps. A response whose shape changed raises, and
  `POST /v1/resolve` answers 501 — an episode page carries no media URL, the player container is empty
  and the bundle that fills it is obfuscated JavaScript.
- `fixtures/dramacool/2026-11-30/` and its README: seven captures (grid, feed, taxonomy, a Latin search,
  a Korean search, a series page, an episode page) plus the one asset the source refuses, sanitized —
  the source host, the CDN host, the tracking id and the source's own brand name are replaced, and
  nothing session-specific is in a committed byte.
- `backend/tests/test_secondary_adapter.py`: 21 tests, all offline — addressing, the grid, the JSON feed,
  the taxonomy lookup, the episode block, one identity across two responses, search in Latin and in
  Korean, the loud refusals, the poll loop with no duplicates, and the API end to end.

### Changed

- `backend/krstream/adapters/__init__.py`, `backend/krstream/config.py`, `.env.example`: the lane is
  registered, `KNOWN_ADAPTERS` is `dotoritv`, `viki`, `dramacool`, and enabling it requires
  `KRSTREAM_DRAMACOOL_BASE_URL`, documented with a placeholder only.
- `backend/tests/test_adapters.py`, `backend/tests/test_config.py`, `backend/tests/conftest.py`: the
  registry now knows three lanes, the new variable has its two config cases, and the captures have
  fixtures of their own.
- Documentation: the three sources pages say what this lane does, what it refuses and why; the three
  configuration pages document the new variable; the three READMEs and the three index pages mark step 9
  done.
- The version is 0.11.0 for the backend, the add-on and the repository, so a release carries one number.

### Verified

- Live, on the Docker host over SSH and on the development box, with the committed captures renamed
  away so nothing could be read from them: the browse grid parsed 25 rows live, its own JSON feed
  parsed 40 rows live, the taxonomy lookup named the series a row points at, a Latin query came back
  from the source with 20 hits and the Korean one with an honest empty list, and `resolve` refused
  loudly — the parser reads the source, not the file.
- On the host itself, `deploy.sh` run three times: the first poll landed rows in SQLite and the second
  and third added none, `/v1/health` stayed green with both lanes reporting a closed breaker, and
  `/v1/new` and `/v1/search` answered from the database exactly as documented, `resolve` at 501.
- Offline gates, run separately and green: `pytest backend/tests` (124), `pytest addon/tests` (42),
  `ruff check`, `ruff format --check`, the secret scan (138 files), `mkdocs build --strict`, and the
  changelog extractor on this section.
- Not exercised this session: Kodi playback on the two boxes. This lane has no playback, and the
  add-on shows it as such.

## [0.10.0] - 2026-11-30

The image is published, not hand-built. A workflow builds the backend image and pushes it, and the stack
on the Docker host runs that published image: what runs is what the pipeline produced, so a source change
rebuilds everything and a stale hand-made file is never the truth.

### Added

- `.github/workflows/image.yml`: the only workflow that publishes a container image. A push to the default
  branch publishes the floating tag `latest`; a version tag publishes `v0.10.0`, `0.10.0`, `0.10` and `0`
  and moves `latest` to it; a manual run can rebuild any commit. A build refuses to publish when the tag
  does not match the version the code reports, login uses the repository secrets `DOCKERHUB_USERNAME` and
  `DOCKERHUB_TOKEN`, and no credential is written into a committed file. Both `linux/amd64` and
  `linux/arm64` are published, with the runner's own layer cache.

### Changed

- `docker-compose.yml`: the service runs the published image `blastbeng/krstream:latest`; `KRSTREAM_IMAGE`
  pins a version, and the `build:` section stays for a local build on request.
- `scripts/deploy.sh`: pulls the published image by default, builds locally with `--build`, and with
  `--skip-build` reuses what the host already has. `KRSTREAM_IMAGE` is validated and, when the operator
  set one, written to the stack-local `.env`, so the systemd unit sees the same reference the script used.
- `.github/workflows/ci.yml`: the build job is labelled for what it is — built and smoke-tested, never
  pushed.
- Documentation: the three quick starts, the three configuration pages, the three contributing pages, the
  three READMEs and the three site index pages now say where the image comes from, and `.env.example`
  documents `KRSTREAM_IMAGE` with a placeholder only.
- The version is 0.10.0 for the backend, the add-on and the repository, so a release carries one number.

### Verified

- Offline: `pytest backend/tests` (100) and `pytest addon/tests` (42) run separately and green;
  `ruff check` and `ruff format --check` clean; the secret scan (127 files) clean;
  `mkdocs build --strict` clean; `sh -n` and `bash -n` on `scripts/deploy.sh` clean;
  `docker compose config` resolves the service to the published image.
- Live on GitHub after the push, outside CI as always: the workflow built the image on the pushed commit,
  the guard step matched the tag against the version in the code, and the floating tag was published.
- On the Docker host: `deploy.sh` pulled the published image, the container runs the published tag, the
  health endpoint is green and a second run left the same state.
- Not exercised this session: Kodi playback on the two boxes. Nothing in the add-on changed but its version.

## [0.9.0] - 2026-11-30

Roadmap step 8: the Viki lane is running code, not a plan. The adapter asks the third-party public API
live — four browse lanes, a search that takes Korean input, and the novelty feed — and refuses playback
loudly, because playback on that source stays with the community add-on already on the box. What is
committed this release as captures are test inputs: at runtime the service talks to the API itself.

### Added

- `backend/krstream/adapters/viki.py`: the `viki` adapter. Four browse lanes — drama, variety, films
  and the recent order the API gives by itself — served through the search endpoint, because that is the
  endpoint which answers an anonymous client; a JSON parser that reads a body already in memory, so it
  can be exercised offline; and the public client values published in the community add-on's source,
  treated as what they are: client identifiers, not user credentials, and not secrets.
- Signing: `HMAC-SHA1(secret, "<path>?<sorted query>&t=<timestamp>")`, with `t` and the signature sent in
  the query string because the shared HTTP client this adapter is given sends no extra headers. On
  2026-11-30 the API returned the same payload with a correct signature, with a deliberately broken one
  and with none at all, so the lane signs because the published scheme says to and does not depend on
  being checked.
- `fixtures/viki/2026-11-30/`: six sanitized captures — four browse responses (one of them the same
  endpoint asked in Korean), the recent order, and one series' episodes — with hosts replaced by names in
  the reserved `.invalid` zone, titles and descriptions replaced by placeholders, authors and genres
  renamed, and no session data of any kind. `fixtures/viki/README.md` documents each capture, the
  sanitization, and how many items the parser is expected to read out of each.
- `backend/tests/test_viki_adapter.py`: twenty offline tests — signature equality, a Korean query reaching
  the signed string percent-encoded, the title language preference, full normalization of a capture,
  blocked rows not offered, episodes named from their parent, the recent order preserved, live requests
  verified through a recording fetcher, playback refused, and a shape change reported loudly.

### Changed

- The registry now ships two adapters (`dotoritv`, `viki`); `config.py` accepts `viki` by name and
  requires `KRSTREAM_VIKI_BASE_URL` when it is enabled, so the real host stays out of the repository, and
  `.env.example` documents the new variable with a placeholder only.
- A resolve on this lane answers 501 end to end: the adapter refuses to resolve, the API maps that refusal
  to 501, and a test asserts the answer instead of a silent empty result.
- The version is 0.9.0 for the backend, the add-on and the repository, so a release carries one number.
- Documentation synced in the three languages — sources, configuration, architecture, roadmap tables,
  troubleshooting and the three READMEs — including the honest note that the public client id lives in the
  adapter module and not in the secrets file.

### Verified

- Offline: `pytest backend/tests` (100) and `pytest addon/tests` (42) run separately and green;
  `ruff check` and `ruff format --check` clean; the secret scan (126 files) clean;
  `mkdocs build --strict` clean.
- Live from this network on 2026-11-30, outside CI as always: the browse endpoints answer an anonymous
  client, the signature is not checked on them, `sort=` is ignored on both endpoints, and a query typed in
  Korean is answered.
- Not run this session: the stack on the Docker host with the lane enabled, which needs the operator's
  base URL in the environment file. No add-on change was needed — the thin client already groups by
  source, so a second adapter is a settings change.

## [0.8.0] - 2026-11-30

The Pages path `/krstream/repo` is now a Kodi add-on repository, so Kodi can install the add-on from it
and check for a newer version on its own. Nothing binary is committed: the folder is generated by CI
from the same sources the tests run against, and it is served by Pages, so it always carries what
`main` published.

### Added

- `scripts/build_kodi_repo.py`: a deterministic, offline generator — it packages both add-ons, writes the
  catalogue `addons.xml` with its `.md5` (Kodi refuses a repository it cannot verify), drops each zip
  under `<addon-id>/<id>-<version>.zip`, and generates the `index.html` link page, because Pages does
  not render directory listings. Two runs on the same input produce byte-identical output: fixed zip
  timestamps, entries in sorted order.
- `addon/repository.krstream/addon.xml`: the repository add-on — Kodi only lists other add-ons when a
  repository add-on points its `<info>`, `<checksum>` and `<datadir zip="true">` at the published path.
  A plain file-manager source can install a zip but never offers to update it.
- `addon/tests/test_kodi_repo.py`: six offline tests — the two add-ons must be on the same release, the
  layout and the declared assets must match, the checksum file must equal the md5 of the catalogue, the
  catalogue must be sorted by id, the manifest URLs must be the published path, and every link on the
  generated page must point at a file the generator actually wrote. 42 add-on tests in total.
- `docs/en/install-from-repository.md` (+ `docs/ko/`, `docs/it/`): a guide in three languages — adding
  the source, installing through it, allowing automatic updates, and what to check when the repository
  answers empty.

### Changed

- The version is 0.8.0 for the backend, the add-on and the zips, so a release carries one number.
- `.github/workflows/pages.yml`: builds `site/repo/` from the generator right before the Pages artefact
  is uploaded, and checks the checksum against the catalogue as part of the build.
- Cross-links added in the three languages: the install and quick-start pages, the FAQ, and the READMEs
  now point at the repository guide.
- The three READMEs now lead with a plain link to the documentation site, so the guides are findable from
  the first screen.

### Verified

- Offline: two generator runs byte-identical; `pytest addon/tests` (42) and `pytest backend/tests` (77)
  run separately and green; `ruff check` and `ruff format --check` clean; the secret scan (117 files)
  clean; `mkdocs build --strict` clean.
- On GitHub: `ci` and `pages` green on the pushed commit; the published `addons.xml`, its `.md5`, the
  zips and the link page fetched over HTTPS, checksum matching.
- On the real Kodi 21 box: `repository.krstream` installed from the published zip, and the update check
  run as the box runs it — catalogue fetched over HTTPS, md5 verified against the published checksum,
  and `plugin.video.krstream` listed at 0.8.0 against the 0.7.0 installed there, so an update is offered;
  both zips download from the Pages path on the box. Not re-run: the install of the plugin itself through
  Kodi's menu, a UI step.

## [0.7.0] - 2026-11-30

Roadmap step 7: search, the "new" feed cursor, and the strings in three languages. The novelty feed now
follows what the source published, not what the poller happened to notice first.

### Changed

- `backend/krstream/db.py`: `list_new()` checks the cursor against the publish time the parser reads from
  the source, and sorts by it, so the feed starts with what the source itself calls new. `first_seen_at`
  stays the discovery record it was. An item whose publish time the parser could not read is stored but
  stays out of the feed; the menus that can show it — categories, series, search — still do.
- The version is 0.7.0 for the backend, the add-on and the zip, so a release carries one number; the tests
  that assert it now read it from the package instead of repeating it.

### Added

- `addon/tests/test_package.py`: two offline guards — the add-on strings exist in en/ko/it with the same
  `msgctxt` set in all three, English as the source language, Korean and Italian fully translated, most
  Korean strings carrying Hangul; and every English docs page has Korean and Italian twins with a language
  switcher.
- `docs/en/spike-dotoritv.md` (+ `docs/ko/`, `docs/it/`): the search probes in a table and the
  headless-browser evidence — the source answers a text query only to a browser, so `/v1/search` answers
  from the stored catalogue that live polling fills.
- The same wording in the READMEs and in the docs (en/ko/it): what the novelty feed compares against, and
  why search is served from the catalogue.

### Verified

- Offline: `ruff check`, `ruff format --check`, the secret scan (111 files) and both suites — 77 backend
  tests, 36 add-on tests, no socket opened; `mkdocs build --strict` is clean.
- On the real Docker host: `scripts/deploy.sh` run twice leaves the same state — 660 items, 296 series,
  migrations "already up to date", no duplicates, no manual step. `/v1/health` is green, breaker closed,
  the poll loop running.
- On the real box, through the API: a cursor 24 h ago answers 44 items, the newest published 17 h ago, no
  paid plan; the default week cursor answers 200, ordered by publish time; a cursor set to today answers
  0; Korean input in `/v1/search` (`테이블`) still answers 12 items.
- On the real Kodi 21 box, through the installed 0.7.0 zip over JSON-RPC: the menu labels are Italian while
  the UI is Italian and Korean after switching the UI to Korean, both read from the add-on's own strings;
  the new feed lists items on a first visit and answers empty on the second, because the cursor the add-on
  wrote is now; Korean titles render through the add-on.

## [0.6.0] - 2026-11-30

Roadmap step 6: playback. A click in the add-on now reaches the player. A direct stream is handed over
with the conditions the source asked for; a DRM answer is handed to `inputstream.adaptive`, which asks
for the licence itself. Nothing is proxied and no URL is baked at build time.

### Added

- `resources/lib/krstream/plugin.py`: the DRM branch. The click sets what `inputstream.adaptive` needs —
  the manifest type (the payload decides, the extension is the fallback), the key system, the licence key
  in the `<licence url>|<headers>|R{SSM}|` form, the stream headers — and turns content lookup off so
  the player takes the URL as given. A DRM answer without a licence address, or with no way to tell what
  kind of manifest it is, is refused with an explicit message instead of failing inside the player.
- `resources/lib/krstream/plugin.py`: the subtitles the backend lists are attached to the played item.
- `backend/krstream/adapters/dotoritv.py`: `media_headers()` returns the conditions the source's own
  player sends with a media URL — the player page as `Referer`, the site as `Origin`. The code does not
  claim these change anything for our network, where the media edge answers `403`.
- `addon/tests/`: four new offline tests (34 in total) covering the direct, DRM, incomplete-DRM and
  subtitle branches; the test that used to assert a refusal for DRM now asserts a refusal for a DRM
  answer without a licence address.

### Changed

- String 30029 says what it actually reports — a DRM answer with no licence address — in en/ko/it; the
  old text said the add-on cannot play DRM, which is no longer true.
- Version 0.6.0 for the backend, the add-on and the zip, so a release carries one number.

### Verified

- `ruff check`, `ruff format --check`, the secret scan and both suites pass offline: 76 backend tests,
  34 add-on tests, no socket opened. `scripts/build_addon.py` builds the 0.6.0 zip.
- On the real Docker host: `scripts/deploy.sh` run twice leaves the same state — migrations report "already
  up to date", 660 items across 296 series before and after, no duplicates, no manual step.
- `/v1/health` is green with the poll loop running, and the rows survived the container recreation.
- `/v1/new?since=<24 h ago>` answers: `파이널 테이블` episode 12, published 15 hours earlier, no paid plan.
- On the real Kodi 21 box, through the installed add-on: browse shows Korean labels, and play resolves the
  click and logs the hand-over (`resolve ok … direct`) with the conditions attached — the source's media
  edge then answers `403`, exactly as the spike report documents; one edge node's certificate has also
  expired since the spike.
- Kodi's player on that box played a directly reachable HTTPS stream for over 30 s at normal speed, using
  the `url|Header=value` recipe this add-on produces.
- The DRM hand-over is covered by offline tests on this box: no Widevine CDM is installed here, and no
  adapter returns a DRM answer yet (roadmap step 8).

## [0.5.1] - 2026-11-30

Follow-up to roadmap step 5: the add-on icon, the add-on description and the skin font.

### Changed

- Add-on icon: replaced with a Korean design — a Korean-red disc with a white Hangul syllable on a
  dark ground — checked to stay legible down to 64 px.
- Add-on summary and description in en/ko/it rewritten as plain user-facing text: what the menus do,
  and that a krstream backend has to be running on the local network.
- `scripts/kodi-hangul-font.sh` is now `scripts/kodi-skin-font.sh`, and it selects the fontset Estuary
  already ships for non-Latin text instead of installing one: the fontset the UI calls "Arial based"
  points at Kodi's own full-Unicode font, which draws Hangul *and* the punctuation the Noto Sans KR
  build lacks — the skin's sort footer separates its fields with `∙` (U+2219), and that was the box
  next to "Sort by". `--remove-legacy-skin-copy` deletes the user skin copy the previous approach left
  behind on a box.
- Docs in en/ko/it: the Korean-font section rewritten around that built-in fontset — the `.ttf` and
  static-weight notes stay as advice for anyone who installs a font by hand — and the site screenshot
  refreshed with a capture taken on the box after the change.
- Version 0.5.1 for the add-on, the backend and the zip, so a release carries one number.

Nothing else moves: menus, API calls and tests are those of 0.5.0.

## [0.5.0] - 2026-11-29

Roadmap step 5: the Kodi add-on. `plugin.video.krstream` is a thin client for the `/v1` API —
settings, menus, live listings, search and the novelty cursor — packaged as one installable zip for
Kodi 21 on LibreELEC and Android. Playback (direct first, then DRM passthrough) is step 6.

### Added

- `addon/plugin.video.krstream/`: add-on metadata (`xbmc.python 3.0.0`, `script.module.requests`),
  Kodi 21 settings (`backend_url`, `api_token`, `cache_ttl`, `page_size`), en_gb / ko_kr / it_it
  strings, an icon, and a `default.py` that puts `resources/lib` on `sys.path`.
- `resources/lib/krstream/api.py`: one HTTP client with a TTL cache, a token that never reaches the
  log, and error kinds (`not-configured`, `unreachable`, `unauthorized`, `busy`, `http`,
  `bad-response`) mapped to localized messages.
- `resources/lib/krstream/plugin.py`: routing for the new feed, categories, series, episodes,
  search, sources, settings and play. `is_direct` streams are handed to Kodi with their headers; a
  DRM answer is refused with an explicit message until step 6.
- `resources/lib/krstream/state.py` and `views.py`: the "new since last visit" cursor in the add-on
  profile, and pure row mapping that can be tested without Kodi.
- `addon/tests/`: 30 offline tests with stubbed `xbmc*` modules and a fake API; no socket is opened.
- `scripts/build_addon.py`: deterministic zip (`dist/plugin.video.krstream-<version>.zip`) that
  refuses a version mismatch and never ships tests or `__pycache__`.
- `scripts/kodi-hangul-font.sh`: host-side fix for Korean labels, which Estuary draws as empty boxes
  because its Noto Sans build has no Hangul. It installs a user copy of the skin that uses Noto Sans
  KR and keeps the stock look.
- CI: an `addon` job runs the add-on tests, builds the zip and uploads it as an artifact; the release
  workflow attaches that zip to the release.

### Changed

- `scripts/deploy.sh` is POSIX `sh` because the target host has busybox ash: it locates Docker under
  the LibreELEC add-on paths, survives a busybox `stat`, and writes the stack-local `.env` that the
  systemd unit needs to interpolate `KRSTREAM_ENV_FILE`.
- The backend reports version `0.5.0`, so a release has one number across API, add-on and zip.
- Docs, README and changelog in en/ko/it now describe the add-on flow, the host-side font fix, the
  per-stack configuration directory convention, and show a screenshot of our own UI.

### Fixed

- Korean titles no longer depend on a font pack being installed: the documented fix was verified on
  Kodi 21.3, including the trap that an `.otf` skin font is opened silently and renders no glyphs at
  all, while the same family as `.ttf` works.

## [0.4.0] - 2026-11-29

Roadmap step 4: the backend is a running service. One container polls the dotoritv source on a
twelve-minute cadence, stores what it finds in SQLite, and serves the documented `/v1` API behind a
single shared token. There is still no add-on: step 5 is next.

### Added

- `backend/krstream/config.py`: every environment variable is read and validated once. A missing
  token, a placeholder, a cadence under ten minutes, an unknown adapter or an enabled adapter without
  a base URL stops the boot with an error that names the variable.
- `backend/krstream/httpclient.py`: conditional GET (`If-None-Match` / `If-Modified-Since`), a TTL
  page cache, per-URL single flight, one retry with backoff, a per-host circuit breaker with a
  doubling cool-down and an honest `User-Agent`. The transport is injectable, so tests never open a
  socket.
- `backend/krstream/poller.py`: one job per adapter. Every category is fetched and upserted; a failed
  category is recorded while the successful ones are kept, and an adapter with no successful category
  is never marked healthy.
- `backend/krstream/storage.py`: one SQLite connection behind a lock, migrations at start-up, WAL,
  and a size report that includes the write-ahead log.
- `backend/krstream/api.py`: `/v1/health` (open, no catalogue data), `/v1/categories`,
  `/v1/series`, `/v1/series/{id}/episodes`, `/v1/new?since=&source=`, `/v1/search?q=` with Korean
  input, `POST /v1/resolve` and `/v1/stats`, all behind `Authorization: Bearer`. Resolve answers
  `502` when the source fails and `503` with `Retry-After` when the breaker is open; successful
  answers are cached for `KRSTREAM_RESOLVE_CACHE_SECONDS`.
- `backend/krstream/__main__.py`: logging with URL redaction, APScheduler with one interval job per
  adapter (60 s jitter, immediate first run) and uvicorn. `--migrate-only` and `--poll-once` modes for
  operators and verification.
- `backend/Dockerfile` (python:3.12-slim, non-root uid 10001), `docker-compose.yml` (named volume,
  `cap_drop: ALL`, `no-new-privileges`, tmpfs `/tmp`, log rotation), pinned
  `backend/requirements.txt` and `backend/.dockerignore`.
- `scripts/deploy.sh`: idempotent pull → build → migrate → start → health → first-poll verification,
  with a lock file, `KEY=VALUE` parsing that never evaluates the secrets file, automatic mode 600 on
  that file, an optional `docker-compose@<name>.service` restart, no prompt and no destructive step.
- Forty new offline tests (76 in total): configuration validation, cache and conditional GET, retry,
  breaker opening and recovery, poll idempotency including a concurrent poll, partial and total
  source failures, the token guard, Korean search, resolve caching and the CLI modes.

### Changed

- `requirements-dev.txt` installs the runtime pins from `backend/requirements.txt`, uvicorn
  included, so a local or CI test run exercises the versions that ship.
- `.env.example` now matches the code: `KRSTREAM_ADAPTERS=dotoritv`, the request timeout and breaker
  knobs, no inline comments after values, and the deploy-time variables documented.
- The `dotoritv` parser ignores placeholder thumbnails instead of storing them as posters.
- `/v1/health` reports `status: ok|degraded`; degraded means a redacted error or an open breaker, and
  the API keeps serving the stored catalogue.
- README, the documentation site and the status tables in English, Korean and Italian describe step 4
  as built and name step 5 as next.

### Verified

- `ruff check`, `ruff format --check` and `python -m pytest -q` pass (76 tests) with no network access.
- The image was built with Docker 29 and run against the live dotoritv source: one poll stored 660
  items for 296 series, `/v1/health` answered `ok`, `/v1/stats` reported `categories_ok: 5`, and
  `--poll-once` reported `new: 0` on the same rows when re-upserted.
- `/v1/new?since=<24 h ago>` returned items, 44 stored items were published in the last 24 hours, and
  a Korean search for `테이블` returned the live series.
- `POST /v1/resolve` on a live item returned the HLS URL, cached it for the configured TTL and never
  served it past `expires_at`. Playback from this network is unchanged: the media host answers `403`
  for the manifest to both `curl` and `ffprobe`, exactly as the spike report documents.
- Restarting the container against the same volume kept all 660 items. With the source address made
  unreachable on purpose, the poll failed, the breaker opened, `/v1/health` answered `degraded`, and
  the process kept serving reads instead of crash-looping.
- `docker compose config` accepts the committed compose file with the secrets path injected, and
  `scripts/deploy.sh` passes `bash -n`.

## [0.3.0] - 2026-11-29

Roadmap step 3: the backend core. The adapter contract, the SQLite schema with additive migrations
and the dotoritv source parser now exist and are exercised by thirty-six offline tests. There is no
HTTP server, no poll loop and no container yet — those are step 4.

### Added

- `backend/krstream/`, a standard-library-only core: `htmltree.py` (a small read-only HTML tree on
  `html.parser`), `models.py` (normalized `ContentItem` and `ResolvedStream`), `adapters/base.py`
  (the `SourceAdapter` contract with injected `fetch`), `adapters/dotoritv.py` (the parser and the
  click-time player path) and `db.py` (storage).
- `backend/krstream/migrations/0001_initial.sql`, applied in file-name order and recorded in
  `schema_migrations`: `series`, `items`, `adapters`, unique on `(source, source_id)`.
  `first_seen_at` is written once, `last_seen_at` on every poll, and both the raw relative
  timestamp and the absolute value derived from it are stored.
- `backend/krstream/adapters/dotoritv.py` reads the server-rendered grid (title, episode number,
  thumbnail, date badge, relative upload time, channel), builds the player path at click time and
  extracts the media URL from the player page. A page whose shape changed raises `SourceGone`
  instead of returning an empty list.
- Thirty-six tests in `backend/tests/`: the HTML tree, the grid parser against the committed
  capture, Korean titles, relative-time variants, the player page, the adapter registry, migration
  idempotency, a repeated poll that inserts nothing, the novelty query, and a database that
  survives closing and reopening the file.

### Changed

- The committed captures under `fixtures/dotoritv/2026-11-29/` are now fully sanitized: the
  third-party host and brand became `source.invalid` / "Primary Source", uploader names became
  `channelNN`, and the analytics id, ad-unit account id and theme name were neutralized. The
  capture README documents each replacement.

### Verified

- `ruff check`, `ruff format --check` and `python -m pytest -q` pass (36 tests), and
  `scripts/check_no_secrets.py --all` passes on the working tree.
- The same parser was run by hand against the live category pages from the development machine:
  drama 180 items, variety 180, news 180, movie 60, golf 60, with 44 items stamped same-day
  ("오늘"); a live player page returned the HLS playlist URL, as the spike reported. Nothing was
  served from a committed capture, which is what the new regression test asserts.
- Playback itself is unchanged from the spike: the media host still refuses this network for every
  path under its media prefix, so the `dotoritv` adapter remains listing and novelty until that gate is
  explained.

## [0.2.0] - 2026-11-29

Roadmap step 2: repository skeleton, continuous integration and the trilingual documentation site.
Still no runtime code — the backend arrives with step 3, the container and `deploy.sh` with step 4,
the add-on with step 5.

### Added

- Repository skeleton: `LICENSE` (MIT), `.editorconfig`, a `.gitignore` that covers secrets,
  runtime data and build output, `.env.example` with placeholders only, and the `backend/`,
  `addon/`, `scripts/`, `fixtures/` and `docs/` layout the roadmap refers to.
- `README.md` in English (default) plus `README.ko.md` and `README.it.md`, each with the
  architecture diagram, the honest roadmap status table, the quick-start flow, the source table and
  the language switcher.
- `CONTRIBUTING.md` in English, Korean and Italian, and the long form under `docs/<lang>/contributing.md`.
- This changelog in Korean (`CHANGELOG.ko.md`) and Italian (`CHANGELOG.it.md`), kept in step with the
  English text.
- Documentation site for GitHub Pages (`mkdocs.yml` plus `requirements-docs.txt`), English / Korean /
  Italian navigation and eleven pages per language: overview, quick start, add-on install,
  configuration, architecture, sources and adapters, troubleshooting, FAQ, contributing, license and
  the step 1 spike report.
- GitHub Actions:
  - `ci.yml` — repository hygiene, `ruff check` and `ruff format --check`, offline unit and fixture
    tests (skipped until the backend exists), strict documentation build, and a backend image build
    that activates when `backend/Dockerfile` appears;
  - `pages.yml` — builds the documentation site, refuses private data in the published artefact and
    deploys to GitHub Pages;
  - `release.yml` — `workflow_dispatch` release that extracts the `CHANGELOG.md` section for the
    requested version and packages the add-on zip when the add-on exists.
- `scripts/check_no_secrets.py`, a dependency-free gate that fails on private IPv4 addresses,
  personal home paths, LAN-style hostnames, credential-like assignments, known token formats and
  session cookie values in published files.
- `scripts/changelog_section.py`, used by the release workflow so a tag can never ship an empty
  changelog entry.

### Verified

- The documentation site builds in strict mode with English, Korean and Italian navigation, and the
  generated pages contain no private data.
- `ruff check` and `ruff format --check` pass on every Python file in the repository.
- The hygiene gate passes on the whole working tree and, on purpose, fails on a file containing a
  private IPv4 address (tested and reverted) and on a credential-like assignment (tested and
  reverted).
- Every roadmap claim in the READMEs and on the site is marked done, next or planned: nothing that
  does not exist yet is described as working.

## [0.1.0] - 2026-11-29

First step of the roadmap: the spike on the primary third-party source. Documentation only, no
service code yet.

### Added

- Spike report for the dotoritv source resolver in English, Korean and Italian
  (`docs/en|ko|it/spike-dotoritv.md`), with evidence for the three open questions:
  whether a login is required, whether a source is playable from a plain HTTP client, and
  whether the URL carries session-bound tokens or an expiry.
- Sanitized fixtures captured live from the Docker host
  (`fixtures/dotoritv/2026-11-29/`): the category grid, the video page, the player page that
  carries the media URL, and the CDN refusal headers, plus a README describing the capture and
  the sanitization.

### Findings

- The media URL is rendered into the player page by the server; there is no source XHR and no
  login step to replay. One `GET` on the player page is the whole resolver.
- The playlist URL has no query string, no signature and no expiry, and no cookie is sent to the
  media edge, so there is nothing session-bound to keep alive on the backend.
- Playback is refused by the CDN for every path under `/A/`, for plain clients and for a real
  browser with the ad stack reachable, from this network. The listing lane works; the playback
  lane for this source is blocked below the account layer.

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.18.1...HEAD
[0.18.1]: https://github.com/blastbeng/krstream/compare/v0.18.0...v0.18.1
[0.3.0]: https://github.com/blastbeng/krstream/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/blastbeng/krstream/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0
