# Tutorial: when direct playback fails

Language: [English](tutorials-when-direct-playback-fails.md) · [한국어](../ko/tutorials-when-direct-playback-fails.md) · [Italiano](../it/tutorials-when-direct-playback-fails.md)

Most of the time playback is direct: you press play, the add-on hands your player an address, and the
player pulls the stream itself. This tutorial is about the times it is not, in plain language: what
the ladder is, what the service does when a source's media edge refuses your network, and what you
actually change. The full reference is
[Media routing, the relay and the egress ladder](proxy-routing.md).

## Why some streams need a route

Browsing and playback answer from different places. A source's listing pages can be perfectly happy
with your network while its media edge — the host that actually serves the video — answers only
certain regions and refuses yours, whatever the client sends. Headers, user agents, cookies and TLS
shape change nothing, and DNS is identical for every machine on the LAN: the decision is made at the
media host, on the address of whoever asks.

So the fix is not to argue with the media host. It is to make the request come from somewhere the host
answers, and to keep every piece of the stream on that same path. The backend is a relay: it fetches
the manifest and the segments and streams them to your player, from its own egress, through a proxy
the pool proved, or through the VPN it runs inside its own container. Nothing is cached, nothing is
written to disk, and the route is chosen at the click.

## What the service hands the player

`/v1/resolve` answers with an ordered list of ways to play. The first is the source's own address,
direct. The next ones are relay capabilities: short-lived URLs bound to this item, this method and
this client.

```json
{
  "kind": "relay",
  "url": "https://krstream.example.org/v1/relay/TOKEN",
  "headers": {},
  "relay_token": "TOKEN",
  "relay_base": "https://krstream.example.org/v1/relay/TOKEN",
  "via": "relay"
}
```

The add-on hands the first way to the player; when the player does not come up, it calls
`POST /v1/playback/failed`, takes the next way without a prompt and plays it. The relay rewrites the
manifest so every segment, key and subtitle comes back through the same route, and it forwards a
licence request byte-for-byte when the licence host is the blocked one. If every way fails, one
message names what was tried.

To check a relay by hand, open the `url` with the headers from the answer — the token is the only
credential, it expires in minutes and it is bound to the client that resolved. Nothing about the
source's own address is pasted anywhere: the relay keeps it.

## What you change

Nothing per source. Two things on the backend host, never in a committed file:

| Variable | What it is |
| --- | --- |
| `KRSTREAM_MEDIA_ROUTER` | `auto` (default) keeps the proxy pool and the relay ladder; `off` keeps every request direct |
| `KRSTREAM_MEDIA_PROXY_URL` | one operator-owned proxy as a candidate, never a shortcut past the ladder |

The VPN rung needs a profile instead: put a WireGuard `.conf` or an OpenVPN `.ovpn` in
`<secrets>/vpn` (mode 600), or point `KRSTREAM_VPN_DIR` at the directory that holds it. Without a
profile the rung reports degraded and the ladder has one fewer way; it never invents a tunnel.

There is no per-source switch: routing is decided by probes, for every lane alike. DRM takes the same
path. The only difference is that a DRM answer also carries the `drm` object — keysystem and licence
address — and `inputstream.adaptive` does the Widevine work in Kodi. The service never holds, fetches
or decrypts a licence.

## Then look again

The state of each lane on this network is measured and restated whenever it changes — the full
evidence is in each lane's spike report and in the [research log](providers.md). A lane that lists but
cannot play is unfinished work, and this project says so out loud rather than leaving it silently
enabled.

Press play on something from the first lane. If it plays, the ladder is doing its job. If it does not,
[Troubleshooting](troubleshooting.md) starts from `/v1/health` and works down: the relay counters, the
pool, the tunnel state, and the trace of what the resolve tried.

Users are responsible for the rights to the content they access.
