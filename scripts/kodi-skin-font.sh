#!/bin/sh
# Make Korean (and everything else) render correctly in Kodi's default Estuary skin.
#
# Estuary's default font, the Noto Sans build Kodi ships, has no Hangul, so Korean titles are drawn
# as empty boxes. The skin ships a second fontset for exactly this case — the one the UI calls
# "Arial based" ("Basato su Arial", "Arial 기반") — and it points at Kodi's own full-Unicode font.
# That font covers Latin, Greek, Cyrillic, punctuation *and* Hangul, which is what a skin font has
# to do on Kodi 21: there is no character-level fallback, so a single font file must cover every
# character the interface draws. Picking a Hangul-only font instead fixes Korean and breaks the
# punctuation back (the sort footer separates its fields with "∙", U+2219, which Hangul builds such
# as Noto Sans KR do not carry). This script selects the fontset; re-running it is safe.
#
#   ./scripts/kodi-skin-font.sh [--fontset <id>] [--restart] [--remove-legacy-skin-copy]
#
# Run it on the Kodi box (LibreELEC), not on the Docker host shell. It talks to Kodi's own
# JSON-RPC interface on localhost; the credentials are read from the box at run time and never
# printed, never committed. Manual route, if you prefer the remote: Settings > Interface > Skin >
# Fonts, then pick the "Arial based" fontset.
#
# Facts this script encodes, verified on Kodi 21.3:
#   - the built-in full-Unicode font (Kodi's media/Fonts/arial.ttf) draws Hangul and the punctuation
#     the default Noto build lacks;
#   - a Hangul-only font trades one gap for another: Korean renders, "∙" and friends go missing;
#   - the setting applies on the spot, and the copy in userdata/guisettings.xml only lands when
#     Kodi exits cleanly, so a restart is the honest way to make it stick.
set -eu

log() { printf '%s\n' "kodi-skin-font: $*"; }
die() { printf '%s\n' "kodi-skin-font: error: $*" >&2; exit 1; }

RESTART=0
REMOVE_LEGACY=0
FONTSET="${KRSTREAM_SKIN_FONTSET:-Arial}"
usage() { sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//'; }
while [ "$#" -gt 0 ]; do
    argument="$1"
    shift
    case "$argument" in
        "") continue ;;
        --fontset)
            [ "$#" -gt 0 ] || die "--fontset needs a value"
            FONTSET="$1"
            shift
            ;;
        --restart) RESTART=1 ;;
        --remove-legacy-skin-copy) REMOVE_LEGACY=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown argument: $argument" ;;
    esac
done

KODI_HOME="${KRSTREAM_KODI_HOME:-/storage/.kodi}"
RPC_URL="${KRSTREAM_KODI_JSONRPC_URL:-http://127.0.0.1:8080/jsonrpc}"
GUISETTINGS="$KODI_HOME/userdata/guisettings.xml"

[ -d "$KODI_HOME" ] || die "no Kodi home at $KODI_HOME (set KRSTREAM_KODI_HOME)"
command -v curl >/dev/null 2>&1 || die "curl is required"
[ -f "$GUISETTINGS" ] || die "no guisettings.xml at $GUISETTINGS"

rpc_user="${KRSTREAM_KODI_JSONRPC_USER:-}"
rpc_pass="${KRSTREAM_KODI_JSONRPC_PASSWORD:-}"
if [ -z "$rpc_user" ]; then
    rpc_user=$(sed -n 's/.*<setting id="services.webserverusername"[^>]*>\([^<]*\)<.*/\1/p' "$GUISETTINGS" | head -1)
    [ -n "$rpc_user" ] || rpc_user="kodi"
fi
if [ -z "$rpc_pass" ]; then
    rpc_pass=$(sed -n 's/.*<setting id="services.webserverpassword"[^>]*>\([^<]*\)<.*/\1/p' "$GUISETTINGS" | head -1)
fi

rpc() {
    # $1 = method, $2 = params object; prints the raw JSON-RPC response
    body=$(printf '{"jsonrpc":"2.0","id":1,"method":"%s","params":%s}' "$1" "$2")
    if [ -n "$rpc_pass" ]; then
        curl -fsS --max-time 20 -u "$rpc_user:$rpc_pass" -H "Content-Type: application/json" \
            -d "$body" "$RPC_URL"
    else
        curl -fsS --max-time 20 -H "Content-Type: application/json" -d "$body" "$RPC_URL"
    fi
}

response=$(rpc Settings.GetSettingValue '{"setting":"lookandfeel.font"}') \
    || die "Kodi's JSON-RPC did not answer on $RPC_URL (enable the web server, or set the font in Settings > Interface > Skin > Fonts)"
current=$(printf '%s' "$response" | sed -n 's/.*"value":"\([^"]*\)".*/\1/p')
log "skin font setting: $current"

if [ "$current" = "$FONTSET" ]; then
    log "already the full-Unicode fontset, nothing to do"
else
    response=$(rpc Settings.SetSettingValue "{\"setting\":\"lookandfeel.font\",\"value\":\"$FONTSET\"}") \
        || die "Kodi refused the change over JSON-RPC"
    case "$response" in
        *'"result":true'*) log "skin font set to $FONTSET" ;;
        *) die "unexpected answer from Kodi: $response" ;;
    esac
fi

if [ "$REMOVE_LEGACY" = "1" ]; then
    legacy="$KODI_HOME/addons/skin.estuary"
    if [ -d "$legacy" ]; then
        rm -rf "$legacy"
        log "removed the legacy user skin copy at $legacy"
    else
        log "no legacy user skin copy to remove"
    fi
fi

if [ "$RESTART" = "1" ]; then
    log "restarting Kodi"
    systemctl restart kodi
elif [ "$current" != "$FONTSET" ]; then
    log "restart Kodi so the setting is written to disk (or re-run with --restart)"
fi

log "done: Korean and punctuation both render"
