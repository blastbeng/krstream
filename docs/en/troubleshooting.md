# Troubleshooting

Language: [English](troubleshooting.md) · [한국어](../ko/troubleshooting.md) · [Italiano](../it/troubleshooting.md)

Start with the backend: if `/v1/health` is not green, nothing in Kodi can be right.

```sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Connection refused / timeout | Container not running, or the port is not published on the LAN | `docker compose ps`, then the stack unit status; check the port mapping in the compose file |
| `401` on any `/v1` call except health | Token missing or different from `KRSTREAM_API_TOKEN` | Send `Authorization: Bearer <token>`; fix the add-on setting or the secrets file |
| Health shows `status: degraded` | At least one adapter has a `last_error` or an open breaker | Read the redacted `last_error`: an HTTP status, a network error or a parse error. A parse error means the adapter must be fixed, not the data. The API keeps serving the last good catalogue |
| Health shows `last_poll` hours old | Poll loop not scheduled, or the process restarted repeatedly | `docker compose logs --tail=100`; look for start-up errors such as a missing token |
| Breaker `open` | Repeated failures against one host | Nothing to do: it half-opens after the cool-down and closes on the first success. If it stays open, the host is blocking you |
| `/v1/resolve` answers `503` with `Retry-After` | The per-host breaker is open | Wait for the cool-down, then press play again. The service will not hand out a URL it cannot refresh |
| `/v1/new?since=` answers `422` | The cursor was not ISO-8601, or a literal `+` in `+00:00` was decoded as a space | Percent-encode the cursor (`--data-urlencode` in curl), or send it without the offset as `...Z` |
| `/v1/new` returns nothing | Empty database, or no items since the cursor | `/v1/stats` for row counts; the add-on's new-feed cursor can be reset in its settings |
| `/v1/new` returns old items | Cursor was reset, or the database was recreated | Check the volume: data must survive a stack restart |
| `/v1/resolve` returns an error | The source refused, or the media host blocks our network | See the adapter section below |
| Playback starts and stops | The resolved URL expired before the player used it | Keep the resolve cache short; the add-on re-resolves on every play |
| Boxes instead of Korean text in Kodi | A font pack replaced the default font | Restore the Kodi default font, or install Noto with Hangul coverage |
| `Install from zip` fails: missing dependency | `script.module.requests` is not installed | Install that module package first, then the add-on zip |
| `deploy.sh` stops with `configuration error` | A required variable is missing, too short, or still the example | Compare the secrets file with `.env.example`; the message names the variable |
| `deploy.sh` cannot reach the stack unit | No rights for `systemctl`, or the unit name is not the one in `KRSTREAM_STACK_NAME` | Run it with the rights the host uses for that unit, or pass `--compose` |
| `deploy.sh` warns that no items arrived | The first poll failed or the source is empty | `/v1/health` and `/v1/stats` show why; the next poll runs on the configured cadence |

## Checking a deploy

`deploy.sh` is the supported path and prints what it did. To reproduce its checks by hand:

```sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
curl -s -H "Authorization: Bearer $TOKEN" http://<host>:<port>/v1/stats
docker compose run --rm --no-deps backend python -m krstream --poll-once
```

The last command polls synchronously and prints one JSON line per adapter with `seen`, `new` and
`updated`. Running it twice inside the cache window reports `new: 0` and inserts nothing.

## Korean titles render as empty boxes

Kodi draws list labels with the skin font, and Estuary's `NotoSans-Regular.ttf` has no Hangul
glyphs; the Korean language pack adds translations, not a font. The add-on cannot work around this.

`scripts/kodi-hangul-font.sh` installs a user copy of Estuary whose `Font.xml` points at Noto Sans KR
(SIL OFL 1.1), so the interface keeps the stock look:

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-hangul-font.sh
sh kodi-hangul-font.sh --restart
```

Run it on the Kodi box itself (on LibreELEC only `/storage` is writable). Two details are easy to get
wrong:

- the font must be **TrueType (`.ttf`)**. Kodi 21 opens an OpenType `.otf` file without logging an
  error and then draws no text at all, so every label in every list goes blank.
- the copy must keep the skin id `skin.estuary`, otherwise Kodi treats it as a different skin and the
  layout changes.

The copy lives in `<kodi-home>/addons/skin.estuary` and shadows the built-in skin; delete it to go
back to the untouched one.

## Adapter-specific notes

**Primary source.** Listing, search and the new feed work. A resolve may fail because the media host
refuses our network for every path under its media prefix — that is a property of the source from
this network, not a bug in the resolver. The [spike report](spike-primary-source.md) has the
evidence. Options are a different network, or treating this adapter as listing-only.

**Viki.** Browse and search only; playback is not implemented by design. If the API starts answering
`invalid app`, the public client credentials in [Configuration](configuration.md) have been rotated
upstream — update them in the secrets file.

**Kiwidisk.** Parked. Expect `disabled` in health until an operator pays for a tier and the stub is
implemented; it is not a bug.

## When you report a problem

Include: the `/v1/health` output, the affected adapter, the exact endpoint and status code, and the
redacted log lines around the failure. Never paste your token, your cookies, your hostnames or your
LAN addresses into an issue.
