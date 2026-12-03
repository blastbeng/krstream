# Media routing and the proxy pool

Language: [English](proxy-routing.md) · [한국어](../ko/proxy-routing.md) · [Italiano](../it/proxy-routing.md)

Browsing a lane and playing from it are two different networks. The catalogue and the player page
answer this network; a media edge may decide, by the region the request comes from, that it will not
serve it. That refusal is not a bug in the add-on and not a login problem: the same address, asked
from a proxy with an exit in an answering region, returns the playlist (the evidence is in
`docs/en/spike-dotoritv.md`). This page describes what the service does about it: it hands the player
an **ordered list of ways to play**, and it keeps a **pool of proxies** it finds, checks, uses, bans,
blacklists and deletes on its own.

## What the service does, and what it never does

The service does not carry the media. Not a playlist, not a segment, not a rewritten manifest: there
is no endpoint whose response body is media, and the backend opens no stream socket for a client.
`POST /v1/resolve` answers with the source's **own** address plus the routes that can reach it, and
the player fetches the stream itself, direct or through a proxy named in the answer. A play therefore
costs this service one small request, never a stream of segments.

DRM and non-DRM streams take exactly this path. A DRM method carries an extra `drm` block (keysystem
and licence URL) and nothing else changes: listing, parsing, storage, the ladder and the fallback are
the same code.

## The ladder

For one direct stream, the ways to play are produced in this order:

1. **Direct** — the source's own address, no third party. Once a host has refused a direct request,
   direct is skipped for that host for 15 minutes, so a lane that cannot be reached directly does not
   pay for the same refusal on every click.
2. **The operator's proxy** — `KRSTREAM_MEDIA_PROXY_URL`, when set. An explicit decision comes first;
   if it fails repeatedly it steps aside for ten minutes and comes back on its own.
3. **The sticky route** — the proxy that last worked for this host, while it keeps working **and
   while that proof is recent** (15 minutes). A media session is usually bound to the exit address
   that fetched it, so the same route is kept — but a free proxy can die without ever failing here,
   and proof from an hour ago is a guess.
4. **The pool** — candidates ranked by what the service already knows: proxies that worked for this
   host, then proxies in a region the edge answers, then the best record and the lowest latency.

A stream the source already answered with somebody else's address (an embedded player URL) has
exactly one way to play, and the answer says so.

The ladder is a **hand-off**: the route is named to the client, which asks the source for its own
address through it. The service only probes — small, cached requests — to know which routes answer;
it never fetches a segment on the player's behalf.

### A route is named only with proof

A client that is handed a dead address waits out its own player timeout before it asks for the next
one, so a wrong first guess costs the user the whole click. The **first way is therefore the one that
just answered**: before an address is named, the source's own address is asked directly, once — a
bounded 8-second request for the manifest — and when that is refused, the routes that could carry it
are asked and the one that did is named.

- **recent memory** — a direct address that answered in the last two minutes, the sticky route
  qualified above (a success recorded in the last 15 minutes), and **the operator's proxy**, which is
  an explicit decision, are named without asking again;
- otherwise **one probe, now** — the direct address and, if it refuses, the ladder. The route that
  answered is named first and recorded exactly like a player's success, so the next clicks are memory
  instead of another probe;
- if the probe proves nothing, the click is answered with a **refusal** (`503`, `Retry-After: 60`)
  instead of the ranked order: an address the service has just failed to prove is not a way to play,
  and naming eight of them makes the player wait out eight timeouts before the same error. That host
  is then spared another probe for two minutes while background discovery refills the pool.

What the probe settles is also what a player cannot settle on its own: a source that refuses this
network outright is not offered directly again for 15 minutes, and a certificate this box will not
verify becomes a fact **every** way to play carries, so the player never fails a check the source
cannot pass. A refusal has to reach the ladder as an answer: the HTTP client under it raises on
`4xx`, so the transport hands that status back as a response — otherwise a `403` from the edge would
be filed as a failed route instead of a refused network, and direct would be asked again on every
click.

This is a hand-off like the rest of the ladder: the probe reads one answer and closes the body, so no
segment ever travels through the service.

Every outcome is fed back. A success makes that proxy the sticky route for that host and improves its
score; a failure counts against it, per host and globally. Nothing answers → the resolve request fails
**loudly** with `502` and the reason; the service never serves a cached page, a stored file or an
empty body in place of a stream.

### When the edge's certificate fails

A media edge can be reachable but present a certificate this box will not accept — expired, or issued
for another name, decided per exit node. `KRSTREAM_MEDIA_TLS_VERIFY` decides what a probe does:

| Mode | Behaviour |
| --- | --- |
| `auto` *(default)* | A probe first verifies the certificate; a route that fails *because of the certificate* is remembered as TLS-relaxed for that host for six hours, and the ladder is walked once more without verification. The resolve answer then says so for every way it names, so the player skips the check too. |
| `strict` | Never relax. Certificate failures are reported, and a host whose edge cannot be verified stays unplayable — the honest choice when you would rather know. |
| `off` | Skip verification from the first attempt. Only appropriate for stream addresses that carry no private data. |

## How the route reaches the player

`POST /v1/resolve` answers with the ordered `methods`, and repeats the first one at the top level for
clients that predate the list:

```json
{
  "kind": "proxy",
  "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8",
  "headers": {"Referer": "https://source.example.invalid/view/PLAY.php"},
  "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http", "name": "sticky"},
  "via": "proxy:sticky",
  "methods": [
    {"kind": "direct", "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8", "proxy": null, "via": "direct"},
    {"kind": "proxy", "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8", "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http", "name": "sticky"}, "via": "proxy:sticky"}
  ],
  "subtitles": []
}
```

`proxy` is a route, never a rewrite of `url`. The add-on then sets Kodi's **global** HTTP proxy to
that host and port for the click — Kodi 21 has no per-stream proxy setting, so this is the only place
a proxy can be named — and puts the box's own settings back the next time the add-on starts.

A method may also carry `"tls": {"verify": false}` when the probes proved that host's certificate is
one the box will not accept (an expired certificate, typically). The add-on adds `verifypeer=false`
to that single address, because Kodi would otherwise refuse to open it whatever the route; a host
whose certificate is fine carries no `tls` block. Every method is asked before it is handed over,
direct included: one 2 KB range request with the same headers (and through the same route) replaces a
failed playback and the dialog that comes with it. A refusal — an HTTP error status or an unreachable
host — moves on to the next method; a slow answer is not a refusal, so that route is still tried. Once
handed over, the add-on's service watches the player.

"The player fetches it through the route" is two things on Kodi 21.3, measured on the box. Kodi uses
two network stacks for one stream: its own HTTP layer reads the global proxy settings, and the player
itself is ffmpeg, which never reads them and takes its proxy from `http_proxy` in the process
environment. With only the settings borrowed, the playlists came back through the route and playback
then failed with `OpenDemuxStream - Error creating demuxer`; with the same route in `http_proxy` the
stream played. So the add-on writes a named route in both places, snapshots both, and gives both back
at the next start of the add-on. A borrowed route therefore reaches other add-ons until krstream runs
again — the price of Kodi 21 having no per-item proxy. The add-on's own calls to this service ignore
the environment, so the API is always reached directly.

Kodi writes its `network.*` settings to `guisettings.xml` when it shuts down, not when they change: a
route that is still borrowed when the box goes down comes back on the next start. The snapshot is what
makes that recoverable — the next run of the add-on puts the box's own values back — but only a
read-back proves it happened. A restore Kodi accepted and dropped would leave the box on a third-party
route while the snapshot said nothing was owed, and the session after that would take the borrowed
route for the box's own value. `restore()` therefore reads the four settings back after writing them
and keeps the snapshot when one did not take: the next run retries, and the log names the setting
instead of claiming the box was restored. `apply()` holds a borrow to the same standard, so a route
Kodi accepts and drops never counts as lent.

Because the media never comes back here, the service cannot see whether a route worked, so the add-on
says so: `POST /v1/proxy_outcome` with `{host, proxy, ok, source?, reason?}` feeds the same pool
memory the ladder uses. A route reported to work becomes sticky for that host; one reported to fail
is counted against it. An address the service never named is reported as `recorded: false` instead of
being added on a client's word.

### When a route dies under the player

The probe catches a refusal, so what reaches the player is a route that answered. A route can still
stop carrying the stream after minutes of playback — a proxy that starts rate-limiting looks exactly
like that — and somebody has to notice. It cannot be the code that answered the click: **Kodi stops a
plugin's script the moment the item is resolved**, measured on the box (`setResolvedUrl` returns and
not one line after it runs). So the add-on ships a background **service** with the same add-on — one
zip, one install — and the two halves talk through a small note in the add-on profile: which item is
playing, on which route, and which ways were already reported dead.

The service follows the playback and calls it dead on these observations:

- the player is open but **not playing at all for 10 seconds** — Kodi keeps the player up while it
  buffers and says "not playing" until audio and video actually start, which is what a proxy that
  stops answering looks like;
- the position stops moving for **25 seconds while the player still says it is playing**;
- over a **40-second window, the route delivers less than half of real time** — a proxy that
  rate-limits after a while keeps the player up and lets the clock crawl, which the freeze watch
  alone would never catch. Real-time playback passes easily; startup is measured only inside the
  window, and a **pause is not a fault** (the window restarts when the stream resumes);
- playback **ends far from its own end** (more than a minute before the total) — Kodi reads a
  truncated stream as the end of the file;
- the route **never starts** at all within its 90-second start window.

A stop that came **without an end** is the user's own decision: the note is dropped, nothing is
started again, no dialog appears. When a route is dead the service sends what was tried to
`POST /v1/playback/failed`:

```json
{"source": "dotoritv", "id": "a497548", "method_tried": "proxy:sticky 203.0.113.7:8080", "error": "route stopped carrying the stream"}
```

The service counts the named route against the pool, remembers it for that item, and answers with the
next way to play — a full resolve payload, the same shape as any other answer. The add-on applies its
route (Kodi's proxy settings are borrowed again) and hands it to the player: no prompt, no retry
dialog. Only when the answer says `exhausted`, with `tried` listing every route, does a message
appear, and it names what was tried. A dead address is excluded **by address**, not only by the label
it carried, so the same proxy cannot come back under a second name and make the fallback loop.

## Which proxies are usable

Measured, not assumed (spike of 2026-11-30, five public lists, one cycle):

| Question | Answer |
| --- | --- |
| Do free public proxies carry this lane's media? | **Yes.** 10 of 14 candidates with an exit in an answering region returned the playlist; ffmpeg played five seconds through 4 of 6 tried. |
| Which exits answer? | The ones in the geo matrix: `US`, `CA`, `BR`, `IN` answered; European, Asian and Middle-Eastern exits were refused (`403`), same as direct. |
| How big is the pool in practice? | One cycle read five lists and found ~1 700 distinct addresses; the pool keeps the best 240 (`KRSTREAM_PROXY_POOL_MAX`). |
| How stable are they? | Not very: in one sample, 35 of 80 answered at all, and two of six failed within the same minute. Latency ranged 0.7–2.7 s for the working ones, with outliers at 12 s. |
| What does that mean for playback? | A single fixed proxy is a single point of failure. A ranked pool with fallback is not: the ladder moves on and the next request remembers. |

What is **not** usable, and is filtered out automatically: proxies that are dead on arrival, SOCKS
entries (this release speaks HTTP proxies only), and anything that resolves inside this network
(private, loopback, link-local, shared address space) — a public list must never be able to point the
service at the LAN.

A route is not proved by its first bytes. Answering a manifest and then trickling the media is what a
rate-limited proxy does, and it used to pass the click-time probe: four kilobytes of a response were
enough. The probe now reads a real piece of the stream through the same route — up to **256 KB**, and
a route that ends a body on its own must have delivered at least **32 KB at 32 KB/s** — so a proxy
that cannot sustain a stream is not named to the player. The player's own service still watches the
route afterwards, because a proxy can degrade after minutes of playback.


## Where the pool comes from

Nine public, keyless endpoints are the defaults, and every one of them answered from our network the
day it joined. Each is one `GET` per discovery cycle; none needs an account, a token or a cookie, and
nothing about the viewer is sent to them.

| List | Shape | What it adds |
| --- | --- | --- |
| `raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt` | one `ip:port` per line | volume, no geography |
| `raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt` | one `http://ip:port` per line | volume, no geography |
| `api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=us&ssl=yes&anonymity=elite` | `ip:port` per line, US only | small, already regional |
| `www.proxy-list.download/api/v1/get?type=http&country=US` | `ip:port` per line, US only | small, already regional |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=US` | JSON rows with `ip`, `port`, `country`, `protocols` | geography, before a proxy is asked |
| `raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt` | one `ip:port` per line | volume, no geography |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=CA` | JSON rows, `CA` only | answering-region exits |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=BR` | JSON rows, `BR` only | answering-region exits |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=IN` | JSON rows, `IN` only | answering-region exits |

The cycle runs every `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` (default 60, minimum 15), with
jitter, and once 45 seconds after boot. It admits what is new, checks a batch of candidates, and
prunes. A check is one request through the proxy to a neutral endpoint that answers with the caller's
exit country (`https://www.cloudflare.com/cdn-cgi/trace` by default): that is how a proxy learns its
own region, and why the pool can prefer an exit that the media edge answers. The per-host history the
player reports is what wins afterwards.

An operator can replace the list wholesale with `KRSTREAM_PROXY_LIST_URLS` (semicolon-separated,
**https only**), point the check at another endpoint with `KRSTREAM_PROXY_PROBE_URL`, and change the
answering regions with `KRSTREAM_PROXY_COUNTRY_HINTS`.

## Removing a proxy: bans, blacklist, deletion

Four different removals, on purpose, in increasing order of evidence:

- a **ban** is short and local. Four failures in a row (default, `KRSTREAM_PROXY_BAN_FAILURES`) and
  the proxy is not asked for `KRSTREAM_PROXY_BAN_MINUTES` (default 180). Per host the bar is lower:
  two failures in a row and that proxy is skipped for that host for twenty minutes — a proxy can be
  good for one edge and refused by another. Bans expire by themselves; a success clears them at once.
- a **retirement** is for the address that never answered once: three checks (default) with no
  success and it is no longer a candidate. Its history stays in the pool, because that history is
  the evidence for the next step.
- the **blacklist** keeps an address out of discovery and routing for a **TTL**, not forever. A
  retired address, and any address that is later deleted, is blacklisted for
  `KRSTREAM_PROXY_BLACKLIST_MINUTES` (default 1440, one day). While the entry lives, a list that
  keeps publishing that address cannot get it re-admitted or re-probed; when the TTL lapses, the next
  discovery cycle lifts the entry and the address gets a fresh chance. Dead today is not dead
  forever — public proxies change owners, and a fixed one comes back.
- **deletion** is the only irreversible step, and it needs evidence, not a bad day. An entry is
  deleted when it is a retired entry older than six hours (long enough to have been seen by more than
  one cycle), or when it has been checked at least six times, its success rate is at most 10 % and
  nothing has worked for two days. A proxy that carried a stream this morning and fails this
  afternoon is banned, not deleted. Deletion removes the `proxies` row and the per-host memory; the
  blacklist row stays until its TTL expires.

An operator can blacklist addresses directly with `KRSTREAM_PROXY_BLACKLIST`: `ip:port` drops one
proxy, a bare `ip` drops every port on that host. Those entries are configuration, not evidence, so
they apply for as long as they are configured and are not subject to the TTL.

The pool is capped. When a discovery cycle finds more than `KRSTREAM_PROXY_POOL_MAX` candidates, the
least useful entries are evicted — retired first, then banned, then the worst record and the slowest.

## Configuration

All of these are optional; the defaults are the ones described above. The full table, with every
other variable, is in [Configuration](configuration.md).

| Variable | Default | Purpose |
| --- | --- | --- |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | `auto` builds the ladder and the pool for every enabled lane; `off` hands out the source's own address only (a `KRSTREAM_MEDIA_PROXY_URL`, if set, is still used). |
| `KRSTREAM_MEDIA_PROXY_URL` | *(empty)* | The operator's own proxy: the first proxy in the ladder. |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadence of the discovery cycle; below 15 is refused at boot. |
| `KRSTREAM_PROXY_LIST_URLS` | the nine defaults | Which lists are read. Semicolon-separated, https only. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | How many candidates the pool keeps. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | How many candidates one cycle checks (eight at a time). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | The neutral endpoint used to learn a proxy's exit country and latency. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout of one check, and of one proxy attempt during playback. |
| `KRSTREAM_PROXY_ATTEMPTS` | `8` | How many pool routes one ladder may name. |
| `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `20` | Wall-clock budget for the probe attempts. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | How many pool routes one window probes at once (1–8). `1` restores strict one-at-a-time order. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | `auto` retries a certificate failure without verification for that host, `strict` never relaxes, `off` never verifies. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | When a proxy is banned, and for how long. |
| `KRSTREAM_PROXY_BLACKLIST` | *(empty)* | Addresses never to use: `ip:port` or a bare `ip` for every port on that host. Configuration, not evidence; applies while set. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | TTL of an automatic blacklist entry (retired or dead). After it, the address may be discovered again. Below 30 is refused at boot. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | Regions known to be answered by the dotoritv media edge. A hint, not a rule. |

## Watching it work

- `GET /v1/health` carries a `media_router` block: whether it is enabled, how many proxies are
  usable, how many are banned or blacklisted, when the last discovery ran. It never turns the
  service `degraded`.
- `GET /v1/stats` (token required) carries the full picture: pool, countries, per-host sticky routes,
  blacklist counts (`blacklisted`, `operator_blacklist`), routes handed out, the TLS mode
  (`tls_verify`), hosts currently probed without verification (`tls_relaxed_hosts`), which hosts had
  direct refused, and how many blacklist entries the last cycle released.
- `python -m krstream --discover-once` runs one cycle and prints what it did, without starting the
  service — the quickest way to see the pool fill up.
- The container log has one line per cycle: what was found, added, checked and working.

A first boot has an empty pool: discovery runs 45 seconds later, and the first playback after that
may still need the next route. That is expected; the next request starts from the learned route.

## Troubleshooting

| Symptom | What it means | What to do |
| --- | --- | --- |
| `/v1/health` shows `"pool": 0` for a while | discovery has not run or every list failed | check the container log for `proxy-discovery` lines; the list endpoints must be reachable from the host |
| `POST /v1/resolve` answers `503` with `Retry-After: 60` | nothing can carry this item right now: direct is refused and no pool route could be proved | wait for a cycle, raise `KRSTREAM_PROXY_VERIFY_BATCH`, or set `KRSTREAM_MEDIA_PROXY_URL` to a proxy you trust |
| Playback starts but stalls after a minute | the route became slow or died mid-stream | the add-on asks `POST /v1/playback/failed` and the next route is handed over; if it keeps happening, the pool is too small for this host — raise `KRSTREAM_PROXY_POOL_MAX` |
| Every method fails with a certificate error in the log | the media edge serves a certificate this box will not accept, per exit node | `auto` already probes those hosts without verification; if you set `strict`, that is the answer you chose. Check `tls_relaxed_hosts` in `/v1/stats` |
| The playlist loads, then every segment is `403` | the session was opened by one exit and the segments are being asked from another — the source binds the session to the exit address | this is what the sticky retry exists for; if it persists, the sticky route is dead. Nothing to configure: the next resolve opens a new session through a live route |
| Lots of `banned` and nothing usable | a run of bad luck, or a network that blocks proxies generally | wait for the next cycle (bans expire), and check `countries` in `/v1/stats` |
| A proxy you know works never appears | it is in `operator_blacklist`, or its automatic blacklist TTL has not lapsed | check `/v1/stats`; remove the pattern from `KRSTREAM_PROXY_BLACKLIST`, or wait for the TTL (one day by default) |
| A dead address keeps coming back | its TTL lapsed and the list still publishes it, as designed | blacklist it in `KRSTREAM_PROXY_BLACKLIST` if it is a nuisance, or lower `KRSTREAM_PROXY_BLACKLIST_MINUTES` |
| An address you blacklisted came back | it was blacklisted automatically (TTL), not by the operator | operator entries never lapse; automatic ones do |

## Security and courtesy

- A public list is untrusted input: only routable IPv4 addresses and real ports are admitted, and
  nothing that points into this network.
- The service sends an honest `User-Agent` and nothing personal. No account, cookie or token goes to
  a list or a proxy.
- Proxies see the media request and the headers the source expects (the player page as `Referer`),
  never your token: the token guards the player's calls to this service, and the service does not
  make the media request at all.
- Load is bounded: one `GET` per list per cycle, checks eight at a time, small cached probes.
- Nothing is stored: a failed route is a failed route, and the next one is tried.

Users are responsible for the rights to the content they access.
