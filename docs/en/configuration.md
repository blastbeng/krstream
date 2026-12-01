# Configuration

Language: [English](configuration.md) · [한국어](../ko/configuration.md) · [Italiano](../it/configuration.md)

There are two configuration surfaces: the backend (environment variables in the on-host secrets
file) and the add-on (Kodi settings). Nothing else needs editing, and no configuration value is
ever committed.

## Backend environment

The file is read by compose from the on-host secrets directory, for example
`<secrets-dir>/krstream/krstream.env`, mode 600. [`/.env.example`](https://github.com/blastbeng/krstream/blob/main/.env.example)
lists every key with a placeholder.

`<secrets-dir>` stands for wherever the host keeps operator state. If it keeps one directory per
compose stack — the usual convention with the LibreELEC Docker add-on — the file lives at
`<configs-dir>/krstream/krstream.env` and that path is passed as `KRSTREAM_ENV_FILE`; the stack
directory stays a plain checkout of this repository.

| Variable | Default | Purpose |
| --- | --- | --- |
| `KRSTREAM_API_TOKEN` | — (required) | The single shared token every `/v1` call must present as `Authorization: Bearer <token>`. The service refuses to start without it. |
| `KRSTREAM_HOST` | `0.0.0.0` | Bind address inside the container. |
| `KRSTREAM_PORT` | `8080` | Port inside the container; compose maps it to the host. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | The one SQLite file, in the container volume. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Logs go to stdout and are redacted. |
| `KRSTREAM_ADAPTERS` | `dotoritv` | Comma-separated adapter names to enable. The build publishes `dotoritv`, `nunoo`, `viki` and `dramacool`, plus the disabled `kiwidisk` stub; an unknown name refuses the boot instead of being ignored. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | Poll cadence per adapter. Values below `10` are rejected. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | How long a fetched source page may be reused inside the poll loop. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | How long a resolved stream URL may be reused by `/v1/resolve`. Kept short on purpose. |
| `KRSTREAM_REQUEST_TIMEOUT_SECONDS` | `20` | Per-request timeout towards a source. |
| `KRSTREAM_BREAKER_FAILURES` | `3` | Consecutive failures after which the per-host breaker opens. |
| `KRSTREAM_BREAKER_RESET_SECONDS` | `60` | First cool-down of the breaker; it doubles on each reopening, capped at 15 minutes. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+repository URL)` | Honest User-Agent sent to every source. Do not disguise the client. |
| `KRSTREAM_MEDIA_PROXY_URL` | *(empty)* | Proxy for media traffic, for the lanes named below. An `http(s)` proxy address, set by the operator, never committed. Empty means every request goes direct. |
| `KRSTREAM_MEDIA_PROXY_SOURCES` | *(empty)* | Which enabled lanes may be given a proxy route. Direct streams only: DRM stays client-side. `all` covers every enabled lane. |
| `KRSTREAM_MEDIA_PROXY_MODE` | `client` | How a named route reaches the player: `client` answers with the source's own address plus the proxy the player must use (the stream never passes through the service), `service` hands back an address of this service instead. |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | With a lane named above, `auto` adds the route ladder and the discovered proxy pool; `off` keeps every request direct (the static proxy above is still used when set). See [Media routing and the proxy pool](proxy-routing.md). |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadence of the discovery cycle that reads the public lists and checks candidates. Below `15` is refused. |
| `KRSTREAM_PROXY_LIST_URLS` | five public lists | Where candidates come from, semicolon-separated, **https only**. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | How many candidates the pool keeps. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | How many candidates one cycle checks (eight at a time). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | Neutral endpoint that answers with the caller's exit country, used to verify a proxy and learn its region. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout of one check, and of one proxy attempt during playback. |
| `KRSTREAM_PROXY_ATTEMPTS` / `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `8` / `20` | How many routes one media request may try, and the wall-clock budget for them. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | How many pool routes are fetched at once in one window (1–8). The cheap routes — direct, static proxy, sticky — always stay one at a time. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | Certificate policy for the media lane. `auto` retries a certificate failure without verification, per host, for six hours; `strict` never relaxes and reports the failure; `off` never verifies. Only media proxies are affected, never the API or the catalogue fetches. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | Failures in a row before a proxy is banned, and how long the ban lasts. Per host the bar is two failures and twenty minutes. |
| `KRSTREAM_PROXY_BLACKLIST` | *(empty)* | Addresses never to use: `ip:port` or a bare `ip` for every port on that host. Configuration, not evidence; applies while set. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | TTL of an automatic blacklist entry (retired or dead). After it the address may be discovered again. Below `30` is refused. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | Regions whose exits the dotoritv media edge answers. A ranking hint, not a rule. |
| `KRSTREAM_SOURCE_HOST_TTL_MINUTES` | `360` | How long a discovered source address is trusted before it is proved again. Values below `15` are rejected. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | Read only by the parked kiwidisk stub, which stays disabled, and read only to report that they are set: nothing is ever sent anywhere with them. Paid tier, not implemented. |

The Viki public client values published in the community add-on source (app id, app secret, device
id, app version) are built into the `viki` adapter as defaults, because they are public client
credentials and not user credentials: they are not secrets, they do not belong in the secrets file.
The Viki API's own address is a platform constant, part of the adapter.

## Where a source address comes from

No source address is configuration. There is no `*_BASE_URL` variable for any lane — not for
dotoritv, not for nunoo, not for dramacool, not for the parked kiwidisk stub. Every adapter starts
from its own name and finds its current address on the web, the same way a viewer does:

1. A per-lane **discovery rule** holds the search queries to run and the page that proves a
   candidate really is the lane (a marker string on a known path — the platform footer, a listing
   route, a genre page). Rules live in `backend/krstream/discovery.py`, one per lane.
2. The backend searches the public web for those queries, harvests the hosts that show up,
   discards everything that can never be a source (search engines, social platforms, aggregators
   that do not serve media), and ranks the rest by whether they appear in the lane's own queries.
3. Each candidate is **proved by fetching it**: HTTPS first, then HTTP, path and marker checked. A
   host that answers the marker is the lane's address today. A marker is markup the lane's parser
   reads, never a word a page could merely mention: a front that answers every path with the same
   shell — its own name in a link, and nothing parseable — is refused, because a name a page carries
   in its own URL is not proof that it serves the lane.
4. The address is cached in memory and in the `source_hosts` table of the same SQLite file, so a
   restart reuses what was already proved, and is re-proved after
   `KRSTREAM_SOURCE_HOST_TTL_MINUTES`.
5. Any failed fetch through an adapter forgets the address, and so does a listing that answers
   without the lane: a front that serves HTTP 200 with a shell and no cards is a moved front, not an
   outage. Forgetting drops the stored row too, so the next request discovers again and a restart
   never hands the dead front back. A lane that rotates its front therefore fixes itself within one
   request, with no restart and no operator edit.

Two consequences worth knowing. First: a front that rotates is not an outage, so a broken play after
a rotation is a discovery bug, not a reason to configure a hostname — and it is reported on
`/v1/health` under `sources`, with the address in use, where it came from (`discovered`, `cached` or
`platform`), when it was last proved, and the discovery statistics. Second: because nothing names a
host, a source that disappears from the search results is reported as such instead of being served
from a stale constant. Nothing here reads a committed page at runtime: the sanitized captures under
`fixtures/` exist for the tests only.

The Viki lane and the parked kiwidisk stub are the exception, and they say why in code: a published
API address and a deliberately disabled stub do not rotate, so those two carry a `platform_url`
constant instead of a search rule.

Rules of thumb:

- **Never** put a value in `.env.example`, in compose, in docs or in tests. Only placeholders.
- A media proxy left at the example value, a media proxy that is not a plain `http(s)` address, and
  a proxy naming an adapter that is not enabled all stop the boot. A proxy configured for nothing is
  a decision you meant to make, so the service asks rather than guessing.
- The service refuses to start when `KRSTREAM_API_TOKEN` is missing, shorter than 16 characters or
  still holds the example value, when `KRSTREAM_POLL_INTERVAL_MINUTES` is below `10`, or when an
  `KRSTREAM_ADAPTERS` names a lane the build does not publish. A loud failure at boot beats a
  service that polls nowhere. A source that cannot be discovered is not a boot failure: it is
  reported on `/v1/health` and retried.
- Changing `KRSTREAM_ADAPTERS` or `KRSTREAM_POLL_INTERVAL_MINUTES` needs only a stack restart:
  both are read at boot.
- The database path must stay inside the volume. Migrations are additive and run at start-up (and
  once more from `deploy.sh`), so a restart after an update never drops the catalogue.

## Media proxy

The listing lane and the media of the dotoritv source answer from different places, and the media host
answers some regions and refuses others. From a network it refuses, a playlist request comes back
refused whatever the client sends — headers, user agent, cookies, TLS shape (the evidence is
[`fixtures/dotoritv/2026-11-29/media-geo-matrix.txt`](https://github.com/blastbeng/krstream/blob/main/fixtures/dotoritv/2026-11-29/media-geo-matrix.txt)).

When your network is one of those, the answer is a proxy that sits in a region the media host answers,
and only media traffic goes through it:

- `KRSTREAM_MEDIA_PROXY_URL` — the proxy, an `http(s)` address, on the host, never committed;
- `KRSTREAM_MEDIA_PROXY_SOURCES` — the enabled lanes whose media it carries.

Then `POST /v1/resolve` answers with the source's own address plus a `proxy` object naming the route,
and the player fetches the stream itself through it: the media never passes through this service, and
the payload carries no extra credential. Because the service cannot see the result, the add-on reports
it back with `POST /v1/proxy_outcome`, which is how a working route becomes sticky for that host.

"The player fetches it through the route" is two things on Kodi 21.3, measured on the box. Kodi uses
two network stacks for one stream: its own HTTP layer reads the global proxy settings, and the player
itself is ffmpeg, which never reads them and takes its proxy from `http_proxy` in the process
environment. With only the settings borrowed, the playlists came back through the route and playback
then failed with `OpenDemuxStream - Error creating demuxer`; with the same route in `http_proxy` the
stream played. So the add-on writes a named route in both places, snapshots both, and gives both back
at the next start of the add-on. A borrowed route therefore reaches other add-ons until krstream runs
again — the price of Kodi 21 having no per-item proxy. The add-on's own calls to this service ignore
the environment, so the API is always reached directly.

`KRSTREAM_MEDIA_PROXY_MODE=service` changes that: the player gets an address of this service instead,
the fetch leaves through the proxy with the honest user agent and the headers the source's own player
sends, and a playlist comes back rewritten so the player's next request comes back here too. That path
needs the token, so the payload includes it in `headers` — the same token the add-on already presents
on every call.

A single fixed proxy is a single point of failure, so the service can also run its own pool: with
`KRSTREAM_MEDIA_ROUTER=auto` and a lane named in `KRSTREAM_MEDIA_PROXY_SOURCES`, every media request
walks a ladder — direct, the static proxy above, the route that last worked for that host, then a
ranked pool of public proxies discovered and verified on a schedule. Failing proxies are banned while
they fail, blacklisted for a TTL (one day by default) when they never answer, and deleted only when
the evidence says they are dead; a media request fails loudly when no route answers. The whole
mechanism, including `KRSTREAM_PROXY_BLACKLIST`, is described in
[Media routing and the proxy pool](proxy-routing.md).

Two things this deliberately is not. It is not a proxy for DRM: a DRM manifest and its licence stay
between Kodi's inputstream add-on and the source, which is why the payload's `drm` field never gets
rewritten. And it is not a cache: every play is fetched live, and a refusal from the media host is
reported as a refusal, so a broken play never quietly becomes a stored copy.

## Deploy-time variables

`scripts/deploy.sh` reads a few variables from its own environment; they never reach the container.

| Variable | Default | Purpose |
| --- | --- | --- |
| `KRSTREAM_IMAGE` | the published image, floating `latest` tag | What the container runs. Set it to pin a version; `deploy.sh` validates it and writes it to the stack-local `.env`, which is also what the systemd unit reads. |
| `KRSTREAM_ENV_FILE` | `./.env` when present | Path to the secrets file described above. Required when neither exists. |
| `KRSTREAM_STACK_NAME` | unset | When the host drives this stack with `docker-compose@<name>.service`, `deploy.sh` restarts that unit instead of calling `docker compose up`. |
| `KRSTREAM_PORT` | `8080` | Read from the secrets file, exported for the compose port mapping and the health check. |

## Add-on settings

`settings.xml` carries the backend address, the token, and the playback and cache controls — nothing
else, so there is little to misconfigure:

| Setting id | Default | Purpose |
| --- | --- | --- |
| `backend_url` | empty | `http://<host>:<port>` of your backend. Required: until it is set, the add-on says it is not configured instead of guessing an address. |
| `api_token` | empty | The same value as `KRSTREAM_API_TOKEN`. Masked on screen. |
| `cache_ttl` | `300` | Seconds a menu list is reused before asking the backend again. |
| `use_proxy` | `true` | Honour the route `/v1/resolve` names for this stream: borrow Kodi's global HTTP proxy settings and the `http_proxy` the player itself reads while it plays, and hand both back to the box's own values at the next start. Off means playback always goes direct. |
| `page_size` | `50` | Items per page in "New since last visit" and in the other lists. |
| `language` | `auto` | Language for the add-on's own menus, labels and notifications: `auto` follows the Kodi interface language and falls back to English when that language is not one of the three shipped; `en`, `ko`, `it` pin it. The settings screen itself follows Kodi's language. |
| `self_update` | `true` | Check the published repository at launch and install a newer release of the add-on itself. |

The file is in the shape Kodi 21 reads — one `<section>`, the categories inside it, and a `<default>`
element per setting. Kodi drops a setting it cannot read without saying anything on screen, so
`addon/tests/test_settings_xml.py` holds the file to those rules and the troubleshooting page names the
symptom (`requested setting (backend_url) was not found` in `kodi.log` with debug logging on).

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
| `GET` | `/v1/new?since=<iso>&source=` | The novelty feed: items the source published after `since`, newest first. |
| `GET` | `/v1/search?q=` | Text search over titles, Korean input accepted. |
| `POST` | `/v1/resolve` | `{source, id}` → `{url, headers{}, expires_at, is_direct, drm, subtitles[], proxy, via}`. `proxy` names the route the player should use, or is `null`. |
| `POST` | `/v1/proxy_outcome` | `{host, proxy, ok, source?, reason?}` — the player's verdict on a route it was handed. Returns `{recorded, host, proxy, reason}`; an address the service never named is not recorded. |
| `GET` | `/v1/media/<host>/<path>` | One media address of a lane the operator put behind the proxy: the request leaves through it, a playlist comes back rewritten. GET and HEAD, streaming, byte ranges passed through. |
| `GET` | `/v1/stats` | Counts per adapter, database size, last poll durations. |

`/v1/resolve` is the only endpoint that talks to a source at request time. It returns a URL that
works now, and an `expires_at` you can trust for a couple of minutes; the add-on calls it again the
next time you press play. A source that cannot answer is reported as `502`; a breaker that is open
for that host answers `503` with `Retry-After`, never a guess and never a stale URL.
`/v1/new` without `since` returns the last seven days, so a first run is useful instead of empty.
`/v1/search` queries the stored catalogue and, when an adapter supports it, the live source too;
`dotoritv` is catalogue-only in this release. It is catalogue-only because the source answers a text
query with nothing at all without a browser: its search form posts to the homepage, which renders an
empty grid, and no JSON endpoint is open (the [spike report](spike-dotoritv.md) documents the
probes). The stored catalogue is what live polling fills, so a search result is one poll old at worst,
never older than the polling interval you configured.

`/v1/health` answers `200` with `status: "ok"` or `status: "degraded"`. Degraded means at least one
enabled adapter has a redacted `last_error` or an open breaker; the process is still serving reads.
The endpoint deliberately needs no token and carries no catalogue data, which is what makes it
usable as the container health check.

## Ports and exposure

The service listens on one port on the LAN. There is no public domain, no tunnel and no reverse
proxy requirement. If your host already runs a reverse proxy on `:80`/`:443`, that is the future
hook for TLS on the LAN, not a supported configuration today.
