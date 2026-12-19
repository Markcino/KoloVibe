"""B-1: the reviewed production profile for the gateway service (shared case: staging_runtime/tests/production_profile.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from staging_runtime.tests import production_profile as profile_testing  # noqa: E402


class ProductionProfileTests(profile_testing.ProductionProfileCase):
    SERVICE = "gateway"


from django.test import SimpleTestCase, override_settings  # noqa: E402


class ProductionRouteCapabilityTests(SimpleTestCase):
    """B-1: production follows the staging capability gate, but never opens a money or advertising route."""

    @override_settings(ENVIRONMENT="production", STAGING_CAPABILITIES=frozenset(
        {"finance", "event_checkout", "advertiser_accounts", "advertising_admin", "ad_delivery", "media"}))
    def test_money_and_advertising_routes_stay_closed_even_if_named(self):
        from service import capabilities

        for name in capabilities.PRODUCTION_CLOSED:
            self.assertFalse(capabilities.enabled(name), name)
        self.assertTrue(capabilities.enabled("media"))

    @override_settings(ENVIRONMENT="production", STAGING_CAPABILITIES=frozenset())
    def test_everything_is_closed_by_default(self):
        from service import capabilities

        self.assertFalse(any(capabilities.enabled(name) for name in capabilities.CAPABILITIES))
