# Tutorial: when direct playback fails

Language: [English](tutorials-when-direct-playback-fails.md) · [한국어](../ko/tutorials-when-direct-playback-fails.md) · [Italiano](../it/tutorials-when-direct-playback-fails.md)

Most of the time playback is direct: you press play, the add-on hands your player an address, and the
player pulls the stream itself. This tutorial is about the times it is not, in plain language: what a
route is, what the service does when a source's media edge refuses your network, and what you
actually change. The full reference is [Media routing and the proxy pool](proxy-routing.md).

## Why some streams need a route

Browsing and playback answer from different places. A source's listing pages can be perfectly happy
with your network while its media edge — the host that actually serves the video — answers only
certain regions and refuses yours, whatever the client sends. Headers, user agents, cookies and TLS
shape change nothing, and DNS is identical for every machine on the LAN: the decision is made at the
media host, on the address of whoever asks.

So the fix is not to argue with the media host. It is to make the request come from somewhere the host
answers: a proxy the service has proved can carry that source's media. The bytes travel from that
proxy to your player. The service never carries them, never rewrites a playlist and never serves a
segment: it finds routes, proves them, and names them. Nothing is cached and nothing is baked at build
time — the route is chosen at the click, as always.

## What the service hands the player

`/v1/resolve` answers with an ordered list of ways to play. The first is the source's own address,
direct. Each following one is the same address plus a `proxy` object naming a route:

```json
{
  "kind": "proxy",
  "url": "<the source's own address, unchanged>",
  "headers": {"Referer": "<the source's player page>"},
  "proxy": {"name": "pool 203.0.113.7:8080", "host": "203.0.113.7", "port": 8080, "type": "http"},
  "via": "proxy:pool"
}
```

The add-on hands the first way to the player; when the player does not come up, it takes the next
without a prompt and reports the dead route back, so the pool learns. If every way fails, one message
names what was tried. On Kodi 21 the route is applied for that click to both places Kodi keeps a
proxy — the global proxy settings, and `http_proxy` for the player, which is ffmpeg and does not read
Kodi's settings — and the box's own values are put back at the next start.

To test a route by hand, the same thing is `curl -x http://203.0.113.7:8080` with the headers from the
answer, or `ffmpeg -http_proxy http://203.0.113.7:8080`. No token is needed: the media host wants the
source's headers, not the household's.

## What you change

Nothing per source. Two settings, both on the backend host, never in a committed file:

| Variable | What it is |
| --- | --- |
| `KRSTREAM_MEDIA_ROUTER` | `auto` (default) keeps the pool and offers its routes; `off` keeps every request direct |
| `KRSTREAM_MEDIA_PROXY_URL` | the operator's own proxy, tried right after direct when set, never committed |

There is no per-source switch: routing is decided by probes, for every lane alike. DRM takes the same
path. The only difference is that a DRM answer also carries the `drm` object — keysystem and licence
address — and `inputstream.adaptive` does the Widevine work in Kodi. The service never holds or
fetches a licence.

## The honest state of each lane on this network

Measured from this network, restated whenever it changes — the full evidence is in each lane's spike
report and in the [research log](providers.md):

| Lane | Playback path |
| --- | --- |
| `dotoritv` | through a route from the pool: the media edge refuses this network, an answered region does not |
| `nunoo` | **blocked**, and reported as such: the media edge refuses every route this service can reach; browse, search and the novelty feed work, and the resolver keeps answering at click time |
| `viki` | browse, search and the novelty feed only; playback stays in the community Viki add-on on the box, DRM client-side |
| `dramacool` | no playback by design: a resolve answers `501` with the reason; browse, search and the novelty feed are its job |
| `kiwidisk` | parked stub, disabled, no network |

A lane that lists but cannot play is unfinished work, and this project says so out loud rather than
leaving it silently enabled.

## Then look again

Press play on something from the first lane. If it plays, the ladder is doing its job. If it does not,
[Troubleshooting](troubleshooting.md) starts from `/v1/health` and works down, and a `502` from the
service lists what it tried.

Users are responsible for the rights to the content they access.
