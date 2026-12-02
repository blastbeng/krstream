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

COPY krstream ./krstream

# The host filesystem is read-only for this container; only the volume is writable.
RUN addgroup --system --gid 10001 krstream \
    && adduser --system --uid 10001 --ingroup krstream --no-create-home krstream \
    && mkdir -p /data \
    && chown krstream:krstream /data

USER 10001:10001

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import base64, os, urllib.request; pair = base64.b64encode((os.environ.get('KRSTREAM_ADMIN_USERNAME', 'admin') + ':' + os.environ.get('KRSTREAM_ADMIN_PASSWORD', 'admin')).encode()).decode(); urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:%s/v1/health' % os.environ.get('KRSTREAM_PORT', '8080'), headers={'Authorization': 'Basic ' + pair}), timeout=4)"

CMD ["python", "-m", "krstream"]
