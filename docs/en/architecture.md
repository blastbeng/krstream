# Architecture

Language: [English](architecture.md) · [한국어](../ko/architecture.md) · [Italiano](../it/architecture.md)

Two processes, one contract:

- a **backend** container that polls sources, parses them, stores what it finds and resolves streams
  on demand;
- a **thin Kodi add-on** that only speaks HTTP to that backend.

The backend can never push anything into Kodi, and the add-on never parses a third-party page.

![krstream architecture: live sources, one backend that indexes and relays, a thin Kodi client](../assets/architecture.svg)

## Data flow

```mermaid
sequenceDiagram
  participant Src as Third-party source
  participant Poll as Poll loop
  participant DB as SQLite
  participant API as /v1 API
  participant Ladder as Egress ladder
  participant Relay as /v1/relay
  participant Addon as Kodi add-on

  loop every 10–15 min, per adapter
    Poll->>Src: conditional GET (If-None-Match / If-Modified-Since)
    Src-->>Poll: HTML or JSON
    Poll->>Poll: parse with code, normalize
    Poll->>DB: upsert series + items (first_seen_at, description, poster_url)
  end

  Addon->>API: GET /v1/news?since=<last visit>
  API->>DB: select the newest items, paginated
  API-->>Addon: JSON list (description + poster URL)

  Addon->>API: POST /v1/resolve {source, id}
  API->>Src: fetch the page that carries the media address
  API->>Ladder: probe direct, then relay, pool and VPN
  Ladder-->>API: ordered methods, each with its evidence
  API-->>Addon: methods[] + trace
  Addon->>Relay: GET /v1/relay/{token} (when the method is a relay)
  Relay->>Src: stream through the chosen egress
  Src-->>Relay: bytes
  Relay-->>Addon: bytes, in bounded memory
  Addon->>API: POST /v1/playback/failed (when the first method dies)
  API-->>Addon: the next method, or the exhausted trace
```

## Components

| Component | Choice | Why |
| --- | --- | --- |
| Web framework | FastAPI on `python:3.12-slim` | Sync SQLite and source requests run in FastAPI's worker threads; typed responses, tiny image. |
| Scheduler | APScheduler | One poll job per adapter, jittered, no external queue. |
| Storage | One SQLite file in a named volume | Disk on the host is tight; no Redis, no object storage, no second service. |
| HTTP client | One hardened client per adapter | Conditional GET, timeouts, retry with backoff, per-host circuit breaker. |
| Client | Kodi add-on, stdlib only | Must run on LibreELEC x86_64 and Android Kodi 21; no compiled dependencies. |

## Runtime as built

| Module | Responsibility |
| --- | --- |
| `krstream/config.py` | Reads and validates the environment once; a missing or placeholder value stops the boot instead of producing requests to nowhere. |
| `krstream/httpclient.py` | Conditional GET, per-URL single-flight, a TTL cache, one retry with backoff, a per-host circuit breaker and an honest User-Agent. Adapters receive it as a plain `fetch` callable. Only host failures (5xx, 401/403/429, a network error) count for the breaker and retire a remembered front; a plain 4xx answer from a healthy host does neither, and the adapter still reports the error. Health and breaker reporting read the remembered address without starting a discovery search. |
| `krstream/discovery.py` | Where each source answers today: one rule per lane (the queries and the marker that proves a candidate), candidate ranking and the blocklist of hosts that are never a source, proof by fetching the probe path, one hop into result pages, decoding of the redirects some engines wrap their answers in, a short back-off after a search that found nothing, and the address remembered in the `source_hosts` table so a restart does not pay for a search. One listing without cards does not retire the front — a section the source publishes empty looks the same — and a poll retires it only when every lane came back that way while the pages still answered. |
| `krstream/mediaproxy.py` | The probe transport behind the route ladder: one small, budgeted request per route to prove it carries our content, plus the vocabulary its failures are reported in. The relay streams through the same vocabulary; this module itself is not mounted on the API and rewrites nothing. |
| `krstream/relay.py` | The only media surface: capability tokens bound to one item, method and client; Range passthrough; HLS/DASH manifest, key, init-map and subtitle rewriting so every segment comes through us; license passthrough when that host is blocked; bounded in-memory buffers, abort on disconnect, hard concurrency caps, zero bytes on disk. When one upstream connection is throttled below the stream's own bitrate, the relay reads that object — a 206 answer or a full 200 that advertises byte ranges — over two ranged connections in object order, drawn from the same per-host budget. |
| `krstream/vpn.py` | The in-container VPN rung: discovers public WireGuard/OpenVPN profiles or reads the operator's own from the secrets directory, runs one tunnel inside a private policy-routed context, marks only the relay's upstream sockets, refuses instead of leaking when the tunnel is down, and tears everything down on stop. |
| `krstream/proxypool.py`, `proxysources.py`, `proxyrouter.py` | The proxy pool and its router: public proxies discovered from keyless lists on a schedule, verified through a neutral endpoint that reveals their exit country, ranked per host (what a candidate has already done for that host, then its country, then the sustained throughput measured through it and its latency), and removed by ban, TTL blacklist and evidence-based deletion. The router proves which address can carry a host and feeds every outcome back; the ladder itself lives in `api.py` and the bytes travel through `relay.py`. |
| `krstream/poller.py` | One job per adapter: the source's own category list is read live first and stored (a failed read falls back to the last stored list and is reported), then every category is fetched, parsed and upserted. A failed category is recorded and the good pages are kept; an adapter with no successful category is not marked successful. Page 1 of every lane is read each poll; deeper pages of a paginated grid are walked across polls inside a per-adapter page budget. |
| `krstream/storage.py` | One SQLite connection behind a lock: the scheduler thread writes, API workers read, migrations run at start-up. |
| `krstream/api.py` | The `/v1` routes, the credential dependency (API key or HTTP Basic), the short resolve cache and the health report. |
| `krstream/auth.py` | Password derivations, API-key digests, sessions, registration and approval rules. |
| `krstream/web.py` | The small server-rendered interface: sign in, register, dashboard/configuration, administrator approval. |
| `krstream/__main__.py` | Entry point: logging with URL redaction, migrations, APScheduler (one interval job per adapter, 60 s jitter, immediate first run) and uvicorn. |

`--migrate-only` and `--poll-once` are the operator modes: `deploy.sh` runs the first before starting
the stack, and the second is a synchronous smoke test that prints one JSON line per adapter.

## Adapter contract

Every source is a module implementing the same small interface, so the API and the poll loop never
learn source-specific details:

```python
class SourceAdapter(ABC):
    name: str                     # "dotoritv", "nunoo", "viki", "dramacool", "kiwidisk"
    enabled: bool                 # parked adapters ship disabled

    categories_page: str = "/"     # where the source publishes its own section list
    fetches_categories: bool = False

    def fetch_categories(self) -> list[Category]: ...   # live, every poll; ``lanes()`` when the
                                                       # source has no page to read
    def lanes(self) -> Sequence[Category]: ...          # fixed API lanes, for a source without one
    def listing_path(self, category: Category) -> str: ...  # the path the source itself links

    def parse_listing(self, html, category, *, now=None) -> list[ContentItem]: ...  # pure
    def play_path(self, item) -> str: ...
    def parse_play_page(self, html, item=None) -> ResolvedStream: ...               # pure

    def fetch_listing(self, category) -> list[ContentItem]: ...                     # live
    def resolve(self, item) -> ResolvedStream: ...                                  # live
```

The pure methods take a page that is already in memory; the live ones go through an injected
`fetch` callable. That split is why the same parser is exercised offline in CI — against pages built in
`backend/tests/pages.py` — and why a stored page can never become the answer at runtime.

`resolve()` returns `url`, `headers`, `expires_at`, `is_direct`, `drm` (or `null`) and `subtitles`.
An adapter that cannot resolve returns an explicit error, never a stale URL and never a guess. The
contract is implemented in `backend/krstream/adapters/base.py`; the dotoritv source is
`backend/krstream/adapters/dotoritv.py`, the nunoo lane is
`backend/krstream/adapters/nunoo.py`, the Viki lane is `backend/krstream/adapters/viki.py`, which
reads JSON and refuses to resolve under its documented protection, and the kiwidisk lane is
`backend/krstream/adapters/kiwidisk.py`: enabled as a live indexer, it reads the source's own
navigation, browse pages, search, synopsis and poster URL, and refuses `resolve` with the honest
login/paid blocker the source itself answers — never a fabricated media URL.

Adapter addresses are runtime data resolved by the finder, with two documented canonical-platform
exceptions: `viki`'s published API address (plus its public web-client address) and `kiwidisk`'s
canonical platform entry are fixed platform services, not rotating fronts, and carry `platform_url`
constants instead of a discovery rule (§9.2/§17 amendment proposal recorded in the docs and audit).

## The add-on's two halves

The Kodi add-on is one installable zip with two entry points, and the split is a measured fact:
Kodi stops a plugin's script the moment it resolves an item, so a click cannot watch what it started.

| Entry point | What it does |
| --- | --- |
| `default.py` → `krstream.plugin` | The menus, the wizard, the settings and the click: it asks `/v1/resolve`, hands Kodi the first method — a source address or a relay capability URL — writes the hand-over note and answers Kodi with `setResolvedUrl`. It runs no proxy and no VPN. Everything after that line belongs to the service. |
| `service.py` → `krstream.service` | Runs for the whole Kodi session. It reads the note, follows the position and the distance to the end, and when a route stops carrying the stream it asks `/v1/playback/failed`, applies the next route and hands it to the player. A stop the user asked for is left alone. |

Both halves build the player item through `krstream.playback`, so a route handed over by the service
is byte-for-byte the same item the plugin would have handed over, headers, DRM properties and
subtitles included.

## Database

Additive migrations only, applied in file-name order from `backend/krstream/migrations/` and recorded
in `schema_migrations`:

| Table | Key columns |
| --- | --- |
| `series` | `id`, `source`, `source_id`, `title`, `category`, `poster_url`, `description`, `metadata_at`, `first_seen_at`, `last_seen_at` |
| `items` | `id`, `source`, `source_id`, `series_id`, `title`, `episode_no`, `episode_label`, `published_at`, `published_hint`, `page_path`, `data_target`, `thumb_url`, `description`, `uploader`, `payload_hash`, `first_seen_at`, `last_seen_at` |
| `adapters` | `name`, `enabled`, `last_poll_at`, `last_ok_at`, `last_error`, `breaker_state` |
| `categories` | `source`, `key`, `title`, `path`, `kind`, `position`, `seen_at` — rewritten from the source's own list on every poll, so a section the source dropped stops being offered |
| `source_hosts`, `endpoints` | where each source answers now, with provenance, state and the time it was last proved |
| `proxies` | the media pool: address, the hosts it proved, state, strikes, banned until |
| `credentials` | a discovered client credential, its provenance, TTL and last verification |

Uniqueness is `(source, source_id)` on both tables, so a repeated poll is an upsert and cannot
duplicate rows. `first_seen_at` is written once and never updated: it is the discovery record, and it
is no longer what the novelty cursor is checked against — the cursor is compared with the derived
publish time, because a first poll sees a whole grid at once and a six-year-old clip that happens to
sit on a category's top row is not news. The source publishes relative times ("4 시간 전"), which are
stored next to the absolute value we derived from them, so a parsing change is visible instead of
silent. An item whose publish time cannot be read is kept in the database and stays out of the feed:
the feed would rather say nothing than guess.

## Paginated discovery and the order of a listing

A browse grid is rarely one page, and a poll that reads only the first page shows only the newest slice
of a catalogue — which is exactly what an add-on would then be missing. Every adapter therefore
declares whether its grids paginate and how many extra pages one poll may ask for. On each poll the
poller reads page 1 of every category, the lane that keeps novelty and freshness exact, and then spends
that adapter's page budget on deeper pages one lane at a time: a lane keeps the budget until its own end
or until the poll's pages run out, and the lane the next poll starts from rotates, so no lane is starved
and no poll hammers one host. Draining one lane instead of sprinkling a page across all of them is what
reaches a deep archive at all — a lane hundreds of pages deep advanced less than one page per poll when
the budget was shared, so its deeper catalogue was never read. A walk of a category ends
when the source answers an empty page, when the first card of a deeper page repeats the one already
seen (the source clamped the request), or after two consecutive failures; the cursor then resets and
the walk starts again from page 2 — but only after a sweep interval of a few hours, because page 1 is
already read on every poll and re-reading a whole archive each cycle would spend the budget learning
nothing. Deeper pages carry no freshness of their own, so their items keep
the source's own order through a rank offset, and a failed deeper page is never counted against the
lane that answered page 1. Each lane's position — cursor, measured last page, rank offset, failure
count and the moment its sweep falls due — is stored in the database beside the catalogue, so a
restart, a deploy or a crash resumes the walk where it stopped instead of starting page 2 of every lane
again; the upserts are idempotent regardless, so re-reading a page cannot duplicate a row.

Every listing is ordered by release chronology, newest first. `/v1/news`, `/v1/new`, `/v1/search`, an
episode list and `/v1/series` all sort on the element's publish time; where the source prints no
release time but its own page names the month it filed the element — the cover bucket a platform
prints in its image path — that month is the chronology instead, and only an element with neither
falls back to the moment it was first seen. Ties break on the row id ascending. In
`/v1/news` a dated row always comes before an undated one, because the deep archive is read long after
it was published and a discovery instant is not a release date; undated rows follow, ordered by
discovery. One poll
writes a single timestamp for everything it found, so elements discovered together share
`first_seen_at` and the id order — the order the source itself printed — decides between them: the
newest released comes first, and a page never repeats what the previous page already showed. Series
are ordered by the release time of their newest episode, never by the poll that last touched them.

## Item metadata: the source's text and the source's image address

Every element the API returns — from `/v1/news`, `/v1/series`, an episode list, `/v1/new` and
`/v1/search` — carries two fields taken from the source itself:

- `description`: the synopsis the source page publishes, scraped by the adapter from the response it
  already reads, refreshed on each poll. A source that publishes none yields `""`; nothing is
  generated, translated, summarised or replaced by the title.
- `poster`: the absolute URL of the image the source page uses for that element. When the page has
  no image the value is `null`; the client then draws its own neutral icon.

The backend stores the address, never the bytes. It holds no image file, no thumbnail directory, no
BLOB and no endpoint whose response is an image, and it never rewrites a poster to one of our hosts.
The client hands the URL to Kodi, which fetches it from the third-party host. If a source refuses
that image to a client without a `Referer` or a cookie, that is a metadata limitation recorded in its
source log — the service does not become an image host to work around it. Where a browse grid carries
no synopsis and the programme page does, the poller asks a bounded number of pages per cycle and
records the answer, including "no synopsis", so the cost stays inside the poll budget.

## Politeness

- At most one poll every 10 minutes per adapter, enforced in code, not by convention.
- Conditional GET and a response cache inside the poll window.
- Single-flight: a second request for the same URL waits for the first, and a second poll of the
  same adapter waits for the one in progress; neither duplicates traffic.
- Exponential backoff on errors, per-host circuit breaker that opens after repeated failures and
  closes on its own.
- Honest `User-Agent` with the project name and URL. No cookie replay beyond what a source's own
  public pages set, no evasion of access controls.

## Failure semantics

- A source that changes shape fails loudly: the adapter records the parse error, `/v1/health`
  answers `status: "degraded"` with a redacted message, and the catalogue keeps the last good data
  instead of inventing rows.
- A resolve that cannot produce a fresh URL answers `502`; an open breaker answers `503` with
  `Retry-After`. Cached URLs are short-lived and are never served beyond `expires_at`.
- Test inputs are code, not captured files: the suite builds its pages in `backend/tests/pages.py`,
  so renaming or deleting nothing on disk changes the service — that is an explicit acceptance test.
- Killing the network for two minutes opens the breaker and closes it again without a crash loop;
  restarting the stack keeps the data because it lives in the volume.

## DRM boundary

The container never decrypts anything. For a DRM item the backend returns the manifest plus the
license URL, and `inputstream.adaptive` in Kodi does the Widevine exchange on the client. No
Widevine library, no CDM, no proxy of license traffic in the image.

The service is also a relay. When a stream cannot reach the player from the player's network, the
ladder manufactures a path: the player fetches `/v1/relay/<token>` and the backend fetches the source
from its own egress, through a proved proxy or through the VPN it runs inside this container. Bytes
pass through memory in bounded chunks and are forgotten; a disconnect aborts the upstream fetch.
Every non-direct route is a relay sub-path, so the add-on itself never runs a proxy or a VPN.

![The egress ladder: direct, direct with metadata, relay, relay through the pool, relay through the in-container VPN, then alternatives](../assets/egress-ladder.svg)

## Security posture

- Every `/v1` call, health included, needs an account. An **API key** (`X-Api-Key` or bearer) is
  accepted on every path. A **username and password** (HTTP Basic) is accepted only from a private
  or loopback peer on a direct connection; a request that arrived through the public entry is
  refused before the secret is verified, with a reason that names the API key. There is no shared
  token in the environment.
- The operator web interface (`/web/*`) is a LAN/VPN surface. A `/web` request that arrived through
  the public entry is answered `404` — no form, no redirect, no cookie — by a check in the request
  handler, not by a proxy rule. The reverse proxy is a plain TLS terminator: it terminates TLS and
  forwards the request unchanged, and no guarantee depends on its configuration.
- Forwarded headers (`X-Forwarded-Proto`, `-Host`, `-Port`, `-For`, `Forwarded`) are honoured only
  from the peers named in `KRSTREAM_TRUSTED_PROXIES`. A request from a trusted proxy counts as
  proxied even when the proxy names no client: an unknown origin is public, never LAN.
- Accounts register on `/web/register` and stay unusable until an administrator approves them.
  Passwords are stored as PBKDF2-HMAC-SHA256 derivations, API keys as SHA-256 digests; an API key is
  shown once, when it is created, and can be revoked without touching the password.
- Browser sessions are HttpOnly, SameSite=Lax cookies, and every state-changing web form is a POST
  with a double-submit CSRF token.
- The documented path is LAN/VPN only. An operator may publish the JSON API on one HTTPS name
  through their own reverse proxy; the project owns no domain and offers no relay to third parties.
  The relay exists for this install's own clients, and the egress tunnel runs only inside the
  backend container (§9.2b).
- Secrets live on the host outside the repository, mode 600; compose interpolates them.
- Logs go to stdout with credentials, cookies and account identifiers redacted.
- The container runs read-only and unprivileged in the host's terms — no privileged mode, no host
  network, no host PID — with exactly `NET_ADMIN` and `/dev/net/tun` for its own tunnel.

## Deployment layout

One stack per directory under the host's stacks directory, driven by its existing
`docker-compose@<name>.service` systemd unit. krstream ships a compose file and an idempotent
`scripts/deploy.sh` (pull, migrate, up, health, verify) rather than its own supervisor, and it does
not touch the other stacks on the host.
