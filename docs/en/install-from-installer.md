# Install with the installer

Language: [English](install-from-installer.md) · [한국어](../ko/install-from-installer.md) · [Italiano](../it/install-from-installer.md)

`krstream-installer.zip` is the **only Kodi artifact** krstream publishes. It is attached to the
newest [Release](https://github.com/blastbeng/krstream/releases) and it is a small Kodi add-on that
carries the complete, version-matched add-on inside it. Installing it fetches nothing: the add-on
travels inside the zip, so the install works even when the box has no useful network. On its first
start the installer unpacks that bundled copy into its own add-on folder, next to itself, then no-ops
for good. The installer therefore has an add-on id of its own
(`plugin.video.krstream.installer`): it never writes over the folder of the add-on it installs, which
is also what lets the same zip install on Windows, where Kodi cannot rename an add-on folder whose
files are loaded. From that moment the add-on updates itself when Kodi starts and every time you open
it — there is nothing else to install or subscribe to.

## What the release carries

| Asset | What it is |
| --- | --- |
| `krstream-installer.zip` | the installer with the current add-on inside it |
| `krstream-installer.zip.sha256` | its checksum, so you can prove the download |
| `version.txt` | the version, read by the add-on's own update check |

The direct download is
`https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip`. Everything is
produced by CI for that tag; nothing is built by hand.

## Install

1. Download `krstream-installer.zip` and put it where Kodi can read it: the `Download` folder on
   Android, or any share the box can see on LibreELEC. If you prefer a terminal, `curl -L -O` the
   direct URL above.
2. In Kodi open **Settings → System → Add-ons** and enable **Unknown sources** if Kodi has not asked
   you yet.
3. **Add-ons → Install from zip file**, pick `krstream-installer.zip`, and wait for the notification.
4. Open **krstream** once. The installer validates the bundled add-on, writes it into its own add-on
   folder beside itself, asks Kodi to rescan local add-ons and enables it; the menu you get is the
   real one, running under the add-on's own id. If Kodi had already started the installer's service,
   this step happened at the last start instead.
5. Point the add-on at your backend on the first run, as described in
   [Install the Kodi add-on](install-addon.md).

The add-on needs no module dependency: it runs on the Python standard library that Kodi ships, so
nothing else has to be present in your repositories for the install to succeed.

## Install straight from the browsable directory

Kodi's **Install from zip file** can walk an HTTPS directory, so the same file is also published at a
stable address on the documentation site:

`https://blastbeng.github.io/krstream/repo/`

1. In Kodi open **Settings → File manager → Add source**, choose **<None>**, type
   `https://blastbeng.github.io/krstream/repo/` and give it a name, for example `krstream`.
2. **Add-ons → Install from zip file → krstream → krstream-installer.zip**, and continue from step 4
   of [Install](#install) above.

That directory holds exactly the zip and its `.sha256` — copied from the newest Release only after
the checksum was verified — behind one plain directory index, the same kind of page a web server
prints for a folder: the file name and nothing else. It is a mirror of one file, not a second build
and not a Kodi repository: Kodi does not subscribe to it, nothing in it updates the add-on, and it
serves no catalogue. The directory carries no version page: the Release page is where the version,
the sha256 and the changelog are written down. Updates keep arriving through the add-on's own
updater, which reads the GitHub Release ([The add-on updates itself](self-update.md)), and uses this
same mirrored file only if the Release download cannot be read.

## What the installer does, and what it does not

- It validates the zip before writing anything: the root manifest must be the installer's own id and
  version, the bundled payload must be `plugin.video.krstream` with that same version, and any zip
  entry that would write outside the target folder is refused.
- It installs once and records a persisted flag; later starts are a no-op even if the bootstrap file
  is somehow still the one running.
- It never fetches anything, never prompts, never restarts Kodi and never updates the add-on: after
  the first install the add-on's own updater is the only writer of its files.
- It is not a Kodi repository; there is no catalogue to subscribe to.

## Verify the download

```sh
sha256sum krstream-installer.zip
```

Compare the output with the `.sha256` asset of the same release. If they differ, download again: a
damaged zip is never installed.

## If you already installed the old repository

Versions up to 0.25.8 published a Kodi repository (`repository.krstream`). That path is gone now.
Uninstall the old repository entry so Kodi stops asking for a catalogue that no longer exists:

**Add-ons → My add-ons → Add-on repository → krstream repository → Uninstall.**

Keep the krstream add-on itself: the current release installs over it on its next start or open once
it is running a version that carries this lane. If it is still an old version and refuses to update,
install `krstream-installer.zip` over it once by hand and it joins the new lane.

Then the usual [Troubleshooting](troubleshooting.md) and the [FAQ](faq.md) apply. You are responsible
for the rights to the content you access.
