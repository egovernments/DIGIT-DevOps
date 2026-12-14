FROM python:3.12-slim

# Engine builds with context = repo root and passes WORK_DIR (the service sub-dir);
# standalone `docker build security-dashboard/` works with the default.
ARG WORK_DIR=.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY ${WORK_DIR}/requirements.txt .
RUN pip install --no-cache-dir --upgrade "pip>=26.2.0" \
    && pip install --no-cache-dir -r requirements.txt

COPY ${WORK_DIR}/ .
RUN python manage.py collectstatic --noinput

EXPOSE 8000
ENV GUNICORN_WORKERS=3 GUNICORN_TIMEOUT=60 PORT=8000 RUN_MIGRATIONS=1 SYNC_ESTATE_ON_START=0
RUN addgroup --system app && adduser --system --ingroup app app
USER app

CMD ["sh", "-c", "if [ \"$RUN_MIGRATIONS\" = \"1\" ]; then python manage.py migrate --noinput; fi && if [ \"$SYNC_ESTATE_ON_START\" = \"1\" ]; then python manage.py sync_estate || true; fi && exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT} --workers ${GUNICORN_WORKERS} --timeout ${GUNICORN_TIMEOUT} --access-logfile - --error-logfile -"]
