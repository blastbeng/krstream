#!/bin/sh
# Idempotent deploy for the krstream backend stack.
#
# Runs on the Docker host, from the stack directory. Re-running it is safe: the published image is
# pulled (or built locally with --build), migrations are additive, and `up -d` converges. It never
# deletes data and never touches another stack.
#
#   KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
#
# Options:
#   --no-pull          skip git pull (default: pull when this is a git checkout)
#   --pull             force git pull
#   --compose          always use docker compose, even when a systemd unit exists
#   --systemd          require the docker-compose@<name>.service unit
#   --build            build the image locally instead of pulling the published one
#   --skip-build       neither pull nor build: use the image already on the host
#   --timeout=<secs>   health wait budget (default 120)
#   -h, --help         this text
#
# POSIX sh on purpose: the target host (LibreELEC) has busybox ash and no bash.
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PULL="auto"
MODE="auto"
PULL_IMAGE=1
BUILD_IMAGE=0
TIMEOUT=120

log() { printf '%s\n' "deploy: $*"; }
die() { printf '%s\n' "deploy: error: $*" >&2; exit 1; }
usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; }

for argument in "$@"; do
    case "$argument" in
        --no-pull) PULL=0 ;;
        --pull) PULL=1 ;;
        --compose) MODE=compose ;;
        --systemd) MODE=systemd ;;
        --build) BUILD_IMAGE=1 PULL_IMAGE=0 ;;
        --skip-build) PULL_IMAGE=0 ;;
        --timeout=*) TIMEOUT="${argument#*=}" ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown argument: $argument" ;;
    esac
done

# One deploy at a time, without waiting for the previous one.
if command -v flock >/dev/null 2>&1; then
    exec 9>"$ROOT/.deploy.lock"
    flock -n 9 || die "another deploy is already running"
fi

# --- secret file ----------------------------------------------------------

ENV_FILE="${KRSTREAM_ENV_FILE:-}"
if [ -z "$ENV_FILE" ] && [ -f "$ROOT/.env" ]; then
    ENV_FILE="$ROOT/.env"
fi
if [ -z "$ENV_FILE" ] || [ ! -f "$ENV_FILE" ]; then
    die "set KRSTREAM_ENV_FILE to the on-host secrets file (see .env.example and docs/quick-start)"
fi
ENV_FILE="$(cd "$(dirname "$ENV_FILE")" && pwd)/$(basename "$ENV_FILE")"

mode_bits="$(stat -c '%a' "$ENV_FILE" 2>/dev/null || true)"
if [ -z "$mode_bits" ]; then
    # BusyBox stat has no -c; derive the same answer from the permission column.
    # shellcheck disable=SC2012 # the permission column is the point; the name never is
    checkout_perms="$(ls -l "$ENV_FILE" 2>/dev/null | cut -c1-10)"
    if [ "$(printf '%s' "$checkout_perms" | cut -c5-10)" = "------" ]; then
        mode_bits=600
    fi
fi
if [ -n "$mode_bits" ] && [ "$mode_bits" != "600" ]; then
    chmod 600 "$ENV_FILE" 2>/dev/null || die "cannot set mode 600 on $ENV_FILE"
    log "tightened permissions on the secret file to 600"
fi

# Read KEY=VALUE lines without executing the file.
while IFS='=' read -r key value || [ -n "$key" ]; do
    key="$(printf '%s' "$key" | tr -d '\r')"
    value="$(printf '%s' "$value" | tr -d '\r')"
    case "$key" in
        ''|*[!A-Z0-9_]*|[0-9]*) continue ;;
    esac
    value="${value#\"}"; value="${value%\"}"
    value="${value#\'}"; value="${value%\'}"
    export "$key=$value"
done < "$ENV_FILE"

ADMIN_USER="${KRSTREAM_ADMIN_USERNAME:-admin}"
ADMIN_PASS="${KRSTREAM_ADMIN_PASSWORD:-admin}"
if [ -z "$ADMIN_USER" ] || [ -z "$ADMIN_PASS" ]; then
    die "KRSTREAM_ADMIN_USERNAME and KRSTREAM_ADMIN_PASSWORD must both be set"
fi

PORT="${KRSTREAM_PORT:-8080}"
case "$PORT" in
    ''|*[!0-9]*) die "KRSTREAM_PORT must be a number" ;;
esac
ADAPTERS="${KRSTREAM_ADAPTERS:-dotoritv}"
case "$ADAPTERS" in
    ''|*[!a-z0-9_,]*) die "KRSTREAM_ADAPTERS must be a comma-separated list of adapter names" ;;
esac
# No source address is checked here on purpose: the service discovers where each source is serving
# right now, and a front that moved is a runtime question, not a deploy-time one.

export KRSTREAM_ENV_FILE="$ENV_FILE"
export KRSTREAM_PORT="$PORT"

# The systemd unit starts compose with this directory as WorkingDirectory, so the variables used by
# the compose file must also be reachable there. Generate the stack-local .env (gitignored, 600)
# instead of asking the operator to duplicate them.
IMAGE="${KRSTREAM_IMAGE:-}"
if [ -n "$IMAGE" ]; then
    # An image reference with a tag or a digest; nothing else can reach compose. A digest is the
    # stronger pin: the operator can name exactly the artifact CI published and nothing else can
    # answer under that reference.
    case "$IMAGE" in
        # The character class keeps the dash last: busybox ash reads an inner range differently
        # and would reject a valid registry path such as ghcr.io/<owner>/<name>:latest.
        *[!A-Za-z0-9._:@/-]*) die "KRSTREAM_IMAGE must be an image name with a tag or a digest" ;;
    esac
    case "$IMAGE" in
        *@sha256:*)
            digest="${IMAGE##*@sha256:}"
            case "$digest" in
                ''|*[!0-9a-f]*) die "KRSTREAM_IMAGE carries an invalid @sha256: digest" ;;
            esac
            [ "${#digest}" -eq 64 ] || die "KRSTREAM_IMAGE carries an invalid @sha256: digest"
            ;;
        *:*) ;;
        *) die "KRSTREAM_IMAGE must carry a tag or an @sha256: digest, for example <image>:latest" ;;
    esac
    if [ "$BUILD_IMAGE" = 1 ]; then
        case "$IMAGE" in
            *@*) die "--build needs a tag, not a digest: a local build cannot produce a pinned digest" ;;
        esac
    fi
fi

old_umask="$(umask)"
umask 077
{
    printf 'KRSTREAM_ENV_FILE=%s\nKRSTREAM_PORT=%s\n' "$ENV_FILE" "$PORT"
    # Only when the operator pinned one: the compose file carries the published default.
    if [ -n "$IMAGE" ]; then
        printf 'KRSTREAM_IMAGE=%s\n' "$IMAGE"
    fi
} > "$ROOT/.env"
chmod 600 "$ROOT/.env"
umask "$old_umask"

# --- tooling --------------------------------------------------------------

# Immutable hosts (LibreELEC) keep the compose binary outside the login PATH. Put both known
# locations in front so the same script works from an SSH shell and from the systemd unit.
for candidate in /storage/docker/bin /storage/.kodi/addons/service.system.docker/bin; do
    if [ -d "$candidate" ]; then
        PATH="$candidate:$PATH"
    fi
done
export PATH

command -v docker >/dev/null 2>&1 || die "docker is not installed"
if docker compose version >/dev/null 2>&1; then
    COMPOSE=plugin
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=standalone
else
    die "neither 'docker compose' nor 'docker-compose' is available"
fi

compose() {
    if [ "$COMPOSE" = plugin ]; then
        docker compose "$@"
    else
        docker-compose "$@"
    fi
}

if command -v curl >/dev/null 2>&1; then
    HTTP=curl
elif command -v python3 >/dev/null 2>&1; then
    HTTP=python3
else
    die "curl or python3 is required for the health check"
fi

http_health() {
    if [ "$HTTP" = curl ]; then
        curl -fsS --max-time 5 -u "${ADMIN_USER}:${ADMIN_PASS}" \
            "http://127.0.0.1:${PORT}/v1/health"
    else
        KRSTREAM_USER="$ADMIN_USER" KRSTREAM_PASS="$ADMIN_PASS" python3 - "$PORT" <<'PY'
import base64, os, sys, urllib.request
pair = base64.b64encode(
    f"{os.environ['KRSTREAM_USER']}:{os.environ['KRSTREAM_PASS']}".encode()
).decode()
request = urllib.request.Request(
    f"http://127.0.0.1:{sys.argv[1]}/v1/health",
    headers={"Authorization": "Basic " + pair},
)
with urllib.request.urlopen(request, timeout=5) as response:
    sys.stdout.write(response.read().decode())
PY
    fi
}

http_stats() {
    if [ "$HTTP" = curl ]; then
        curl -fsS --max-time 5 -u "${ADMIN_USER}:${ADMIN_PASS}" \
            "http://127.0.0.1:${PORT}/v1/stats"
    else
        KRSTREAM_USER="$ADMIN_USER" KRSTREAM_PASS="$ADMIN_PASS" python3 - "$PORT" <<'PY'
import base64, os, sys, urllib.request
pair = base64.b64encode(
    f"{os.environ['KRSTREAM_USER']}:{os.environ['KRSTREAM_PASS']}".encode()
).decode()
request = urllib.request.Request(
    f"http://127.0.0.1:{sys.argv[1]}/v1/stats",
    headers={"Authorization": "Basic " + pair},
)
with urllib.request.urlopen(request, timeout=5) as response:
    sys.stdout.write(response.read().decode())
PY
    fi
}

# --- pull -----------------------------------------------------------------

if [ "$PULL" != 0 ] && command -v git >/dev/null 2>&1 \
    && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    log "pulling the stack directory"
    git pull --ff-only
fi

# --- build, migrate, start ------------------------------------------------

# The image the compose file points at is the published one: pull it. A local build is opt-in with
# --build, and --skip-build keeps whatever the host already has.
if [ "$BUILD_IMAGE" = 1 ]; then
    log "building the backend image locally"
    compose build --pull backend
elif [ "$PULL_IMAGE" = 1 ]; then
    log "pulling the published backend image"
    compose pull -q backend
else
    log "reusing the image the host already has"
fi

log "applying migrations"
compose run --rm --no-deps backend python -m krstream --migrate-only

STACK_NAME="${KRSTREAM_STACK_NAME:-}"
if [ "$MODE" = auto ]; then
    if [ -n "$STACK_NAME" ] && command -v systemctl >/dev/null 2>&1 \
        && systemctl is-enabled "docker-compose@${STACK_NAME}.service" >/dev/null 2>&1; then
        MODE=systemd
    else
        MODE=compose
    fi
fi

if [ "$MODE" = systemd ]; then
    [ -n "$STACK_NAME" ] || die "--systemd needs KRSTREAM_STACK_NAME"
    log "restarting docker-compose@${STACK_NAME}.service"
    systemctl restart "docker-compose@${STACK_NAME}.service"
else
    log "starting the stack"
    compose up -d --remove-orphans
fi

# --- health and verify ----------------------------------------------------

log "waiting up to ${TIMEOUT}s for /v1/health"
started_at="$(date +%s)"
deadline=$((started_at + TIMEOUT))
health=""
while [ "$(date +%s)" -lt "$deadline" ]; do
    if health="$(http_health 2>/dev/null)"; then
        break
    fi
    health=""
    sleep 2
done
if [ -z "$health" ]; then
    die "health endpoint stayed unavailable; see the stack logs for the backend container"
fi
log "health: $(printf '%s' "$health" | tr -d '\n' | cut -c1-200)"

stats="$(http_stats)" || die "the API rejected the configured token"
log "stats: $(printf '%s' "$stats" | tr -d '\n' | cut -c1-200)"

# The first poll starts with the container; wait for it so a fresh deploy proves itself.
poll_deadline=$(( $(date +%s) + TIMEOUT ))
items=0
while [ "$(date +%s)" -lt "$poll_deadline" ]; do
    items="$(printf '%s' "$stats" | sed -n 's/.*"items": *\([0-9][0-9]*\).*/\1/p' | head -1)"
    [ -n "$items" ] || items=0
    [ "$items" -gt 0 ] && break
    sleep 5
    stats="$(http_stats)" || true
done
if [ "$items" -gt 0 ]; then
    log "first poll landed ${items} item(s); the service is live"
else
    log "warning: no items yet after ${TIMEOUT}s; the next poll is scheduled, check adapter health"
fi

log "done: http://127.0.0.1:${PORT}/v1/health"
