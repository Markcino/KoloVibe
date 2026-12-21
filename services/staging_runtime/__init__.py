"""Shared deployment configuration, without cross-service application imports."""

import json
import os
from pathlib import Path
import re
import ssl

SERVICES = {"gateway", "identity", "content", "creators", "engagement", "points",
            "moderation", "audit", "business", "events", "advertising", "finance"}


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing staging configuration: {name}")
    return value


def file_value(name, *, private=False):
    path = Path(required(name))
    try:
        if private and path.stat().st_mode & 0o077:
            raise RuntimeError(f"Staging secret must be owner-only: {name}")
        value = path.read_text().strip()
    except (OSError, UnicodeError):
        raise RuntimeError(f"Cannot read staging configuration: {name}") from None
    if not value:
        raise RuntimeError(f"Empty staging configuration: {name}")
    return value


def secret(name):
    value = file_value(name, private=True)
    if len(value) < 32 or "\n" in value or "\r" in value:
        raise RuntimeError(f"Invalid staging credential: {name}")
    return value


# B-1 (production infrastructure PR 477): the deployed profiles. `production` reuses every staging control below
# (secret files, TLS PostgreSQL, TLS listener, HSTS, secure cookies, DEBUG off, exact allowed hosts, the fail-closed
# capability policy) and adds the production-only refusals in `production_guard`. Nothing about a production
# deployment (database, hosts, peers, keys) is written here: every value comes from the environment or a secret file.
DEPLOYED_ENVIRONMENTS = ("staging", "production")
PRODUCTION_SECRET_KEY_MINIMUM = 50
# Local development flags and inline credentials that only `KOLOVIBE_ENV=local` reads. Production refuses to start
# when any of them is present, whatever its value, so a copied development variable cannot reach a live process.
LOCAL_ONLY_VARIABLE = re.compile(r"KOLOVIBE_LOCAL_[A-Z0-9_]+")
INLINE_CREDENTIALS = frozenset({
    "DJANGO_SECRET_KEY", "KOLOVIBE_RABBITMQ_URL", "KOLOVIBE_SMTP_USER", "KOLOVIBE_SMTP_PASSWORD",
    "KOLOVIBE_CALLER_GATEWAY_KEY", "KOLOVIBE_CALLER_MODERATION_KEY", "KOLOVIBE_GATEWAY_OUTBOUND_KEY",
    "KOLOVIBE_MODERATION_OUTBOUND_KEY",
})
# Money and advertising stay closed in production (mandate: no live payments, ad charging or payouts). These services
# may carry no capability, and these settings switches must stay off; event checkout takes payment, so Events is here.
MONEY_AND_ADVERTISING_SERVICES = ("finance", "advertising", "events")
MONEY_AND_ADVERTISING_SWITCHES = ("LOCAL_FINANCE_ENABLED", "LOCAL_ADVERTISING_ENABLED", "LOCAL_EVENTS_ENABLED")


def deployed(environment):
    return environment in DEPLOYED_ENVIRONMENTS


def django_secret_key(environment):
    """The service's Django key, from its owner-only secret file; production needs at least 50 characters."""
    value = secret("DJANGO_SECRET_KEY_FILE")
    if environment == "production" and len(value) < PRODUCTION_SECRET_KEY_MINIMUM:
        raise RuntimeError("Production requires a DJANGO_SECRET_KEY_FILE of at least 50 characters")
    return value


def production_guard(environ=None):
    """Refuse local-only flags and inline credentials before any production setting is read."""
    environ = os.environ if environ is None else environ
    refused = sorted(name for name in environ if LOCAL_ONLY_VARIABLE.fullmatch(name) or name in INLINE_CREDENTIALS)
    if refused:
        raise RuntimeError("Production refuses local-only or inline-credential settings: " + ", ".join(refused))


def production_closed(settings, caps):
    """After the capability policy ran: no money or advertising capability or switch may be open in production."""
    from . import capabilities as policy

    # E-09: the only capability these services may carry is `privacy_erasure`, which opens no route and runs only a
    # worker that accepts Identity's erasure and export requests (and its reply dispatcher).
    allowed = frozenset(policy.WORKER_CAPABILITIES)
    if any(policy.APPLICABLE.get(name, frozenset()) - allowed for name in MONEY_AND_ADVERTISING_SERVICES):
        raise RuntimeError("Production keeps money and advertising capabilities closed")
    if settings["KOLOVIBE_SERVICE_NAME"] in MONEY_AND_ADVERTISING_SERVICES and caps - allowed:
        raise RuntimeError("Production keeps money and advertising capabilities closed")
    if any(settings.get(name) for name in MONEY_AND_ADVERTISING_SWITCHES):
        raise RuntimeError("Production keeps money and advertising capabilities closed")


AMQPS_PORTS = (None, 5671)

# (settings switch, capability) per service: the same switches local development drives from its own flags.
FEATURE_SWITCHES = {
    "content": (("LOCAL_MEDIA_ENABLED", "media"), ("LOCAL_MODERATION_ENABLED", "moderation")),
    "engagement": (("LOCAL_POINTS_ENABLED", "points"),),
    "points": (("LOCAL_POINTS_ENABLED", "points"),),
    "moderation": (("LOCAL_MODERATION_ENABLED", "moderation"),),
    "gateway": (("LOCAL_MEDIA_ENABLED", "media"), ("LOCAL_MODERATION_ENABLED", "moderation"),
                ("LOCAL_POINTS_ENABLED", "points"), ("LOCAL_BUSINESS_ENABLED", "business")),
}


def broker_url():
    """The authenticated AMQPS broker URI, read from an owner-only secret file, never from the environment.

    The vhost may be percent-encoded: the live broker's vhost is named `/kolovibe`, written `/%2Fkolovibe` in the URI.
    A URI carries the broker credential, so a plain `KOLOVIBE_RABBITMQ_URL` variable (visible in
    `docker service inspect`) is refused in staging.
    """
    from urllib.parse import urlsplit

    if os.environ.get("KOLOVIBE_RABBITMQ_URL"):
        raise RuntimeError("The broker URI must come from KOLOVIBE_RABBITMQ_URL_FILE, not the environment")
    value = file_value("KOLOVIBE_RABBITMQ_URL_FILE", private=True)
    try:
        uri = urlsplit(value)
        valid = (uri.scheme == "amqps" and uri.hostname and uri.username and uri.password
                 and uri.port in AMQPS_PORTS and re.fullmatch(r"(?:/(?:[A-Za-z0-9_.-]|%2[Ff]){1,64})?", uri.path)
                 and not uri.query and not uri.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError("Invalid broker URI secret")
    return value


def broker_ca():
    """The CA file that must verify the broker's certificate (explicit; no system-store fallback)."""
    path = required("KOLOVIBE_RABBITMQ_CA_FILE")
    try:
        ssl.create_default_context(cafile=path)
    except (OSError, ssl.SSLError):
        raise RuntimeError("Invalid broker CA") from None
    return path


def r2_configuration():
    """Validated private-bucket settings: identifiers from the environment, keys only from secret files."""
    account, bucket = os.environ.get("KOLOVIBE_R2_ACCOUNT_ID", ""), os.environ.get("KOLOVIBE_R2_MEDIA_BUCKET", "")
    if not re.fullmatch(r"[0-9a-f]{32}", account) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
        raise RuntimeError("Invalid R2 account or bucket identifier")
    for name in ("KOLOVIBE_R2_ACCESS_KEY_FILE", "KOLOVIBE_R2_SECRET_KEY_FILE"):
        value = file_value(name, private=True)
        if len(value) < 16 or any(character.isspace() for character in value):
            raise RuntimeError("Invalid R2 credential")
    proxy = os.environ.get("KOLOVIBE_R2_HTTPS_PROXY", "")
    try:
        from urllib.parse import urlsplit
        url = urlsplit(proxy)
        valid = (url.scheme == "http" and url.hostname and url.port and "@" not in url.netloc
                 and re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", url.hostname)
                 and url.path in ("", "/") and not url.query and not url.fragment and not set("?#") & set(proxy))
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError("R2 access requires KOLOVIBE_R2_HTTPS_PROXY as a plain http://host:port proxy origin")
    return account, bucket


def json_file(name, *, private=False):
    try:
        value = json.loads(file_value(name, private=private))
    except ValueError:
        raise RuntimeError(f"Invalid staging JSON: {name}") from None
    if not isinstance(value, dict):
        raise RuntimeError(f"Staging configuration must be an object: {name}")
    return value


SES_HOST = re.compile(r"email-smtp\.[a-z]{2}(?:-[a-z]+)+-[0-9]\.amazonaws\.com")
SES_PORTS = (587, 2587)


def ses_transport(host, port, ca_file, configuration_set):
    """DEC-P2-27 O10: Amazon SES through its SMTP endpoint, STARTTLS on a submission port, public trust only."""
    if not SES_HOST.fullmatch(host) or port not in SES_PORTS:
        raise RuntimeError("SES needs its regional SMTP endpoint on port 587 or 2587")
    if ca_file:
        raise RuntimeError("SES uses public certificate trust; a private CA file is refused")
    if configuration_set and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", configuration_set):
        raise RuntimeError("Invalid SES configuration set name")


def configure(settings):
    from urllib.parse import urlsplit

    service = settings["KOLOVIBE_SERVICE_NAME"]
    production = "production" in (settings.get("ENVIRONMENT"), os.environ.get("KOLOVIBE_ENV"))
    if production:
        production_guard()
    if required("KOLOVIBE_SERVICE_NAME") != service:
        raise RuntimeError("Staging service identity does not match its image")
    if os.environ.get("DJANGO_DEBUG", "0") != "0":
        raise RuntimeError("DEBUG is forbidden in staging")
    hosts = required("KOLOVIBE_ALLOWED_HOSTS").split(",")
    if any(not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", host)
           or host in ("localhost", "testserver") for host in hosts):
        raise RuntimeError("Staging requires exact approved hostnames")
    database = settings["DATABASES"]["default"]
    if database["ENGINE"] != "django.db.backends.postgresql":
        raise RuntimeError("Staging requires TLS PostgreSQL; SQLite is forbidden")
    file_value("KOLOVIBE_DB_PASSWORD_FILE", private=True)
    database["OPTIONS"]["connect_timeout"] = 3
    database["OPTIONS"]["options"] += " -c statement_timeout=2000"
    for name in ("KOLOVIBE_DB_SSLROOTCERT", "KOLOVIBE_INTERNAL_CA_FILE"):
        try:
            ssl.create_default_context(cafile=required(name))
        except (OSError, ssl.SSLError):
            raise RuntimeError(f"Invalid staging CA: {name}") from None
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    file_value("KOLOVIBE_TLS_KEY_FILE", private=True)
    try:
        context.load_cert_chain(required("KOLOVIBE_TLS_CERT_FILE"),
                                required("KOLOVIBE_TLS_KEY_FILE"))
    except (OSError, ssl.SSLError):
        raise RuntimeError("Invalid staging server certificate/key") from None
    callers = json_file("KOLOVIBE_CALLER_KEYS_FILE", private=True)
    if any(name not in SERVICES or not isinstance(key, str) or len(key) < 32
           for name, key in callers.items()):
        raise RuntimeError("Invalid staging caller credentials")
    if service == "audit" and (set(callers) - {"identity", "moderation", "creators", "content", "points", "gateway"}
                               or len(set(callers.values())) != len(callers)):
        raise RuntimeError("Audit producers require distinct caller credentials")
    callers_have_gateway = "gateway" in callers
    settings["STAGING_PROBE_TOKEN"] = secret("KOLOVIBE_PROBE_TOKEN_FILE")
    enabled = os.environ.get("KOLOVIBE_STAGING_ACCOUNTS", "0")
    if enabled not in ("0", "1"):
        raise RuntimeError("Invalid staging account capability")
    accounts = enabled == "1"
    settings["STAGING_ACCOUNTS"] = accounts
    privileged = os.environ.get("KOLOVIBE_STAGING_PRIVILEGED", "0")
    if privileged not in ("0", "1"):
        raise RuntimeError("Invalid privileged capability")
    settings["STAGING_PRIVILEGED"] = privileged == "1"
    from . import capabilities as policy
    caps = policy.parse(os.environ.get("KOLOVIBE_STAGING_CAPABILITIES"))
    policy.check(service, caps, accounts=accounts, privileged=privileged == "1")
    settings["STAGING_CAPABILITIES"] = caps
    # The services gate their routes and workers on these switches. Outside local development they are
    # never read from the environment: only the approved capability set can turn them on.
    for switch, capability in FEATURE_SWITCHES.get(service, ()):
        settings[switch] = capability in caps
    if production:
        production_closed(settings, caps)
    if (service in ("identity", "content", "creators") or caps and service in (
            "business", "engagement", "points", "moderation")
            ) and not callers_have_gateway:
        raise RuntimeError("Staging peer requires an approved gateway credential")
    if privileged == "1" and (not accounts or service not in ("gateway", "identity")):
        raise RuntimeError("Privileged capability requires approved account services")
    creator_onboarding = os.environ.get("KOLOVIBE_STAGING_CREATOR_ONBOARDING", "0")
    if creator_onboarding not in ("0", "1"):
        raise RuntimeError("Invalid staging creator onboarding capability")
    settings["STAGING_CREATOR_ONBOARDING"] = creator_onboarding == "1"
    if creator_onboarding == "1" and (
        service not in ("gateway", "creators") or service == "gateway" and privileged != "1"
    ):
        raise RuntimeError("Creator onboarding requires the approved creator service and an MFA-enabled gateway")
    if accounts:
        if service not in ("gateway", "identity"):
            raise RuntimeError("Account capability belongs only to gateway/identity")
        approvals = json_file("KOLOVIBE_ACCOUNT_APPROVAL_FILE")
        if any(not isinstance(approvals.get(name), str) or not approvals[name].strip()
               for name in ("identity", "smtp", "credentials", "transport")):
            raise RuntimeError("Staging accounts require recorded approval references")
        if service == "identity":
            from django.core.validators import validate_email
            from django.core.exceptions import ValidationError
            try:
                port = int(required("KOLOVIBE_SMTP_PORT"))
                validate_email(required("KOLOVIBE_FROM_EMAIL"))
                if not 1 <= port <= 65535:
                    raise ValueError("Invalid SMTP port")
                host = required("KOLOVIBE_SMTP_HOST")
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host):
                    raise ValueError("Invalid SMTP host")
            except (ValueError, ValidationError):
                raise RuntimeError("Invalid approved SMTP port/from address") from None
            backend = "service.mail.VerifiedSMTPBackend"
            if os.environ.get("KOLOVIBE_EMAIL_PROVIDER", "smtp") == "ses":
                ses_transport(host, port, os.environ.get("KOLOVIBE_SMTP_CA_FILE", ""),
                              os.environ.get("KOLOVIBE_SES_CONFIGURATION_SET", ""))
                backend = "service.mail.SesSMTPBackend"
            elif os.environ.get("KOLOVIBE_EMAIL_PROVIDER", "smtp") != "smtp":
                raise RuntimeError("Unknown email provider")
            settings.update(
                EMAIL_HOST=host,
                EMAIL_PORT=port,
                EMAIL_HOST_USER=file_value("KOLOVIBE_SMTP_USER_FILE", private=True),
                EMAIL_HOST_PASSWORD=file_value("KOLOVIBE_SMTP_PASSWORD_FILE", private=True),
                DEFAULT_FROM_EMAIL=required("KOLOVIBE_FROM_EMAIL"),
                EMAIL_TIMEOUT=5,
                EMAIL_BACKEND=backend,
                EMAIL_USE_TLS=True, EMAIL_USE_SSL=False,
            )
            if os.environ.get("KOLOVIBE_SMTP_CA_FILE"):
                try:
                    ssl.create_default_context(cafile=required("KOLOVIBE_SMTP_CA_FILE"))
                except (OSError, ssl.SSLError):
                    raise RuntimeError("Invalid SMTP trust configuration") from None
        if privileged == "1":
            if any(not isinstance(approvals.get(name), str) or not approvals[name].strip()
                   for name in ("mfa", "audit")):
                raise RuntimeError("Privileged sessions require MFA/audit approval references")
            if service == "identity":
                from cryptography.fernet import Fernet
                try:
                    Fernet(file_value("KOLOVIBE_MFA_ENCRYPTION_KEY_FILE", private=True).encode())
                except ValueError:
                    raise RuntimeError("Invalid MFA encryption credential") from None
                secret("KOLOVIBE_OUTBOUND_KEY_FILE")
                audit_peers = json_file("KOLOVIBE_TRUSTED_PEERS_FILE")
                # D-11: Audit plus exactly the peers Identity's own capabilities call (notifications: Engagement).
                if set(audit_peers) != policy.trusted_peers(service, caps, accounts=accounts, privileged=True):
                    raise RuntimeError("Identity requires the approved audit destination")
                if not isinstance(audit_peers["audit"], str):
                    raise RuntimeError("Invalid audit destination")
                try:
                    audit_url = urlsplit(audit_peers["audit"])
                    audit_url.port
                except ValueError:
                    raise RuntimeError("Invalid audit destination") from None
                if (audit_url.scheme != "https" or not audit_url.hostname or audit_url.username
                        or audit_url.password or audit_url.path not in ("", "/")
                        or audit_url.query or audit_url.fragment):
                    raise RuntimeError("Identity audit destination must use verified HTTPS")
    if service == "gateway":
        secret("KOLOVIBE_OUTBOUND_KEY_FILE")
        peers = json_file("KOLOVIBE_TRUSTED_PEERS_FILE")
        expected = policy.gateway_peers(caps, accounts)
        if set(peers) != expected:
            raise RuntimeError("Staging peers must match the enabled capabilities")
        for origin in peers.values():
            if not isinstance(origin, str):
                raise RuntimeError("Invalid staging peer origin")
            try:
                url = urlsplit(origin)
                url.port
            except ValueError:
                raise RuntimeError("Invalid staging peer origin") from None
            if (url.scheme != "https" or not url.hostname or url.username
                    or url.password or url.path not in ("", "/")
                    or url.query or url.fragment):
                raise RuntimeError("Staging peers require canonical HTTPS origins")
    wanted = set() if service == "gateway" else policy.trusted_peers(service, caps, accounts=accounts,
                                                                     privileged=privileged == "1")
    if wanted:
        secret("KOLOVIBE_OUTBOUND_KEY_FILE")
        receiver_peers = json_file("KOLOVIBE_TRUSTED_PEERS_FILE")
        if set(receiver_peers) != wanted:
            raise RuntimeError("Staging peers must match the enabled capabilities")
        for origin in receiver_peers.values():
            try:
                url = urlsplit(origin) if isinstance(origin, str) else None
                url.port
            except (ValueError, AttributeError):
                raise RuntimeError("Invalid staging peer origin") from None
            if (url.scheme != "https" or not url.hostname or url.username or url.password
                    or url.path not in ("", "/") or url.query or url.fragment):
                raise RuntimeError("Staging peers require canonical HTTPS origins")
    if service == "content" and "media" in caps:
        r2_configuration()
        broker_url()
        broker_ca()
    if service in ("engagement", "points") and "points" in caps:
        broker_url()
        broker_ca()
    settings.update(
        DEBUG=False, ALLOWED_HOSTS=hosts, ROOT_URLCONF="staging_runtime.urls",
        SECURE_SSL_REDIRECT=True, SECURE_HSTS_SECONDS=3600,
        SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True,
        SECURE_CONTENT_TYPE_NOSNIFF=True, X_FRAME_OPTIONS="DENY",
        DATA_UPLOAD_MAX_MEMORY_SIZE=8192,
    )
    # Cookie-free APIs use bearer/HMAC auth; web CSRF stays in the web app.
    # A restricted pilot must not claim domain-wide HSTS/preload approval.
    settings["SILENCED_SYSTEM_CHECKS"] = ["security.W003", "security.W005", "security.W021"]
    # #145: redacted JSON logs on stdout with request correlation (platform and retention are OD-08).
    from . import telemetry
    settings["LOGGING"] = telemetry.logging_config(service)
    settings["KOLOVIBE_CORRELATION_HEADERS"] = telemetry.outbound_headers
    settings["MIDDLEWARE"] = [
        "staging_runtime.telemetry.RequestTelemetryMiddleware",
        "staging_runtime.middleware.ApiSecurityHeadersMiddleware",
        "staging_runtime.middleware.RestrictedStagingMiddleware",
        *settings["MIDDLEWARE"],
        "django.middleware.clickjacking.XFrameOptionsMiddleware",
    ]


def database_options(schema):
    """libpq options for a service's database connection: its schema and, for the migration job only, its owner role.

    The running service never sets KOLOVIBE_DB_MIGRATION_ROLE, so it stays the unprivileged runtime role. The migration
    login sets it to kolovibe_<schema> so that every table, sequence and trigger it creates is owned by that role and
    not by a login (D11-002). Only the schema's own owner role is accepted; the value is never passed through.
    """
    options = "-c search_path=" + schema
    role = os.environ.get("KOLOVIBE_DB_MIGRATION_ROLE", "")
    if role:
        if schema not in SERVICES or role != "kolovibe_" + schema:
            raise RuntimeError("Invalid migration role for this service")
        options += " -c role=" + role
    return options
