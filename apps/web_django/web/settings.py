"""Django template client for local work, the restricted AWS web host and the reviewed production profile.

Production (B-1) reuses every staging control: fixed owner-only secret mounts, verified database and gateway TLS,
secure `__Host-` cookies, HSTS, DEBUG off. Nothing about a production deployment is written here: the database name,
host and role, the approved console hostnames and the gateway origin come from the environment and fail closed.
"""

import base64
import hashlib
import os
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit
from cryptography.fernet import Fernet

BASE_DIR = Path(__file__).resolve().parent.parent
ENVIRONMENT = os.environ.get("KOLOVIBE_ENV")
if ENVIRONMENT not in ("local", "staging", "production"):
    raise RuntimeError("Unsupported web environment")
DEPLOYED = ENVIRONMENT in ("staging", "production")
# WC-09: a deployed console key is at least 50 characters (Django's own deployment check minimum).
SECRET_KEY_MINIMUM = 50 if DEPLOYED else 32
HOSTNAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)*")


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing web configuration: {name}")
    return value


if ENVIRONMENT == "production":
    # Local-only fixture and inline credentials are refused, so a copied development variable cannot reach production.
    if any(name.startswith("KOLOVIBE_LOCAL_") or name == "DJANGO_SECRET_KEY" for name in os.environ):
        raise RuntimeError("Production web refuses local-only or inline-credential settings")
if DEPLOYED:
    def mount(variable, staging_path, message):
        """A secret file path: staging keeps its fixed mounts; production takes the path its stack names."""
        path = os.environ.get(variable, "")
        if (path != staging_path) if ENVIRONMENT == "staging" else not path.startswith("/"):
            raise RuntimeError(message)
        return path

    def private_file(path):
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            info = os.fstat(descriptor)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o400):
                raise RuntimeError("Staging web secret must be owner-only")
            value = os.read(descriptor, 257).decode("utf-8").strip()
            if not value or len(value) > 256:
                raise RuntimeError("Invalid staging web secret")
            return value
        finally:
            os.close(descriptor)

    SECRET_KEY = private_file(mount("KOLOVIBE_WEB_SECRET_KEY_FILE", "/run/secrets/web_django_key",
                                    "Staging web requires its fixed secret mount"))
    WEB_TOKEN_KEY = private_file(mount("KOLOVIBE_WEB_TOKEN_KEY_FILE", "/run/secrets/web_token_key",
                                       "Staging web requires a separate credential-encryption key")).encode("ascii")
    Fernet(WEB_TOKEN_KEY)
    WEB_DB_PASSWORD = private_file(mount("KOLOVIBE_WEB_DB_PASSWORD_FILE", "/run/secrets/web_db_password",
                                         "Staging web requires its own database role"))
    WEB_DB_CA = mount("KOLOVIBE_WEB_DB_CA_FILE", "/run/secrets/web_db_ca", "Staging web requires verified database TLS")
    GATEWAY_CA = mount("KOLOVIBE_WEB_GATEWAY_CA_FILE", "/run/secrets/web_gateway_ca",
                       "Staging web requires verified gateway TLS")
    if ENVIRONMENT == "production":
        import ssl
        for _ca in (WEB_DB_CA, GATEWAY_CA):
            try:
                ssl.create_default_context(cafile=_ca)
            except (OSError, ssl.SSLError):
                raise RuntimeError("Production web requires readable database and gateway CA files") from None
else:
    SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
    # Local fixture only; staging retains its independently provisioned key.
    WEB_TOKEN_KEY = base64.urlsafe_b64encode(hashlib.sha256(
        ("kolovibe-local-web-credentials:" + SECRET_KEY).encode()).digest())
if len(SECRET_KEY) < SECRET_KEY_MINIMUM:
    raise RuntimeError("A private web secret key of at least %d characters is required" % SECRET_KEY_MINIMUM)
GATEWAY_URL = os.environ.get("KOLOVIBE_GATEWAY_URL", "")
# FP-CM: the comment policy version each comment decision cites. An owner value with no default; comment decisions
# are refused until it is set.
COMMENT_POLICY_VERSION = os.environ.get("KOLOVIBE_COMMENT_POLICY_VERSION", "")
# D-10: the profile photo policy version each photo decision cites, and the one https origin signed photo previews
# come from. Owner and operations values with no default: decisions are refused and previews withheld until set.
PHOTO_POLICY_VERSION = os.environ.get("KOLOVIBE_PHOTO_POLICY_VERSION", "")
IMAGE_PREVIEW_ORIGIN = os.environ.get("KOLOVIBE_IMAGE_PREVIEW_ORIGIN", "")
origin = urlsplit(GATEWAY_URL)
if (origin.path not in ("", "/") or origin.username is not None
        or origin.password is not None or origin.query or origin.fragment
        or (ENVIRONMENT == "staging" and GATEWAY_URL != "https://gateway:8000")
        or (ENVIRONMENT == "production" and (origin.scheme != "https" or not origin.hostname
                                             or not HOSTNAME.fullmatch(origin.hostname)))
        or (ENVIRONMENT == "local" and (origin.scheme != "http" or origin.hostname != "127.0.0.1"))):
    raise RuntimeError("Web gateway origin is not approved")
GATEWAY_HOST = None
DEBUG = False
if ENVIRONMENT == "production":
    # The approved console hostnames, comma-separated; exact names only (no wildcard, IP literal or test host).
    ALLOWED_HOSTS = required("KOLOVIBE_WEB_ALLOWED_HOSTS").split(",")
    if any(not HOSTNAME.fullmatch(host) or "." not in host or host.replace(".", "").isdigit()
           for host in ALLOWED_HOSTS):
        raise RuntimeError("Production web requires exact approved hostnames")
else:
    ALLOWED_HOSTS = (["kolovibe.cabetechs.shop"] if ENVIRONMENT == "staging"
                     else ["127.0.0.1", "localhost", "testserver"])
ROOT_URLCONF = "web.urls"
INSTALLED_APPS = ["django.contrib.staticfiles", "django.contrib.sessions", "web"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "web.security.AdminSecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
    "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
}]
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Strict"
CSRF_COOKIE_SECURE = DEPLOYED
SESSION_COOKIE_SECURE = DEPLOYED
SESSION_COOKIE_NAME = "__Host-kolovibe_session" if DEPLOYED else "sessionid"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 15 * 60
SESSION_COOKIE_DOMAIN = None
SESSION_COOKIE_PATH = "/"
SESSION_ENGINE = "django.contrib.sessions.backends.db"
CSRF_TRUSTED_ORIGINS = ["https://" + host for host in ALLOWED_HOSTS] if DEPLOYED else []
SECURE_PROXY_SSL_HEADER = (("HTTP_X_FORWARDED_PROTO", "https") if DEPLOYED else None)
SECURE_SSL_REDIRECT = DEPLOYED
# Thirty days for the single approved host. Subdomains of the shared apex are not covered
# and preload is not requested until every subdomain is confirmed HTTPS-only.
SECURE_HSTS_SECONDS = 30 * 86400 if DEPLOYED else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
USE_TZ = True
if ENVIRONMENT == "production":
    # D-02: the console's migration job (infra/production/stack/migrations.yml `migrate-web`) connects with its own
    # migration login and acts as the `web` schema owner role, so every table it creates is owned by that role and not
    # by a login (the D11-002 model the services follow). Only that exact role is accepted; the running console never
    # sets it and stays the runtime role.
    WEB_DB_OPTIONS = "-c search_path=web"
    _migration_role = os.environ.get("KOLOVIBE_WEB_DB_MIGRATION_ROLE", "")
    if _migration_role:
        if _migration_role != "kolovibe_web":
            raise RuntimeError("Invalid web migration role")
        WEB_DB_OPTIONS += " -c role=kolovibe_web"
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": required("KOLOVIBE_WEB_DB_NAME"), "USER": required("KOLOVIBE_WEB_DB_USER"),
        "PASSWORD": WEB_DB_PASSWORD, "HOST": required("KOLOVIBE_WEB_DB_HOST"),
        "PORT": os.environ.get("KOLOVIBE_WEB_DB_PORT", "5432"),
        "OPTIONS": {"sslmode": "verify-full", "sslrootcert": WEB_DB_CA, "options": WEB_DB_OPTIONS},
        "CONN_MAX_AGE": 0,
    }}
elif ENVIRONMENT == "staging":
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "kolovibe_staging", "USER": "kolovibe_web_app",
        "PASSWORD": WEB_DB_PASSWORD, "HOST": "kolovibe-postgres", "PORT": "5432",
        "OPTIONS": {"sslmode": "verify-full", "sslrootcert": "/run/secrets/web_db_ca",
                    "options": "-c search_path=web"},
        "CONN_MAX_AGE": 0,
    }}
else:
    # Local test fixture only. Staging images remove SQLite and cannot select this profile.
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "web-local.sqlite3"}}

CSRF_FAILURE_VIEW = "web.views.error_403"
