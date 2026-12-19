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
            "options": database_options("events"),
        },
        "CONN_MAX_AGE": 0,
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "local.sqlite3",
    }}
KOLOVIBE_SERVICE_NAME = "events"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Owner policy values (DR-EV-10, DR-EV-12) are not decided. They come only from a reviewed policy file; an absent file
# or value makes the dependent operation answer 503 policy_unavailable (service/policy.py). Nothing is defaulted here.
_policy_file = os.environ.get("KOLOVIBE_EVENTS_POLICY_FILE")
EVENTS_POLICY = json.loads(Path(_policy_file).read_text()) if _policy_file else {}
if not isinstance(EVENTS_POLICY, dict):
    raise RuntimeError("Events policy file must hold a JSON object")
# Signed QR ticket credentials (EV-R-071; DR-EV-40). The keys are a file supplied by deployment, never Git:
# {"active_key_id": id, "keys": {id: base64 of at least 32 random bytes}}; more than one key overlaps a rotation.
# Absent, credentials cannot be shown or checked and both answer 503 (service/credentials.py). Nothing is defaulted.
_ticket_keys_file = os.environ.get("KOLOVIBE_EVENTS_TICKET_KEYS_FILE")
EVENTS_TICKET_CREDENTIAL_KEYS = json.loads(Path(_ticket_keys_file).read_text()) if _ticket_keys_file else None
# Audit BE-06: delivery of approved refunds to Finance (service/finance_refunds.py). Engineering retry defaults, not
# owner policy: permanent Finance refusals before the delivery stops for an operator, and the exponential backoff
# between attempts (base and cap, seconds). Each can be set by deployment.
EVENTS_REFUND_DELIVERY_MAX_REFUSALS = int(os.environ.get("KOLOVIBE_EVENTS_REFUND_DELIVERY_MAX_REFUSALS", "3"))
EVENTS_REFUND_DELIVERY_BACKOFF_SECONDS = int(os.environ.get("KOLOVIBE_EVENTS_REFUND_DELIVERY_BACKOFF_SECONDS", "60"))
EVENTS_REFUND_DELIVERY_BACKOFF_MAX_SECONDS = int(os.environ.get("KOLOVIBE_EVENTS_REFUND_DELIVERY_BACKOFF_MAX_SECONDS",
                                                                "3600"))
if ENVIRONMENT in ("staging", "production"):
    from staging_runtime import configure
    configure(globals())
