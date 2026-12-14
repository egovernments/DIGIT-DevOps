# Multi-stage on Chainguard (Wolfi): an aggressively-patched, ~0-CVE base.
# Builder (-dev) has a shell + pip; runtime is distroless (no shell/pip/apk).
# Same image family so the CPython/ABI matches; Wolfi is glibc-based so the
# manylinux wheels (psycopg2-binary, cryptography) load fine.
FROM cgr.dev/chainguard/python:latest-dev AS builder
ARG WORK_DIR=.
USER root
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN pip install --no-cache-dir --upgrade "pip>=26.2.0"
COPY ${WORK_DIR}/requirements.txt .
RUN pip install --no-cache-dir --target=/app/pydeps -r requirements.txt

COPY ${WORK_DIR}/ .
RUN PYTHONPATH=/app/pydeps python manage.py collectstatic --noinput

FROM cgr.dev/chainguard/python:latest
WORKDIR /app
COPY --from=builder /app /app
ENV PYTHONPATH=/app/pydeps PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DJANGO_SETTINGS_MODULE=config.settings \
    GUNICORN_WORKERS=3 GUNICORN_TIMEOUT=60 PORT=8000 \
    RUN_MIGRATIONS=1 SYNC_ESTATE_ON_START=0
EXPOSE 8000
ENTRYPOINT ["python", "/app/docker-entrypoint.py"]
