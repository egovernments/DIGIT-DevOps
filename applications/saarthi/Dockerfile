FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN useradd -m -u 10001 bot && mkdir -p /opt/automation-hub/data && chown -R bot /opt/automation-hub
USER bot

CMD ["python", "app.py"]
