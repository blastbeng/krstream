# One small image: FastAPI + APScheduler on the standard slim runtime, no build toolchain.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TMPDIR=/tmp

WORKDIR /app

COPY requirements.txt ./
RUN pip install --requirement requirements.txt

# The egress clients are part of the deliverable, not a deployment detail (§9.2b.4): the backend
# starts and stops its own WireGuard and OpenVPN tunnels inside this container. CI builds the image
# and never opens a tunnel.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends iproute2 openvpn wireguard-tools ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY krstream ./krstream

# The host filesystem is read-only for this container; only the volume is writable. The process
# runs as root inside its own namespaces because creating a WireGuard interface needs CAP_NET_ADMIN
# and the tun device (§9.2b.4) — the container itself is still unprivileged, read-only and capped.
RUN mkdir -p /data

EXPOSE 8080

# The probe signs in with the operator's own account, so it pays one password verification (a
# deliberate 0.4 s of PBKDF2, §16.2) on top of the health answer itself. The box is shared with the
# household's other stacks and its load spikes well past 3, where the same request was measured at
# several seconds: a probe that gives up on a service which is answering fine gets the container
# killed by the host's watchdog, which is not a health signal but an outage caused by one. The
# timeouts therefore leave room for a loaded host, and three failures in a row are still required.
HEALTHCHECK --interval=30s --timeout=20s --start-period=40s --retries=3 \
    CMD python -c "import base64, os, urllib.request; pair = base64.b64encode((os.environ.get('KRSTREAM_ADMIN_USERNAME', 'admin') + ':' + os.environ.get('KRSTREAM_ADMIN_PASSWORD', 'admin')).encode()).decode(); urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:%s/v1/health' % os.environ.get('KRSTREAM_PORT', '8080'), headers={'Authorization': 'Basic ' + pair}), timeout=15)"

CMD ["python", "-m", "krstream"]
