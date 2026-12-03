# krstream

Language: [English](index.md) · [한국어](../ko/index.md) · [Italiano](../it/index.md)

Self-hosted services that feed dynamic Korean content into Kodi.

krstream is a small backend you run on your own Docker host plus a thin Kodi add-on. The backend
polls community third-party sources for Korean drama, variety, news and movies, parses the live
responses in code, stores every item with the timestamp it was first seen, and serves a JSON API.
The add-on does nothing but call that API, so the content it shows is always as fresh as the last
poll, never a playlist frozen at build time.

Users are responsible for the rights to the content they access.

## Why it exists

Most Kodi add-ons for Korean content are either a hand-made playlist that rots, or a browser
automation stack that cannot run on a TV box. krstream keeps the hard part on a machine that can
do it — a container that polls, parses, caches and resolves — and keeps the add-on thin enough to
run on LibreELEC and Android with the Python standard library only.

## How it fits together

```mermaid
flowchart LR
  subgraph src["Third-party sources (live)"]
    S1["dotoritv<br/>server-rendered HTML"]
    S5["nunoo<br/>server-rendered HTML"]
    S2["Viki public API"]
    S3["dramacool<br/>community"]
    S4["kiwidisk<br/>parked stub"]
  end

  subgraph host["Docker host — one compose stack"]
    P["poll loop<br/>every 10–15 min"]
    DB[("SQLite<br/>series · items · first_seen_at")]
    API["HTTP API /v1<br/>FastAPI + accounts"]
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

One container, one SQLite file, no Redis, no object storage, no web UI. The add-on is a separate
thin client: the backend cannot push anything into Kodi.

## What is in the box

| Piece | What it does |
| --- | --- |
| Source adapters | One module per source: `dotoritv`, `nunoo` and `viki` run live at runtime (Viki reads its client identifier from the provider's public web client, so it needs no secret), plus the parked `dramacool` lane and a `kiwidisk` stub. |
| Poll loop | APScheduler, 10–15 minutes per adapter, conditional GET, aggressive cache, single-flight, exponential backoff, per-host circuit breaker. |
| Storage | SQLite: `series`, `items` (with `first_seen_at`), `adapters` registry. Additive migrations only. |
| HTTP API | `/v1/health`, `/v1/sources`, `/v1/categories`, `/v1/series`, `/v1/series/{id}/episodes`, `/v1/news?limit=&offset=`, `/v1/new?since=`, `/v1/search?q=`, `POST /v1/resolve`, `/v1/stats`. API key or HTTP Basic, plus a small `/web` interface for accounts. |
| Resolver | Called on click: returns a playable URL now, or a manifest plus license URL when the stream is DRM. Never a URL baked at build time. |
| Kodi add-on | Four doors: News · Channels · Search · Settings. Channels browses each source's own live sections, aggregated and per provider; a title found by several sources asks which one to play from. Plays direct streams itself and hands DRM to `inputstream.adaptive`. |

## Status

krstream is built one roadmap step per release. The table below is the honest state of `main`.

| Step | Scope | State |
| --- | --- | --- |
| 1 | Spike on the dotoritv source, written report, evidence recorded | done — [report](spike-dotoritv.md) |
| 2 | Repository skeleton, CI, docs site, README and changelog in English, Korean and Italian | done |
| 3 | Backend core: adapter interface, database, `dotoritv` parser tested on in-code pages | done |
| 4 | Poll loop, `/v1` API, accounts, health, compose file, `deploy.sh` | done |
| 5 | Kodi add-on skeleton: settings, menus, live list from the API | done |
| 6 | Playback: direct first, then DRM passthrough | done |
| 7 | Search, new-feed cursor, Korean and Italian strings | shipped inside 0.5.0; refinement planned |
| 8 | Viki browse adapter: browse, search and new releases | done |
| 9 | nunoo adapter (the nunoo source): parser, episode list, search; playback reported blocked — the edge refuses every route we reach | done — v0.15.0, [report](spike-nunoo.md) |
| 10 | Dramacool adapter: browse, search and the novelty feed, one live source | done |
| 11 | kiwidisk stub: interface plus a disabled stub | done |
| 12 | Documentation depth, screenshots, troubleshooting | done — v0.16.0 |
| 13 | Media router: discovered proxy pool, per-host fallback, bans, TTL blacklist, evidence-based deletion | done |
| 14 | Dynamic categories read live per source, the four-door navigation (News · Channels · Search · Settings) with aggregated and per-provider views, and the cross-provider chooser | done — v0.22.0, [menus](navigation.md) |

The backend image, the compose stack and `scripts/deploy.sh` exist as of step 4 and are exercised
on a real Docker host. As of this release the image the stack runs is the one the pipeline publishes:
a release publishes its version tag and `latest` from the same build, and the stack runs that
published `latest` rather than one built on a workstation. As of step 5 the add-on is installed on Kodi 21 from the release zip and
lists categories, series, episodes, search results and the novelty feed from the live API. As of
step 6 a click in that list is resolved on the spot and handed to the player: a direct stream with
the conditions the source asked for, a DRM stream to `inputstream.adaptive`, subtitles attached when
the source lists them. As of step 8 the Viki lane is live as well: four browse lanes, a search that
takes Korean input and the novelty feed, all answered by its public API, with playback deliberately
left to the community add-on on the box. Everything on this site that is not built yet is marked as
planned rather than described as working.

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
