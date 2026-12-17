# Troubleshooting

Language: [English](troubleshooting.md) · [한국어](../ko/troubleshooting.md) · [Italiano](../it/troubleshooting.md)

Start with the backend: if `/v1/health` is not green, nothing in Kodi can be right.

```sh
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
```

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Connection refused / timeout | Container not running, or the port is not published on the LAN | `docker compose ps`, then the stack unit status; check the port mapping in the compose file |
| `401` on any `/v1` call | No credential, or a wrong API key / password | Send `X-Api-Key: <key>` or HTTP Basic; create or check the credential at `/web` on the backend |
| `403` with `awaiting-approval` | The account exists but no administrator approved it | Sign in at `/web` as an administrator and approve the account |
| Health shows `status: degraded` | At least one adapter has a `last_error` or an open breaker | Read the redacted `last_error`: an HTTP status, a network error or a parse error. A parse error means the adapter must be fixed, not the data. The API keeps serving the last good catalogue |
| Health shows `last_poll` hours old | Poll loop not scheduled, or the process restarted repeatedly | `docker compose logs --tail=100`; look for start-up errors such as a bootstrap administrator that could not be created |
| Breaker `open` | Repeated failures against one host | Nothing to do: it half-opens after the cool-down and closes on the first success. If it stays open, the host is blocking you |
| `/v1/resolve` answers `503` with `Retry-After` | The per-host breaker is open | Wait for the cool-down, then press play again. The service will not hand out a URL it cannot refresh |
| The same `503` names the source's answer, e.g. `(direct: HTTP 403)` | The source's own media edge refused this network, and no pool route could be proved | Nothing is wrong with the catalogue or the credentials: it is a blocked media lane. Leave the ladder to keep probing — the relay and, as a last rung, the VPN in the backend. The refusal is the edge's answer, not an empty database |
| The `503` says the source's own CDN reports its domain suspended or not configured | One media edge answered its own landing page instead of the file | The page is named so you read what the source said, but it is not the verdict: the same host can serve one region and answer that page to another, so the ladder keeps escalating — direct, relay, pool, VPN, then the same title on another enabled source — and only an exhausted ladder reports the host blocked. A later click asks again, so a source that switches its media back on is reachable without a restart |
| `/v1/new?since=` answers `422` | The cursor was not ISO-8601, or a literal `+` in `+00:00` was decoded as a space | Percent-encode the cursor (`--data-urlencode` in curl), or send it without the offset as `...Z` |
| `/v1/new` returns nothing | Empty database, or no items since the cursor | `/v1/stats` for row counts; the add-on's new-feed cursor can be reset in its settings |
| `/v1/new` returns old items | Cursor was reset, or the database was recreated | Check the volume: data must survive a stack restart |
| `/v1/resolve` returns an error | The source refused, or the media host blocks our network | See the adapter section below |
| Playback starts and stops | The resolved URL expired before the player used it | Keep the resolve cache short; the add-on re-resolves on every play |
| Playback stops at once on a DRM stream | `inputstream.adaptive` is disabled, or no Widevine CDM is installed on the box | Enable the inputstream add-on and let `inputstreamhelper` fetch the CDM; the backend hands over the manifest, the licence address and the keysystem, and only forwards a licence request when its host is blocked |
| Boxes instead of Korean text in Kodi | A font pack replaced the default font | Restore the Kodi default font, or install Noto with Hangul coverage |
| `Install from zip` fails: missing dependency | An older release declared `script.module.requests`; since 0.21.2 the add-on declares nothing | Install the zip of the current release: no external module is needed |
| A second entry called **krstream installer** in the add-on list | The 0.28.0 release shipped a temporary separate installer add-on | Uninstall it once (Add-ons → My add-ons → krstream installer → Uninstall) and install the current `krstream-installer.zip`. From this release the zip installs krstream and nothing else |
| `Install from zip` fails, or Kodi says the add-on is already installed | The same add-on is present and Kodi has to replace its folder; on Windows that fails while Kodi or another program holds its files | Uninstall krstream first, restart Kodi, then install the zip again. Also check that Kodi's `addons` folder is writable (a Kodi under `C:\Program Files` needs rights; the portable install does not) and that antivirus or OneDrive is not locking it |
| `deploy.sh` stops with `configuration error` | A required variable is missing, too short, or still the example | Compare the secrets file with `.env.example`; the message names the variable |
| `deploy.sh` cannot reach the stack unit | No rights for `systemctl`, or the unit name is not the one in `KRSTREAM_STACK_NAME` | Run it with the rights the host uses for that unit, or pass `--compose` |
| Playback fails at once, browsing works | The media host answers some regions and refuses ours, whatever the client sends | Leave `KRSTREAM_MEDIA_ROUTER=auto`: the ladder supplies direct, relay, a proved proxy and the in-container VPN. A profile in `<secrets>/vpn` makes the last rung available; see [media routing](proxy-routing.md) |
| The resolved address answers `401` when you paste it into a browser or a bare player | The `/v1/resolve` answer carries the headers the media host expects, and they only travel with the client that asked | Play through the add-on — it applies the headers the resolve payload hands it — rather than pasting the bare address |
| The pool is empty in `/v1/health` | The discovery cycle has not run yet, or no list is reachable from this network | `python -m krstream --discover-once` on the host; the [routing page](proxy-routing.md) lists the lists and the rules |
| A proxy you expected is not being used | It is banned, retired, or in the blacklist — an automatic entry until its TTL lapses, an operator one while it is set | `/v1/stats` shows pool, bans and blacklist; a blacklisted address is a candidate again after the TTL (one day by default) |
| Playback fails and the `502` detail says `certificate has expired` | The media edge serves a certificate this box will not accept, decided per exit node | `KRSTREAM_MEDIA_TLS_VERIFY=auto` (the default) retries those hosts without verification and remembers them for six hours; the [routing page](proxy-routing.md) explains the three modes |
| A dead address keeps coming back | Its TTL lapsed and a list still publishes it, which is the design | Blacklist it in `KRSTREAM_PROXY_BLACKLIST` if it is a nuisance, or lower `KRSTREAM_PROXY_BLACKLIST_MINUTES` |
| `deploy.sh` warns that no items arrived | The first poll failed or the source is empty | `/v1/health` and `/v1/stats` show why; the next poll runs on the configured cadence |
| The add-on has no **Configure** screen, or the endpoint cannot be set | 0.18.0 shipped `settings.xml` in a shape Kodi 21 does not read, so Kodi loaded no settings at all and said nothing on screen | Update the add-on to 0.18.1 or newer (it updates itself at launch); with debug logging on, the old symptom reads `requested setting (backend_url) was not found` |
| `ImportError: cannot import name 'UTC'`, or any traceback before the first menu | A build older than 0.21.4 imported `datetime.UTC`, which the Python Kodi bundles on Windows does not have | Install the current release from the [add-on page](install-addon.md): a build that fails while importing never reaches its own updater, so that first reinstall is manual — later versions update themselves again |

## Checking a deploy

`deploy.sh` is the supported path and prints what it did. To reproduce its checks by hand:

```sh
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/stats
docker compose run --rm --no-deps backend python -m krstream --poll-once
```

The last command polls synchronously and prints one JSON line per adapter with `seen`, `new` and
`updated`. Running it twice inside the cache window reports `new: 0` and inserts nothing.

## The port answers on the host but not from another machine

Symptom: on the host, `curl http://127.0.0.1:8787/web/login` answers `200`, while another machine
on the LAN or behind a VPN times out — even though other services on the same host answer.

The published port is Docker's, so packets from another machine cross the host's `FORWARD` chain and
the per-bridge rules Docker writes for the container. A host that has gone through many container
recreations, or that carries hand-written `FORWARD` rules for a VPN interface, can end up with a rule
set where the container still answers its published port on loopback while packets from elsewhere
are dropped without a reply. Nothing in the backend looks at the source address: the API refuses an
anonymous caller with `401` from any address, and the web pages answer anyone.

Check the host, not the code:

```sh
iptables -S FORWARD | head            # a DROP policy is normal; look for DOCKER-FORWARD and DOCKER-BRIDGE
docker inspect -f '{{json .NetworkSettings.Ports}}' krstream-backend
KRSTREAM_ENV_FILE=<secrets-file> ./scripts/deploy.sh
```

Recreating the container reinstalls the bridge rules, and that is the fix. If the host also runs a
VPN, allow its interface explicitly (`-A FORWARD -i <vpn-interface> -j ACCEPT`) instead of widening
the policy. After any such change, the test that matters is the one from the other machine:

```sh
curl -i -m 8 http://<host>:<port>/web/login     # expect 200 and the sign-in form
```

## The web interface does not open from another device

`/web/login` is the only page that answers without a session; `/web` redirects to it and `/v1/*`
needs a credential. So a request that reaches the service always gets an answer — a sign-in form or
a `401` — never a browser timeout. Test the path from the device that cannot open it:

```sh
curl -i -m 8 http://<address>:<port>/web/login
```

- `200` with the sign-in form: the service is reachable, so the address typed in the browser was not the one this device can route.
- `401` on `/v1/health` while `/web/login` answers `200`: correct, the API refuses anonymous callers by design.
- Timeout or *connection refused*: the address is not routed from that device; nothing in the backend changes that.

Which address to type depends on the path, and the sign-in page names the one you actually used:

| You are | Type |
| --- | --- |
| on the same host | `http://127.0.0.1:<port>` |
| on the LAN | the host's LAN address, `http://<lan-ip>:<port>` |
| through a VPN | the address the VPN gives the host — the tunnel address, not the LAN one, unless the VPN routes the LAN subnet |
| through a reverse proxy | the public name the proxy serves, e.g. `https://krstream.example.org` |

A full-tunnel VPN that does not carry the LAN subnet is the usual reason a LAN address stops
answering while the box is up: use the tunnel address, or add the LAN subnet to the profile's
`AllowedIPs`. The address that opens `/web/login` is the one to paste into the add-on.

Behind a reverse proxy, preserve the original `Host` (`ProxyPreserveHost On`, `proxy_set_header
Host $host`) and send `X-Forwarded-Proto`; if the proxy rewrites `Host`, pin
`KRSTREAM_PUBLIC_URL` to the public address so the dashboard hands out the right one. The compose
file publishes the port on every interface, so a VPN-only reachability gap is routing, not the
service.

Exposing the backend to the internet is an operator decision: the API refuses anonymous callers,
but the web interface and every account live behind that one port. Close it at the router unless
you need it open.

## Playback fails at once while browsing works

Browsing and playback answer from different places. The listing host answers this network; the media
host answers some regions and refuses others, and headers, user agent, cookies, TLS shape and the exact
headers the source's own player sends change nothing (the origin matrix and a sample refusal are in the
[dotoritv spike report](spike-dotoritv.md#answered-from-an-allowed-network-2026-11-30)). DNS is not the
mechanism: every resolver gives the same answers, so the decision is made at the media host, on the
address of whoever asks.

The fix is not on the player. Every rung the ladder can use lives in the backend (§9.2b): the add-on
hands Kodi one URL, and when that URL is not the source's own address it is a relay sub-path
(`/v1/relay/{token}`) that our backend fetches — directly, through a third-party proxy, or through
the in-container VPN. The add-on runs no proxy, never writes Kodi's global proxy settings and never
sets `http_proxy`: a stale client-side proxy is a Kodi setting to clear, not a krstream one.

`POST /v1/resolve` answers an ordered list of methods; the first that can work is used, and the log
names it:

```
[krstream <version>] resolve ok for dotoritv (a497782) relay subs=0
```

`direct`, `relay`, `relay-proxy` and `relay-vpn` are all normal outcomes. If a rung cannot leave the
box the engine escalates: a broken first route is not a failure, it is the next line in the list.
Leave the router at its default (`KRSTREAM_MEDIA_ROUTER=auto`); `KRSTREAM_MEDIA_PROXY_URL` is a
candidate for the backend's pool, never something the player is told to use, and the VPN rung needs
a profile in the secrets directory (`<secrets>/vpn`, `KRSTREAM_VPN_DIR`). Nothing is served from a
cache here — if no rung carries the stream, playback fails, loudly, exactly as it should.

When the log says

```
[krstream <version>] route stopped after playing: relay
```

the route was in use and died under the player: the add-on asked the service for the next way to
play and handed that over, so there is nothing to do. A message appears only when every route has
failed, and it names the ones that were tried.

A route Kodi could not open at all — the player never appears, and the log shows a `Failed with
code` at the open — is replaced the same way, within about twenty seconds, without a popup. The
service reads Kodi's player list for that: after a failed open the player object survives and still
reports speed 0, which looks exactly like a pause, so the list, not the speed, is the witness.

## Korean titles render as empty boxes

Kodi draws list labels with the skin font, and Estuary's `NotoSans-Regular.ttf` has no Hangul
glyphs; the Korean language pack adds translations, not a font. The add-on cannot work around this.
Kodi 21 has no character-level fallback either, so the one font a label uses has to cover every
character in it — which is why a skin font is the only real place to fix this.

Estuary already ships a fontset for non-Latin text: pick the one the UI calls **Arial based** and
restart Kodi. It points at Kodi's own full-Unicode font, which draws Hangul and all the Latin
punctuation the default font has — Korean titles and the separators in the skin's own labels
included. The path is **Settings → Interface → Skin → Fonts** in English; in Italian
**Impostazioni → Interfaccia → Skin → Caratteri**, where the entry reads *Basato su Arial*, and in
Korean **설정 → 인터페이스 → 스킨 → 글꼴**, where it reads *Arial 기반*.

`scripts/kodi-skin-font.sh` does the same selection over Kodi's own JSON-RPC interface, so you can
apply it without a remote — run it on the Kodi box itself (on LibreELEC only `/storage` is writable):

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-skin-font.sh
sh kodi-skin-font.sh --restart
```

The JSON-RPC credentials are read from the box at run time; they are never printed and never
committed. Re-running the script is safe, and if an older setup left a user copy of the skin behind
in `<kodi-home>/addons/skin.estuary`, `--remove-legacy-skin-copy` deletes it and the box goes back to
the built-in skin plus this setting.

Do not point the skin at a Hangul-only font: Korean starts rendering, and the punctuation breaks the
other way — the sort footer separates its fields with `∙` (U+2219), which the Noto Sans KR build does
not carry, so an empty box simply moves next to "Sort by". If you do install your own font, it has to
be **TrueType (`.ttf`)** — Kodi 21 opens an OpenType `.otf` without logging an error and then draws no
text at all — and a **static Regular (400)** build, because a variable font renders at its default
instance, which for Noto Sans KR is Thin, and the whole interface ends up hairline thin.

## Adapter-specific notes

**Dotoritv source.** Listing, search and the new feed work. A resolve may fail because the media host
refuses our network for every path under its media prefix — that is a property of the source from
this network, not a bug in the resolver. The [spike report](spike-dotoritv.md) has the
evidence. Options are a different network, or treating this adapter as listing-only.

**Viki.** Browse, search and the novelty feed work from the API; its streams are protected (FairPlay
on HLS, PlayReady and Widevine on DASH) and the licence is issued only to the provider's signed app
client, so a protected item answers with the protection named and the add-on shows the designed
"browsing only" message. The client identifier is acquired at runtime from the provider's public
web client and validated by a signed request, cached in SQLite with a TTL; if `/v1/health` reports
the lane degraded, no operator file is edited — the lane re-acquires by itself with no deploy.

**Kiwidisk.** Enabled. Its live catalogue — categories, browse, search, the source's synopsis and
poster URL — is polled from the public source. Playback is gated at the source itself: the anonymous
player check answers login required and a media address is released only in a signed-in paid
session, so `POST /v1/resolve` answers 501 naming that login/paid blocker. That is the honest
report required by §0B.4/§18, not a bug; account credentials, if an operator has a paid account,
live only in the on-host secret (`KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD`, mode 600).

## When you report a problem

Include: the `/v1/health` output, the affected adapter, the exact endpoint and status code, and the
redacted log lines around the failure. Never paste a password, an API key, your cookies, your hostnames or your
LAN addresses into an issue.
