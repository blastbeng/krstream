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
| Health shows an adapter in `error` | The source refused the request or changed its markup | Read the redacted log line: HTTP status or parse error. A parse error means the adapter must be fixed, not the data |
| Health shows `last_poll` hours old | Poll loop not scheduled, or the process restarted repeatedly | `docker compose logs --tail=100`; look for start-up errors such as a missing token |
| Breaker `open` | Repeated failures against one host | Nothing to do: it closes on its own after the cool-down. If it stays open, the host is blocking you |
| `/v1/new` returns nothing | Empty database, or no items since the cursor | `/v1/stats` for row counts; the add-on's new-feed cursor can be reset in its settings |
| `/v1/new` returns old items | Cursor was reset, or the database was recreated | Check the volume: data must survive a stack restart |
| `/v1/resolve` returns an error | The source refused, or the media host blocks our network | See the adapter section below |
| Playback starts and stops | The resolved URL expired before the player used it | Keep the resolve cache short; the add-on re-resolves on every play |
| Boxes instead of Korean text in Kodi | A font pack replaced the default font | Restore the Kodi default font, or install Noto with Hangul coverage |
| `Install from zip` fails: missing dependency | `script.module.requests` is not installed | Install that module package first, then the add-on zip |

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
