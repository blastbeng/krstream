# Changelog

English · [한국어](CHANGELOG.ko.md) · [Italiano](CHANGELOG.it.md)

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.0] - 2026-11-30

Roadmap step 7: search, the "new" feed cursor, and the strings in three languages. The novelty feed now
follows what the source published, not what the poller happened to notice first.

### Changed

- `backend/krstream/db.py`: `list_new()` checks the cursor against the publish time the parser reads from
  the source, and sorts by it, so the feed starts with what the source itself calls new. `first_seen_at`
  stays the discovery record it was. An item whose publish time the parser could not read is stored but
  stays out of the feed; the menus that can show it — categories, series, search — still do.
- The version is 0.7.0 for the backend, the add-on and the zip, so a release carries one number; the tests
  that assert it now read it from the package instead of repeating it.

### Added

- `addon/tests/test_package.py`: two offline guards — the add-on strings exist in en/ko/it with the same
  `msgctxt` set in all three, English as the source language, Korean and Italian fully translated, most
  Korean strings carrying Hangul; and every English docs page has Korean and Italian twins with a language
  switcher.
- `docs/en/spike-primary-source.md` (+ `docs/ko/`, `docs/it/`): the search probes in a table and the
  headless-browser evidence — the source answers a text query only to a browser, so `/v1/search` answers
  from the stored catalogue that live polling fills.
- The same wording in the READMEs and in the docs (en/ko/it): what the novelty feed compares against, and
  why search is served from the catalogue.

### Verified

- Offline: `ruff check`, `ruff format --check`, the secret scan (111 files) and both suites — 77 backend
  tests, 36 add-on tests, no socket opened; `mkdocs build --strict` is clean.
- On the real Docker host: `scripts/deploy.sh` run twice leaves the same state — 660 items, 296 series,
  migrations "already up to date", no duplicates, no manual step. `/v1/health` is green, breaker closed,
  the poll loop running.
- On the real box, through the API: a cursor 24 h ago answers 44 items, the newest published 17 h ago, no
  paid plan; the default week cursor answers 200, ordered by publish time; a cursor set to today answers
  0; Korean input in `/v1/search` (`테이블`) still answers 12 items.
- On the real Kodi 21 box, through the installed 0.7.0 zip over JSON-RPC: the menu labels are Italian while
  the UI is Italian and Korean after switching the UI to Korean, both read from the add-on's own strings;
  the new feed lists items on a first visit and answers empty on the second, because the cursor the add-on
  wrote is now; Korean titles render through the add-on.

## [0.6.0] - 2026-11-30

Roadmap step 6: playback. A click in the add-on now reaches the player. A direct stream is handed over
with the conditions the source asked for; a DRM answer is handed to `inputstream.adaptive`, which asks
for the licence itself. Nothing is proxied and no URL is baked at build time.

### Added

- `resources/lib/krstream/plugin.py`: the DRM branch. The click sets what `inputstream.adaptive` needs —
  the manifest type (the payload decides, the extension is the fallback), the key system, the licence key
  in the `<licence url>|<headers>|R{SSM}|` form, the stream headers — and turns content lookup off so
  the player takes the URL as given. A DRM answer without a licence address, or with no way to tell what
  kind of manifest it is, is refused with an explicit message instead of failing inside the player.
- `resources/lib/krstream/plugin.py`: the subtitles the backend lists are attached to the played item.
- `backend/krstream/adapters/primary.py`: `media_headers()` returns the conditions the source's own
  player sends with a media URL — the player page as `Referer`, the site as `Origin`. The code does not
  claim these change anything for our network, where the media edge answers `403`.
- `addon/tests/`: four new offline tests (34 in total) covering the direct, DRM, incomplete-DRM and
  subtitle branches; the test that used to assert a refusal for DRM now asserts a refusal for a DRM
  answer without a licence address.

### Changed

- String 30029 says what it actually reports — a DRM answer with no licence address — in en/ko/it; the
  old text said the add-on cannot play DRM, which is no longer true.
- Version 0.6.0 for the backend, the add-on and the zip, so a release carries one number.

### Verified

- `ruff check`, `ruff format --check`, the secret scan and both suites pass offline: 76 backend tests,
  34 add-on tests, no socket opened. `scripts/build_addon.py` builds the 0.6.0 zip.
- On the real Docker host: `scripts/deploy.sh` run twice leaves the same state — migrations report "already
  up to date", 660 items across 296 series before and after, no duplicates, no manual step.
- `/v1/health` is green with the poll loop running, and the rows survived the container recreation.
- `/v1/new?since=<24 h ago>` answers: `파이널 테이블` episode 12, published 15 hours earlier, no paid plan.
- On the real Kodi 21 box, through the installed add-on: browse shows Korean labels, and play resolves the
  click and logs the hand-over (`resolve ok … direct`) with the conditions attached — the source's media
  edge then answers `403`, exactly as the spike report documents; one edge node's certificate has also
  expired since the spike.
- Kodi's player on that box played a directly reachable HTTPS stream for over 30 s at normal speed, using
  the `url|Header=value` recipe this add-on produces.
- The DRM hand-over is covered by offline tests on this box: no Widevine CDM is installed here, and no
  adapter returns a DRM answer yet (roadmap step 8).

## [0.5.1] - 2026-11-30

Follow-up to roadmap step 5: the add-on icon, the add-on description and the skin font.

### Changed

- Add-on icon: replaced with a Korean design — a Korean-red disc with a white Hangul syllable on a
  dark ground — checked to stay legible down to 64 px.
- Add-on summary and description in en/ko/it rewritten as plain user-facing text: what the menus do,
  and that a krstream backend has to be running on the local network.
- `scripts/kodi-hangul-font.sh` is now `scripts/kodi-skin-font.sh`, and it selects the fontset Estuary
  already ships for non-Latin text instead of installing one: the fontset the UI calls "Arial based"
  points at Kodi's own full-Unicode font, which draws Hangul *and* the punctuation the Noto Sans KR
  build lacks — the skin's sort footer separates its fields with `∙` (U+2219), and that was the box
  next to "Sort by". `--remove-legacy-skin-copy` deletes the user skin copy the previous approach left
  behind on a box.
- Docs in en/ko/it: the Korean-font section rewritten around that built-in fontset — the `.ttf` and
  static-weight notes stay as advice for anyone who installs a font by hand — and the site screenshot
  refreshed with a capture taken on the box after the change.
- Version 0.5.1 for the add-on, the backend and the zip, so a release carries one number.

Nothing else moves: menus, API calls and tests are those of 0.5.0.

## [0.5.0] - 2026-11-29

Roadmap step 5: the Kodi add-on. `plugin.video.krstream` is a thin client for the `/v1` API —
settings, menus, live listings, search and the novelty cursor — packaged as one installable zip for
Kodi 21 on LibreELEC and Android. Playback (direct first, then DRM passthrough) is step 6.

### Added

- `addon/plugin.video.krstream/`: add-on metadata (`xbmc.python 3.0.0`, `script.module.requests`),
  Kodi 21 settings (`backend_url`, `api_token`, `cache_ttl`, `page_size`), en_gb / ko_kr / it_it
  strings, an icon, and a `default.py` that puts `resources/lib` on `sys.path`.
- `resources/lib/krstream/api.py`: one HTTP client with a TTL cache, a token that never reaches the
  log, and error kinds (`not-configured`, `unreachable`, `unauthorized`, `busy`, `http`,
  `bad-response`) mapped to localized messages.
- `resources/lib/krstream/plugin.py`: routing for the new feed, categories, series, episodes,
  search, sources, settings and play. `is_direct` streams are handed to Kodi with their headers; a
  DRM answer is refused with an explicit message until step 6.
- `resources/lib/krstream/state.py` and `views.py`: the "new since last visit" cursor in the add-on
  profile, and pure row mapping that can be tested without Kodi.
- `addon/tests/`: 30 offline tests with stubbed `xbmc*` modules and a fake API; no socket is opened.
- `scripts/build_addon.py`: deterministic zip (`dist/plugin.video.krstream-<version>.zip`) that
  refuses a version mismatch and never ships tests or `__pycache__`.
- `scripts/kodi-hangul-font.sh`: host-side fix for Korean labels, which Estuary draws as empty boxes
  because its Noto Sans build has no Hangul. It installs a user copy of the skin that uses Noto Sans
  KR and keeps the stock look.
- CI: an `addon` job runs the add-on tests, builds the zip and uploads it as an artifact; the release
  workflow attaches that zip to the release.

### Changed

- `scripts/deploy.sh` is POSIX `sh` because the target host has busybox ash: it locates Docker under
  the LibreELEC add-on paths, survives a busybox `stat`, and writes the stack-local `.env` that the
  systemd unit needs to interpolate `KRSTREAM_ENV_FILE`.
- The backend reports version `0.5.0`, so a release has one number across API, add-on and zip.
- Docs, README and changelog in en/ko/it now describe the add-on flow, the host-side font fix, the
  per-stack configuration directory convention, and show a screenshot of our own UI.

### Fixed

- Korean titles no longer depend on a font pack being installed: the documented fix was verified on
  Kodi 21.3, including the trap that an `.otf` skin font is opened silently and renders no glyphs at
  all, while the same family as `.ttf` works.

## [0.4.0] - 2026-11-29

Roadmap step 4: the backend is a running service. One container polls the primary source on a
twelve-minute cadence, stores what it finds in SQLite, and serves the documented `/v1` API behind a
single shared token. There is still no add-on: step 5 is next.

### Added

- `backend/krstream/config.py`: every environment variable is read and validated once. A missing
  token, a placeholder, a cadence under ten minutes, an unknown adapter or an enabled adapter without
  a base URL stops the boot with an error that names the variable.
- `backend/krstream/httpclient.py`: conditional GET (`If-None-Match` / `If-Modified-Since`), a TTL
  page cache, per-URL single flight, one retry with backoff, a per-host circuit breaker with a
  doubling cool-down and an honest `User-Agent`. The transport is injectable, so tests never open a
  socket.
- `backend/krstream/poller.py`: one job per adapter. Every category is fetched and upserted; a failed
  category is recorded while the successful ones are kept, and an adapter with no successful category
  is never marked healthy.
- `backend/krstream/storage.py`: one SQLite connection behind a lock, migrations at start-up, WAL,
  and a size report that includes the write-ahead log.
- `backend/krstream/api.py`: `/v1/health` (open, no catalogue data), `/v1/categories`,
  `/v1/series`, `/v1/series/{id}/episodes`, `/v1/new?since=&source=`, `/v1/search?q=` with Korean
  input, `POST /v1/resolve` and `/v1/stats`, all behind `Authorization: Bearer`. Resolve answers
  `502` when the source fails and `503` with `Retry-After` when the breaker is open; successful
  answers are cached for `KRSTREAM_RESOLVE_CACHE_SECONDS`.
- `backend/krstream/__main__.py`: logging with URL redaction, APScheduler with one interval job per
  adapter (60 s jitter, immediate first run) and uvicorn. `--migrate-only` and `--poll-once` modes for
  operators and verification.
- `backend/Dockerfile` (python:3.12-slim, non-root uid 10001), `docker-compose.yml` (named volume,
  `cap_drop: ALL`, `no-new-privileges`, tmpfs `/tmp`, log rotation), pinned
  `backend/requirements.txt` and `backend/.dockerignore`.
- `scripts/deploy.sh`: idempotent pull → build → migrate → start → health → first-poll verification,
  with a lock file, `KEY=VALUE` parsing that never evaluates the secrets file, automatic mode 600 on
  that file, an optional `docker-compose@<name>.service` restart, no prompt and no destructive step.
- Forty new offline tests (76 in total): configuration validation, cache and conditional GET, retry,
  breaker opening and recovery, poll idempotency including a concurrent poll, partial and total
  source failures, the token guard, Korean search, resolve caching and the CLI modes.

### Changed

- `requirements-dev.txt` installs the runtime pins from `backend/requirements.txt`, uvicorn
  included, so a local or CI test run exercises the versions that ship.
- `.env.example` now matches the code: `KRSTREAM_ADAPTERS=primary`, the request timeout and breaker
  knobs, no inline comments after values, and the deploy-time variables documented.
- The primary parser ignores placeholder thumbnails instead of storing them as posters.
- `/v1/health` reports `status: ok|degraded`; degraded means a redacted error or an open breaker, and
  the API keeps serving the stored catalogue.
- README, the documentation site and the status tables in English, Korean and Italian describe step 4
  as built and name step 5 as next.

### Verified

- `ruff check`, `ruff format --check` and `python -m pytest -q` pass (76 tests) with no network access.
- The image was built with Docker 29 and run against the live primary source: one poll stored 660
  items for 296 series, `/v1/health` answered `ok`, `/v1/stats` reported `categories_ok: 5`, and
  `--poll-once` reported `new: 0` on the same rows when re-upserted.
- `/v1/new?since=<24 h ago>` returned items, 44 stored items were published in the last 24 hours, and
  a Korean search for `테이블` returned the live series.
- `POST /v1/resolve` on a live item returned the HLS URL, cached it for the configured TTL and never
  served it past `expires_at`. Playback from this network is unchanged: the media host answers `403`
  for the manifest to both `curl` and `ffprobe`, exactly as the spike report documents.
- Restarting the container against the same volume kept all 660 items. With the source address made
  unreachable on purpose, the poll failed, the breaker opened, `/v1/health` answered `degraded`, and
  the process kept serving reads instead of crash-looping.
- `docker compose config` accepts the committed compose file with the secrets path injected, and
  `scripts/deploy.sh` passes `bash -n`.

## [0.3.0] - 2026-11-29

Roadmap step 3: the backend core. The adapter contract, the SQLite schema with additive migrations
and the primary source parser now exist and are exercised by thirty-six offline tests. There is no
HTTP server, no poll loop and no container yet — those are step 4.

### Added

- `backend/krstream/`, a standard-library-only core: `htmltree.py` (a small read-only HTML tree on
  `html.parser`), `models.py` (normalized `ContentItem` and `ResolvedStream`), `adapters/base.py`
  (the `SourceAdapter` contract with injected `fetch`), `adapters/primary.py` (the parser and the
  click-time player path) and `db.py` (storage).
- `backend/krstream/migrations/0001_initial.sql`, applied in file-name order and recorded in
  `schema_migrations`: `series`, `items`, `adapters`, unique on `(source, source_id)`.
  `first_seen_at` is written once, `last_seen_at` on every poll, and both the raw relative
  timestamp and the absolute value derived from it are stored.
- `backend/krstream/adapters/primary.py` reads the server-rendered grid (title, episode number,
  thumbnail, date badge, relative upload time, channel), builds the player path at click time and
  extracts the media URL from the player page. A page whose shape changed raises `SourceGone`
  instead of returning an empty list.
- Thirty-six tests in `backend/tests/`: the HTML tree, the grid parser against the committed
  capture, Korean titles, relative-time variants, the player page, the adapter registry, migration
  idempotency, a repeated poll that inserts nothing, the novelty query, and a database that
  survives closing and reopening the file.

### Changed

- The committed captures under `fixtures/primary/2026-11-29/` are now fully sanitized: the
  third-party host and brand became `source.invalid` / "Primary Source", uploader names became
  `channelNN`, and the analytics id, ad-unit account id and theme name were neutralized. The
  capture README documents each replacement.

### Verified

- `ruff check`, `ruff format --check` and `python -m pytest -q` pass (36 tests), and
  `scripts/check_no_secrets.py --all` passes on the working tree.
- The same parser was run by hand against the live category pages from the development machine:
  drama 180 items, variety 180, news 180, movie 60, golf 60, with 44 items stamped same-day
  ("오늘"); a live player page returned the HLS playlist URL, as the spike reported. Nothing was
  served from a committed capture, which is what the new regression test asserts.
- Playback itself is unchanged from the spike: the media host still refuses this network for every
  path under its media prefix, so the primary adapter remains listing and novelty until that gate is
  explained.

## [0.2.0] - 2026-11-29

Roadmap step 2: repository skeleton, continuous integration and the trilingual documentation site.
Still no runtime code — the backend arrives with step 3, the container and `deploy.sh` with step 4,
the add-on with step 5.

### Added

- Repository skeleton: `LICENSE` (MIT), `.editorconfig`, a `.gitignore` that covers secrets,
  runtime data and build output, `.env.example` with placeholders only, and the `backend/`,
  `addon/`, `scripts/`, `fixtures/` and `docs/` layout the roadmap refers to.
- `README.md` in English (default) plus `README.ko.md` and `README.it.md`, each with the
  architecture diagram, the honest roadmap status table, the quick-start flow, the source table and
  the language switcher.
- `CONTRIBUTING.md` in English, Korean and Italian, and the long form under `docs/<lang>/contributing.md`.
- This changelog in Korean (`CHANGELOG.ko.md`) and Italian (`CHANGELOG.it.md`), kept in step with the
  English text.
- Documentation site for GitHub Pages (`mkdocs.yml` plus `requirements-docs.txt`), English / Korean /
  Italian navigation and eleven pages per language: overview, quick start, add-on install,
  configuration, architecture, sources and adapters, troubleshooting, FAQ, contributing, license and
  the step 1 spike report.
- GitHub Actions:
  - `ci.yml` — repository hygiene, `ruff check` and `ruff format --check`, offline unit and fixture
    tests (skipped until the backend exists), strict documentation build, and a backend image build
    that activates when `backend/Dockerfile` appears;
  - `pages.yml` — builds the documentation site, refuses private data in the published artefact and
    deploys to GitHub Pages;
  - `release.yml` — `workflow_dispatch` release that extracts the `CHANGELOG.md` section for the
    requested version and packages the add-on zip when the add-on exists.
- `scripts/check_no_secrets.py`, a dependency-free gate that fails on private IPv4 addresses,
  personal home paths, LAN-style hostnames, credential-like assignments, known token formats and
  session cookie values in published files.
- `scripts/changelog_section.py`, used by the release workflow so a tag can never ship an empty
  changelog entry.

### Verified

- The documentation site builds in strict mode with English, Korean and Italian navigation, and the
  generated pages contain no private data.
- `ruff check` and `ruff format --check` pass on every Python file in the repository.
- The hygiene gate passes on the whole working tree and, on purpose, fails on a file containing a
  private IPv4 address (tested and reverted) and on a credential-like assignment (tested and
  reverted).
- Every roadmap claim in the READMEs and on the site is marked done, next or planned: nothing that
  does not exist yet is described as working.

## [0.1.0] - 2026-11-29

First step of the roadmap: the spike on the primary third-party source. Documentation only, no
service code yet.

### Added

- Spike report for the primary source resolver in English, Korean and Italian
  (`docs/en|ko|it/spike-primary-source.md`), with evidence for the three open questions:
  whether a login is required, whether a source is playable from a plain HTTP client, and
  whether the URL carries session-bound tokens or an expiry.
- Sanitized fixtures captured live from the Docker host
  (`fixtures/primary/2026-11-29/`): the category grid, the video page, the player page that
  carries the media URL, and the CDN refusal headers, plus a README describing the capture and
  the sanitization.

### Findings

- The media URL is rendered into the player page by the server; there is no source XHR and no
  login step to replay. One `GET` on the player page is the whole resolver.
- The playlist URL has no query string, no signature and no expiry, and no cookie is sent to the
  media edge, so there is nothing session-bound to keep alive on the backend.
- Playback is refused by the CDN for every path under `/A/`, for plain clients and for a real
  browser with the ad stack reachable, from this network. The listing lane works; the playback
  lane for this source is blocked below the account layer.

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/blastbeng/krstream/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/blastbeng/krstream/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0
