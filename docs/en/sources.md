# Sources and adapters

Language: [English](sources.md) · [한국어](../ko/sources.md) · [Italiano](../it/sources.md)

krstream does not host content. It reads pages and APIs that community third-party sources already
serve publicly, and it hands Kodi a playable URL. Each source is one adapter module, and an adapter
is enabled or disabled by configuration.

Users are responsible for the rights to the content they access.

## The adapters

| Adapter | Provides | Playback | State |
| --- | --- | --- | --- |
| `primary` | Categories, series, episodes, search, novelty feed. Server-rendered HTML, same-day uploads. | Resolver implemented; the stream host refuses our network (see below) | Live from step 4: poll, store, novelty feed, resolve |
| `viki_api` | Browse, search, new releases via the public API | Not ours: playback stays in the reference add-on on the box | Live from step 8 |
| `secondary` | Community sources for Korean content hosted abroad | Direct, resolved by the backend | Planned (step 9) |
| `kiwidisk` | Nothing yet — interface plus a disabled stub that only reads env credentials | — | Parked (step 10) |

## Primary adapter

The [spike report](spike-primary-source.md) documents the whole request chain with evidence and
sanitized fixtures. The short version:

- Category pages are server-rendered and list same-day uploads; the resolver is a single `GET` on
  the player page, which renders the media URL itself. There is no source XHR and no login step.
- The media URL carries no signature, no query string and no expiry, so nothing needs to be kept
  alive on the backend for it.
- A text query has no browser-free request — the search form posts to a homepage shell that renders
  nothing, and no JSON endpoint is open — so search answers from the stored catalogue, which is what
  the polling fills.
- The stream host refuses every request under its media path from our network — plain client and
  real browser alike. The listing lane works; playback from this network does not.

That last point is the reason the resolver is built but not celebrated: the adapter delivers
categories, series, episodes, search and the novelty feed today, and a `resolve` that fails loudly
instead of pretending.

## Viki adapter

Viki is a secondary lane on purpose. Its public catalogue no longer carries the same-day Korean
lineup: the KOCOWA catalogue left Viki at the end of 2025, so "new on Viki" is not "new Korean TV
tonight". The adapter therefore provides **browse, search and new releases only**.

What it does from step 8, every bit of it live:

- four browse lanes — drama, variety, films, and the recent order the API itself gives — served through
  the search endpoint, because that is the endpoint that answers an anonymous client;
- a query typed in Korean is answered by that same endpoint, so this is the lane that answers search
  live rather than from the stored catalogue;
- the novelty feed uses the API's own `updated_at` stamps, not a guessed relative time;
- rows the source marks as not servable to this client are not offered to Kodi either;
- the signature is computed over the path, the sorted query and the timestamp, and sent as `t` plus
  `sign` in the query string, because the shared HTTP client sends no extra headers. On 2026-11-30 the
  same payload came back with a correct signature, with a deliberately broken one and without any, so
  this lane signs because the published scheme says to and does not depend on being checked. `sort=` is
  ignored on both endpoints, so the recent lane is "the order the API calls recent";
- titles are shown in Korean when the API carries a Korean title, and fall back to English.

None of this reads a committed file at runtime: the captures exist so the tests can feed the parser
offline, and a parser that no longer recognises the response says so loudly.

Playback is deliberately out of scope. Viki streams are DRM protected, and the community add-on
that already handles them is installed on the box: krstream does not reimplement it, does not touch
its session and does not proxy its license traffic.

The API credentials used by that add-on are public client credentials published in its source, not
user credentials; they are therefore committed with the project and documented in
[Configuration](configuration.md). A user account, if you need one, is yours and stays on your box.

Attribution: the signature scheme and endpoint shapes were taken from the public community add-on
`plugin.video.vikir` by Arias800 (GPL-2 in metadata, AGPL in file headers). krstream ships its own
implementation of the documented request shape and copies no code from it; if that ever changes,
the licence of the copied part comes with it.

## Secondary adapter

Community sources that host Korean content abroad, chosen per roadmap step 9. The adapter is
ordinary: live fetch, parse, upsert, resolve. A source that starts requiring an account the
operator does not have is disabled, not worked around.

## kiwidisk

KIWI+ (the kiwidisk / Broad & Media service) targets non-Korean viewers and its Android TV tier
needs a paid monthly subscription; the free tier covers already-downloaded content. krstream ships
an interface and a disabled stub that reads credentials from the environment and nothing else. It
is not sold as working, and it will not be, without an account the operator owns.

## What krstream will not do

- No evasion of access controls, no DRM handling inside the container, no scraping behind a paywall.
- No downloading and no library management: this is a streaming front end, and the media automation
  lane on your server is a different tool.
- No re-publication of third-party assets: titles, metadata timestamps and poster URLs are fetched
  at runtime, and posters are linked, not mirrored.
