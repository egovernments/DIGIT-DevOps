import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

def _env(key, default=""):
    return os.environ.get(key, default)


def _flag(key, default="0"):
    return _env(key, default).lower() in ("1", "true", "yes", "on")


def _csv(key, default=""):
    return [v.strip() for v in _env(key, default).split(",") if v.strip()]


SECRET_KEY = _env("DJANGO_SECRET_KEY", "dev-insecure-key-change-in-prod")
DEBUG = _flag("DJANGO_DEBUG", "1")
ALLOWED_HOSTS = _csv("DJANGO_ALLOWED_HOSTS", "*") or ["*"]
CSRF_TRUSTED_ORIGINS = _csv("DJANGO_CSRF_TRUSTED")

# Public host/domain (informational + convenience for CSRF when a scheme+host given).
PUBLIC_HOST = _env("PUBLIC_HOST")  # e.g. security.digit.org
if PUBLIC_HOST and PUBLIC_HOST not in ALLOWED_HOSTS and "*" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(PUBLIC_HOST)
if PUBLIC_HOST:
    _origin = f"https://{PUBLIC_HOST}"
    if _origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_origin)

# Served under this path prefix / base context-path (ingress passes it through un-stripped).
URL_PREFIX = _env("URL_PREFIX", "dashboard").strip("/")

# Behind an ingress / reverse proxy that terminates TLS.
USE_X_FORWARDED_HOST = _flag("USE_X_FORWARDED_HOST", "1")
if _flag("SECURE_PROXY_SSL_HEADER", "1"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = _flag("SESSION_COOKIE_SECURE", "0")
CSRF_COOKIE_SECURE = _flag("CSRF_COOKIE_SECURE", "0")
# Scope cookies to the context-path so multiple apps can share a host.
SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = f"/{URL_PREFIX}/" if URL_PREFIX else "/"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "scanner",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "scanner.core.context.branch_context",
    ]},
}]

# DB: Postgres when POSTGRES_HOST set, else local SQLite.
if _env("POSTGRES_HOST"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _env("POSTGRES_DB", "securitydashboard"),
        "USER": _env("POSTGRES_USER", "securitydashboard"),
        "PASSWORD": _env("POSTGRES_PASSWORD"),
        "HOST": _env("POSTGRES_HOST"),
        "PORT": _env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": int(_env("POSTGRES_CONN_MAX_AGE", "60")),
        "OPTIONS": {"sslmode": _env("POSTGRES_SSLMODE", "prefer")},
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": _env("SQLITE_PATH", str(BASE_DIR / "data" / "db.sqlite3")),
    }}

# Cache: Redis when REDIS_URL is set (shared across gunicorn workers / replicas),
# else per-process in-memory. Read views are cached briefly so hundreds of
# concurrent users hit the cache, not the DB; collection runs out-of-band so a
# few minutes of staleness is harmless.
if _env("REDIS_URL"):
    CACHES = {"default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": _env("REDIS_URL"),
    }}
else:
    CACHES = {"default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "sd-cache",
    }}
# Seconds to cache rendered read-only pages. 0 disables (default off in DEBUG so
# local iteration is live; ~3 min in prod).
VIEW_CACHE_TTL = int(_env("VIEW_CACHE_TTL", "0" if DEBUG else "180"))

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = f"/{URL_PREFIX}/static/" if URL_PREFIX else "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedStaticFilesStorage"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Ingest API bearer token (optional). When set, POST /api/v1/ingest requires it.
INGEST_TOKEN = _env("INGEST_TOKEN")

# New-critical alerting (optional). When ALERT_WEBHOOK_URL is set, each ingest
# that introduces a critical finding not present in the service's previous scan
# POSTs a summary (Slack/Teams-compatible `text` + structured fields) to it.
# No-op when unset. Fired after the DB commit, best-effort (failures are logged).
ALERT_WEBHOOK_URL = _env("ALERT_WEBHOOK_URL")
ALERT_TIMEOUT = int(_env("ALERT_TIMEOUT", "8"))

# Branch gates shown in the selector; the default is pre-selected (top-right).
BRANCHES = _csv("BRANCHES", "master,develop") or ["master", "develop"]
DEFAULT_BRANCH = _env("DEFAULT_BRANCH", "master")
# Default cluster for the security-posture (Kubescape + Kyverno) section.
POSTURE_DEFAULT_CLUSTER = _env("POSTURE_DEFAULT_CLUSTER", "unified-dev")
# Severities that block a gate when CI sends no explicit pass/fail.
GATE_BLOCK_SEVERITIES = _csv("GATE_BLOCK_SEVERITIES", "CRITICAL") or ["CRITICAL"]
# A live service not scanned within this many days is flagged 'stale'.
STALE_AFTER_DAYS = int(_env("STALE_AFTER_DAYS", "7"))
# Combined (code+image) score below which the build gate blocks (all findings count).
# Display default; the authoritative per-repo/service policy is the engine's
# .trivy/gate-config.yaml. Keep in step with that file's `default.min_score`.
GATE_MIN_SCORE = int(_env("GATE_MIN_SCORE", "80"))
# Build-history retained per (service, branch) for metrics trends (~1 year,
# matching the security-reports blob store's 365-day lifecycle).
RETENTION_DAYS = int(_env("RETENTION_DAYS", "365"))
# Remediation SLA per severity (days): how long a service may carry open findings
# of a severity before the SLA/aging view flags it as breached. 0 = no SLA.
SLA_CRITICAL_DAYS = int(_env("SLA_CRITICAL_DAYS", "7"))
SLA_HIGH_DAYS = int(_env("SLA_HIGH_DAYS", "30"))
SLA_MEDIUM_DAYS = int(_env("SLA_MEDIUM_DAYS", "90"))
SLA_LOW_DAYS = int(_env("SLA_LOW_DAYS", "180"))
# Private security-reports blob store (durable source of record the poller reads).
# Preferred auth = storage account key (REPORT_BLOB_ACCOUNT + REPORT_BLOB_KEY):
# the poller lists/reads via the azure-storage-blob SDK. REPORT_BLOB_READ_SAS is
# a legacy fallback (raw REST) used only when no account key is set.
REPORT_BLOB_ACCOUNT = _env("REPORT_BLOB_ACCOUNT", "egovdevsecops")
REPORT_BLOB_CONTAINER = _env("REPORT_BLOB_CONTAINER", "reports")
REPORT_BLOB_KEY = _env("REPORT_BLOB_KEY")
REPORT_BLOB_BASE = _env("REPORT_BLOB_BASE", "https://egovdevsecops.blob.core.windows.net/reports")
REPORT_BLOB_READ_SAS = _env("REPORT_BLOB_READ_SAS")
# Security-score weighting (percent secured = weighted code/image scan scores).
CODE_WEIGHT = float(_env("CODE_WEIGHT", "0.4"))
IMAGE_WEIGHT = float(_env("IMAGE_WEIGHT", "0.6"))

# GitHub integration for the Code Build dispatcher (branches/tags/runs + workflow_dispatch).
GITHUB_API = _env("GITHUB_API", "https://api.github.com")
GITHUB_TOKEN = _env("GITHUB_TOKEN")  # server token for read-only listing (prod: per-user via oauth2-proxy)
BUILD_DISPATCH_ENABLED = _flag("BUILD_DISPATCH_ENABLED", "0")  # gate real workflow_dispatch until OAuth
BUILD_WORKFLOW_FILE = _env("BUILD_WORKFLOW_FILE", "build.yml")
BUILD_RUN_FILTER = _env("BUILD_RUN_FILTER", "Build")  # recent-runs name filter (Code Build)
BUILD_CONFIG_PATH = _env("BUILD_CONFIG_PATH", "build/build-config.yml")
REGISTRY_NAMESPACE = _env("REGISTRY_NAMESPACE", "egovio")  # image preview: <ns>/<image>
GITHUB_CACHE_TTL = int(_env("GITHUB_CACHE_TTL", "120"))  # seconds
# Who may accept risk (suppress a CVE): members of this org team, plus any extra
# logins. Team membership is read server-side via the GitHub App token.
SUPPRESS_ALLOWED_TEAM = _env("SUPPRESS_ALLOWED_TEAM", "egovernments/egov-devops")  # org/team-slug
SUPPRESS_ALLOWED_USERS = _csv("SUPPRESS_ALLOWED_USERS")  # extra GitHub logins
# GitHub App (digit-devops-workflows) — installation token for stable server-side
# GitHub access (reads + per-user access checks); never expires mid-session.
# Falls back to GITHUB_TOKEN when unset. Private key via inline PEM or file path.
GITHUB_APP_CLIENT_ID = _env("GITHUB_APP_CLIENT_ID")
GITHUB_APP_INSTALLATION_ID = _env("GITHUB_APP_INSTALLATION_ID")
GITHUB_APP_PRIVATE_KEY = _env("GITHUB_APP_PRIVATE_KEY")
GITHUB_APP_PRIVATE_KEY_PATH = _env("GITHUB_APP_PRIVATE_KEY_PATH")

# Estate: which repos the dashboard tracks (shown 'not onboarded' until a scan
# arrives). CURATED LIST by default — only the repos you list appear, no org-wide
# discovery. Each ESTATE_REPOS entry is a repo name, an "org/name", or a GitHub
# URL; a bare name resolves against ESTATE_DEFAULT_ORG.
ESTATE_REPOS = _csv("ESTATE_REPOS")         # the curated repo list (configmap)
ESTATE_DEFAULT_ORG = _env("ESTATE_DEFAULT_ORG", "egovernments")  # org for bare names
ESTATE_EXCLUDE = _csv("ESTATE_EXCLUDE")     # "org/name" or bare repo names to skip
# Optional: also auto-discover ALL repos in these orgs (off by default; needs token)
ESTATE_ORGS = _csv("ESTATE_ORGS")
ESTATE_INCLUDE_ARCHIVED = _flag("ESTATE_INCLUDE_ARCHIVED", "0")
ESTATE_INCLUDE_FORKS = _flag("ESTATE_INCLUDE_FORKS", "0")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": _env("LOG_LEVEL", "INFO")},
}
