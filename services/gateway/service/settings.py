"""Fail-closed application settings: local, staging, or the reviewed production profile (staging_runtime)."""
import os
import re
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
ENVIRONMENT = os.environ.get("KOLOVIBE_ENV")
LOCAL_POINTS_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_POINTS_ENABLED") == "1"
LOCAL_MODERATION_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_MODERATION_ENABLED") == "1"
LOCAL_MEDIA_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_MEDIA_ENABLED") == "1"
LOCAL_BUSINESS_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_BUSINESS_ENABLED") == "1"
LOCAL_EVENTS_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_EVENTS_ENABLED") == "1"
LOCAL_ADVERTISING_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_ADVERTISING_ENABLED") == "1"
LOCAL_FINANCE_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_FINANCE_ENABLED") == "1"
LOCAL_EVENT_REPLAY_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED") == "1"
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
INSTALLED_APPS = []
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
            "options": database_options("gateway"),
        },
        "CONN_MAX_AGE": 0,
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "local.sqlite3",
    }}
KOLOVIBE_SERVICE_NAME = "gateway"
# Name of a request header the trusted edge sets to the caller's address and overwrites on every request
# (for example "CF-Connecting-IP" behind Cloudflare). Empty means no client origin is forwarded.
KOLOVIBE_TRUSTED_CLIENT_IP_HEADER = os.environ.get("KOLOVIBE_TRUSTED_CLIENT_IP_HEADER", "")
if KOLOVIBE_TRUSTED_CLIENT_IP_HEADER and not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{1,63}", KOLOVIBE_TRUSTED_CLIENT_IP_HEADER):
    raise RuntimeError("Invalid trusted client address header name")
from .app_links import load_configuration as load_app_links

# Owner decision SIM-02: share links open the app (iOS Universal Links, Android App Links); no public website.
APP_LINKS = load_app_links()
from .compatibility import validate_configuration

APP_COMPATIBILITY = {
    "ios": validate_configuration(
        os.environ.get("KOLOVIBE_APP_MIN_VERSION_IOS"),
        os.environ.get("KOLOVIBE_APP_LATEST_VERSION_IOS"),
        os.environ.get("KOLOVIBE_APP_STORE_URL_IOS"),
    ),
    "android": validate_configuration(
        os.environ.get("KOLOVIBE_APP_MIN_VERSION_ANDROID"),
        os.environ.get("KOLOVIBE_APP_LATEST_VERSION_ANDROID"),
        os.environ.get("KOLOVIBE_APP_STORE_URL_ANDROID"),
    ),
}
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
if ENVIRONMENT in ("staging", "production"):
    from staging_runtime import configure
    configure(globals())
