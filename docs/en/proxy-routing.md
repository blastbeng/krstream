# Media routing, the relay and the egress ladder

Language: [English](proxy-routing.md) · [한국어](../ko/proxy-routing.md) · [Italiano](../it/proxy-routing.md)

Browsing a lane and playing from it are two different networks. The catalogue and the player page
answer this network; a media edge may decide, by the region the request comes from, that it will not
serve it. That refusal is not a bug in the add-on and not a login problem: the same address, asked
through a route with an exit in an answering region, returns the playlist (the evidence is in
`docs/en/spike-dotoritv.md`).

## The backend is a directory and a relay

The service indexes public content, and when a stream cannot reach the player from the player's own
network it manufactures a path. It may tunnel the bytes itself (player → backend → proxy or VPN
egress → source), or hand the player a third-party address when that is the cheapest working route.

What it never does:

- store media — no file, no cache, no segment, no recording, no object storage;
- transcode, remux or repackage anything;
- decrypt: for a DRM item it hands the manifest, the licence address and the keysystem, and Kodi's
  `inputstream.adaptive` does the exchange on the client;
- carry an image: a poster is the source's URL, passed through untouched.

Bytes relayed through the service travel in memory in bounded chunks and are forgotten; a client that
disconnects aborts the upstream fetch. DRM and non-DRM streams take the same path — a DRM method
differs only by carrying a `drm` block.

## The ladder

`POST /v1/resolve` answers with an **ordered list of ways to play** (`methods`). The add-on plays the
first and asks for the next one when it fails. The ladder escalates:

1. **direct** — the source's own address, exactly as published;
2. **direct with metadata** — the Referer, user agent, cookie or token the stream needs;
3. **relay** — the player fetches `/v1/relay/<token>` and the backend fetches the source from its own
   egress;
4. **relay through a third-party proxy** — the backend fetches through an address the pool proved;
5. **relay through the in-container VPN** — the backend fetches through a tunnel it runs itself.
   A tunnel exit answers in some regions and is refused in others, so the rung is not one
   endpoint: every ranked endpoint the pool holds is its own way to play, carrying the country
   it leaves from, and the player walks them in the pool's order. A UDP endpoint is left to its
   handshake instead of being refused by a TCP probe, a tunnel counts only once the client reports
   it ready and a pushed option the client logs as an error is not treated as fatal, an exit that
   just failed sinks in the ranking for a while, and the first request through a tunnel gets a
   longer budget than a proxy before it is declared dead. A failed dial stops the client it
   started and removes its temporary profile;
6. **alternative transports the source offers** — another manifest flavour (HLS/DASH), another
   rendition, another mirror host or player endpoint, IPv6, a different legitimate TLS name. The
   source declares them on its resolved stream and the ladder offers each as its own relay/direct
   candidate after the VPN rung, in source order, through one code path with no DRM branch, no
   fixed proxy and no per-source flag; a failed alternative is reported by its stable label and
   skipped next time. Chained VPN plus proxy remains an open roadmap step;
7. **another source** — the same title on another enabled source. When a source's own rungs are
   spent, the service answers the same click with the counterpart episode from a source that carries
   the series (same episode number, else the same release day, else that series' newest), played
   through that source's own ladder. The answer names the source that plays, the add-on says
   "playing from …", and a click rescued once is never handed back to the source that failed.

A host that refused a direct request is not offered direct again for a while; an address the player
reported dead is skipped by address, not only by the label it carried.

**One click has a depth.** The pool holds hundreds of addresses, and a host that refuses them all
answers the next one with the same `403` just as fast: handing the player a fresh address for ever is
one answer repeated, not an escalation, and it kept the last rung from ever being reached. A single
click is therefore handed at most sixteen distinct routes (`KRSTREAM_LADDER_DEPTH`, `0` for no limit).
The depth counts the distinct routes already reported dead for that item, so a route repeated by the
player does not spend it twice; past it the service asks the next source for the same title and, when
there is none, answers with the trace of what was tried. The depth belongs to the click and to the
short route-memory window, not to the pool: a later click starts again from the full ladder.

## What a method looks like

```json
{
  "source": "dotoritv",
  "id": "a497548",
  "methods": [
    {"kind": "direct", "url": "https://media.example.invalid/playlist.m3u8", "headers": {"Referer": "https://source.example.invalid/"}, "via": "direct"},
    {"kind": "relay", "url": "https://krstream.example.org/v1/relay/TOKEN", "relay_token": "TOKEN", "relay_base": "https://krstream.example.org/v1/relay/TOKEN", "via": "relay"},
    {"kind": "relay-proxy", "url": "https://krstream.example.org/v1/relay/TOKEN2", "relay_token": "TOKEN2", "via": "relay-proxy:pool 203.0.113.7:8080"},
    {"kind": "relay-vpn", "url": "https://krstream.example.org/v1/relay/TOKEN3", "relay_token": "TOKEN3", "via": "relay-vpn:US:1a2b3c4d", "egress": {"country": "US", "asn": null}},
    {"kind": "relay-vpn", "url": "https://krstream.example.org/v1/relay/TOKEN4", "relay_token": "TOKEN4", "via": "relay-vpn:JP:5e6f7a8b", "egress": {"country": "JP", "asn": null}}
  ],
  "subtitles": [],
  "trace": {"attempts": []}
}
```

`trace.attempts` lists, in order, the ways the player already reported dead for this click — the
rung each belonged to and, for a tunnel, its egress country — with no route address in it. It is
empty on a fresh click and grows with every `/v1/playback/failed`.

A relay method's token is a capability: short-lived, bound to one item, one method and one client,
redacted in logs, rejected when expired, reused, foreign or absent. A request that uses a live
token slides its expiry forward, so a stream longer than the mint's window keeps playing; an idle
token still expires. The relay is the only endpoint
whose response body is media. It supports range requests, rewrites every manifest reference — variant,
segment, key, initialisation map, subtitle, and a DRM licence address — back to a relay sub-path, and
streams the bytes without writing any to disk.

The add-on runs no proxy and no VPN of any kind: every non-direct route is a relay sub-path, so a
blocked segment host and a blocked manifest host are reached the same way.

## Resource limits

The box is small, so the relay is capped: total concurrent streams (6 by default), per client (4) and
per upstream host (4). The per-client figure is not a queue depth: an HLS player legitimately opens
the variant and several segment fetches at once, and a cap below that refuses the player's own reads. A stream over the cap gets a fast refusal the client turns into "next method",
never an unbounded wait. There is no disk buffering, no media cache and no pre-fetching.

## The proxy pool

With `KRSTREAM_MEDIA_ROUTER=auto` the service reads public proxy lists on a schedule, checks
candidates through a neutral endpoint that reveals their exit country, keeps what answers and bans,
blacklists and finally deletes what does not. The pool is worldwide: Korean egress is one candidate
among many. Ranking is empirical and per (source host, protocol): a proxy that already served that
host first, then one whose country/ASN answered it, then latency and load.

A proof is not a promise. A free address stops answering without ever failing for us, so a candidate
whose last success is older than `KRSTREAM_PROXY_REVERIFY_HOURS` (six by default) is checked again —
stalest first, inside the batch a cycle already agreed to pay for — and an address that has stopped
answering goes back to the ban/retire/delete path instead of keeping the reward of a success nobody
has seen since. The same window governs the VPN pool below: a pool full of yesterday's successes must
not become a lane that never dials again.

The service dials each candidate itself, in the protocol its list publishes — HTTP CONNECT, SOCKS4/4a
or SOCKS5 — because a free pool largely speaks SOCKS and an address dialled as the wrong protocol
answers nothing. The player is never asked to run one: a SOCKS route is consumed in-container by the
relay, and only a plain HTTP proxy can be handed to a player at all.

`KRSTREAM_MEDIA_PROXY_URL` adds one operator-owned proxy as a candidate; it is never a shortcut past
the ladder, and no per-source routing switch exists. Which lane needs a route is decided by probes.

Every outcome is remembered. A success makes a proxy the sticky route for that host and improves its
score; a failure counts against it, per host and globally, and takes the sticky slot away until the
proxy succeeds for that host again — a proof our own fetch has just disproven is not a proof to hand
back first. A `2xx` is a success only when the body is media: an address that answers with an HTML or
JSON page, or a few bytes of plain text for a `.ts` or `.mp4` (the "OK" of a proxy that terminates TLS
itself), is a failed route — it never becomes the sticky route for that host, and the relay asks the
next route. Nothing answers → the resolve request says so, with the trace of what was tried, instead
of serving a stored page.

## The in-container VPN

The image ships WireGuard and OpenVPN clients, and the backend starts and stops them itself. Profiles
are the operator's own, from the on-host secret (`<secrets>/vpn`, or `KRSTREAM_VPN_DIR`), mode 600;
no endpoint, key or profile is ever committed or logged. Without a profile the rung reports degraded
and the ladder simply has one fewer way.

The pool beside it is filled at runtime, exactly like the proxy lists above: a scheduled cycle reads
the public catalogues of free endpoints, decodes the client profile each publisher serves to a
browser, and keeps only the rows that dial without an account — a row that asks for a login is left
to the operator's lane. A discovered profile is written down only for the length of the dial that
needs it and removed again afterwards; the endpoint, its country and what the service proved about it
are rows in the same database, with a TTL, a provenance and a last-verified timestamp. An endpoint is
*working* only after our own content has gone through it, recorded per host, and the ranking is the
pool's one rule: proven for this host first, then a country the host answers, then fastest and least
loaded. The operator's own profiles are always dialled before a discovered endpoint, and the tunnel
is torn down before a cycle ends. At click time the exit is picked for the host the click is about, and each ranked endpoint
is named as its own way to play — the answer carries the country it leaves from as data, never
the address, and the label is the country plus a digest, which is what the player echoes back
when a way does not play. The relay dials exactly the endpoint its capability named: a tunnel
from another country would silently change the route the client was told about. What each
tunnelled fetch taught is kept per (endpoint, host) — the bytes that arrived prove the endpoint
for that host, and a refusal is the same lesson as a dead handshake, so the next answer ranks
another country first. A tunnel standing from a previous click never stands in for the exit a
grant named: the relay dials the endpoint its answer promised, and only a grant that named none
(an operator's profile, or a tunnel already standing when nothing could be ranked) uses what is
there. An operator's own profile is never second-guessed.

The pool keeps countries, not just the nearest ones: when it is full, an endpoint from a country it
does not carry yet displaces the worst of the most represented country — a pool capped by distance
would be a pool of one region, and a host that refuses that region would have no rung at all. Only
an endpoint already proved for one of our hosts is never the one displaced.

The tunnel is isolated by construction:

- it lives in the container's own network namespace — no host interface, route, resolver, firewall
  rule or other service is touched;
- it does not replace the default route: a dedicated routing table plus one `fwmark` rule carries
  only the sockets the relay marks, so direct fetches and the inbound listener keep the normal path;
- when the tunnel is down, a marked fetch is refused instead of leaving from our own address — the
  kill-switch is a refusal, never a silent leak;
- stopping the container deletes the rule and the interface it created; nothing else changes.

The container gets exactly `cap_add: NET_ADMIN` and `/dev/net/tun`: no privileged mode, no host
networking, no host PID.

## When a route dies under the player

A route can carry the manifest and then starve. The add-on's service follows the playback — position,
distance to the end, bytes per second — and when a route stops carrying the stream it reports
`POST /v1/playback/failed` with the method it tried. The backend counts that route against the pool,
remembers it for the item and answers with the next way: no prompt, no retry dialog.

Only when the ladder is exhausted does a message appear, naming what was tried. A stop that came
without an end is the user's own decision: nothing is restarted and no dialog appears.

## What the operator can watch

`/v1/health` and `/v1/stats` report, as counters only: how many relay slots are in use and how many
bytes passed, the pool size by country, bans and blacklist, the tunnel state (up/down and which client
kind), and per-host route memory. They never report a token, a proxy address, a VPN endpoint or a
profile.

When a click finds nothing left, the spent ladder leaves a diagnosis instead of vanishing: `/v1/stats`
carries an `exhausted` block with how many clicks ran out, a counter for each rung that was tried, and
the last one — source, item, media host, how many ways were tried, the rungs they belonged to, and the
source's own answer (a 403, a timeout, a suspended origin). The backend log writes the same line once
per spent click. A rung is a class (`direct`, `relay`, `relay-proxy:pool`, `relay-vpn:KR`), never an
address, and a token never appears in it. The refusal handed back to the client follows the same rule:
when nothing can carry the item it names the source's answer with any route address replaced by
`<route>`.
