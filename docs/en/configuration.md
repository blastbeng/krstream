# Configuration

Language: [English](configuration.md) · [한국어](../ko/configuration.md) · [Italiano](../it/configuration.md)

There are two configuration surfaces: the backend (environment variables in the on-host secrets
file) and the add-on (Kodi settings). Nothing else needs editing, and no configuration value is
ever committed.

## Backend environment

The file is read by compose from the on-host secrets directory, for example
`<secrets-dir>/krstream/krstream.env`, mode 600. [`/.env.example`](https://github.com/blastbeng/krstream/blob/main/.env.example)
lists every key with a placeholder.

| Variable | Default | Purpose |
| --- | --- | --- |
| `KRSTREAM_API_TOKEN` | — (required) | The single shared token every `/v1` call must present as `Authorization: Bearer <token>`. The service refuses to start without it. |
| `KRSTREAM_HOST` | `0.0.0.0` | Bind address inside the container. |
| `KRSTREAM_PORT` | `8080` | Port inside the container; compose maps it to the host. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | The one SQLite file, in the container volume. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Logs go to stdout and are redacted. |
| `KRSTREAM_ADAPTERS` | all enabled except parked ones | Comma-separated adapter names to enable, e.g. `primary,viki_api`. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | Poll cadence per adapter. Values below `10` are rejected. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | How long a fetched source page may be reused inside the poll loop. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | How long a resolved stream URL may be reused by `/v1/resolve`. Kept short on purpose. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+repository URL)` | Honest User-Agent sent to every source. Do not disguise the client. |
| `KRSTREAM_PRIMARY_BASE_URL` | — | Base URL of the primary source, set by the operator, never committed. |
| `KRSTREAM_VIKI_APP` | `100005a` | Viki public client id published in the community add-on source. |
| `KRSTREAM_VIKI_APP_SECRET` | published value | Viki public client secret, same origin. Committable: it is not a user credential. |
| `KRSTREAM_VIKI_DEVICE_ID` | published value | Device id used by that add-on. |
| `KRSTREAM_VIKI_APP_VERSION` | published value | App version used by that add-on. |
| `KRSTREAM_SECONDARY_BASE_URL` | — | Base URL of the secondary community source, operator supplied. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | Read only by the parked kiwidisk stub, which stays disabled. Paid tier, not implemented. |

Rules of thumb:

- **Never** put a value in `.env.example`, in compose, in docs or in tests. Only placeholders.
- Changing `KRSTREAM_ADAPTERS` or `KRSTREAM_POLL_INTERVAL_MINUTES` needs only a stack restart:
  both are read at boot.
- The database path must stay inside the volume. Migrations are additive and run at start-up, so a
  restart after an update never drops the catalogue.

## Add-on settings

`settings.xml` carries exactly one meaningful setting plus cache controls, so there is nothing to
misconfigure:

| Setting id | Default | Purpose |
| --- | --- | --- |
| `backend_url` | empty | `http://<host>:<port>` of your backend. Required. |
| `api_token` | empty | The same value as `KRSTREAM_API_TOKEN`. |
| `cache_ttl` | `300` | Seconds a menu list is reused before asking the backend again. |
| `new_page_size` | `50` | Items per page in "New since last visit". |
| `preferred_audio` | `ko` | Hint passed to the player when a stream carries several audio tracks. |

The add-on keeps exactly one piece of state on the Kodi box: the timestamp of your last visit to
the new feed. Everything else is requested from the backend.

## Endpoints

All responses are JSON. Every request needs the token.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/v1/health` | Adapter states, last poll, circuit breaker state. No token needed, no data leaked. |
| `GET` | `/v1/categories` | Categories grouped by adapter. |
| `GET` | `/v1/series?category=&source=` | Series list, filtered. |
| `GET` | `/v1/series/{id}/episodes` | Episodes of one series, newest first. |
| `GET` | `/v1/new?since=<iso>&source=` | The novelty feed: everything with `first_seen_at` after `since`. |
| `GET` | `/v1/search?q=` | Text search over titles, Korean input accepted. |
| `POST` | `/v1/resolve` | `{source, id}` → `{url, headers{}, expires_at, is_direct, drm, subtitles[]}`. |
| `GET` | `/v1/stats` | Counts per adapter, database size, last poll durations. |

`/v1/resolve` is the only endpoint that talks to a source at request time. It returns a URL that
works now, and an `expires_at` you can trust for a couple of minutes; the add-on calls it again the
next time you press play.

## Ports and exposure

The service listens on one port on the LAN. There is no public domain, no tunnel and no reverse
proxy requirement. If your host already runs a reverse proxy on `:80`/`:443`, that is the future
hook for TLS on the LAN, not a supported configuration today.
