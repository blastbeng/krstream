# Tutorial: Korean titles on screen

Language: [English](tutorials-korean-title-rendering.md) · [한국어](../ko/tutorials-korean-title-rendering.md) · [Italiano](../it/tutorials-korean-title-rendering.md)

You installed the add-on, the lists are full of Korean titles, and they render as empty boxes. Nothing
is broken: the font your skin draws with simply has no Hangul in it. This page is the ten-minute fix,
and the reference notes are in
[Troubleshooting → Korean titles render as empty boxes](troubleshooting.md#korean-titles-render-as-empty-boxes).

## Why it happens

Kodi 21 draws a label in one font — there is no character-level fallback — so that one font has to
cover every character in the label. Estuary's default font covers Latin, Greek and Cyrillic, and has
no Hangul. Korean text has no Latin letters to fall back on, so it disappears. A Korean language pack
does not help here: it adds translations, not fonts, and the add-on itself cannot change your skin's
fonts.

## The fix, by hand

1. **Settings → Interface → Skin → Fonts.**
2. Pick the fontset the skin calls **Arial based**. It is not really Arial: it points at Kodi's own
   full-Unicode font, which draws Hangul *and* the punctuation the default font has.
3. Restart Kodi. The setting applies on the spot, but the copy saved in the settings file only lands
   on a clean exit, so the restart is what makes it stick.

In Italian the path reads **Impostazioni → Interfaccia → Skin → Caratteri**, and the entry is
*Basato su Arial*. In Korean it is **설정 → 인터페이스 → 스킨 → 글꼴**, and the entry is
*Arial 기반*.

## The fix, by script

`scripts/kodi-skin-font.sh` makes the same selection over Kodi's own JSON-RPC interface, so you do not
need a remote. Run it **on the Kodi box itself** — on LibreELEC only `/storage` is writable — and give
it a restart so the change sticks:

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-skin-font.sh
sh kodi-skin-font.sh --restart
```

It reads the JSON-RPC credentials from the box at run time; they are never printed and never
committed. Re-running it is safe. If an older setup left a user copy of the skin behind in
`<kodi-home>/addons/skin.estuary`, `--remove-legacy-skin-copy` deletes it and the box goes back to the
built-in skin plus this setting. The fontset can also be pinned with `--fontset <id>` or the
`KRSTREAM_SKIN_FONTSET` variable; the default is the full-Unicode set described above.

## What not to do

- **A Hangul-only font** fixes Korean and breaks the punctuation the other way: the sort footer
  separates its fields with `∙` (U+2219), which Hangul builds such as Noto Sans KR do not carry, so an
  empty box simply moves next to "Sort by".
- **An OpenType `.otf`** is opened by Kodi 21 without any error and then draws no text at all. Use
  **TrueType (`.ttf`)**.
- **A variable font** renders at its default instance, which for Noto Sans KR is Thin — the whole
  interface ends up hairline thin. Use a static Regular (400) build.

## Then look again

Open the add-on's Categories menu: titles like 우리들의 발라드2 should read as Korean text, the menus
included if your interface language is Korean or Italian. The screenshot on the [overview
page](index.md) is the add-on with this fix applied.

Users are responsible for the rights to the content they access.
