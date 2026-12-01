# Install from the repository

Language: [English](install-from-repository.md) · [한국어](../ko/install-from-repository.md) · [Italiano](../it/install-from-repository.md)

`https://blastbeng.github.io/krstream/repo` is a Kodi add-on repository. Install the add-on from it and
Kodi can check for newer versions on its own; installing the zip by hand works, but then every update
is a download and an install you do yourself.

The path is not a copy of a page saved by hand. The documentation workflow rebuilds it from the newest
release on every deploy, so what it lists is what the tests ran against.

## What lives there

| Path | What Kodi uses it for |
| --- | --- |
| `addons.xml` | the catalogue: every add-on's own `addon.xml`, in one file, sorted by id |
| `addons.xml.md5` | the checksum Kodi verifies before it trusts that catalogue |
| `plugin.video.krstream/plugin.video.krstream-<version>.zip` | the add-on |
| `repository.krstream/repository.krstream-<version>.zip` | the repository entry point, install this first |
| `index.html` | the address Kodi reads as a directory listing: one anchor per entry, folders with a trailing slash |

Both zips ride the same release, and the tests fail if the catalogue, the checksum or the file names
drift apart.

## Add the source

Kodi does not browse this path over WebDAV — GitHub Pages answers `PROPFIND` with `405` — so it reads
`index.html` as a plain directory index: it keeps an anchor only when the link text equals the link
target, and calls an entry a folder when the target ends with `/`. The page below is written to that
rule, and the repository tests check it against Kodi's own reader, so the source lists folders you can
open instead of showing nothing.

1. In Kodi open **File manager → Add source**.
2. Choose **<None>** and type the whole address **with the trailing slash**:
   `https://blastbeng.github.io/krstream/repo/`. Kodi builds every entry it opens from the address it
   just read, so the slash is what makes `repository.krstream/` resolve inside `/repo/` and not one
   folder beside it.
3. Name it, `krstream` is enough, and confirm.
4. **Settings → System → Add-ons** and enable **Unknown sources** if Kodi has not asked you yet.

## Install

1. **Add-ons → Install from zip file → krstream → repository.krstream/** and pick
   `repository.krstream-<version>.zip`. This is the entry point: after it, krstream appears under
   **Install from repository**.
2. **Add-ons → Install from repository → krstream repository → krstream**.
3. **Settings → Add-ons → Update automatically** — **Always** is what makes the update arrive by
   itself. Kodi compares the version in the catalogue with the one it has installed.

The add-on needs `script.module.requests`. Kodi installs dependencies it can reach, so if the module is
not in any repository you have enabled, install it first and then install krstream again.

## What updates without you

Since 0.18.0 the add-on checks the same catalogue when it is opened and, if a newer release is
published, replaces its own files over HTTPS — no dialog, no restart, at most once every six hours.
The *Update automatically* setting above still matters for Kodi's own installer and for the repository;
the add-on's own lane covers the box that was installed from a zip by hand. Everything about it,
including how to turn it off, is on [The add-on updates itself at launch](self-update.md).

## If you would rather use the zip

Nothing changes on the backend side. Download `plugin.video.krstream-<version>.zip` from the
[Releases](https://github.com/blastbeng/krstream/releases) page or from the source you added, install
it, and do the same for each new release. The settings survive an update installed this way.

## When the repository shows nothing

- A source that lists nothing, or lists files but no add-on folder, is the directory-index rule above:
  remove the source and add it again as `https://blastbeng.github.io/krstream/repo/` — trailing slash
  included. Measured on Kodi 21.3: a source typed without the slash lists the same four entries but
  cannot open any of them, because Kodi glues the address it was given to each link and asks for
  `/krstream/repoplugin.video.krstream/` instead of `/krstream/repo/plugin.video.krstream/`; a box that
  already read the older page keeps that listing until Kodi is restarted.
- The checksum is checked first: if `addons.xml.md5` does not match the catalogue, Kodi ignores the
  repository and says so in the log.
- Kodi has to reach GitHub over HTTPS from the box, not from your laptop. A proxy that terminates TLS
  will break the checksum if it rewrites the body.
- The catalogue is rebuilt by the workflow, so an empty page usually means the deploy has not run yet.

Then the usual [Troubleshooting](troubleshooting.md) and the [FAQ](faq.md) apply. You are responsible
for the rights to the content you access.
