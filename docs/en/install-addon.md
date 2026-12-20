# Install the Kodi add-on

Language: [English](install-addon.md) · [한국어](../ko/install-addon.md) · [Italiano](../it/install-addon.md)

!!! note "Which zip to install"
    Install `krstream-installer.zip` from [the Release](install-from-installer.md). It is built by CI,
    it is the only Kodi artifact, and it carries the complete add-on inside it — the install itself
    needs no network. After that the add-on updates itself when Kodi starts and every time you open
    it. No other zip is published.

The add-on is a thin client. It stores no catalogue and no database: everything it shows comes from
your krstream backend over HTTP.

## Before you start

- The backend must answer on your network, and you need an approved account on it: sign in at
  `http://<host>:<port>/web` and either create an API key or use the account's username and password.
- Kodi 21 "Omega". On Android this is the Play Store build; on LibreELEC any 21.x image.
- The add-on has no dependency to install: it runs on the Python Kodi ships, with the standard
  library only. The zip never ships compiled code and declares no module dependency.

## Install with the installer

1. Download `krstream-installer.zip` from the [Releases](https://github.com/blastbeng/krstream/releases)
   page and put it where Kodi can read it: the `Downloads` folder on Android, or any share the box
   can see on LibreELEC. Kodi can also install it straight from the browsable directory
   `https://blastbeng.github.io/krstream/repo/` — see
   [Install with the installer](install-from-installer.md#install-straight-from-the-browsable-directory).
2. In Kodi open **Settings → System → Add-ons** and enable **Unknown sources** (Kodi asks for this
   once).
3. Go to **Add-ons → Install from zip file**, pick `krstream-installer.zip`, and wait for the
   notification that the add-on is installed: the zip *is* krstream, so Kodi reports that one add-on.
4. Open **krstream** from your add-ons. Nothing is downloaded at this point.
5. On first start the setup wizard asks for the language, the backend address and, optionally, your
   credentials, cache TTL and self-update preference, then verifies the connection. The settings
   screen is under **Add-ons → Program add-ons → krstream → Configure**.

## Point it at your backend

| Setting | Value | Notes |
| --- | --- | --- |
| Backend base URL | `http://<host>:<port>` | No trailing slash needed. Must be reachable from the Kodi box, not just from your laptop. The documented LAN default offered by the wizard is `krstream.local:8787` <!-- secret-check: allow -->. |
| Authentication method | `API key — LAN and internet` or `Username and password — LAN only` | An API key is the credential for the LAN, a VPN and the internet. Username and password is accepted only from the LAN or a VPN; the backend refuses it over the internet. |
| API key | the key from `/web` | Create it on the dashboard and paste it here. Shown once. |
| Username / Password | the approved account | Used when the method is username and password. |
| Cache TTL | seconds, default `300` | How long menu lists are reused before asking the backend again. |
| Request timeout | seconds, default `60` | How long the add-on waits for the backend. Leave it: the backend proves the route on the stream before answering a click. |
| Retries | default `1` | Repeated catalogue reads when the backend sends no answer. Clicks are never retried. |
| New-feed page size | default `50` | How many items "New since last visit" shows per request. |
| Language | default `auto` | The language of the add-on's own menus and messages. `auto` follows the Kodi interface language and falls back to English; `en`, `ko`, `it` pin it. |
| Source filter | empty | Comma-separated source slugs or names to show in Channels and the menus. Empty shows every source the backend reports enabled. |
| Device id | empty | A label for this box in the "new since last visit" cursor. Changing it starts a fresh cursor on the next News visit. |
| Verbose logging | off | Write the add-on's debug lines to `kodi.log`; the log stays redacted either way. |
| Reset wizard | off | Run the first-run wizard again on the next add-on start; it clears itself once the wizard finishes. |

## Check that it works

1. Open **krstream → Channels**. Every source the backend reports enabled should show up with the
   name the backend gives it. If this list is empty, the add-on cannot reach the backend — see
   [Troubleshooting](troubleshooting.md).
2. Open a source, then **TV Shows → Categories**, pick one, open a series, open an episode. The
   backend's own state is one row further, under **Channels → Source status**. The add-on asks the
   backend to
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
