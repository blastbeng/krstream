# FAQ

Language: [English](faq.md) · [한국어](../ko/faq.md) · [Italiano](../it/faq.md)

**Does krstream host or provide content?**
No. It reads pages and APIs that third-party sources already serve publicly, and it hands Kodi a
playable URL. Users are responsible for the rights to the content they access.

**Do I need a paid plan?**
Not for the service, which is MIT and self-hosted. The sources are their own thing: the `dotoritv`
adapter works anonymously, Viki browse works through public client credentials, and the kiwidisk
lane is enabled as a live catalogue indexer (categories, browse, search, synopsis, poster URL)
while the source itself gates playback behind its signed-in paid tier — `resolve` reports that
blocker honestly instead of faking a URL, and an account, if you have one, lives only in the
on-host secret.

**Do I need an account anywhere?**
Not for the lanes that exist today, and krstream never creates accounts automatically: registration
flows that require an interactive browser challenge are out of scope.

**Do I need a browser on the server?**
No. That is the point of doing the work in a backend: no headless Chrome, no Selenium, no Playwright
in the container, and no browser on the TV box either.

**Why is the add-on so thin?**
Kodi 21 runs Python on LibreELEC and on Android with no compiler and a small dependency set. Parsing
third-party pages there would be brittle and slow; the add-on only talks to your backend.

**Which Kodi versions are supported?**
Kodi 21 "Omega" only, on LibreELEC x86_64 and Android. Older versions have a different Python and
add-on API.

**Does it work outside my LAN?**
The documented install is LAN/VPN. An operator may publish the JSON API on one HTTPS name through
their own reverse proxy: the **API key** is then the internet credential, while username + password
and the web interface stay LAN/VPN-only. The add-on runs no proxy and no VPN — the backend's egress
ladder does that work. The project owns no domain and offers no relay to third parties.

**Where is my data?**
In one SQLite file inside the container volume. Restarting the stack keeps it; recreating the volume
does not. Everything can be rebuilt by polling again, because the sources are the source of truth.

**How does "new since last visit" work?**
The add-on sends the timestamp of your previous visit, and `/v1/new?since=` reports the items whose
publication time — the source's own stamp, parsed from "4 시간 전", "yesterday", "just now" — is after
it, newest first. The time we first saw an item is stored too (`first_seen_at`), as a record of when
the database learnt about it, but it is no longer the cursor: on a first poll every item is "just
seen", and a clip the source published six years ago would be reported as news. An item with no
readable publication time is stored and stays out of the feed, which prefers not to guess.

**Why not use Sonarr, Radarr or TMDb here?**
Those are library automation tools, and TMDb is weak on Korean titles. krstream is a streaming front
end: it does not download and does not manage a library, and the media automation stack on your
server stays untouched.

**Why SQLite and not Postgres or Redis?**
Disk on the host is tight and the workload is a few hundred rows every ten minutes for one
household. One file, no second service, no cache server.

**Why does the `dotoritv` adapter refuse to play from some networks?**
Because the media host has a region policy on the client's address: from some networks the very same
media address answers 200 and from others it answers 403, plain clients and real browsers alike, for
every path under its media prefix. Listing works everywhere; playback follows the policy. The evidence
is in the [spike report](spike-dotoritv.md), and the answer is
[media routing](configuration.md#media-routing).

**Browsing works but playback fails at once: what do I set?**
Leave `KRSTREAM_MEDIA_ROUTER=auto`: the service walks the ladder for you — direct, relay from its own
egress, relay through a proxy the pool proved, relay through the VPN it runs in its own container. The
add-on just plays the first method and asks for the next when it fails. `KRSTREAM_MEDIA_PROXY_URL`
adds one proxy as a candidate, never a shortcut. Browsing talks to the source and works; playback is
the media host's decision, and the ladder manufactures a route it accepts. See the
[configuration guide](configuration.md#media-routing).

**Do I have to find proxies for it myself?**
No. The service reads a handful of public lists on a schedule, checks what it finds, and keeps what
answers, worldwide — a Korean exit is one candidate among many, never a default. If the pool has
nothing that carries a host, the last rung is a VPN the backend runs itself, with the profiles you put
in the on-host secret. You set nothing to make the ladder work; you add list URLs or name an address
never to use only when you have a reason to. The whole model is in
[Media routing, the relay and the egress ladder](proxy-routing.md).

**What about DRM?**
It stays in Kodi, in `inputstream.adaptive`. The backend returns a manifest, a license URL and the
keysystem and never decrypts anything. When the licence host itself is blocked, the relay forwards
the licence request byte-for-byte — it never parses a key and never holds one.

**Are subtitles included?**
When a source offers them, the adapter lists them with language and URL and the add-on passes them
to the player. No translation, no subtitle storage.

**Can I use it with several households?**
Accounts are sized for one household, but each person (and each Kodi box) can have its own account,
API key, approval state and revocation. It is still one catalogue and one backend, not a
multi-tenant service.

**How do updates work?**
Pull on the host and run `scripts/deploy.sh`. Migrations are additive, so a restart after an update
keeps the catalogue. Releases are published with a changelog entry for every step of the roadmap.

**Can Kodi update the add-on on its own?**
Yes: install it once with the [installer](install-from-installer.md). From then on the add-on reads the
newest published release when Kodi starts and every time you open it, verifies the package checksum and
replaces its own files without a dialog or a restart.
