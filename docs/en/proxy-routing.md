# Media routing and the proxy pool

Language: [English](proxy-routing.md) · [한국어](../ko/proxy-routing.md) · [Italiano](../it/proxy-routing.md)

Browsing a lane and playing from it are two different networks. The catalogue and the player page
answer this network; a media edge may decide, by the region the request comes from, that it will not
serve it. That refusal is not a bug in the add-on and not a login problem: the same address, asked
from a proxy with an exit in an answering region, returns the playlist (the evidence is in
`docs/en/spike-dotoritv.md` and `fixtures/media/2026-11-30/proxy-answer.txt`).

This page describes what the service does about it: a **route ladder** in front of every direct
stream, and a **pool of proxies** it keeps finding, checking, using, banning, blacklisting and
deleting on its own.

## What the router does

The service does not carry the media. `POST /v1/resolve` answers with the source's **own** address
plus the route that can reach it, and the player fetches the stream itself through that proxy — so a
play costs this service one small request, not a stream of segments. The route is chosen from the
same ladder either way:

1. the route that last worked for this host (the sticky route), so a session that is bound to one
   exit address keeps it;
2. the operator's proxy, when one is set — an explicit decision comes first;
3. the pool, ranked by what the service already knows.

When the answer travels through the service instead (`KRSTREAM_MEDIA_PROXY_MODE=service`, or a lane
whose host has no route to name), the ladder below is walked inside the request and the player is
handed an address of the service (`/v1/media/...`). The two paths share the pool and its memory; the
difference is only who does the fetching.

The service-side ladder, used for route selection and for that fallback, tries routes in this order,
stopping at the first answer:

1. **Direct.** Cheapest, no third party. Once a host has refused a direct request, direct is skipped
   for that host for 15 minutes, so a lane that cannot be reached directly does not pay for the same
   refusal on every segment.
2. **The operator's proxy** — `KRSTREAM_MEDIA_PROXY_URL`, when one is set. An explicit decision comes
   first; if it fails repeatedly it steps aside for ten minutes and comes back on its own.
3. **The sticky route** — the proxy that last worked for this host, while it keeps working. A media
   session is usually bound to the exit address that fetched it, so the same route is kept for the
   host instead of re-rolling the dice on every segment.
4. **The pool** — candidates ranked by what the service already knows: proxies that worked for this
   host, then proxies in an answering region, then the best record and the lowest latency.

Every outcome is fed back. A success makes that proxy the sticky route for that host and improves its
score; a failure counts against it, per host and globally. One request tries at most
`KRSTREAM_PROXY_ATTEMPTS` routes within `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS`, so a bad pool costs
seconds, not minutes. When nothing answers, the request fails **loudly** with `502` and the list of
what was tried — the service never serves a cached page, a stored file or an empty body in place of a
stream.

### Cheap routes first, the pool in parallel

The three routes that carry a healthy request — direct, the operator's proxy, the sticky route — are
tried one at a time and in that order, because in the normal case one of them answers and the request
costs exactly one attempt. Only when those steps aside does the pool run: candidates are fetched in
hedged **windows** of `KRSTREAM_PROXY_PARALLEL` (default 3), best-ranked first, and the first answer
closes the window. Two consequences worth knowing:

- the wall clock is bounded by the number of *windows*, not by the number of candidates, so eight
  attempts with a six-second timeout fit a twenty-second budget instead of overrunning it;
- an attempt that loses the race is closed, not abandoned: nothing is left half-read, and the losers
  are not blamed for a race they did not win.

The **sticky route** gets one retry before it is given up, and that retry does not count against it. A
media session is bound to the exit that fetched the playlist (`nimblesessionid` and friends), so the
sticky route is frequently the *only* address a segment will accept: a single stall must not ban it
and send the segments to exits that answer `403` for a session they never opened.

### When the edge's certificate fails

A media edge can be reachable but present a certificate this box will not accept — expired, or issued
for another name, decided per exit node, so one proxy in the pool may succeed where another fails.
`KRSTREAM_MEDIA_TLS_VERIFY` decides what to do:

| Mode | Behaviour |
| --- | --- |
| `auto` *(default)* | First pass verifies every certificate. If a route fails *because of the certificate*, that failure is recorded against nobody, the route is remembered as TLS-relaxed for that host for six hours, and the ladder restarts once **without** verification. |
| `strict` | Never relax. Certificate failures are reported as failures, and a host whose edge cannot be verified stays unplayable — the honest choice when you would rather know. |
| `off` | Skip verification from the first attempt. Fastest, and appropriate only for stream addresses that carry no private data (they carry a short-lived playlist, not credentials). |

Verification is still the default: the relaxed pass exists because an unplayable, certificate-broken
edge is a worse outcome than a stream this service already knows to be public. What leaves the box is
still the honest `User-Agent` and the headers the source expects — never your token.

The router covers **direct, non-DRM streams only**, and only for the lanes named in
`KRSTREAM_MEDIA_PROXY_SOURCES`. DRM (Widevine) is never proxied: the manifest and the licence URL go
to the player and the player does the rest.

## How the route reaches the player

`POST /v1/resolve` answers with the source's address in `url` and, when the lane is proxied, a
`proxy` object beside it:

```json
{
  "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8",
  "headers": {"Referer": "https://source.example.invalid/view/PLAY.php"},
  "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http"},
  "via": "proxy:sticky"
}
```

`proxy` is a route, never a rewrite of `url`, and `via` says which one (`direct`, `proxy:sticky`,
`proxy:static`, `proxy:pool`, or `service` for the fallback). The add-on then sets Kodi's **global**
HTTP proxy to that host and port for the click — Kodi 21 has no per-stream proxy setting, so this is
the only place a proxy can be named — and puts the box's own settings back the next time the add-on
starts. The stream itself never passes through krstream.

Because the media never comes back here, the service cannot see whether a route worked, so the add-on
says so: `POST /v1/proxy_outcome` with `{host, proxy, ok, source?, reason?}` feeds the same pool
memory the route ladder uses. A route reported to work becomes sticky for that host; one reported to
fail is counted against it and can be banned for that host. An address the service never named is
reported as `recorded: false` instead of being added on a client's word.

The `service` fallback keeps working exactly as it did: the player asks the service's own address,
the service walks the ladder, puts the source's headers back on the request, streams byte ranges
through untouched and rewrites a playlist so the next request comes back as well. It authenticates
with the same household token, which arrives in `headers` as `Authorization: Bearer <token>`.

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
own region, and why the pool can prefer an exit that the media edge answers.

An operator can replace the list wholesale with `KRSTREAM_PROXY_LIST_URLS` (semicolon-separated,
**https only**), point the check at another endpoint with `KRSTREAM_PROXY_PROBE_URL`, and change the
answering regions with `KRSTREAM_PROXY_COUNTRY_HINTS`. The learned per-host history is what wins
afterwards: a proxy that worked for a host is preferred over any static guess about its country.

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
| `KRSTREAM_MEDIA_ROUTER` | `auto` | `auto` enables the router for the lanes named below; `off` keeps every request direct (a `KRSTREAM_MEDIA_PROXY_URL`, if set, is still used). |
| `KRSTREAM_MEDIA_PROXY_SOURCES` | *(empty)* | Lanes whose media may be routed. `all` covers every enabled lane. Empty means the router is built but never used. |
| `KRSTREAM_MEDIA_PROXY_URL` | *(empty)* | The operator's own proxy: the first proxy in the ladder. |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadence of the discovery cycle; below 15 is refused at boot. |
| `KRSTREAM_PROXY_LIST_URLS` | the five defaults | Which lists are read. Semicolon-separated, https only. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | How many candidates the pool keeps. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | How many candidates one cycle checks (eight at a time). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | The neutral endpoint used to learn a proxy's exit country and latency. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout of one check, and of one proxy attempt during playback. |
| `KRSTREAM_PROXY_ATTEMPTS` | `8` | How many routes one media request may try. |
| `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `20` | Wall-clock budget for those attempts. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | How many pool routes one window fetches at once (1–8). `1` restores strict one-at-a-time order. |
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
  blacklist counts (`blacklisted`, `operator_blacklist`), requests routed and failed, attempts,
  parallel windows (`parallel_attempts`), the TLS mode (`tls_verify`), hosts currently read without
  verification (`tls_relaxed_hosts`) and how many attempts went out that way (`unverified`), which
  hosts had direct refused, and how many blacklist entries the last cycle released.
- `python -m krstream --discover-once` runs one cycle and prints what it did, without starting the
  service — the quickest way to see the pool fill up.
- The container log has one line per cycle: what was found, added, checked and working.

A first boot has an empty pool: discovery runs 45 seconds later, and the first playback after that
may still walk several routes before one answers. That is expected; the next request starts from the
learned route.

## Troubleshooting

| Symptom | What it means | What to do |
| --- | --- | --- |
| `/v1/health` shows `"pool": 0` for a while | discovery has not run or every list failed | check the container log for `proxy-discovery` lines; the list endpoints must be reachable from the host |
| Every playback is `502` with `no route carried the stream` | the ladder was walked and nothing answered | look at the detail: if it lists only `direct: HTTP 403`, the pool is empty or all banned; raise `KRSTREAM_PROXY_VERIFY_BATCH`, or set `KRSTREAM_MEDIA_PROXY_URL` to a proxy you trust |
| Playback starts but stalls after a minute | the sticky proxy became slow or died mid-stream | the next request falls back; if it keeps happening, the pool is too small for this host — raise `KRSTREAM_PROXY_POOL_MAX` |
| `502` whose detail says `certificate has expired` (or `certificate verify failed`) on every route | the media edge serves a certificate this box will not accept, per exit node | `auto` already retries those hosts without verification; if you set `strict`, that is the answer you chose. Check `tls_relaxed_hosts` in `/v1/stats` |
| The playlist loads, then every segment is `403` | the session was opened by one exit and the segments are being asked from another — the source binds the session to the exit address | this is what the sticky retry exists for; if it persists, the sticky route is dead. Nothing to configure: the next resolve opens a new session through a live route |
| `media_router.enabled` is `false` | no lane is named in `KRSTREAM_MEDIA_PROXY_SOURCES` | name the lane, or `all` |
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
  not your token: the token guards the player's calls to this service, which then fetches upstream.
- Load is bounded: one `GET` per list per cycle, checks eight at a time, at most
  `KRSTREAM_PROXY_ATTEMPTS` attempts and a deadline per request.
- DRM is never proxied. Nothing is stored: a failed fetch is a failed fetch.

Users are responsible for the rights to the content they access.
