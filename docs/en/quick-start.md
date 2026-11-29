# Quick start

Language: [English](quick-start.md) · [한국어](../ko/quick-start.md) · [Italiano](../it/quick-start.md)

!!! warning "Planned flow"
    The backend container and `scripts/deploy.sh` arrive with roadmap step 4, the add-on zip with
    step 5. This page describes the happy path the repository is being built towards; nothing here
    is runnable against `main` yet. See [Status](index.md#status).

## What you need

- A Docker host you control, on your own network. Everything here is LAN-only: no public domain, no
  tunnel, no port forwarding.
- One directory per stack under the host's stacks directory, driven by its
  `docker-compose@<name>.service` systemd unit. krstream follows that convention instead of
  inventing its own.
- Kodi 21 "Omega" on LibreELEC x86_64 or on Android. Both run the same add-on zip.
- A free port on the host, for example `8080`, reachable from the Kodi box.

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

    At minimum it holds `KRSTREAM_API_TOKEN` (any long random string; one shared token per
    household). See [Configuration](configuration.md).

3. **Deploy.** One idempotent command: pull, migrate, compose up, wait for health, verify. Running
   it twice leaves the same state and creates no duplicates.

    ```sh
    ./scripts/deploy.sh
    ```

4. **Check health** from any machine on the LAN:

    ```sh
    curl -s -H "Authorization: Bearer <token>" http://<host>:<port>/v1/health
    ```

    A green answer lists each adapter, its last successful poll and its circuit state. The first
    poll fills the database; nothing is seeded from a committed file.

5. **Install the add-on** and set the backend base URL to `http://<host>:<port>`. Follow
   [Install the Kodi add-on](install-addon.md).

6. **Open "New since last visit"** in the add-on. The first run shows whatever the last poll found;
   afterwards it shows only what appeared since your previous visit.

## What "working" looks like

- `/v1/new` returns at least one episode published in the last 24 hours.
- `POST /v1/resolve` returns a URL that `ffprobe` can open from a plain HTTP client, with no
  browser in the loop.
- Restarting the stack keeps the data; killing the network for a couple of minutes opens the
  per-host circuit breaker and closes it again without a crash loop.

## After that

- [Configuration](configuration.md) — endpoints, adapters, poll interval, token.
- [Architecture](architecture.md) — why it is one container and one SQLite file.
- [Troubleshooting](troubleshooting.md) — when health is not green or the add-on cannot connect.
