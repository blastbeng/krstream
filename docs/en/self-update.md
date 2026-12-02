# The add-on updates itself

Language: [English](self-update.md) · [한국어](../ko/self-update.md) · [Italiano](../it/self-update.md)

You install krstream once, with the [installer](install-from-installer.md). After that there is no
catalogue to subscribe to and no update to install by hand: the add-on checks the newest published
release **when Kodi starts** and **every time you open the add-on**. If a newer release exists it
downloads the release's installer zip over HTTPS, takes only the add-on payload out of it, verifies
everything and replaces its own files — no dialog, no settings screen and no Kodi restart. This page
says exactly what happens and how to turn it off.

## What happens at Kodi start and at every open

1. The add-on reads `version.txt` from the newest published release:
   `https://github.com/blastbeng/krstream/releases/latest/download/version.txt`.
2. If that version is newer than the one running, it downloads `krstream-installer.zip` from the
   same release and its `.sha256` file. If the Release asset cannot be read, it takes the
   byte-identical copy from the documentation site's
   [`/repo/` directory](https://blastbeng.github.io/krstream/repo/) instead: same file, same
   checksum, same validation.
3. It verifies the checksum, checks that the package is krstream's own installer — the root manifest
   must be `plugin.video.krstream.installer` (an older build that shipped it under the add-on's id
   is still accepted) — that its version is strictly newer, then extracts **only** the
   `plugin.video.krstream` payload bundled at
   `resources/payload/`. The installer itself is never installed. The payload's `addon.xml` must
   declare the same version and the same add-on id; path entries that would escape the add-on
   directory are refused.
4. It writes the payload over its own directory, drops stale bytecode, and asks Kodi to rescan local
   add-ons.
5. You get one notification: *Update installed: 0.26.0*. When the release is not newer, nothing
   happens and nothing is shown.

There is no timer and no six-hour interval: the check runs at Kodi's login/startup, through the
add-on's service, and again whenever the top-level menu is opened. A check that fails — no network,
GitHub unreachable, a package that does not validate — is written to `kodi.log` and the add-on goes
on browsing and playing what it already has. The next start or open tries again.

## Why this lane exists

All of the following was measured on Kodi 21.3 (LibreELEC 12.2.1, x86_64) during the spike that
produced this feature, not assumed:

- A plugin **can** replace its own files while it runs. Replacing the tree and running
  `UpdateLocalAddons` made the running Kodi report the new version within about a second, with no
  restart and no dialog.
- The lane was then run end to end over HTTPS on the box: the menu listed first, `0.17.0 -> 0.18.0`
  logged, the files written in about 300 ms, and Kodi answering `0.18.0` to `Addons.GetAddonDetails`
  right after.
- Kodi's own installer is not reachable from a plugin without a cost. `InstallAddon` on an add-on that
  is already installed is a no-op; `InstallFromZip` opens the modal file browser, and while that modal
  is up Kodi refuses further add-on calls.
- A Kodi repository works, but on Kodi's clock: a box whose repository add-on was installed but left
  **disabled** never checked anything at all. The old catalogue route also needed a second add-on
  (`repository.krstream`) that had to be kept current by hand.

So the shipped path is one installer zip plus a self-updating add-on, with no Kodi repository in
between.

## What it will not do

- It does not touch Kodi settings, repositories or other add-ons. It writes only inside its own
  directory.
- It does not install anything from a third party: `version.txt`, the installer zip and the checksum
  are assets of our own GitHub release, produced by CI for that tag. The installer and checksum are
  also mirrored byte-for-byte in our documentation site's `/repo/` directory, and that mirror is
  read only when the Release asset cannot be fetched.
- It does not install the installer over itself: only the payload bundled inside it is written.
- It does not run when the add-on is idle: the checks happen at Kodi's start and when you open it.
- It does not survive a broken package: a checksum mismatch installs nothing, the files it replaced
  are restored if a write fails, and the version inside the installer must match `version.txt`.

## Turning it off

**Settings → Add-ons → krstream → Updates → Update the add-on when Kodi starts and when you open
it** — turn the switch off. The add-on then stays on the installed version until you install the
installer zip again or replace the add-on by hand. Turning it back on resumes the checks at the next
start or open.

## What you see in the log

```
[krstream 0.26.0] self-update: running 0.25.8, published 0.26.0
[krstream 0.26.0] self-update: 0.25.8 -> 0.26.0
[krstream 0.26.0] self-update: wrote 42 files for 0.26.0, Kodi rescans local add-ons
```

A failure reads `self-update failed:` with the reason — a URL that answered, a checksum that did not
match, a directory that could not be written. Nothing in that list stops the add-on from browsing and
playing what it already has.

Then the usual [Troubleshooting](troubleshooting.md) and the [FAQ](faq.md) apply. You are responsible
for the rights to the content you access.
