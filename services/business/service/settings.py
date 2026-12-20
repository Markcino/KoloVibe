"""Fail-closed application settings: local, staging, or the reviewed production profile (staging_runtime)."""
import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
ENVIRONMENT = os.environ.get("KOLOVIBE_ENV")
if ENVIRONMENT not in ("local", "staging", "production"):
    raise RuntimeError("An explicit local, staging or production profile is required.")
if ENVIRONMENT in ("staging", "production"):
    from staging_runtime import django_secret_key
    SECRET_KEY = django_secret_key(ENVIRONMENT)
else:
    SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY or len(SECRET_KEY) < 32:
    raise RuntimeError("A unique DJANGO_SECRET_KEY of at least 32 characters is required")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
# Decision C erasure worker (service/celery_app.py): local only until a staging and broker plan is approved.
ERASURE_BROKER_URL = os.environ.get("KOLOVIBE_RABBITMQ_URL", "") if ENVIRONMENT == "local" else ""
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
ROOT_URLCONF = "service.urls"
INSTALLED_APPS = ["service"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "service.service_auth.ServiceAuthMiddleware",
]
TEMPLATES = []
_pg_vars = ("KOLOVIBE_DB_NAME", "KOLOVIBE_DB_USER", "KOLOVIBE_DB_HOST",
            "KOLOVIBE_DB_PASSWORD_FILE", "KOLOVIBE_DB_SSLROOTCERT")
if any(os.getenv(k) for k in _pg_vars):
    if not all(os.getenv(k) for k in _pg_vars):
        raise RuntimeError("Incomplete PostgreSQL database configuration")
    _password = Path(os.environ["KOLOVIBE_DB_PASSWORD_FILE"]).read_text().strip()
    if not _password:
        raise RuntimeError("Empty PostgreSQL database credential")
    from staging_runtime import database_options
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["KOLOVIBE_DB_NAME"],
        "USER": os.environ["KOLOVIBE_DB_USER"],
        "PASSWORD": _password,
        "HOST": os.environ["KOLOVIBE_DB_HOST"],
        "PORT": os.getenv("KOLOVIBE_DB_PORT", "5432"),
        "OPTIONS": {
            "sslmode": "verify-full",
            "sslrootcert": os.environ["KOLOVIBE_DB_SSLROOTCERT"],
            "options": database_options("business"),
        },
        "CONN_MAX_AGE": 0,
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "local.sqlite3",
    }}
KOLOVIBE_SERVICE_NAME = "business"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
if ENVIRONMENT in ("staging", "production"):
    from staging_runtime import configure
    configure(globals())


def _days(name, default):
    """A whole number of days from the environment, never below one (DEC-P2-27 O9 windows)."""
    return max(1, int(os.environ.get(name, str(default))))


BUSINESS_TRANSFER_CANCEL_DAYS = _days("KOLOVIBE_BUSINESS_TRANSFER_CANCEL_DAYS", 7)
BUSINESS_CLOSURE_REVERSIBLE_DAYS = _days("KOLOVIBE_BUSINESS_CLOSURE_REVERSIBLE_DAYS", 14)
BUSINESS_CLOSED_INQUIRY_DAYS = _days("KOLOVIBE_BUSINESS_CLOSED_INQUIRY_DAYS", 90)
