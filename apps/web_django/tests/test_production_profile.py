"""B-1 and WC-09: the console's reviewed production profile (shared fixture: services/staging_runtime/tests/production_profile.py)."""
import secrets
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import TestCase

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services"))
from staging_runtime.tests import production_profile as profile_testing  # noqa: E402

WEB = ROOT / "apps/web_django"


class ConsoleProductionProfileTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.directory = Path(tempfile.mkdtemp(prefix="kolovibe-console-production-"))
        cls.addClassCleanup(shutil.rmtree, cls.directory, True)
        cert, _ = profile_testing.certificate(cls.directory)
        secret = lambda name, value: profile_testing.owner_only(cls.directory / name, value)  # noqa: E731
        cls.host = "console-" + secrets.token_hex(4) + ".example.test"
        cls.database = {"KOLOVIBE_WEB_DB_NAME": "db_" + secrets.token_hex(6),
                        "KOLOVIBE_WEB_DB_HOST": "db-" + secrets.token_hex(6),
                        "KOLOVIBE_WEB_DB_USER": "role_" + secrets.token_hex(6)}
        cls.base = {
            "KOLOVIBE_ENV": "production", "KOLOVIBE_GATEWAY_URL": "https://gateway-" + secrets.token_hex(4) + ":8000",
            "KOLOVIBE_WEB_SECRET_KEY_FILE": secret("web_django_key", secrets.token_urlsafe(64)),
            "KOLOVIBE_WEB_TOKEN_KEY_FILE": secret("web_token_key", Fernet.generate_key().decode()),
            "KOLOVIBE_WEB_DB_PASSWORD_FILE": secret("web_db_password", secrets.token_urlsafe(32)),
            "KOLOVIBE_WEB_DB_CA_FILE": str(cert), "KOLOVIBE_WEB_GATEWAY_CA_FILE": str(cert),
            "KOLOVIBE_WEB_ALLOWED_HOSTS": cls.host, **cls.database,
        }

    def load(self, *cases):
        return profile_testing.load_settings("web.settings", WEB, (WEB,), self.base, list(cases))

    def assertRefused(self, *cases):
        for case, result in zip(cases, self.load(*cases)):
            with self.subTest(case=sorted(case)):
                self.assertIn("error", result, "production console accepted an unsafe configuration")

    def test_production_reuses_staging_hardening_with_nothing_hard_coded(self):
        (result,) = self.load({})
        self.assertNotIn("error", result, result.get("error"))
        values = result["settings"]
        self.assertFalse(values["DEBUG"])
        self.assertEqual(values["ALLOWED_HOSTS"], [self.host])
        self.assertEqual(values["CSRF_TRUSTED_ORIGINS"], ["https://" + self.host])
        self.assertTrue(values["SECURE_SSL_REDIRECT"] and values["SESSION_COOKIE_SECURE"] and values["CSRF_COOKIE_SECURE"])
        self.assertGreater(values["SECURE_HSTS_SECONDS"], 0)
        self.assertEqual(values["SSLMODE"], "verify-full")
        self.assertEqual((values["NAME"], values["HOST"], values["USER"]),
                         tuple(self.database[name] for name in ("KOLOVIBE_WEB_DB_NAME", "KOLOVIBE_WEB_DB_HOST",
                                                                 "KOLOVIBE_WEB_DB_USER")))
        settings_text = (WEB / "web/settings.py").read_text()
        production_block = settings_text[settings_text.index('if ENVIRONMENT == "production":\n    # D-02'):
                                         settings_text.index('elif ENVIRONMENT == "staging":\n    DATABASES')]
        self.assertNotIn("kolovibe_staging", production_block)
        self.assertNotIn("kolovibe-postgres", production_block)

    def test_production_fails_closed_on_missing_configuration_or_secrets(self):
        names = ("KOLOVIBE_WEB_SECRET_KEY_FILE", "KOLOVIBE_WEB_TOKEN_KEY_FILE", "KOLOVIBE_WEB_DB_PASSWORD_FILE",
                 "KOLOVIBE_WEB_DB_CA_FILE", "KOLOVIBE_WEB_GATEWAY_CA_FILE", "KOLOVIBE_WEB_ALLOWED_HOSTS",
                 "KOLOVIBE_WEB_DB_NAME", "KOLOVIBE_WEB_DB_HOST", "KOLOVIBE_WEB_DB_USER", "KOLOVIBE_GATEWAY_URL")
        self.assertRefused(*({name: None} for name in names))
        readable = profile_testing.owner_only(self.directory / "readable", secrets.token_urlsafe(64), mode=0o644)
        self.assertRefused({"KOLOVIBE_WEB_SECRET_KEY_FILE": readable},
                           {"KOLOVIBE_WEB_DB_CA_FILE": str(self.directory / "missing-ca")})

    def test_WC_09_deployed_secret_key_needs_fifty_characters(self):
        short = profile_testing.owner_only(self.directory / "short", "k" + secrets.token_hex(24))  # 49 characters
        self.assertRefused({"KOLOVIBE_WEB_SECRET_KEY_FILE": short})
        enough = profile_testing.owner_only(self.directory / "enough", "k" + secrets.token_hex(25))  # 51 characters
        (result,) = self.load({"KOLOVIBE_WEB_SECRET_KEY_FILE": enough})
        self.assertNotIn("error", result, result.get("error"))
        self.assertIn("SECRET_KEY_MINIMUM = 50 if DEPLOYED else 32", (WEB / "web/settings.py").read_text())

    def test_D_02_only_the_migration_job_acts_as_the_web_schema_owner_role(self):
        (running, migrating) = self.load({}, {"KOLOVIBE_WEB_DB_MIGRATION_ROLE": "kolovibe_web"})
        self.assertEqual(running["settings"]["DB_OPTIONS"], "-c search_path=web")
        self.assertEqual(migrating["settings"]["DB_OPTIONS"], "-c search_path=web -c role=kolovibe_web")
        self.assertRefused({"KOLOVIBE_WEB_DB_MIGRATION_ROLE": "kolovibe_identity"},
                           {"KOLOVIBE_WEB_DB_MIGRATION_ROLE": "kolovibe_web -c role=postgres"})

    def test_production_refuses_local_flags_inline_keys_bad_hosts_and_plain_gateway(self):
        self.assertRefused({"KOLOVIBE_LOCAL_FINANCE_ENABLED": "1"}, {"DJANGO_SECRET_KEY": secrets.token_urlsafe(64)},
                           {"KOLOVIBE_WEB_ALLOWED_HOSTS": "*"}, {"KOLOVIBE_WEB_ALLOWED_HOSTS": "testserver"},
                           {"KOLOVIBE_WEB_ALLOWED_HOSTS": "192.0.2.10"},
                           {"KOLOVIBE_WEB_ALLOWED_HOSTS": self.host + ",*.example.test"},
                           {"KOLOVIBE_GATEWAY_URL": "http://gateway:8000"},
                           {"KOLOVIBE_GATEWAY_URL": "https://gateway:8000/api"})

    def test_django_deployment_check_passes_under_the_production_profile(self):
        # The only findings are the two deliberate HSTS choices: subdomains of the console's apex and preload stay off
        # until the owner confirms every subdomain is HTTPS-only (settings comment; owner input, not silenced here).
        result = profile_testing.run_manage(WEB, (WEB,), self.base, "check", "--deploy", "--fail-level", "ERROR")
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])
        report = result.stdout + result.stderr
        self.assertIn("System check identified 2 issues", report)
        self.assertEqual(sorted(set(__import__("re").findall(r"security\.[EW]\d{3}", report))),
                         ["security.W005", "security.W021"])
