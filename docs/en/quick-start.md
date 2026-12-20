# Quick start

Language: [English](quick-start.md) · [한국어](../ko/quick-start.md) · [Italiano](../it/quick-start.md)

This page takes you from a clone to a running backend that answers `/v1/health` and is filling its
database from the live source, then to the Kodi add-on that browses it. Every backend step can also
be verified with `curl` and `python3` before you touch Kodi.

## What you need

- A Docker host you control, on your own network. The documented path is the LAN: no tunnel and no
  port forwarding. An operator may publish the JSON API on one HTTPS name through their own
  reverse proxy — the API key is then the internet credential, while username + password stays
  LAN/VPN-only (see [Accounts](accounts.md)).
- One directory per stack under the host's stacks directory, driven by its
  `docker-compose@<name>.service` systemd unit. krstream follows that convention instead of
  inventing its own.
- Docker 24 or newer with the compose plugin, `git`, and either `curl` or `python3` on the host.
- A free port on the host, for example `8080`, reachable from the Kodi box.
- Kodi 21 "Omega" on LibreELEC x86_64 or on Android, with the add-on installed with
  [the installer](install-from-installer.md); after that it keeps itself current.

## Steps

1. **Place the stack.** Put the repository on the Docker host in its own stack directory and keep
   it there; the stack is updated by pulling, not by copying files around.

    ```sh
    cd <stacks-dir>/krstream
    git pull --ff-only
    ```

2. **Create the secrets file** outside the repository, so it never reaches git. Placeholders only
   in the repository (`.env.example`); the real values live here, mode 600.

    ```sh
    install -d -m 700 <secrets-dir>/krstream
    install -m 600 /dev/null <secrets-dir>/krstream/krstream.env
    ${EDITOR:-vi} <secrets-dir>/krstream/krstream.env
    ```

    At minimum it holds:

    - `KRSTREAM_ADMIN_USERNAME` / `KRSTREAM_ADMIN_PASSWORD` — the first administrator, created on
      the first boot. Change the default `admin` / `admin` before the service is reachable by
      anyone else; these values are never committed.
    - `KRSTREAM_PORT` — the port on the LAN, `8080` unless you need another one.

    That is the whole list. Source addresses are not configuration: every adapter finds its own
    current address on the web at runtime (see
    [Where a source address comes from](configuration.md#where-a-source-address-comes-from)), so
    there is nothing to fill in when a source rotates its front.

    The rest has working defaults; see [Configuration](configuration.md). `deploy.sh` reads the
    file itself (`KEY=VALUE` lines, no shell evaluation) and tightens it to mode 600 if needed.

3. **Deploy.** One idempotent command: pull the repository, pull the published image, migrate,
   start, wait for health, and wait for the first poll to land rows. Running it twice leaves the
   same state and creates no duplicates.

    ```sh
    KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
    ```

    The container runs the image the pipeline publishes — `ghcr.io/blastbeng/krstream-backend`, floating tag
    `latest` — unless `KRSTREAM_IMAGE` pins a version. The host never builds an image: every
    delivered version comes from CI.

    If the stack is driven by a `docker-compose@<name>.service` unit, add
    `KRSTREAM_STACK_NAME=<name>` so `deploy.sh` restarts that unit instead of calling
    `docker compose up` directly. `--help` lists the other flags.

4. **Sign in and create the credentials** at `http://<host>:<port>/web` with the bootstrap
   administrator. Every Kodi box, on the LAN or elsewhere, must authenticate: either with an API
   key created on that dashboard, or with the username and password of an approved account. New
   accounts register at `/web/register` and wait for an administrator's approval. See
   [Accounts and the web interface](accounts.md).

5. **Check health and read the catalogue**, authenticated exactly like a Kodi box — HTTP Basic or
   an API key:

    ```sh
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/stats
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/categories
    curl -s -u '<admin-user>:<admin-password>' -G --data-urlencode "q=테이블" \
        http://<host>:<port>/v1/search
    # or, with a key created on the dashboard:
    curl -s -H "X-Api-Key: <key>" http://<host>:<port>/v1/stats
    ```

    Use `--data-urlencode` (or percent-encoding) for `q=` and for `since=`: a raw `+` in a
    timestamp is decoded as a space.

6. **Install the add-on.** On first start it opens a short setup wizard: pick the language, enter
   the backend base URL (`http://<host>:<port>`), and optionally the authentication — the API key
   (LAN and internet) or username and password (LAN only) — before it checks the connection.
   Later changes live in the add-on settings. Follow [Install the Kodi add-on](install-addon.md).

## What "working" looks like today

- `/v1/health` answers `ok`, the adapter has a `last_ok_at`, and `/v1/stats` shows rows.
- The first poll fills the database; the same poll repeated (`--poll-once` twice, or the next
  scheduled run) reports `new: 0` and creates no duplicate rows.
- `/v1/new` returns items whose `first_seen_at` is after the cursor, and the live catalogue
  currently has items published in the last 24 hours.
- `POST /v1/resolve` returns a URL and, for a direct source, `is_direct: true`. Whether that URL
  plays depends on the media host: from some networks it answers `403` for every path under its
  media prefix, as the [spike report](spike-dotoritv.md) documents. A refusal is honest and
  visible; it is never replaced by a stale link.
- Pressing play resolves that click and hands the answer to the player: the URL with the conditions
  the source asked for, or, for a DRM answer, the manifest and the licence address passed to
  `inputstream.adaptive`. Subtitles the source lists are attached.
- Restarting the stack keeps the data; killing the network opens the per-host circuit breaker and
  the service keeps answering `/v1/health` with `status: degraded` instead of crash-looping.

## After that

- [Configuration](configuration.md) — endpoints, adapters, poll interval, accounts and credentials.
- [Architecture](architecture.md) — why it is one container and one SQLite file.
- [Troubleshooting](troubleshooting.md) — when health is not green or the API refuses a call.
