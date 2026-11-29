#!/bin/sh
# Make Korean (Hangul) labels render in Kodi's default Estuary skin.
#
# Estuary ships a Noto Sans build that covers Latin, Greek and Cyrillic but no Hangul, so Korean
# titles are drawn as empty boxes no matter what the add-on sends. Kodi takes skin fonts from the
# skin itself, which leaves one honest fix: a user copy of Estuary whose Font.xml points at Noto
# Sans KR. This script creates that copy. Re-running it is safe.
#
#   ./scripts/kodi-hangul-font.sh [--restart]
#
# Run it on the Kodi box (LibreELEC: only /storage is writable), not on the Docker host shell.
#
# Facts this script encodes, verified on Kodi 21.3:
#   - an .otf skin font is opened but renders no glyphs; a .ttf of the same family works, so the
#     font is a TrueType build of Noto Sans KR (variable, drawn at the default Regular weight);
#   - a user copy of skin.estuary shadows the built-in one, so the look of the UI does not change;
#   - the copy lives outside this repository: no third-party asset is committed.
set -eu

log() { printf '%s\n' "kodi-hangul-font: $*"; }
die() { printf '%s\n' "kodi-hangul-font: error: $*" >&2; exit 1; }

RESTART=0
for argument in "$@"; do
    case "$argument" in
        --restart) RESTART=1 ;;
        -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown argument: $argument" ;;
    esac
done

KODI_HOME="${KRSTREAM_KODI_HOME:-/storage/.kodi}"
BUILTIN_SKIN="${KRSTREAM_BUILTIN_SKIN:-/usr/share/kodi/addons/skin.estuary}"
TARGET="$KODI_HOME/addons/skin.estuary"
FONT_URL="https://raw.githubusercontent.com/google/fonts/main/ofl/notosanskr/NotoSansKR%5Bwght%5D.ttf"

[ -d "$KODI_HOME" ] || die "no Kodi home at $KODI_HOME (set KRSTREAM_KODI_HOME)"
[ -f "$BUILTIN_SKIN/addon.xml" ] || die "no built-in Estuary at $BUILTIN_SKIN (set KRSTREAM_BUILTIN_SKIN)"
command -v curl >/dev/null 2>&1 || die "curl is required"

if [ ! -d "$TARGET" ]; then
    log "copying the built-in Estuary to $TARGET"
    cp -a "$BUILTIN_SKIN" "$TARGET"
else
    log "user skin copy already present, leaving it in place"
fi

font="$TARGET/fonts/NotoSansKR-Regular.ttf"
if [ ! -s "$font" ]; then
    log "downloading Noto Sans KR (SIL OFL 1.1) to $font"
    partial="$font.part"
    if ! curl -fsSL --max-time 180 -o "$partial" "$FONT_URL"; then
        rm -f "$partial"
        die "download failed; fetch NotoSansKR-Regular.ttf yourself and drop it in $TARGET/fonts"
    fi
    mv "$partial" "$font"
else
    log "Korean font already installed"
fi

font_xml="$TARGET/xml/Font.xml"
[ -f "$font_xml" ] || die "the skin copy has no xml/Font.xml"
sed -i 's/NotoSans-Regular\.ttf/NotoSansKR-Regular.ttf/g' "$font_xml"
log "patched $(grep -c 'NotoSansKR-Regular\.ttf' "$font_xml") font definition(s) in Font.xml"

# A copy with the same version as the built-in skin is fine, but bumping it makes the intent
# explicit and keeps any add-on update from silently replacing the font.
version=$(sed -n 's/.*<addon[^>]*version="\([0-9][0-9.]*\)".*/\1/p' "$TARGET/addon.xml" | head -1)
builtin_version=$(sed -n 's/.*<addon[^>]*version="\([0-9][0-9.]*\)".*/\1/p' "$BUILTIN_SKIN/addon.xml" | head -1)
if [ -n "$version" ] && [ "$version" = "$builtin_version" ]; then
    bumped=$(printf '%s' "$version" | awk -F. '{ if (NF >= 3) { printf "%s.%s.%d", $1, $2, $3 + 1 } else { printf "%s.1", $0 } }')
    sed -i "2s/version=\"[0-9][0-9.]*\"/version=\"$bumped\"/" "$TARGET/addon.xml"
    log "skin copy version $version -> $bumped"
fi

if [ "$RESTART" = "1" ]; then
    log "restarting Kodi"
    systemctl restart kodi
else
    log "restart Kodi to load the skin copy (or re-run with --restart)"
fi

log "done: Korean titles render in the stock-looking Estuary skin"
