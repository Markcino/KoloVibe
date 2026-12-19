"""Contract (audit BE-10/11): Engagement's views-snapshot fact and rows satisfy Finance's consumer and loader.

The vector is shared with services/engagement/tests/test_views_snapshots.py, which asserts the same digest from the
producer's own function. Change both together or not at all."""
from uuid import UUID

from django.test import SimpleTestCase

from service import inbox
from service.snapshots import views_digest

SNAPSHOT_ID, PERIOD, RULE = "5b0c3a52-3f43-4c8e-9a0e-1f2d3c4b5a69", "2026-11", "qualified_watch_v1"
ROWS = [("00000000-0000-4000-8000-000000000002", 7), ("00000000-0000-4000-8000-000000000001", 3)]
DIGEST = "0e5b7e6b3fec2afc12897190c3afe80c4d0bf181963c9231acceef365a58e111"


class ViewsSnapshotContractTests(SimpleTestCase):
    def test_the_producers_fact_data_parses_and_its_rows_reproduce_the_signed_hash(self):
        self.assertEqual(views_digest(UUID(SNAPSHOT_ID), PERIOD, RULE, [(UUID(a), v) for a, v in ROWS]), DIGEST)
        fact = inbox._snapshot({"snapshot_id": SNAPSHOT_ID, "period": PERIOD, "rule_version": RULE,
                                "snapshot_hash": DIGEST})
        self.assertEqual(fact, {"snapshot_id": UUID(SNAPSHOT_ID), "period": PERIOD, "rule_version": RULE,
                                "snapshot_hash": DIGEST})
        self.assertIn("engagement", inbox.PRODUCERS[inbox.VIEWS_SNAPSHOT_FINALIZED])
