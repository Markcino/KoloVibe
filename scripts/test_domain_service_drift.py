"""Keep the dispatcher and validation code of the membership-scoped domain services identical (DRY by test).

Events and Advertising own separate data and deploy separately, so each carries its own copy of the dispatcher,
validation, error, throttle and step-up modules (the repository's service-identity precedent). This test fails
the build if a fix lands in one copy only. Domain words are normalised before comparing.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {"events": ("Events", "organizer", "organizers"), "advertising": ("Advertising", "advertiser", "advertisers")}
SHARED = ("api.py", "validation.py", "errors.py", "throttle.py", "step_up.py", "verification.py")


def normalised(service, name):
    label, singular, plural = SERVICES[service]
    text = (ROOT / "services" / service / "service" / name).read_text()
    text = re.sub(r"^from \. import .*  # noqa: E402,F401  \(registers the operations\)$", "", text, flags=re.M)
    text = text.replace(f'"{service}.', '"domain.')  # audit kinds carry the service name
    text = text.replace(singular.capitalize(), "Unit")
    return text.replace(label, "DOMAIN").replace(plural, "units").replace(singular, "unit")


class DomainServiceDriftTests(unittest.TestCase):
    def test_shared_modules_are_identical_after_normalising_domain_words(self):
        for name in SHARED:
            with self.subTest(module=name):
                copies = {service: normalised(service, name) for service in SERVICES}
                self.assertEqual(len(set(copies.values())), 1, f"{name} drifted between {sorted(SERVICES)}")


if __name__ == "__main__":
    unittest.main()
