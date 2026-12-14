"""Container entrypoint: migrate (optional), seed (optional), then gunicorn.

Drives the start-up sequence in-process so the Dockerfile keeps a single
ENTRYPOINT instead of a long inline shell CMD.
"""
import os
import sys

import django

django.setup()

from django.core.management import call_command  # noqa: E402

if os.environ.get("RUN_MIGRATIONS", "1") == "1":
    call_command("migrate", "--noinput")

if os.environ.get("SYNC_ESTATE_ON_START", "0") == "1":
    try:
        call_command("sync_estate")
    except Exception as exc:  # non-fatal: boot even if estate sync fails
        sys.stderr.write(f"sync_estate skipped: {exc}\n")

# Close the DB connection opened above so gunicorn's forked workers each open
# their own; an inherited connection is shared across the fork (SSL bad record mac).
from django.db import connections  # noqa: E402

connections.close_all()

from gunicorn.app.wsgiapp import run  # noqa: E402

sys.argv = [
    "gunicorn", "config.wsgi:application",
    "--bind", f"0.0.0.0:{os.environ.get('PORT', '8000')}",
    "--workers", os.environ.get("GUNICORN_WORKERS", "3"),
    "--timeout", os.environ.get("GUNICORN_TIMEOUT", "60"),
    "--access-logfile", "-", "--error-logfile", "-",
]
run()
