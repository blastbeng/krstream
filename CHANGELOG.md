# Changelog

English · [한국어](CHANGELOG.ko.md) · [Italiano](CHANGELOG.it.md)

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
