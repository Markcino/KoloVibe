"""B-1: the reviewed production profile for the advertising service (shared case: staging_runtime/tests/production_profile.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from staging_runtime.tests import production_profile as profile_testing  # noqa: E402


class ProductionProfileTests(profile_testing.ProductionProfileCase):
    SERVICE = "advertising"
