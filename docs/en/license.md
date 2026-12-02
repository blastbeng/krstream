# License and attribution

Language: [English](license.md) · [한국어](../ko/license.md) · [Italiano](../it/license.md)

## Our code

MIT. The full text is in [`LICENSE`](https://github.com/blastbeng/krstream/blob/main/LICENSE).

In short: use it, change it, redistribute it, keep the copyright notice. No warranty.

## What that does not cover

- **Third-party sources.** krstream ships no media and no third-party catalogue. Titles, metadata
  and poster URLs are fetched at runtime by your instance. Users are responsible for the rights to
  the content they access.
- **Reference community add-ons.** The Viki lane was designed after the public community add-on
  `plugin.video.vikir` by Arias800, whose metadata declares GPL-2 and whose file headers carry AGPL.
  No code is copied from it: the signature scheme and endpoint shapes are documented behaviour of a
  public API and are reimplemented here. If code is ever taken from it, that code keeps its original
  licence and the attribution moves into the file header, not into a footnote.
- **Trademarks and logos.** No third-party logo or brand asset is committed or hot-linked. Source
  names appear only as neutral identifiers in configuration and documentation.
- **Kodi.** Kodi and `inputstream.adaptive` are their own projects with their own licences; the
  add-on only uses their public Python and player APIs.

## Dependencies

Backend and add-on dependencies are ordinary open-source packages pinned by lock file or version
range, each under its own licence. The add-on deliberately depends on the Python standard library
only, so its licence surface stays small and it installs on a TV box without a compiler and without
a single module to download.
