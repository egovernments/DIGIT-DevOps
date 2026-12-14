# Multi-stage: build wheels on slim-bookworm, run on distroless (no shell,
# no apt/perl/tar/util-linux/etc) so the image carries far fewer OS CVEs.
# Builder and runtime are both Debian 12 / CPython 3.11 so wheel ABI matches.
FROM python:3.11-slim-bookworm AS builder
ARG WORK_DIR=.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN pip install --no-cache-dir --upgrade "pip>=26.2.0"
COPY ${WORK_DIR}/requirements.txt .
RUN pip install --no-cache-dir --target=/app/pydeps -r requirements.txt

COPY ${WORK_DIR}/ .
RUN PYTHONPATH=/app/pydeps python manage.py collectstatic --noinput

FROM gcr.io/distroless/python3-debian12:nonroot
WORKDIR /app
COPY --from=builder /app /app
ENV PYTHONPATH=/app/pydeps PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DJANGO_SETTINGS_MODULE=config.settings \
    GUNICORN_WORKERS=3 GUNICORN_TIMEOUT=60 PORT=8000 \
    RUN_MIGRATIONS=1 SYNC_ESTATE_ON_START=0
EXPOSE 8000
USER 65532
ENTRYPOINT ["/usr/bin/python3", "/app/docker-entrypoint.py"]
