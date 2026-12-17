FROM python:3.12-slim

# Engine builds with context = repo root and passes WORK_DIR (the service sub-dir); standalone `docker build applications/saarthi/` works with the default.
ARG WORK_DIR=.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/saarthi

COPY ${WORK_DIR}/requirements.txt .
RUN pip install --no-cache-dir --upgrade "pip>=26.2.0" \
    && pip install --no-cache-dir -r requirements.txt

COPY ${WORK_DIR}/ .

RUN useradd -m -u 10001 bot && mkdir -p /opt/automation-hub/data && chown -R bot /opt/automation-hub
USER bot

CMD ["python", "-m", "app"]
