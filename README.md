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

Users are responsible for the rights to the content they access.

## Why it exists

Kodi add-ons for Korean content are usually either a hand-made playlist that rots, or a browser
automation stack that cannot run on a TV box. krstream puts the hard part — polling, parsing,
caching, resolving — in a container that can do it, and keeps the add-on thin enough to run on
LibreELEC and Android with the Python standard library only.

## Architecture

```mermaid
flowchart LR
  subgraph src["Third-party sources (live)"]
    S1["dotoritv<br/>server-rendered HTML"]
    S5["nunoo<br/>server-rendered HTML"]
    S2["Viki public API"]
    S3["the dramacool lane"]
    S4["kiwidisk<br/>parked stub"]
  end

  subgraph host["Docker host — one compose stack"]
    P["poll loop<br/>every 10–15 min"]
    DB[("SQLite<br/>series · items · first_seen_at")]
    API["HTTP API /v1<br/>FastAPI + shared token"]
    RS["resolve on click<br/>short-TTL cache"]
    P --> DB
    DB --> API
    API --> RS
  end

  subgraph client["Kodi 21 Omega"]
    A["krstream add-on<br/>thin client"]
  end

  S1 --> P
  S5 --> P
  S2 --> P
  S3 --> P
  S4 -.-> P
  A -->|"JSON, LAN only"| API
  RS -->|"mp4 / m3u8 + headers"| A
  A -->|"manifest + license URL"| DRM["inputstream.adaptive<br/>Widevine stays in Kodi"]
```

- **One container, one SQLite file.** No Redis, no object storage, no web UI.
- **Sources are adapters.** One module each, live at runtime; a source that changes shape fails
  loudly instead of serving a stale hand-made file.
- **The novelty feed is the point.** `/v1/new?since=` reports what the source published since your
  last visit, newest first — the source's own stamp, not the moment our poll happened to notice.
- **Resolve at click time.** A playable URL is produced when you press play, never baked at build.
- **DRM stays in Kodi.** The backend hands over a manifest and a license URL and nothing else.
- **A lane that cannot be reached directly is still playable.** When a media edge refuses this
  network, a route ladder walks direct → operator proxy → the route that last worked → a pool of
  public proxies the service discovers and verifies on a schedule; failing proxies are banned,
  blacklisted for a TTL and deleted only on evidence. See
  [media routing and the proxy pool](https://blastbeng.github.io/krstream/proxy-routing/).

## Screenshot

![The krstream add-on listing Korean drama series in Kodi](docs/assets/kodi-series-ko.png)

## Quick start

```sh
# on the Docker host, inside the stack directory
git pull --ff-only
install -d -m 700 <secrets-dir>/krstream
install -m 600 /dev/null <secrets-dir>/krstream/krstream.env
# fill in KRSTREAM_API_TOKEN and, if needed, KRSTREAM_PORT; source addresses are discovered at runtime
KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

`deploy.sh` pulls when the stack directory is a git checkout, pulls the published image, applies
migrations, starts the stack, waits for `/v1/health` and waits for the first poll to land rows.
Running it twice leaves the same state and creates no duplicates. The image it runs is the one the
pipeline publishes — `ghcr.io/blastbeng/krstream-backend`, floating tag `latest`. The Kodi artifact that consumes
this API is `krstream-installer.zip`, attached to every [release](https://github.com/blastbeng/krstream/releases).

- [Quick start](https://blastbeng.github.io/krstream/en/quick-start/) · [Install the add-on](https://blastbeng.github.io/krstream/en/install-addon/)
- [Configuration](https://blastbeng.github.io/krstream/en/configuration/) · [Architecture](https://blastbeng.github.io/krstream/en/architecture/)
- [Sources and adapters](https://blastbeng.github.io/krstream/en/sources/) · [Troubleshooting](https://blastbeng.github.io/krstream/en/troubleshooting/)
- [Install with the installer](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip) — one `krstream-installer.zip`; after it the add-on updates itself when Kodi starts and every time it is opened
- [Browsable installer directory](https://blastbeng.github.io/krstream/repo/) — the same zip, mirrored from the Release for Kodi's *Install from zip file*; it is not a Kodi repository and Kodi never updates from it
- Start here: [install the add-on from the zip](https://blastbeng.github.io/krstream/en/tutorials-install-from-zip/), [the add-on updates itself](https://blastbeng.github.io/krstream/en/self-update/), [Korean titles on screen](https://blastbeng.github.io/krstream/en/tutorials-korean-title-rendering/), [when direct playback fails](https://blastbeng.github.io/krstream/en/tutorials-when-direct-playback-fails/)

## Status

One roadmap step per release; this table is the honest state of `main`.

| Step | Scope | State |
| --- | --- | --- |
| 1 | Spike on the dotoritv source, written report, evidence recorded | done |
| 2 | Repository skeleton, CI, docs site, README and changelog in en/ko/it | done |
| 3 | Backend core: adapter interface, database, `dotoritv` parser on in-code pages | done |
| 4 | Poll loop, `/v1` API, token, health, compose file, `deploy.sh` | done |
| 5 | Kodi add-on skeleton: settings, menus, live list from the API | done |
| 6 | Playback: direct first, then DRM passthrough | done |
| 7 | Search, new-feed cursor, Korean and Italian strings | shipped inside 0.5.0; refinement planned |
| 8 | Viki browse adapter: browse, search and new releases | done |
| 9 | nunoo adapter (the nunoo source): parser, episode list, search; playback reported blocked — the edge refuses every route we reach | done — v0.15.0 |
| 10 | Dramacool adapter: browse, search and the novelty feed, one live source | done |
| 11 | kiwidisk stub: interface plus a disabled stub | done |
| 12 | Documentation depth, screenshots, troubleshooting | done — v0.16.0 |

The backend container, the compose file, the deploy script and the add-on exist today. The
screenshot above is our own UI on a Kodi 21 box; no capture of a third-party site or app is ever
published.

## Sources

| Adapter | Provides | State |
| --- | --- | --- |
| `dotoritv` | Categories, series, episodes, search, novelty feed; same-day uploads | live from step 4: poll, store, novelty feed, resolve |
| `nunoo` | Categories, series, episodes, search, novelty feed; search answered live; day-granular stamps | live from step 9: poll, store, novelty feed, search, resolve |
| `viki` | Browse, search, new releases only — playback stays in the community add-on on the box | live from step 8 |
| `dramacool` | Community sources for Korean content hosted abroad: browse, search, novelty feed | live from step 10 |
| `kiwidisk` | Interface plus a disabled stub; paid tier, not implemented | parked stub from step 11: registered, boots disabled, no network |

The [spike report on dotoritv](docs/en/spike-dotoritv.md) and the [spike report on the
second](docs/en/spike-nunoo.md) document each source's request chain with evidence: media URLs
are rendered by the server, no login is involved, and the stream hosts refuse our network for direct
playback — which is why playback runs through the media proxy. The [provider research
log](docs/en/providers.md) records every candidate checked and its verdict.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI service, adapters, poll loop, database, tests |
| `addon/` | Kodi add-on, packaged as a zip by CI |
| `scripts/` | Deploy, release and repository hygiene scripts |
| `docs/` | Documentation site in English, Korean and Italian |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) first. The rules that matter: no secrets, no LAN addresses,
no hostnames and no personal paths in any committed file; no captured pages in the tree either — the
tests build their inputs in code; contributions under MIT.

## Sponsor this project

krstream is a spare-time project: no ads, no telemetry, no paid tier. If it earned a place in your
setup, a one-off tip pays for the time behind the next fix.

[![Sponsor on GitHub](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![Donate with PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)

## License

MIT for our own code, see [LICENSE](LICENSE). No third-party catalogue, media, logo or trademark is
bundled or hot-linked. Users are responsible for the rights to the content they access.
