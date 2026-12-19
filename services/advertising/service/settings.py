"""Fail-closed application settings: local, staging, or the reviewed production profile (staging_runtime)."""
import json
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
            "options": database_options("advertising"),
        },
        "CONN_MAX_AGE": 0,
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "local.sqlite3",
    }}
KOLOVIBE_SERVICE_NAME = "advertising"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Owner policy values (AD-R-001 registration limits, AD-R-005 team limits; DR-AD-10 to DR-AD-15) are not decided. They come only from a reviewed policy file; an absent file
# or value makes the dependent operation answer 503 policy_unavailable (service/policy.py). Nothing is defaulted here.
_policy_file = os.environ.get("KOLOVIBE_ADVERTISING_POLICY_FILE")
ADVERTISING_POLICY = json.loads(Path(_policy_file).read_text()) if _policy_file else {}
if not isinstance(ADVERTISING_POLICY, dict):
    raise RuntimeError("Advertising policy file must hold a JSON object")
if ENVIRONMENT in ("staging", "production"):
    from staging_runtime import configure
    configure(globals())
