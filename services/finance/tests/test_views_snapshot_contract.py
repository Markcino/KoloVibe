"""Contract (audit BE-10/11): Engagement's views-snapshot fact and rows satisfy Finance's consumer and loader.

The vector is shared with services/engagement/tests/test_views_snapshots.py, which asserts the same digest from the
producer's own function. Change both together or not at all."""
import json
from pathlib import Path
from uuid import UUID

from django.test import SimpleTestCase

from service import inbox
from service.snapshots import views_digest

def load_contract_vector():
    """The shared views-snapshot vector (packages/contracts/vectors/views_snapshot_v1.json)."""
    path = Path(__file__).resolve().parents[3] / "packages/contracts/vectors/views_snapshot_v1.json"
    data = json.loads(path.read_text())
    return data["snapshot_id"], data["period"], data["rule_version"], [tuple(r) for r in data["rows"]], data["sha256"]


SNAPSHOT_ID, PERIOD, RULE, ROWS, DIGEST = load_contract_vector()


class ViewsSnapshotContractTests(SimpleTestCase):
    def test_the_producers_fact_data_parses_and_its_rows_reproduce_the_signed_hash(self):
        self.assertEqual(views_digest(UUID(SNAPSHOT_ID), PERIOD, RULE, [(UUID(a), v) for a, v in ROWS]), DIGEST)
        fact = inbox._snapshot({"snapshot_id": SNAPSHOT_ID, "period": PERIOD, "rule_version": RULE,
                                "snapshot_hash": DIGEST})
        self.assertEqual(fact, {"snapshot_id": UUID(SNAPSHOT_ID), "period": PERIOD, "rule_version": RULE,
                                "snapshot_hash": DIGEST})
        self.assertIn("engagement", inbox.PRODUCERS[inbox.VIEWS_SNAPSHOT_FINALIZED])
