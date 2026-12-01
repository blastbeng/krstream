# The add-on updates itself at launch

Language: [English](self-update.md) · [한국어](../ko/self-update.md) · [Italiano](../it/self-update.md)

You install the add-on once. After that, opening it once in a while is enough: if a newer release is
published, the add-on fetches it over HTTPS and replaces its own files, with no dialog, no settings
screen and no Kodi restart. This page says what it does, what was measured to prove it works, and how
to turn it off.

## What happens at launch

Every time you open **krstream** from Kodi's add-on list, after the menu is already on screen:

1. the add-on asks the published catalogue — `https://blastbeng.github.io/krstream/repo/addons.xml` —
   which version of `plugin.video.krstream` is current;
2. if that version is newer than the one running, it downloads the matching zip from the same
   repository;
3. it unpacks the zip over its own directory, drops stale bytecode, and asks Kodi to rescan local
   add-ons;
4. you get one notification: *Update installed: 0.18.0*.

At most one check every six hours per installation — the interval Kodi itself would use — and nothing
happens at all when the catalogue is not newer. A check that fails is logged and not repeated for six
hours, so a network outage never turns into a request per menu open.

## Why this lane exists

All of the following was measured on Kodi 21.3 (LibreELEC 12.2.1, x86_64) during the spike that
produced this feature, not assumed:

- A plugin **can** replace its own files while it runs. Replacing the tree and running
  `UpdateLocalAddons` made the running Kodi report the new version within about a second, with no
  restart and no dialog.
- The lane was then run end to end over HTTPS on the box: the menu listed first, `0.17.0 -> 0.18.0`
  logged, 15 files written in about 300 ms, and Kodi answering `0.18.0` to `Addons.GetAddonDetails`
  right after. A second launch the same hour logged the comparison and made no request.
- Kodi's own installer is not reachable from a plugin without a cost. `InstallAddon` on an add-on that
  is already installed is a no-op: no job, no log line. `InstallFromZip` — from a URL or from a local
  path — opens the modal file browser, and while that modal is up Kodi refuses further add-on calls
  (`Activate of window '10000' refused because there are active modal dialogs`).
- `UpdateAddonRepos` only refreshes the manifests and reschedules the next check six hours later
  (`closest next update check … in 21600s`).
- The repository route works, but on Kodi's clock: a box whose `repository.krstream` had been installed
  but left **disabled** never checked anything at all — it sat on an old release while the catalogue
  listed a newer one.

So the [repository lane](install-from-repository.md) stays the right way to install and to keep a
household on automatic updates through Kodi itself; this lane closes the gap between "a release is
published" and "the box is running it", for the people who installed the zip by hand.

## What it will not do

- It does not touch Kodi settings, repositories or other add-ons. It writes only inside its own
  directory.
- It does not install anything from a third party: the catalogue and the zip are our own Pages site,
  built by the documentation workflow from the release being published.
- It does not run when the add-on is idle: the check happens when you open the add-on.
- It does not survive a broken package: the files it replaced are restored if a write fails, and the
  version the catalogue lists must match the version inside the zip.

## Turning it off

**Settings → Add-ons → krstream → Updates → Update the add-on at launch** — turn the switch off. The
add-on then stays on the installed version until you install a newer zip yourself or update through
the [repository](install-from-repository.md). Turning it back on resumes the checks at the next launch.

## What you see in the log

```
[krstream 0.18.0] self-update: running 0.17.0, published 0.18.0
[krstream 0.18.0] self-update: 0.17.0 -> 0.18.0
[krstream 0.18.0] self-update: wrote 15 files for 0.18.0, Kodi rescans local add-ons
```

A failure reads `self-update failed:` with the reason — a URL that answered, a package that did not
validate, a directory that could not be written. Nothing in that list stops the add-on from browsing
and playing what it already has.

Then the usual [Troubleshooting](troubleshooting.md) and the [FAQ](faq.md) apply. You are responsible
for the rights to the content you access.
