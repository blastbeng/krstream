# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0
