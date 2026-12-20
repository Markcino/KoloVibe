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
            "options": database_options("finance"),
        },
        "CONN_MAX_AGE": 0,
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "local.sqlite3",
    }}
KOLOVIBE_SERVICE_NAME = "finance"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Finance policy values (DR-FIN-10 currencies and their minor-unit exponents, and every later financial parameter)
# come only from a reviewed policy file. Nothing is defaulted here: without it, ledger set-up refuses
# (service/policy.py). Only sandbox books can exist (DR-FIN-07); there is no live-book setting at all.
_policy_file = os.environ.get("KOLOVIBE_FINANCE_POLICY_FILE")
FINANCE_POLICY = json.loads(Path(_policy_file).read_text()) if _policy_file else {}
if not isinstance(FINANCE_POLICY, dict):
    raise RuntimeError("Finance policy file must hold a JSON object")
# SEC-02 (ADR-SEC-002): a relayed step-up must carry Identity's signature in every deployed profile, and wherever a
# step-up trust file is configured. Only local development without one keeps the Gateway-attested behaviour.
FINANCE_STEP_UP_ATTESTATION_REQUIRED = ENVIRONMENT != "local" or bool(os.environ.get("KOLOVIBE_STEP_UP_TRUST_FILE"))
if ENVIRONMENT in ("staging", "production"):
    from staging_runtime import configure
    configure(globals())
