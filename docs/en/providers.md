# Provider research log

Language: [English](providers.md) · [한국어](../ko/providers.md) · [Italiano](../it/providers.md)

krstream feeds from more than one source, and the list grows through the research loop, never from
memory: each session checks candidates, records the evidence, and states a verdict — implement, or
park with a reason. At most one candidate is promoted per session; a promotion means a real
adapter: its own module, fixtures, tests and poll slot. Candidates are named by platform and role,
not by brand; hostnames here are the configured placeholders, never the real ones.

Users are responsible for the rights to the content they access.

## 2026-12-01 — the session of documentation depth

Roadmap step 12: tutorials in English, Korean and Italian — install from the zip, Korean titles on
screen, playback through the service — plus a troubleshooting row about the service's own media address.
No candidate was promoted this session, so no adapter was built; this entry records what the research
slice checked from the Docker host, and says which verdicts are carried and which evidence is new.

Candidates checked this session:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| A second public instance of the first primary's platform (instance-family twin) | The twin search ran live from the Docker host today and surfaced no second public instance: the instance lists that answer at all throttle or empty-answer a plain client | **Parked** — carried; there is nothing to probe until an instance surfaces, and last session's reason stands (a second live base URL on the `primary` module is more than a session's slice) |
| Official broadcaster/studio channels that publish episodes themselves | Probed live today: every route of the distribution lane answers `302` — the signup region-gate, from our exit | **Parked** — carried; a plain HTTP client never gets past the gate, so the browser-free-resolver test still fails for the backend |
| A community-maintained catalogue of Korean content, new to this log | Probed live today: `HTTP 500` to a plain client from the Docker host — not reachable for the backend as it stands | **Parked** — fails "reachable live from the Docker host without a browser" today, and remains metadata-only: no resolver of its own, no poll slot |
| The second primary's family front and its chain (re-check) | Re-probed live today: front root `302` → the browse lane `200` (41 KB served), program page `200`; the platform's backend host answers an anonymous client and prints the media address server-side — the field names an hls address, and the embed's own comment says most entries are in fact MP4 — while the pull CDN answers `403` from our exit and ffmpeg refuses | **Covered** — one platform, one adapter; the blocked playback status is unchanged, as its spike report reports |

The box was re-checked as far as healthiness goes — shared code was not touched. `/v1/health` is green
with three enabled adapters on staggered poll slots. `/v1/new` over the last 24 hours answers 35 rows
for the first primary and 2 for the second (both stamped today under the day-granular rule);
`secondary` answers 0, its newest row ~17 hours old, consistent with the lag committed for that lane,
so no action. Resolve on the newest rows: the first primary hands back the service's own media address,
which answers `200` to a plain client when it is sent the token (the proxy covers that lane); the second
primary hands back a click-time address whose byte pull `502`s — no route reaches the edge, blocked as
reported; `secondary` answers `501` with its recorded reason. The container carries no fixtures
directory — only its named volume — so everything above was parsed live, which is acceptance test 8's
whole point.

Screenshots: the existing OUR-UI asset stays, verified clean this session. A fresh capture of our UI
needs a hand at the box's front panel — JSON-RPC can take the screenshot but cannot walk the GUI to the
add-on — and a synthetic capture would be worse than none.

## 2026-12-01 — the session of the second primary source

Roadmap step 9: the second primary source — the rotating front of a Korean community platform —
got its spike and its adapter. The full chain, the three spike answers and the fixtures are in the
[spike report](spike-provider-b.md); this entry records only the research slice around it.

**Promoted and implemented (the one this session):** the second primary source itself, as planned.
Its adapter (`primary_b`) reads browse lanes, program pages, the player embed and search live over
plain HTTP, and resolves the media address from the embed page at click time. Playback is **blocked**
on this network and reported as such: the platform's pull CDN refuses our exit, the media proxy's
pool exits are refused in the regions its hints favour, a Korean exit on a hosting network is
refused too (the denial names its country, KR), and three header stagings change nothing. The
option chosen is written in the spike report's section (b): the lane stays enabled for browse,
search and the novelty feed, `/v1/resolve` keeps minting the click-time address, and the media
router step owns the fix. Committed sanitized fixtures:
[`fixtures/primary_b/2026-12-01/`](https://github.com/blastbeng/krstream/tree/main/fixtures/primary_b/2026-12-01).

Candidates checked this session:

| Candidate (platform and role) | Evidence | Verdict |
| --- | --- | --- |
| The second primary platform's own backend host, treated as a source in its own right (platform twin) | It is already hop 3 of the chain the adapter walks: it answers an anonymous plain HTTP client and prints the media address server-side. A "source" whose list you can only reach through a program page is the same database behind the rotating fronts | **Covered** — one platform, one adapter; the base URL of any front of the family is configuration, not a new module |
| A sibling rotating front of the second primary's family (mirror-family candidate) | The family rotates its front domain; the adapter's base URL is runtime configuration by design, so any front of the family that is up serves the same routes and the same chain. Re-probed live on 2026-12-01: browse 200, program page 200, embed printing the address, media edge 403 from our exit (fixtures) | **Covered** — joining this family is changing the configured base URL, not adding an adapter; no separate poll slot earned |
| Another public instance of the first primary's platform (instance-family candidate) | Same platform as the first primary source, so the same request shape: server-rendered category grids, a player page that prints the media address, and the same CDN policy at the media edge. Nothing was probed this session beyond what the first primary's spike already recorded | **Parked** — promotion would mean a second live base URL on the `primary` module (a registry slot and a poll budget decision per the per-adapter budget rule), which is more than this session's one-adapter slice; next session |
| Official broadcaster/studio channels that publish episodes themselves | They publish into a large video platform whose player the backend cannot satisfy without a browser or a DRM stack: no browser-free resolver exists for the backend, and DRM stays client-side. The box already runs that platform's add-on for these channels | **Parked** — fails the "reachable and resolvable in code, browser-free" test for the backend; the lane stays served on the box by the platform's own add-on |
| Community-maintained catalogues and indexers of Korean content | They answer anonymously and parse in code, but they are catalogues: they point at players they do not control, so there is no stream URL for the backend to resolve at click time; one such lane already exists in the registry as `secondary`, which does earn its slot with a real resolver | **Parked** — no browser-free playback path of their own; metadata-only sources do not earn a poll slot |

No other candidate was promoted this session, so none was built: the second primary source is the
adapter of the session, and the rest of the table is parked with the reason stated, per the loop's
rules.

## How to read this log

- newest entry first; entries are dated by session;
- every claim needs evidence committed with it — a fixture, a probe response, a route that answered;
- **implement** means: spike report → adapter module → fixtures → parser tests → acceptance tests 3,
  4 and 8 run;
- **parked** states why the candidate cannot pass as it stands, or what it would take;
- a base URL is always runtime configuration; the log names platforms and roles, the machine holds
  the hostnames.
