"""Test support only, never imported at runtime: the reviewed production profile (B-1), exercised per service.

Every service's `tests/test_production_profile.py` subclasses `ProductionProfileCase` and names its service; the
console reuses `certificate`, `owner_only` and `load_settings`. Each case imports the settings in a fresh interpreter
with a scrubbed environment (the test runner's own local profile, `DJANGO_SECRET_KEY` included, must not leak in) and
dummy secret files in a temporary directory. The fixture values are random: they prove nothing is hard-coded, and
none of them is a real host, database or credential.
"""

import datetime
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest

SERVICES_ROOT = Path(__file__).resolve().parents[2]
PRESERVED = ("PATH", "HOME", "LANG", "LC_ALL", "SYSTEMROOT", "TMPDIR", "VIRTUAL_ENV")
# Runs in the child: imports the settings module once per case and prints what each case produced.
DRIVER = r"""
import importlib, json, os, sys
module, cases = sys.argv[1], json.loads(sys.stdin.read())
base = dict(os.environ)
results = []
for case in cases:
    os.environ.clear()
    os.environ.update(base)
    for name, value in case.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    sys.modules.pop(module, None)
    try:
        settings = importlib.import_module(module)
    except Exception as error:  # the refusal is the result under test
        results.append({"error": type(error).__name__ + ": " + str(error)})
        continue
    default = settings.DATABASES["default"]
    results.append({"settings": {
        "DEBUG": settings.DEBUG, "ALLOWED_HOSTS": list(settings.ALLOWED_HOSTS),
        "SECRET_KEY_LENGTH": len(settings.SECRET_KEY),
        "SECURE_SSL_REDIRECT": settings.SECURE_SSL_REDIRECT, "SECURE_HSTS_SECONDS": settings.SECURE_HSTS_SECONDS,
        "SESSION_COOKIE_SECURE": settings.SESSION_COOKIE_SECURE, "CSRF_COOKIE_SECURE": settings.CSRF_COOKIE_SECURE,
        "CSRF_TRUSTED_ORIGINS": list(getattr(settings, "CSRF_TRUSTED_ORIGINS", [])),
        "ENGINE": default["ENGINE"], "NAME": str(default["NAME"]), "HOST": default.get("HOST"),
        "USER": default.get("USER"), "PORT": default.get("PORT"), "SSLMODE": default.get("OPTIONS", {}).get("sslmode"),
        "DB_OPTIONS": default.get("OPTIONS", {}).get("options"),
        "CAPABILITIES": sorted(getattr(settings, "STAGING_CAPABILITIES", ())),
        "SWITCHES_ON": sorted(name for name in dir(settings)
                              if name.startswith("LOCAL_") and name.endswith("_ENABLED") and getattr(settings, name)),
    }})
print(json.dumps(results))
"""


def certificate(directory):
    """A one-day self-signed CA certificate and its key, written to `directory` (TLS fixture only)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fixture")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = Path(directory) / "cert.pem", Path(directory) / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    owner_only(key_path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()).decode(), mode=0o600)
    return cert_path, key_path


def owner_only(path, text, *, mode=0o400):
    """Write a throwaway test secret that is owner-only from the moment it exists (no world-readable window)."""
    path = Path(path)
    if path.exists():
        path.unlink()
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(text)
    path.chmod(mode)
    return str(path)


def scrubbed_environment(pythonpath):
    environment = {name: os.environ[name] for name in PRESERVED if name in os.environ}
    environment["PYTHONPATH"] = os.pathsep.join(str(path) for path in pythonpath)
    return environment


def load_settings(module, cwd, pythonpath, base, cases):
    """Import `module` under `base` changed by each case (None removes a variable); one result per case."""
    environment = dict(scrubbed_environment(pythonpath), **base)
    result = subprocess.run([sys.executable, "-c", DRIVER, module], input=json.dumps(cases), cwd=cwd,
                            env=environment, capture_output=True, text=True, timeout=120, check=False)
    if result.returncode != 0:
        raise AssertionError(result.stderr[-4000:])
    return json.loads(result.stdout.strip().splitlines()[-1])


def run_manage(cwd, pythonpath, base, *arguments):
    environment = dict(scrubbed_environment(pythonpath), **base)
    return subprocess.run([sys.executable, "manage.py", *arguments], cwd=cwd, env=environment,
                          capture_output=True, text=True, timeout=120, check=False)


class ProductionProfileCase(unittest.TestCase):
    """The reviewed production profile for one service; subclasses set SERVICE."""

    SERVICE = None
    SECRET_VARIABLES = ("DJANGO_SECRET_KEY_FILE", "KOLOVIBE_DB_PASSWORD_FILE", "KOLOVIBE_TLS_KEY_FILE",
                        "KOLOVIBE_TLS_CERT_FILE", "KOLOVIBE_CALLER_KEYS_FILE", "KOLOVIBE_PROBE_TOKEN_FILE",
                        "KOLOVIBE_DB_SSLROOTCERT", "KOLOVIBE_INTERNAL_CA_FILE")

    @classmethod
    def setUpClass(cls):
        if cls.SERVICE is None:
            raise unittest.SkipTest("abstract production profile case")
        super().setUpClass()
        cls.directory = Path(tempfile.mkdtemp(prefix="kolovibe-production-profile-"))
        cls.addClassCleanup(lambda: __import__("shutil").rmtree(cls.directory, ignore_errors=True))
        cert, key = certificate(cls.directory)
        secret = lambda name, value: owner_only(cls.directory / name, value, mode=0o600)  # noqa: E731
        cls.secret_key = secrets.token_urlsafe(64)
        cls.database = {"KOLOVIBE_DB_NAME": "db_" + secrets.token_hex(6), "KOLOVIBE_DB_HOST": "db-" + secrets.token_hex(6),
                        "KOLOVIBE_DB_USER": "role_" + secrets.token_hex(6), "KOLOVIBE_DB_PORT": "6543"}
        cls.base = {
            "KOLOVIBE_ENV": "production", "DJANGO_DEBUG": "0", "KOLOVIBE_SERVICE_NAME": cls.SERVICE,
            "KOLOVIBE_ALLOWED_HOSTS": cls.SERVICE, "DJANGO_SECRET_KEY_FILE": secret("django_key", cls.secret_key),
            **cls.database,
            "KOLOVIBE_DB_PASSWORD_FILE": secret("db_password", secrets.token_urlsafe(32)),
            "KOLOVIBE_DB_SSLROOTCERT": str(cert), "KOLOVIBE_INTERNAL_CA_FILE": str(cert),
            "KOLOVIBE_TLS_CERT_FILE": str(cert), "KOLOVIBE_TLS_KEY_FILE": str(key),
            "KOLOVIBE_CALLER_KEYS_FILE": secret("caller_keys", json.dumps({"gateway": secrets.token_urlsafe(48)})),
            "KOLOVIBE_PROBE_TOKEN_FILE": secret("probe_token", secrets.token_urlsafe(48)),
        }
        if cls.SERVICE == "gateway":
            # With no capability and accounts off the Gateway reaches exactly Content and Creators (capabilities.py).
            cls.base["KOLOVIBE_OUTBOUND_KEY_FILE"] = secret("outbound_key", secrets.token_urlsafe(48))
            cls.base["KOLOVIBE_TRUSTED_PEERS_FILE"] = secret("trusted_peers", json.dumps(
                {"content": "https://content:8000", "creators": "https://creators:8000"}))
        cls.cwd = SERVICES_ROOT / cls.SERVICE
        cls.pythonpath = (SERVICES_ROOT, cls.cwd)

    def load(self, *cases):
        return load_settings("service.settings", self.cwd, self.pythonpath, self.base, list(cases))

    def assertRefused(self, *cases, pattern=None):
        for case, result in zip(cases, self.load(*cases)):
            with self.subTest(case=sorted(case)):
                self.assertIn("error", result, "production accepted an unsafe configuration")
                if pattern:
                    self.assertRegex(result["error"], pattern)

    def test_production_profile_reuses_staging_hardening_with_values_from_configuration(self):
        (result,) = self.load({})
        self.assertNotIn("error", result, result.get("error"))
        values = result["settings"]
        self.assertFalse(values["DEBUG"])
        self.assertEqual(values["ALLOWED_HOSTS"], [self.SERVICE])
        self.assertGreaterEqual(values["SECRET_KEY_LENGTH"], 50)
        self.assertTrue(values["SECURE_SSL_REDIRECT"])
        self.assertGreater(values["SECURE_HSTS_SECONDS"], 0)
        self.assertTrue(values["SESSION_COOKIE_SECURE"] and values["CSRF_COOKIE_SECURE"])
        self.assertEqual(values["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(values["SSLMODE"], "verify-full")
        self.assertEqual((values["NAME"], values["HOST"], values["USER"], values["PORT"]),
                         tuple(self.database[name] for name in ("KOLOVIBE_DB_NAME", "KOLOVIBE_DB_HOST",
                                                                 "KOLOVIBE_DB_USER", "KOLOVIBE_DB_PORT")))
        # Nothing is open by default, and no money or advertising switch can be on.
        self.assertEqual(values["CAPABILITIES"], [])
        self.assertEqual(values["SWITCHES_ON"], [])

    def test_production_fails_closed_on_a_missing_or_weak_secret(self):
        self.assertRefused(*({name: None} for name in self.SECRET_VARIABLES))
        self.assertRefused({"KOLOVIBE_DB_PASSWORD_FILE": str(self.directory / "missing")},
                           {"DJANGO_SECRET_KEY_FILE": owner_only(self.directory / "short_key",
                                                                 secrets.token_urlsafe(30), mode=0o600)})
        world_readable = owner_only(self.directory / "readable_key", secrets.token_urlsafe(64), mode=0o644)
        self.assertRefused({"DJANGO_SECRET_KEY_FILE": world_readable}, pattern="owner-only")

    def test_production_refuses_local_only_flags_and_inline_credentials(self):
        self.assertRefused({"KOLOVIBE_LOCAL_FINANCE_ENABLED": "1"}, {"KOLOVIBE_LOCAL_ADVERTISING_ENABLED": "0"},
                           {"KOLOVIBE_LOCAL_EVENTS_ENABLED": "1"}, {"DJANGO_SECRET_KEY": secrets.token_urlsafe(64)},
                           {"KOLOVIBE_RABBITMQ_URL": "amqps://fixture"}, pattern="local-only or inline-credential")

    def test_production_refuses_debug_sqlite_wildcard_hosts_and_a_foreign_identity(self):
        self.assertRefused({"DJANGO_DEBUG": "1"}, {"KOLOVIBE_ALLOWED_HOSTS": "*"},
                           {"KOLOVIBE_ALLOWED_HOSTS": "testserver"}, {"KOLOVIBE_ALLOWED_HOSTS": None},
                           {"KOLOVIBE_SERVICE_NAME": "gateway" if self.SERVICE != "gateway" else "identity"},
                           {name: None for name in ("KOLOVIBE_DB_NAME", "KOLOVIBE_DB_HOST", "KOLOVIBE_DB_USER",
                                                    "KOLOVIBE_DB_PASSWORD_FILE", "KOLOVIBE_DB_SSLROOTCERT")})

    def test_production_keeps_every_money_and_advertising_capability_closed(self):
        # No capability is applicable to Finance, Advertising or Events, so naming any of them stops the service.
        for capability in ("account_management", "business", "media"):
            if capability not in self.applicable():
                self.assertRefused({"KOLOVIBE_STAGING_CAPABILITIES": capability})

    def applicable(self):
        sys.path.insert(0, str(SERVICES_ROOT))
        try:
            from staging_runtime import capabilities
        finally:
            sys.path.remove(str(SERVICES_ROOT))
        return capabilities.APPLICABLE[self.SERVICE]

    def test_django_deployment_check_passes_under_the_production_profile(self):
        result = run_manage(self.cwd, self.pythonpath, self.base, "check", "--deploy", "--fail-level", "WARNING")
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])
        self.assertIn("System check identified no issues", result.stdout)
