# krstream

English · [한국어](README.ko.md) · [Italiano](README.it.md)

**Guides and tutorials live on the documentation site: <https://blastbeng.github.io/krstream/>** —
quick start, configuration, installing the add-on with the [installer](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip),
its self-update, troubleshooting and FAQ.

[![CI](https://github.com/blastbeng/krstream/actions/workflows/ci.yml/badge.svg)](https://github.com/blastbeng/krstream/actions/workflows/ci.yml)
[![Docs](https://github.com/blastbeng/krstream/actions/workflows/pages.yml/badge.svg)](https://blastbeng.github.io/krstream/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Self-hosted services that feed dynamic Korean content into Kodi.

krstream is a small backend you run on your own Docker host, plus a thin Kodi add-on. The backend
polls community third-party sources for Korean drama, variety, news and movies, parses the live
responses in code, stores every item with the moment it was first seen, and serves a JSON API. The
add-on only calls that API, so what you browse is always as fresh as the last poll — never a
playlist frozen at build time.

It is also a **relay**: when a stream cannot reach your network from the source, the backend
manufactures a route — through a proved third-party proxy, through the VPN client it runs inside its
own container, or through its own address. Media passes through memory and is forgotten; nothing is
stored.

Users are responsible for the rights to the content they access.

![Architecture: live third-party sources, one backend that indexes and relays, a thin Kodi client](docs/assets/architecture.svg)

## What it does

- **Live, not sampled.** Every adapter polls its source on a 10–15 minute budget, parses the page it
  got, and upserts the result. A source that changes shape fails loudly; no captured page is ever
  served as an answer.
- **Categories are the source's.** A section list is read on every poll and rewritten in SQLite, so
  a category the source adds, renames or drops follows on the next refresh with no code change.
- **The metadata is the source's.** Every element carries the synopsis the source publishes and the
  absolute URL of its poster. No invented text, no placeholder image; when a source has no image the
  poster is `null` and the client draws its own icon.
- **A route at click time.** `/v1/resolve` returns an ordered list of ways to play, each already
  probed. The add-on plays the first and asks for the next on failure — direct, relay, proxy or VPN.
- **DRM stays in Kodi.** The backend hands over a manifest, a license URL and the keysystem;
  `inputstream.adaptive` does the decryption. DRM and non-DRM take the same route and the same ladder.
- **Nothing is stored.** One SQLite file for the catalogue, one container, no Redis, no object
  storage, no media file, no image cache and no image endpoint.

## Architecture

Two processes, one contract:

- a **backend container** (FastAPI + APScheduler + SQLite) that polls, parses, stores and resolves;
- a **thin Kodi add-on** that only speaks HTTP — Python standard library only, no parser, no proxy,
  no VPN, no local database.

The backend can never push anything into Kodi. The add-on lists exactly what `GET /v1/sources`
reports, so a newly enabled source appears by its real name with no client release.

- **Adapters, one module each.** `dotoritv` and `nuunuu` are the two primary sources — the
  family names the menus show, with the front address the finder resolves beside them;
  `dramacool`, `viki` and `kiwidisk` complete the five-source set at their own tier. A source's front
  domain rotates, so the **URL finder** discovers it at runtime and records it with provenance and a
  TTL — no hostname is configuration.
- **Resolve is the ladder.** Direct first, then direct with the metadata the stream needs, then the
  relay from our own address, then the worldwide proxy pool, then the in-container VPN, then
  alternative transports or the same title on another enabled source.
- **The proxy pool is worldwide and empirical.** Candidates are discovered from public lists,
  proved on our own content per host, ranked by what worked for that exact host and by the sustained
  throughput measured through them, blacklisted with a TTL and removed on evidence — never chosen by
  a guessed geography.
- **The VPN is ours alone.** WireGuard and OpenVPN clients live inside the backend image, the tunnel
  runs in a private policy-routed context, only the relay's upstream sockets use it, and a dropped
  tunnel aborts the stream instead of leaking from our own address. The host's interfaces, routes
  and resolver are never touched.
- **Access is enforced in our code.** An API key authenticates a client on every path; a username
  and password is accepted only from a private or loopback peer on a direct connection. A `/web`
  path that arrived through the public entry is answered `404`, not by a proxy rule. A failed check
  never blanks a stored setting.
- **CI builds the only artifacts.** The backend image and the single `krstream-installer.zip` are
  built by GitHub Actions; the zip is published to the Release and mirrored, same bytes, in the
  Pages [`/repo/`](https://blastbeng.github.io/krstream/repo/) directory. There is no Kodi
  repository index and the add-on updates itself.

Read [Architecture](https://blastbeng.github.io/krstream/en/architecture/) for the module map and
the database schema.

## Media routing and the egress ladder

![The egress ladder: direct, direct with metadata, relay, relay through the pool, relay through the in-container VPN, then alternatives](docs/assets/egress-ladder.svg)

A media host may refuse this network outright. That is an input to the ladder, not a verdict: the
engine keeps escalating until a stream plays, for DRM and non-DRM alike. The client only ever
receives plain URLs — either the source's own, or a short-lived relay capability
(`/v1/relay/{token}`) that the backend fetches through the chosen egress. When the first method dies
under the player, the add-on calls `POST /v1/playback/failed` and plays the next one without a
popup. Only a fully exhausted ladder reports "no route", with the attempt trace.

Read [Media routing and the proxy pool](https://blastbeng.github.io/krstream/en/proxy-routing/) for
the method shapes, the relay's guarantees and the VPN isolation.

## Distribution

![One CI build publishes the same installer to the Release and to Pages; after one install the add-on updates itself](docs/assets/distribution.svg)

- One Kodi artifact, `krstream-installer.zip`, built by CI and published twice from the same run:
  the [latest Release](https://github.com/blastbeng/krstream/releases/latest) asset and the plain
  file at <https://blastbeng.github.io/krstream/repo/krstream-installer.zip> with its `.sha256`.
  Same bytes, either goes into Kodi's *Install from zip file*.
- The installer places the add-on once and never installs again. After that the add-on updates
  itself on Kodi start and on add-on start: it validates the published zip and replaces only its own
  payload. No repository is subscribed and Kodi's add-on manager is never the update path.
- The backend runs only the CI image: `ghcr.io/blastbeng/krstream-backend:latest`, pulled by
  `scripts/deploy.sh`. The box never builds.

## Screenshot

![The krstream add-on listing Korean drama series in Kodi](docs/assets/kodi-series-ko.png)

Our own add-on on a Kodi 21 box. No capture of a third-party site or app is ever published.

## Quick start

```sh
# on the Docker host, inside the stack directory
git pull --ff-only
install -d -m 700 <secrets-dir>/krstream
install -m 600 .env.example <secrets-dir>/krstream/krstream.env
# edit it: change KRSTREAM_ADMIN_PASSWORD, adjust KRSTREAM_PORT and the rest
KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

`deploy.sh` pulls the published image, applies migrations, starts the stack, waits for
`/v1/health` and for the first poll to land rows. Running it twice leaves the same state and creates
no duplicates.

Then install the add-on from the zip, open it once, and point it at `http://<host>:<port>`. The
first-run wizard asks for the language, the backend address and — optionally — an API key or a
LAN-only username and password.

- [Quick start](https://blastbeng.github.io/krstream/en/quick-start/) · [Install the add-on](https://blastbeng.github.io/krstream/en/install-addon/)
- [Configuration](https://blastbeng.github.io/krstream/en/configuration/) · [Architecture](https://blastbeng.github.io/krstream/en/architecture/)
- [Sources and adapters](https://blastbeng.github.io/krstream/en/sources/) · [Troubleshooting](https://blastbeng.github.io/krstream/en/troubleshooting/)
- [Install with the installer](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip) — one `krstream-installer.zip`; after it the add-on updates itself
- [Browsable installer directory](https://blastbeng.github.io/krstream/repo/) — the same zip, mirrored from the Release; it is not a Kodi repository
- Tutorials: [install from the zip](https://blastbeng.github.io/krstream/en/tutorials-install-from-zip/), [the add-on updates itself](https://blastbeng.github.io/krstream/en/self-update/), [Korean titles on screen](https://blastbeng.github.io/krstream/en/tutorials-korean-title-rendering/), [when direct playback fails](https://blastbeng.github.io/krstream/en/tutorials-when-direct-playback-fails/)

## State of `main`

This table is the honest state of the repository, not a promise about a future release.

| Area | State |
| --- | --- |
| Backend, poll loop, `/v1` API, SQLite, migrations | working |
| `dotoritv` — first primary | live: categories, series, episodes, search, news, description + poster URL, resolve through the ladder |
| `nuunuu` — second primary | live: same surface, front discovered at runtime |
| Relay, worldwide proxy pool, in-container VPN | in place and unit-tested: `/v1/relay/{token}` with capability tokens and caps, pool ranking and blacklists, WireGuard/OpenVPN rung behind `NET_ADMIN` and `/dev/net/tun`. The next session's test-box pass proves the relay, the pool and the VPN rung end to end |
| Kodi add-on, installer, self-update | working: menus from `/v1/sources`, metadata rendering, automatic fallback, one CI zip |
| `viki` | enabled for browse, search and new releases; its streams are protected (FairPlay on HLS, PlayReady and Widevine on DASH) and the licence is issued only to the provider's own app client, so a protected item answers the designed "browsing only" message |
| `dramacool` | enabled live community catalogue lane: live WordPress categories, listings, search, synopsis and poster URL, and a player chain resolved at click time with the source's referer |
| `kiwidisk` | enabled live catalogue indexer: categories, browse, search, the source's synopsis and poster URL; playback is gated by the source's signed-in paid session and `resolve` answers 501 naming the blocker (an operator-owned account, if present, lives only in the on-host secret) |

The [spike report on dotoritv](docs/en/spike-dotoritv.md) and the [spike report on
nuunuu](docs/en/spike-nunoo.md) document each primary's request chain with evidence. The
[provider log](docs/en/providers.md) records every candidate checked and its verdict.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI service, adapters, poll loop, discovery, egress engine, database, tests |
| `addon/` | Kodi add-on and installer, packaged as a zip by CI |
| `scripts/` | Deploy, release and repository hygiene scripts |
| `docs/` | Documentation site in English, Korean and Italian |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) first. The rules that matter: no secrets, no LAN addresses,
no hostnames of ours and no personal paths in any committed file; no captured pages in the tree
either — the tests build their inputs in code; contributions under MIT.

## Sponsor this project

krstream is a spare-time project: no ads, no telemetry, no paid tier. If it earned a place in your
setup, a one-off tip pays for the time behind the next fix.

[![Sponsor on GitHub](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![Donate with PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)

## License

MIT for our own code, see [LICENSE](LICENSE). No third-party catalogue, media, logo or trademark is
bundled or hot-linked. Users are responsible for the rights to the content they access.
