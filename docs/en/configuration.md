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
| `KRSTREAM_ADMIN_USERNAME` | `admin` | The first administrator, created once on the first boot. Afterwards accounts live in the database and are approved on the web interface. |
| `KRSTREAM_ADMIN_PASSWORD` | `admin` | Password of that first administrator. Change it on the host before exposing the service, and immediately after the first sign-in. |
| `KRSTREAM_SESSION_HOURS` | `168` | Lifetime of a browser session on the web interface. It does not affect API keys or passwords. |
| `KRSTREAM_REGISTRATION_OPEN` | `true` | Whether `/web/register` accepts new accounts. They still wait for an administrator's approval. Set `false` once the household has its accounts. |
| `KRSTREAM_PUBLIC_URL` | empty | The address clients type when a reverse proxy answers for the backend, e.g. `https://krstream.example.org`. Empty means "use the address the request arrived on", which is already correct for a LAN IP, a VPN address or `host:port`. Scheme and host only: the pages link root-relative, so a proxy that mounts the service under a path prefix is not supported. |
| `KRSTREAM_TRUSTED_PROXIES` | empty | Comma-separated addresses or CIDRs of the reverse proxy that fronts this install. A request whose peer is one of them arrived through the public entry and is therefore public, whatever address its `X-Forwarded-For` names: the proxy is the internet door. Forwarded headers from every other peer are ignored. Empty when clients reach the backend directly. LAN and VPN clients keep the LAN credential by connecting to the backend directly. |
| `KRSTREAM_HOST` | `0.0.0.0` | Bind address inside the container. |
| `KRSTREAM_PORT` | `8080` | Port inside the container; compose maps it to the host. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | The one SQLite file, in the container volume. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Logs go to stdout and are redacted. |
| `KRSTREAM_ADAPTERS` | `dotoritv,nunoo,dramacool,viki,kiwidisk` | Comma-separated adapter names to enable. The two primary lanes boot by default, and so do `dramacool`, the community catalogue lane (live WordPress categories, listings, search, detail pages and the player chain with the source's referer), `viki`, the browse/search/new-releases lane (it reads its own client identifier from the provider's public web client at runtime, so no host secret is involved), and `kiwidisk`, which indexes the live public catalogue and carries its synopsis and poster URL while reporting its paid/login playback blocker honestly through `resolve` (see [Sources and adapters](sources.md)). An unknown name refuses the boot instead of being ignored. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | Poll cadence per adapter. Values below `10` are rejected. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | How long a fetched source page may be reused inside the poll loop. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | How long a resolved stream URL may be reused by `/v1/resolve`. Kept short on purpose. |
| `KRSTREAM_REQUEST_TIMEOUT_SECONDS` | `20` | Per-request timeout towards a source. |
| `KRSTREAM_BREAKER_FAILURES` | `3` | Consecutive failures after which the per-host breaker opens. |
| `KRSTREAM_BREAKER_RESET_SECONDS` | `60` | First cool-down of the breaker; it doubles on each reopening, capped at 15 minutes. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+repository URL)` | Honest User-Agent sent to every source. Do not disguise the client. |
| `KRSTREAM_MEDIA_PROXY_URL` | *(empty)* | The operator's own proxy: the first proxy in the ladder every stream is handed. An `http(s)` proxy address, set by the operator, never committed. Empty means the ladder starts with the discovered pool (or, with the router off, with the source's own address only). |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | `auto` builds the route ladder and the discovered proxy pool for every enabled lane; `off` hands out the source's own address only (the static proxy above is still used when set). Nothing is named per lane: which stream needs a route is decided by the probe and by what the player reports. See [Media routing and the proxy pool](proxy-routing.md). |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadence of the discovery cycle that reads the public lists and checks candidates. Below `15` is refused. |
| `KRSTREAM_PROXY_LIST_URLS` | five public lists | Where candidates come from, semicolon-separated, **https only**. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | How many candidates the pool keeps. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | How many candidates one cycle checks (eight at a time). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | Neutral endpoint that answers with the caller's exit country, used to verify a proxy and learn its region. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout of one discovery check (ranking a candidate). |
| `KRSTREAM_PROXY_ATTEMPT_TIMEOUT_SECONDS` | `12` | Timeout of one proxy attempt during a click. A free proxy that carries the media takes eight to ten seconds to the first byte, so this is longer than the discovery probe on purpose; a timeout here counts as an attempt, never as a strike against the route. |
| `KRSTREAM_PROXY_ATTEMPTS` / `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `8` / `20` | How many routes one media request may try, and the wall-clock budget for them. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | How many pool routes are fetched at once in one window (1–8). The cheap routes — direct, static proxy, sticky — always stay one at a time. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | Certificate policy for the media lane. `auto` retries a certificate failure without verification, per host, for six hours; `strict` never relaxes and reports the failure; `off` never verifies. Only media proxies are affected, never the API or the catalogue fetches. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | Failures in a row before a proxy is banned, and how long the ban lasts. Per host the bar is two failures and twenty minutes. |
| `KRSTREAM_PROXY_BLACKLIST` | *(empty)* | Addresses never to use: `ip:port` or a bare `ip` for every port on that host. Configuration, not evidence; applies while set. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | TTL of an automatic blacklist entry (retired or dead). After it the address may be discovered again. Below `30` is refused. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | Regions whose exits the dotoritv media edge answers. A ranking hint, not a rule. |
| `KRSTREAM_PROXY_REVERIFY_HOURS` | `6` | How long a proof is trusted, for the proxy pool and the VPN pool alike. A candidate whose last success is older is checked again, stalest first, in the same bounded batch — so a route that died overnight stops keeping the reward of a success nobody has seen since. |
| `KRSTREAM_SOURCE_HOST_TTL_MINUTES` | `360` | How long a discovered source address is trusted before it is proved again. Values below `15` are rejected. |
| `KRSTREAM_VPN_ENABLED` | `true` | Whether the in-container VPN rung exists in the ladder. `false` removes `relay-vpn`; the relay and the pool keep working. |
| `KRSTREAM_VPN_DIR` | `<secrets>/vpn` | Directory holding operator-owned WireGuard or OpenVPN profiles, mode 600, outside the repository. When it is empty the rung uses only endpoints discovered at runtime. |
| `KRSTREAM_VPN_INTERFACE` / `KRSTREAM_VPN_MARK` | `krstream-vpn` / `0x6B72` | The tunnel interface name and the fwmark only the relay's upstream sockets carry. Change them only if they collide with something else on the host. |
| `KRSTREAM_VPN_CATALOGUE_URLS` | one public catalogue of free endpoints | Where free VPN endpoints come from, semicolon-separated, **https only**. One read each per cycle; a row's client profile is the one the publisher ships for a browser, kept as runtime data. Only rows that dial without an account are admitted. |
| `KRSTREAM_VPN_DISCOVERY_MINUTES` | `60` | Cadence of the cycle that fills the VPN pool. Below `15` is refused; it lives inside the same poll budget as the adapters. |
| `KRSTREAM_VPN_POOL_MAX` | `24` | How many endpoints the pool keeps. |
| `KRSTREAM_VPN_VERIFY_BATCH` | `3` | How many endpoints one cycle dials. A tunnel is one resource, so they are dialled one at a time and torn down before the cycle ends. |
| `KRSTREAM_VPN_CATALOGUE_TIMEOUT_SECONDS` | `45` | Timeout of one catalogue read. |
| `KRSTREAM_VPN_VERIFY_TIMEOUT_SECONDS` | `15` | Timeout of one proof request through a dialled tunnel. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | Account credentials for the kiwidisk paid tier, kept only on the host in the secrets file (mode 600), never in the repository. The adapter reads them only to report that they are set and never prints a value. The lane indexes and searches regardless; playback through the source's signed-in POST flow answers the honest login/payment blocker until such an account exists. |

The `viki` lane needs a public client identifier to sign its calls, and this repository carries none:
not the app id, not any secret, not a device id. There is deliberately **no host setting for it**
either — no `VIKI_APP_ID`, no file in the secrets directory. The lane reads the identifiers the
provider's own live public client ships, proves them with a signed request before use, and stores
the first accepted one in SQLite with its provenance and a TTL; when none is accepted it reports
itself degraded in `/v1/health` with the reason, and it re-acquires by itself when the TTL expires or
the provider rejects a cached value. A rotation therefore never needs a file edited on the host. The
Viki API's own address is a platform constant, part of the adapter.

## Where a source address comes from

No source address is configuration. There is no `*_BASE_URL` variable for any lane — not for
dotoritv, not for nunoo, not for dramacool, not for kiwidisk. Every adapter starts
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
5. Any failed fetch through an adapter retires the address, and so does a listing that answers
   without the lane: a front that serves HTTP 200 with a shell and no cards is a moved front, not an
   outage. Retiring keeps the row as a **lead**, never as a current answer: the next request proves
   it again with one live page test before the web is asked, and only a lead that no longer proves
   sends the resolver back to a search. A search engine that refuses us (they rate-limit a shared
   address) therefore cannot strand a source that is still answering, and a lane that rotates its
   front still fixes itself within one request — no restart, no operator edit.

Two consequences worth knowing. First: a front that rotates is not an outage, so a broken play after
a rotation is a discovery bug, not a reason to configure a hostname — and it is reported on
`/v1/health` under `sources`, with the address in use, where it came from (`discovered`, `database`,
`lead` or `platform`), when it was last proved, and the discovery statistics. Second: because nothing names a
host, a source that disappears from the search results is reported as such instead of being served
from a stale constant. Nothing here reads a file at runtime, and no captured page lives in the tree: the tests build their
inputs in code under `backend/tests/`.

The Viki lane and the kiwidisk lane are the documented canonical-address exceptions: `viki`'s
published API address and `kiwidisk`'s canonical platform entry are fixed platform services, not
rotating fronts, so those modules carry a `platform_url` constant (and `viki` its public web-client
address as `web_client_url`) instead of a search rule. kiwidisk's entry redirects to the host its
relative links and poster paths resolve against; both belong to the same public service, and no
per-source URL env var exists for either lane. `scripts/spec_lint.py` allows URL literals only on
those assignment lines for those two modules. Because §9.2/§17 otherwise forbid a third-party base
URL as a default in code, this is recorded as a contract amendment proposal in the session audit.

Rules of thumb:

- **Never** put a value in `.env.example`, in compose, in docs or in tests. Only placeholders.
- A media proxy left at the example value, or a media proxy that is not a plain `http(s)` address,
  stops the boot. A proxy configured for nothing is a decision you meant to make, so the service
  asks rather than guessing.
- The service refuses to start when `KRSTREAM_POLL_INTERVAL_MINUTES` is below `10`, when an
  `KRSTREAM_ADAPTERS` names a lane the build does not publish, or when the bootstrap administrator
  cannot be created. A loud failure at boot beats a service that polls nowhere. A source that
  cannot be discovered is not a boot failure: it is reported on `/v1/health` and retried.
- There is no shared API token in the environment. Authentication is the account table: an API key
  or a username and password, both created and approved on the web interface (see
  [Accounts and the web interface](accounts.md)).
- Changing `KRSTREAM_ADAPTERS` or `KRSTREAM_POLL_INTERVAL_MINUTES` needs only a stack restart:
  both are read at boot.
- The database path must stay inside the volume. Migrations are additive and run at start-up (and
  once more from `deploy.sh`), so a restart after an update never drops the catalogue.

## Media routing

The listing lane and the media of a source can answer from different places, and a media edge may
answer some regions and refuse others. From a network it refuses, a playlist request comes back
refused whatever the client sends — headers, user agent, cookies, TLS shape (measured on 2026-11-29;
the matrix of exits is in the [spike report](spike-dotoritv.md)).

The backend is a directory **and a relay**. `POST /v1/resolve` answers with an **ordered list of ways
to play** (`methods`): the source's own address first, then the same stream carried by this service —
directly from its own egress, through a proxy the pool proved, or through the VPN client the backend
runs inside its own container. The add-on never runs a proxy or a VPN itself: a non-direct method is a
`/v1/relay/<token>` capability URL, and the manifest is rewritten so every segment, key and subtitle
comes back through the same route. DRM and non-DRM streams take this one path — a DRM method differs
only by carrying a `drm` block, and a blocked licence host is forwarded byte-for-byte, never decrypted.

The proxy candidates come from a pool the service discovers and keeps: with `KRSTREAM_MEDIA_ROUTER=auto`
it reads public proxy lists on a schedule, checks candidates, keeps what answers, bans and blacklists
what does not, and forgets the dead after their TTL. `KRSTREAM_MEDIA_PROXY_URL` is one candidate, never
a shortcut past the ladder. The VPN rung uses the operator's own profiles from the on-host secret
(`<secrets>/vpn`, or `KRSTREAM_VPN_DIR`); no endpoint is ever configuration.

Nothing is stored: bytes pass through memory in bounded chunks, a client disconnect aborts the upstream
fetch, and `/v1/relay` is capped per client, per host and in total.

When the first way does not play, the add-on reports it with `POST /v1/playback/failed` and is handed
the next way for the same item; only when the ladder is exhausted does a message appear, naming what
was tried. The whole mechanism is described in
[Media routing, the relay and the egress ladder](proxy-routing.md).

## Deploy-time variables

`scripts/deploy.sh` reads a few variables from its own environment; they never reach the container.

| Variable | Default | Purpose |
| --- | --- | --- |
| `KRSTREAM_IMAGE` | the published image, floating `latest` tag | What the container runs. Set it to pin a version (`<image>:<version>`) or, stronger, the exact artifact CI published (`<image>@sha256:<digest>`); `deploy.sh` validates either form and writes it to the stack-local `.env`, which is also what the systemd unit reads. |
| `KRSTREAM_ENV_FILE` | `./.env` when present | Path to the secrets file described above. Required when neither exists. |
| `KRSTREAM_STACK_NAME` | unset | When the host drives this stack with `docker-compose@<name>.service`, `deploy.sh` restarts that unit instead of calling `docker compose up`. |
| `KRSTREAM_PORT` | `8080` | Read from the secrets file, exported for the compose port mapping and the health check. |

## Add-on settings

`settings.xml` carries the backend address, the credentials, and the playback and cache controls —
nothing else, so there is little to misconfigure:

| Setting id | Default | Purpose |
| --- | --- | --- |
| `backend_url` | empty | `http://<host>:<port>` of your backend. Required: until it is set, the add-on says it is not configured instead of guessing an address. |
| `auth_method` | `api_key` | Which credential the add-on presents: `api_key` or `password`. |
| `api_key` | empty | The key created on the backend's `/web` dashboard. Masked on screen; the add-on sends it as `X-Api-Key`. |
| `username` | empty | The account name registered on `/web`. Used when `auth_method` is `password`. |
| `password` | empty | That account's password, sent as HTTP Basic. Masked on screen. |
| `cache_ttl` | `300` | Seconds a menu list is reused before asking the backend again. |
| `request_timeout` | `60` | Seconds the add-on waits for an answer. A click can take a while: before replying, the backend proves the route on the stream itself (a direct probe, then the egress ladder: relay, pool, in-container VPN), so cutting it short turns a playable stream into an error. |
| `request_retries` | `1` | How many times a catalogue read is retried when the backend sends no answer at all. A click is never retried: the player asks for the next way to play instead. |
| `page_size` | `50` | Items per page in "New since last visit" and in the other lists. |
| `language` | `auto` | Language for the add-on's own menus, labels and notifications: `auto` follows the Kodi interface language and falls back to English when that language is not one of the three shipped; `en`, `ko`, `it` pin it. The settings screen itself follows Kodi's language. |
| `self_update` | `true` | Check the published repository at launch and install a newer release of the add-on itself. |
| `device_id` | empty | A label for this box in the "new since last visit" cursor. Changing it starts a fresh cursor on the next News visit; an empty value behaves as before. |
| `source_filter` | empty | Comma-separated source slugs or names to show in Channels and the menus (for example `dotoritv, nuunuu`). Empty means every source the backend reports enabled. |
| `verbose_logging` | `false` | Write the add-on's debug lines to `kodi.log`. The log stays redacted either way. |
| `reset_wizard` | `false` | Run the first-run wizard again on the next add-on start. The switch clears itself once the wizard finishes. |

On a fresh install (no backend address stored yet) or when `reset_wizard` is on, the add-on opens a
first-run wizard before any menu: it asks for the language, the backend address (the documented
default `krstream.local:8787` <!-- secret-check: allow --> or a full `http://`/`https://` base URL
with no path) and, optionally, the credentials, cache TTL and self-update preference. It verifies the
connection before finishing, and a failure keeps every value as typed and can be retried.

The file is in the shape Kodi 21 reads — one `<section>`, the categories inside it, and a `<default>`
element per setting. Kodi drops a setting it cannot read without saying anything on screen, so
`addon/tests/test_settings_xml.py` holds the file to those rules and the troubleshooting page names the
symptom (`requested setting (backend_url) was not found` in `kodi.log` with debug logging on).

The add-on keeps exactly one piece of state on the Kodi box: the timestamp of your last visit to
the new feed. Everything else is requested from the backend.

## Endpoints

All responses are JSON, and every request needs credentials: an API key (`X-Api-Key` or
`Authorization: Bearer <key>`) or HTTP Basic (`username:password`). There is no unauthenticated
route and no LAN exemption.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/v1/health` | Adapter states, last poll, circuit breaker state. Requires the same credentials as every other route. |
| `GET` | `/v1/sources` | The enabled sources by their real names, with the address each answers on now and its origin (`primary` / `research` / `api`). |
| `GET` | `/v1/categories` | Categories grouped by adapter. |
| `GET` | `/v1/series?category=&source=` | Series list, filtered. |
| `GET` | `/v1/series/{id}/episodes` | Episodes of one series, newest first. |
| `GET` | `/v1/news?limit=&offset=&since=` | The newest media across every provider, paginated and grouped by source; `since` narrows it to what is newer. |
| `GET` | `/v1/new?since=<iso>&source=` | The novelty feed: items the source published after `since`, newest first. |
| `GET` | `/v1/search?q=` | Text search over titles, Korean input accepted. |
| `POST` | `/v1/resolve` | `{source, id}` → `{methods:[{kind,url,headers{},expires_at,via,proxy,drm,subtitles[]}, …]}`: the ordered ways to play. `proxy` names the route the player should use, or is `null`; the flat keys repeat the first method for older clients. |
| `POST` | `/v1/playback/failed` | `{source, id, method_tried, tried[], error?}` → the next way to play the same item, or `{exhausted:true, tried:[…]}` when every route failed. |
| `POST` | `/v1/proxy_outcome` | `{host, proxy, ok, source?, reason?}` — the player's verdict on a route it was handed. Returns `{recorded, host, proxy, reason}`; an address the service never named is not recorded. |
| `GET` | `/v1/stats` | Counts per adapter, database size, last poll durations. |

`/v1/resolve` is the only endpoint that talks to a source at request time. It returns a URL that
works now, and an `expires_at` you can trust for a couple of minutes; the add-on calls it again the
next time you press play. A source that cannot answer is reported as `502`; a breaker that is open
for that host answers `503` with `Retry-After`, never a guess and never a stale URL.
`/v1/news` walks the whole catalogue, a page at a time; `/v1/new` is the cursor feed over the source's
own publish time and, without `since`, returns the last seven days, so a first run is useful instead
of empty.
`/v1/search` queries the stored catalogue and, when an adapter supports it, the live source too;
`dotoritv` is catalogue-only in this release. It is catalogue-only because the source answers a text
query with nothing at all without a browser: its search form posts to the homepage, which renders an
empty grid, and no JSON endpoint is open (the [spike report](spike-dotoritv.md) documents the
probes). The stored catalogue is what live polling fills, so a search result is one poll old at worst,
never older than the polling interval you configured.

`/v1/health` answers `200` with `status: "ok"` or `status: "degraded"`. Degraded means at least one
enabled adapter has a redacted `last_error` or an open breaker; the process is still serving reads.
The container health check and `deploy.sh` authenticate with the bootstrap administrator from the
on-host environment, so the endpoint is not an unauthenticated window into the service.

## Ports and exposure

The service listens on one port, and that port is all it needs. Nothing in this project publishes
it. If the operator already runs a reverse proxy on `:80`/`:443`, that proxy may terminate TLS for
one name and forward the request unchanged to this port — same method, same path, same headers plus
`X-Forwarded-*`, no path prefix, no rule of its own. It is a plain TLS terminator and not part of
the security boundary: an API key works on every path, a username and password are accepted only
from the LAN/VPN, and `/web` answers `404` to a request that arrives through the public entry. Those
decisions are made by this service, never by the proxy.

**Streaming through the proxy.** Media may traverse this entry. When the ladder hands the player a
`/v1/relay/<token>` address, that response stays open for as long as the playback lasts and the bytes
arrive in chunks, so the proxy must forward it unbuffered: response buffering off (`proxy_buffering
off`), no temporary file (`proxy_max_temp_file_size 0`), a read and send timeout long enough for a
pause between segments, and no response-size cap. It stays a plain pass-through — a streaming
requirement of the deployment, not a security rule, and never a place to add authentication or to
filter paths.

**Proxy identity behind Docker.** A proxy that reaches this port through the host's *published* port
appears to the container as the Docker bridge gateway, not as the proxy itself: its forwarded headers
are ignored and the request is treated as public, so only an API key works. To have the address the
proxy reports honoured — and the web interface and password credential fenced off from it — attach
the proxy to the backend's Docker network and name its address there in `KRSTREAM_TRUSTED_PROXIES`.
Fail-closed is always the fallback: an unnamed peer never gets LAN rights, and neither does a proxied
request, whatever address its chain names. A household device that opens the public name is a
proxied request like any other; to use the password credential and the web interface it connects to
the backend directly, on the LAN address.
