# Captured fixtures — primary source

Sanitized HTTP captures of the primary third-party source (a YouPHPTube v7.8 instance), taken
from the Docker host on 2026-11-29 with an anonymous session and an honest `User-Agent`.
They exist so the parser can be built and tested offline, in CI, without any network call.

| File | Request it came from |
| --- | --- |
| `drama-grid.html` | `GET /cat/drama` — server-rendered category grid with `videos_id` / `data-target` / `title` attributes and `/thumbs/YYYYMMDD/` paths |
| `video-page.html` | `GET /video/<url-encoded data-target>` — the video page, no media in it |
| `play-page.html` | `GET /view/PLAY.php?v=<id>&title=<title>&data=<data-target>` — the page that carries the media URL: `<source src>`, `var mediaId`, `var isMember`, the ad tag and the `dtrToken` call |
| `edge-denied.txt` | `GET https://eN.<site>/A/<YYYYMMDD>/<mediaId>.mp4/playlist.m3u8` — request and response headers of the CDN refusal |

## Sanitization

- the third-party host and brand are replaced with `source.invalid` / `Primary Source`; the real
  base URL lives in the on-host environment file, never in the repository;
- uploader and channel display names replaced with `channelNN`;
- analytics id, ad-unit account id and stylesheet names replaced with neutral placeholders;
- session ids replaced with `<redacted>`, and no `Cookie` or `Set-Cookie` headers are kept;
- the page-issued `dtrToken` value is zeroed (its *shape* is preserved, so the parser can be
  tested against it);
- the ad-tag callback counter is zeroed;
- nothing account-specific, because the captures are anonymous: no accounts, no e-mails, no
  membership payload.

The captures keep the site's public markup shape unchanged, including Korean titles, so tests
exercise real HTML and real encoding.

## Notes for the parser

- `data-target` is opaque and only usable as a navigation key; do not try to decode it.
- `mediaId` in the edge URL is the reversed thumbnail file name, with a counter suffix.
- The player page is the only place that yields a media URL; the JSON endpoints do not.
- `playlist.m3u8` is refused by the CDN from our network for every path under `/A/`
  (including non-existent ones), so playback cannot be verified from these fixtures.
  See `docs/en/spike-primary-source.md`.
