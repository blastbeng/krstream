# Install the Kodi add-on

Language: [English](install-addon.md) · [한국어](../ko/install-addon.md) · [Italiano](../it/install-addon.md)

!!! note "Where the zip comes from"
    Every release from 0.5.0 attaches `plugin.video.krstream-<version>.zip`, built by CI from the
    same commit the tests ran against. [Install from the repository](install-from-repository.md) instead
    if you want Kodi to keep the add-on up to date on its own.

The add-on is a thin client. It stores no catalogue and no database: everything it shows comes from
your krstream backend over HTTP.

## Before you start

- The backend must answer on your network: `http://<host>:<port>/v1/health` should return JSON.
- Kodi 21 "Omega". On Android this is the Play Store build; on LibreELEC any 21.x image.
- The add-on uses `requests`. If Kodi reports a missing dependency `script.module.requests` when
  installing, install that module package from an add-on repository first, then install krstream
  again. The zip never ships compiled code.

## Install from the zip

1. Download `plugin.video.krstream-<version>.zip` from the [Releases](https://github.com/blastbeng/krstream/releases)
   page and put it where Kodi can read it: the `Downloads` folder on Android, or any share the box
   can see on LibreELEC.
2. In Kodi open **Settings → System → Add-ons** and enable **Unknown sources** (Kodi asks for this
   once).
3. Go to **Add-ons → Install from zip file**, pick the zip, and wait for the notification that the
   add-on is installed.
4. Open **Add-ons → Program add-ons → krstream → Configure**.

## Point it at your backend

| Setting | Value | Notes |
| --- | --- | --- |
| Backend base URL | `http://<host>:<port>` | No trailing slash needed. Must be reachable from the Kodi box, not just from your laptop. |
| API token | the value of `KRSTREAM_API_TOKEN` | Optional only if you disabled the token on the backend, which the project does not recommend. |
| Cache TTL | seconds, default `300` | How long menu lists are reused before asking the backend again. |
| New-feed page size | default `50` | How many items "New since last visit" shows per request. |
| Language | default `auto` | The language of the add-on's own menus and messages. `auto` follows the Kodi interface language and falls back to English; `en`, `ko`, `it` pin it. |

## Check that it works

1. Open **krstream → Sources**. Every adapter should show up with its state, exactly as `/v1/health`
   reports it. If this list is empty, the add-on cannot reach the backend — see
   [Troubleshooting](troubleshooting.md).
2. Open **Categories**, pick one, open a series, open an episode. The add-on asks the backend to
   resolve the stream at that moment; it never plays a URL that was stored earlier.
3. Korean titles must render as Korean text. Kodi's default Estuary font (Noto Sans) covers Latin,
   Greek and Cyrillic but not Hangul, so on a stock install Korean labels appear as empty boxes. The
   add-on cannot change skin fonts: [Troubleshooting](troubleshooting.md#korean-titles-render-as-empty-boxes)
   has the host-side fix.

## Android notes

- The file picker starts in a sandboxed view. Put the zip in `Download/` first, then choose
  **External storage → Download**.
- Do not install the add-on through a file manager's "open with Kodi": that path skips the
  dependency check.

## Uninstall

**Add-ons → krstream → Uninstall** removes the add-on and its settings. Your backend data is
untouched: the database lives in the container volume, not on the Kodi box.
