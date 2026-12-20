"""Fail-closed application settings: local, staging, or the reviewed production profile (staging_runtime)."""
import json
import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
ENVIRONMENT = os.environ.get("KOLOVIBE_ENV")
LOCAL_MODERATION_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_MODERATION_ENABLED") == "1"
LOCAL_MEDIA_ENABLED = ENVIRONMENT == "local" and os.environ.get("KOLOVIBE_LOCAL_MEDIA_ENABLED") == "1"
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
            "options": database_options("content"),
        },
        "CONN_MAX_AGE": 0,
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "local.sqlite3",
    }}
KOLOVIBE_SERVICE_NAME = "content"
# The shared image policy (P2-E17; the `shared_images` block of the provisional policy, as JSON) comes only from a
# reviewed file supplied by deployment. Absent, every image operation answers 503 (service/image_policy.py).
_image_policy_file = os.environ.get("KOLOVIBE_CONTENT_IMAGE_POLICY_FILE")
CONTENT_IMAGE_POLICY = json.loads(Path(_image_policy_file).read_text()) if _image_policy_file else None
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
if ENVIRONMENT in ("staging", "production"):
    from staging_runtime import configure
    configure(globals())
# DEC-P2-27 O7: ClamAV runs beside the sandboxed media worker and is reached only through this local socket file.
# Empty means no scanner, and a policy that names clamav then rejects every image as scanner_unavailable.
CONTENT_CLAMD_SOCKET = os.environ.get("KOLOVIBE_CLAMD_SOCKET", "")
CONTENT_CLAMD_TIMEOUT_SECONDS = 30
