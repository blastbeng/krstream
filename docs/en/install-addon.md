# Install the Kodi add-on

Language: [English](install-addon.md) · [한국어](../ko/install-addon.md) · [Italiano](../it/install-addon.md)

!!! warning "Planned flow"
    The add-on zip is produced from roadmap step 5 onwards. Until then there is no file to install;
    this page documents the exact steps the zip will require, including the parts that usually trip
    people up.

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

## Check that it works

1. Open **krstream → Sources**. Every adapter should show up with its state, exactly as `/v1/health`
   reports it. If this list is empty, the add-on cannot reach the backend — see
   [Troubleshooting](troubleshooting.md).
2. Open **Categories**, pick one, open a series, open an episode. The add-on asks the backend to
   resolve the stream at that moment; it never plays a URL that was stored earlier.
3. Korean titles must render as Korean text. Kodi 21 on LibreELEC and Android both carry a font with
   Hangul coverage; if you see boxes instead of characters, the box is using a font pack that
   replaced Noto — see [Troubleshooting](troubleshooting.md).

## Android notes

- The file picker starts in a sandboxed view. Put the zip in `Download/` first, then choose
  **External storage → Download**.
- Do not install the add-on through a file manager's "open with Kodi": that path skips the
  dependency check.

## Uninstall

**Add-ons → krstream → Uninstall** removes the add-on and its settings. Your backend data is
untouched: the database lives in the container volume, not on the Kodi box.
