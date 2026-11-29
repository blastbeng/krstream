# Changelog

English · [한국어](CHANGELOG.ko.md) · [Italiano](CHANGELOG.it.md)

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/blastbeng/krstream/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0
