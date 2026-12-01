# Tutorial: playback through the service

Language: [English](tutorials-playback-through-the-service.md) · [한국어](../ko/tutorials-playback-through-the-service.md) · [Italiano](../it/tutorials-playback-through-the-service.md)

Most of the time playback is direct: you press play, the add-on hands your player an address, and the
player pulls the stream itself. This tutorial is about the times it is not, in plain language: what the
media proxy is, which lanes need it here, and what you actually change. The full reference is
[Media routing and the proxy pool](proxy-routing.md).

## Why some streams need a helper

Browsing and playback answer from different places. A source's listing pages can be perfectly happy
with your network while its media edge — the host that actually serves the video — answers only certain
regions and refuses yours, whatever the client sends. Headers, user agents, cookies, TLS shape change
nothing, and DNS is identical for every machine on the LAN: the decision is made at the media host, on
the address of whoever asks.

So the fix is not to argue with the media host. It is to make the request come from somewhere the host
answers: the service fetches the stream through a route that works and streams it on to your player.
Nothing is cached and nothing is baked at build time — the resolve happens at the click, as always.

## What you change

Two settings, both on the backend host, never in a committed file — this project does not commit
hostnames:

| Variable | What it is |
| --- | --- |
| `KRSTREAM_MEDIA_PROXY_URL` | the proxy address, an `http(s)` proxy, on your host |
| `KRSTREAM_MEDIA_PROXY_SOURCES` | which enabled lanes have their media fetched through it; `all` covers every enabled lane |

Direct streams only. DRM is the exception by design: for a DRM title the backend hands the add-on the
manifest and the licence URL, `inputstream.adaptive` in Kodi does the Widevine work, and the stream
never passes through the service. The backend cannot run Widevine, and does not try to.

When a lane uses a proxy, `/v1/resolve` hands back the **source's own address** plus a `proxy` object
naming the route, and the player fetches the stream itself through that proxy: the media never passes
through krstream. The add-on applies the route for the click to both places Kodi keeps it — the global
proxy settings, and `http_proxy` for the player, which is ffmpeg and does not read Kodi's settings —
and puts the box's values back at its next start. For testing by hand, `curl -x http://<proxy-host>:<proxy-port>`
the URL with the headers from the payload, or play it with `ffmpeg -http_proxy http://<proxy-host>:<proxy-port>`,
does the same.

With `KRSTREAM_MEDIA_PROXY_MODE=service`, or when there is no route to name, the service fetches the
media itself and hands back the **service's own address** plus the headers to present. One consequence
to know when you test by hand: that address is a `/v1` endpoint behind the same shared token as the
rest of the API, so a plain `curl` without the token gets a `401` — send
`Authorization: Bearer <token>`, exactly as the resolve payload tells your player to.

## The honest state of each lane on this network

Measured from this network, restated whenever it changes — the full evidence is in each lane's spike
report and in the [research log](providers.md):

| Lane | Playback path |
| --- | --- |
| `dotoritv` | through the service: the media edge refuses this network, an answered region does not |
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
