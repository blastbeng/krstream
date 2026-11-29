# Architecture

Language: [English](architecture.md) · [한국어](../ko/architecture.md) · [Italiano](../it/architecture.md)

Two processes, one contract:

- a **backend** container that polls sources, parses them, stores what it finds and resolves streams
  on demand;
- a **thin Kodi add-on** that only speaks HTTP to that backend.

The backend can never push anything into Kodi, and the add-on never parses a third-party page.

## Data flow

```mermaid
sequenceDiagram
  participant Src as Third-party source
  participant Poll as Poll loop
  participant DB as SQLite
  participant API as /v1 API
  participant Addon as Kodi add-on
  participant CDN as Stream host

  loop every 10–15 min, per adapter
    Poll->>Src: conditional GET (If-None-Match / If-Modified-Since)
    Src-->>Poll: HTML or JSON
    Poll->>Poll: parse with code, normalize
    Poll->>DB: upsert series + items (first_seen_at)
  end

  Addon->>API: GET /v1/new?since=<last visit>
  API->>DB: select items by first_seen_at
  API-->>Addon: JSON list
  Addon->>API: POST /v1/resolve {source, id}
  API->>Src: fetch the page that carries the media URL
  Src-->>API: page with the URL
  API-->>Addon: {url, headers, expires_at, is_direct, drm}
  Addon->>CDN: play (direct, or via inputstream.adaptive for DRM)
```

## Components

| Component | Choice | Why |
| --- | --- | --- |
| Web framework | FastAPI on `python:3.12-slim` | Sync SQLite work, async HTTP, typed responses, tiny image. |
| Scheduler | APScheduler | One poll job per adapter, jittered, no external queue. |
| Storage | One SQLite file in a named volume | Disk on the host is tight; no Redis, no object storage, no second service. |
| HTTP client | One hardened client per adapter | Conditional GET, timeouts, retry with backoff, per-host circuit breaker. |
| Client | Kodi add-on, stdlib + `requests` | Must run on LibreELEC x86_64 and Android Kodi 21; no compiled dependencies. |

## Adapter contract

Every source is a module implementing the same small interface, so the API and the poll loop never
learn source-specific details:

```python
class SourceAdapter(ABC):
    name: str                     # "primary", "viki_api", "secondary", "kiwidisk"
    enabled: bool                 # parked adapters ship disabled

    def categories(self) -> Sequence[Category]: ...
    def listing_path(self, category: str) -> str: ...

    def parse_listing(self, html, category, *, now=None) -> list[ContentItem]: ...  # pure
    def play_path(self, item) -> str: ...
    def parse_play_page(self, html, item=None) -> ResolvedStream: ...               # pure

    def fetch_listing(self, category) -> list[ContentItem]: ...                     # live
    def resolve(self, item) -> ResolvedStream: ...                                  # live
```

The pure methods take a page that is already in memory; the live ones go through an injected
`fetch` callable. That split is why the same parser is exercised offline in CI and why a committed
capture can never become the answer at runtime.

`resolve()` returns `url`, `headers`, `expires_at`, `is_direct`, `drm` (or `null`) and `subtitles`.
An adapter that cannot resolve returns an explicit error, never a stale URL and never a guess. The
contract is implemented in `backend/krstream/adapters/base.py`; the primary source is
`backend/krstream/adapters/primary.py`.

## Database

Three tables, additive migrations only, applied in file-name order from
`backend/krstream/migrations/` and recorded in `schema_migrations`:

| Table | Key columns |
| --- | --- |
| `series` | `id`, `source`, `source_id`, `title`, `category`, `poster_url`, `first_seen_at`, `last_seen_at` |
| `items` | `id`, `source`, `source_id`, `series_id`, `title`, `episode_no`, `episode_label`, `published_at`, `published_hint`, `page_path`, `data_target`, `thumb_url`, `uploader`, `payload_hash`, `first_seen_at`, `last_seen_at` |
| `adapters` | `name`, `enabled`, `last_poll_at`, `last_ok_at`, `last_error`, `breaker_state` |

Uniqueness is `(source, source_id)` on both tables, so a repeated poll is an upsert and cannot
duplicate rows. `first_seen_at` is written once and never updated: it is what makes
`/v1/new?since=` meaningful, even when the source itself does not publish a date. The source
publishes relative times ("4 시간 전"), which are stored next to the absolute value we derived from
them, so a parsing change is visible instead of silent.

## Politeness

- At most one poll every 10 minutes per adapter, enforced in code, not by convention.
- Conditional GET and a response cache inside the poll window.
- Single-flight: a second poll request for the same adapter waits for the first, it does not
  duplicate traffic.
- Exponential backoff on errors, per-host circuit breaker that opens after repeated failures and
  closes on its own.
- Honest `User-Agent` with the project name and URL. No cookie replay beyond what a source's own
  public pages set, no evasion of access controls.

## Failure semantics

- A source that changes shape fails loudly: the adapter records the parse error, `/v1/health` shows
  it, and the catalogue keeps the last good data instead of inventing rows.
- Committed fixtures are test inputs only. If a fixture is renamed or deleted, the service still
  works because it never reads fixtures at runtime — that is an explicit acceptance test.
- Killing the network for two minutes opens the breaker and closes it again without a crash loop;
  restarting the stack keeps the data because it lives in the volume.

## DRM boundary

The container never decrypts anything. For a DRM item the backend returns the manifest plus the
license URL, and `inputstream.adaptive` in Kodi does the Widevine exchange on the client. No
Widevine library, no CDM, no proxy of license traffic in the image.

## Security posture

- One shared bearer token, checked on every `/v1` call except `/v1/health`.
- LAN only: no public exposure, no tunnel, no port forwarding in the documented path.
- Secrets live on the host outside the repository, mode 600; compose interpolates them.
- Logs go to stdout with tokens, cookies and account identifiers redacted.
- The container runs unprivileged, with a read-only root filesystem where the image allows it.

## Deployment layout

One stack per directory under the host's stacks directory, driven by its existing
`docker-compose@<name>.service` systemd unit. krstream ships a compose file and an idempotent
`scripts/deploy.sh` (pull, migrate, up, health, verify) rather than its own supervisor, and it does
not touch the other stacks on the host.
