# Install with the installer

Language: [English](install-from-installer.md) · [한국어](../ko/install-from-installer.md) · [Italiano](../it/install-from-installer.md)

`https://blastbeng.github.io/krstream/repo/` is a Kodi file source that holds **one file**:
`krstream-installer.zip`. It is not a Kodi repository and there is no catalogue to read. The zip is a
small bootstrap with krstream's own add-on id: it downloads the current release from GitHub, checks
its `sha256`, installs it and hands over to it. From that moment the add-on updates itself when Kodi
starts and every time you open it — there is nothing else to install or subscribe to.

## What lives there

| Path | What it is |
| --- | --- |
| `krstream-installer.zip` | the bootstrap that installs the current release |
| `index.html` | the directory listing Kodi reads, because GitHub Pages has no folder listing |

The path is rebuilt by the documentation workflow, so the installer always points at the newest
published release. The release itself is a CI artifact on the
[Releases](https://github.com/blastbeng/krstream/releases) page; nothing is built by hand.

## Add the source

Kodi does not browse this path over WebDAV — GitHub Pages answers `PROPFIND` with `405` — so it reads
`index.html` as a plain directory index. It keeps an anchor only when the link text equals the link
target, and the generated page follows that rule.

1. In Kodi open **File manager → Add source**.
2. Choose **<None>** and type the whole address **with the trailing slash**:
   `https://blastbeng.github.io/krstream/repo/`.
3. Name it, `krstream` is enough, and confirm.
4. **Settings → System → Add-ons** and enable **Unknown sources** if Kodi has not asked you yet.

## Install

1. **Add-ons → Install from zip file → krstream** and pick `krstream-installer.zip`.
2. Open **krstream** once. The bootstrap downloads the release, verifies it and replaces itself with
   the full add-on; the menu you get is the real one. If Kodi had already started the installer's
   service, this step happened at the last start instead.
3. Point the add-on at your backend on the first run, as described in
   [Install the Kodi add-on](install-addon.md).

The add-on needs no module dependency: it runs on the Python standard library that Kodi ships, so
nothing else has to be present in your repositories for the install to succeed.

## If you already installed the old repository

Versions up to 0.25.8 published a Kodi repository (`repository.krstream`). That path is gone now.
Uninstall the old repository entry so Kodi stops asking for a catalogue that no longer exists:

**Add-ons → My add-ons → Add-on repository → krstream repository → Uninstall.**

Keep the krstream add-on itself: the new release installs over it on its next start or open, once it
is running the version that carries this installer lane. If it is still the old version and refuses to
update, install `krstream-installer.zip` over it once by hand and it joins the new lane.

## If you would rather use a zip

Download `krstream-installer.zip` from the [Releases](https://github.com/blastbeng/krstream/releases)
page or from the source you added, install it with **Install from zip file**, and open krstream once.
The settings and the playback state survive; the installer writes the release over the add-on
directory.

## When the source shows nothing

- A source that lists nothing is the directory-index rule above: remove it and add it again as
  `https://blastbeng.github.io/krstream/repo/` — trailing slash included.
- Kodi has to reach GitHub over HTTPS from the box, not from your laptop: the installer and every
  later update come from GitHub.
- The page is rebuilt by the documentation workflow, so an empty page usually means the deploy has
  not run yet.

Then the usual [Troubleshooting](troubleshooting.md) and the [FAQ](faq.md) apply. You are responsible
for the rights to the content you access.
