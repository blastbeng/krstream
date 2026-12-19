# krstream

Language: [English](index.md) · [한국어](../ko/index.md) · [Italiano](../it/index.md)

Self-hosted services that feed dynamic Korean content into Kodi.

krstream is a small backend you run on your own Docker host plus a thin Kodi add-on. The backend
polls community third-party sources for Korean drama, variety, news and movies, parses the live
responses in code, stores every item with the timestamp it was first seen, and serves a JSON API.
The add-on does nothing but call that API, so the content it shows is always as fresh as the last
poll, never a playlist frozen at build time.

It is also a relay: when a stream cannot reach your network from the source, the backend
manufactures a route — through a proved third-party proxy, through the VPN client it runs inside its
own container, or through its own address. Media passes through memory and is forgotten; nothing is
stored.

Users are responsible for the rights to the content they access.

![Architecture: live third-party sources, one backend that indexes and relays, a thin Kodi client](../assets/architecture.svg)

## Why it exists

Most Kodi add-ons for Korean content are either a hand-made playlist that rots, or a browser
automation stack that cannot run on a TV box. krstream keeps the hard part on a machine that can
do it — a container that polls, parses, stores and resolves — and keeps the add-on thin enough to
run on LibreELEC and Android with the Python standard library only.

## What is in the box

| Piece | What it does |
| --- | --- |
| Source adapters | One module per source. `dotoritv` and `nuunuu` are the two primaries (the family name is what the menus show; the front each answers on today is the finder's runtime data), live at runtime; `dramacool` is enabled as a community catalogue lane with live WordPress categories, listings, search, synopsis, poster URL and the source's player chain; `viki` is enabled for browse, search and new releases; `kiwidisk` is enabled as a live catalogue indexer that carries the source's synopsis and poster URL while reporting its signed-in paid playback blocker honestly. A source's front domain is discovered at runtime, never configured. |
| Poll loop | APScheduler, 10–15 minutes per adapter, conditional GET, aggressive cache, single-flight, exponential backoff, per-host circuit breaker. |
| Storage | SQLite: `series`, `items` (with `first_seen_at`, `description`, `poster_url`), `categories`, `adapters`, `endpoints`, proxies and per-host route memory. Additive migrations only. |
| HTTP API | `/v1/health`, `/v1/sources`, `/v1/categories`, `/v1/series`, `/v1/series/{id}/episodes`, `/v1/news`, `/v1/new`, `/v1/search`, `/v1/stats`, `POST /v1/resolve`, `POST /v1/playback/failed`, and the media surface `/v1/relay/{token}`. An API key works on every path; a username and password only from the LAN/VPN; `/web` is never public. |
| Resolver | Called on click: returns an ordered list of ways to play, each probed — direct, relay, relay through the pool, relay through the in-container VPN. Never a URL baked at build time. |
| Kodi add-on | Four doors: News · Channels · Search · Settings. Channels browses each source's own live sections, aggregated and per provider; a title found by several sources asks which one to play from. It plays direct URLs and relay URLs the same way, and falls back to the next method without a popup. |

## How a click plays

`POST /v1/resolve` answers with a list, not a single URL. The add-on plays the first method; when it
dies under the player it calls `POST /v1/playback/failed` and plays the next one. Every non-direct
route is a relay sub-path fetched by the backend, so the add-on runs no proxy and no VPN. Only a
fully exhausted ladder reports "no route", with the attempt trace.

Read [Media routing and the proxy pool](proxy-routing.md) for the method shapes and the isolation
rules.

## Status

This table is the honest state of `main`, not a promise about a future release.

| Area | State |
| --- | --- |
| Backend, poll loop, `/v1` API, SQLite, migrations | working |
| `dotoritv` — first primary | live: categories, series, episodes, search, news, description + poster URL, resolve through the ladder |
| `nuunuu` — second primary | live: same surface, front discovered at runtime |
| Relay, worldwide proxy pool, in-container VPN | in place: capability tokens and caps, pool ranking and blacklists, WireGuard/OpenVPN rung behind `NET_ADMIN` and `/dev/net/tun` |
| Kodi add-on, installer, self-update | working: menus from `/v1/sources`, metadata rendering, automatic fallback, one CI zip |
| `viki` | enabled for browse, search and new releases; its streams are protected (FairPlay on HLS, PlayReady and Widevine on DASH) and the licence is issued only to the provider's own app client, so a protected item answers the designed "browsing only" message |
| `dramacool` | enabled live community catalogue lane: categories, listings, search, synopsis and poster URL, and a player chain resolved at click time with the source's referer |
| `kiwidisk` | enabled live catalogue indexer: categories, browse, search, synopsis and poster URL from the live source; playback is gated by the source's signed-in paid session and `resolve` answers 501 naming the blocker (account credentials, if any, live only in the on-host secret) |

![The krstream add-on listing Korean drama series in Kodi](../assets/kodi-series-ko.png)

## Start here

- [Quick start](quick-start.md) — what you will run and how the stack is laid out.
- [Install the Kodi add-on](install-addon.md) — from a zip, then point it at your backend.
- [The menus in Kodi](navigation.md) — the four doors, the per-source views and how a title is
  played from the source you choose.
- [Configuration](configuration.md) — every environment variable and add-on setting.
- [Architecture](architecture.md) — components, data flow, politeness rules.
- [Sources and adapters](sources.md) — what each adapter provides, and what it does not.
- [Troubleshooting](troubleshooting.md) and [FAQ](faq.md) — when something is not green.

## Project documents

- [README](https://github.com/blastbeng/krstream#readme) ·
  [한국어](https://github.com/blastbeng/krstream/blob/main/README.ko.md) ·
  [Italiano](https://github.com/blastbeng/krstream/blob/main/README.it.md)
- [CHANGELOG](https://github.com/blastbeng/krstream/blob/main/CHANGELOG.md)
- [CONTRIBUTING](contributing.md)
- [LICENSE](license.md) — MIT for our own code.

## Sponsor this project

krstream is a spare-time project: no ads, no telemetry, no paid tier. If it earned a place in your
setup, a one-off tip pays for the time behind the next fix.

[![Sponsor on GitHub](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![Donate with PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)
