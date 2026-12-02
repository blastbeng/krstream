# Tutorial: install the add-on from the zip

Language: [English](tutorials-install-from-zip.md) · [한국어](../ko/tutorials-install-from-zip.md) · [Italiano](../it/tutorials-install-from-zip.md)

This is the whole path from the download button to a list on screen, spelled out for someone doing it
for the first time. The reference version of the same steps is [Install the Kodi add-on](install-addon.md);
this one just holds your hand.

## What you need before you start

- The backend already running on your network, answering `http://<host>:<port>/v1/health` with JSON.
  If it does not answer yet, stop and finish the [quick start](quick-start.md) first.
- Kodi 21 "Omega" — on a LibreELEC box or on Android.
- The add-on zip from the [releases page](https://github.com/blastbeng/krstream/releases):
  `plugin.video.krstream-<version>.zip`. CI builds it from the same commit the tests ran against.
- The API token, which is the value of `KRSTREAM_API_TOKEN` on the backend host. The add-on cannot
  guess it, and the backend will not answer `/v1` calls without it.

## Install

1. **Get the zip where Kodi can read it.** On a LibreELEC box, any share it mounts. On Android, the
   `Download` folder — the file picker starts in a sandboxed view, so put it there first.
2. **Let Kodi read outside its own folders.** **Settings → System → Add-ons**, enable
   **Unknown sources**. Kodi asks for this once per install and forgets it after; that is normal.
3. **Install the zip.** **Add-ons → Install from zip file**, pick the file. A notification lands when
   it is done. Nothing else has to be installed first: the add-on declares no module dependency and
   uses only the Python standard library that Kodi already ships.
4. **Open the add-on.** **Add-ons → Program add-ons → krstream**. The menus are New since last
   visit, Categories, Series, Search and Sources.

## Point it at the backend

Open **krstream → Configure** (the gear next to the add-on) and fill these fields:

| Field | What to type |
| --- | --- |
| Backend base URL | `http://<host>:<port>` — the address that answered `/v1/health`, reachable **from the Kodi box**, not just from your laptop |
| API token | the backend's `KRSTREAM_API_TOKEN` |
| Cache TTL | leave the default `300` unless you have a reason |
| Language | leave `auto` to follow Kodi (it falls back to English); `en`, `ko`, `it` pin it |

Save, then open **Sources**: every adapter shows up with the state the backend reports. That list is
the fastest proof the wiring works. Then open a category, a series, an episode — the add-on asks the
backend to resolve the stream at the moment you press play, never earlier.

## If Korean titles are empty boxes

That is a font, not the add-on. Kodi's default skin font has no Hangul; the fix is the skin's
full-Unicode fontset, one setting and a restart — it is written out in
[Korean titles on screen](tutorials-korean-title-rendering.md).

## Still stuck

[Troubleshooting](troubleshooting.md) covers refused connections, `401`s, and installs that fail on
the dependency. Never paste your token, your hostnames or your LAN addresses into an issue.

Users are responsible for the rights to the content they access.
