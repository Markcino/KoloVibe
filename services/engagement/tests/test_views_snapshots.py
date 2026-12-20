"""DEC-P2-27 O11 (audit BE-10/11): the finalized qualified-views snapshot Engagement produces for Finance."""
import hashlib
import json
from contextlib import nullcontext
from pathlib import Path
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase

from service import events
from service.event_signing import domain_envelope
from service.models import FraudHold, QualifiedWatch, ViewsSnapshot, ViewsSnapshotRow
from service.views_snapshots import RULE_VERSION, SnapshotRefused, digest, finalize, month_bounds, snapshot_rows

AFTER = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)


def watch(creator, at, account=None, video=None):
    return QualifiedWatch.objects.create(session_id=uuid4(), account_id=account or uuid4(), video_id=video or uuid4(),
                                         creator_user_id=creator, qualified_at=at, duration_ms=30000)


RECORDED = []


def _record(event_type, *, aggregate_id, aggregate_version, data):
    """The outbox insert is PostgreSQL SQL (`::jsonb`); on the test database keep the exact envelope it would store,
    built by the same domain_envelope the real recorder uses, and keep the in-transaction requirement."""
    if not connection.in_atomic_block:
        raise RuntimeError
    ident = uuid4()
    RECORDED.append((str(ident), event_type, domain_envelope(ident, event_type, producer="engagement",
                                                             aggregate_id=aggregate_id,
                                                             aggregate_version=aggregate_version, data=data)))
    return str(ident)


def outbox():
    return list(RECORDED)


class ViewsSnapshotTests(TestCase):
    def setUp(self):
        RECORDED.clear()
        self.enterContext(patch.object(events, "record_domain_event", side_effect=_record))
        self.first, self.second = uuid4(), uuid4()
        watch(self.first, datetime(2026, 11, 1, 0, 0, tzinfo=UTC))          # first instant of the month
        watch(self.first, datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC))
        watch(self.second, datetime(2026, 11, 15, tzinfo=UTC))
        watch(self.second, datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC))  # previous month
        watch(self.second, AFTER)                                            # next month
        held_account, held_video = uuid4(), uuid4()
        watch(self.second, datetime(2026, 11, 20, tzinfo=UTC), account=held_account, video=held_video)
        FraudHold.objects.create(account_id=held_account, video_id=held_video, reason_code="velocity")
        lifted_account, lifted_video = uuid4(), uuid4()
        watch(self.second, datetime(2026, 11, 21, tzinfo=UTC), account=lifted_account, video=lifted_video)
        FraudHold.objects.create(account_id=lifted_account, video_id=lifted_video, reason_code="velocity",
                                 active=False)

    def test_a_month_counts_its_qualified_plays_per_creator_without_held_plays_and_publishes_one_fact(self):
        snapshot, created = finalize("2026-11", now=AFTER)
        self.assertTrue(created)
        rows = dict(ViewsSnapshotRow.objects.filter(snapshot=snapshot).values_list("creator_account_id",
                                                                                   "qualified_views"))
        self.assertEqual(rows, {self.first: 2, self.second: 2})
        self.assertEqual((snapshot.period, snapshot.rule_version, snapshot.row_count, snapshot.total_views),
                         ("2026-11", RULE_VERSION, 2, 4))
        expected = hashlib.sha256(json.dumps(
            {"snapshot_id": str(snapshot.snapshot_id), "period": "2026-11", "rule_version": RULE_VERSION,
             "rows": sorted([[str(self.first), 2], [str(self.second), 2]])},
            sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
        self.assertEqual(snapshot.snapshot_hash, expected)
        [(ident, kind, envelope)] = outbox()
        self.assertEqual(kind, events.VIEWS_SNAPSHOT_FINALIZED)
        self.assertEqual((envelope["producer"], envelope["type"], envelope["aggregate_id"],
                          envelope["aggregate_version"], envelope["event_id"]),
                         ("engagement", kind, str(snapshot.snapshot_id), 1, ident))
        self.assertEqual(envelope["data"], {"snapshot_id": str(snapshot.snapshot_id), "period": "2026-11",
                                            "rule_version": RULE_VERSION, "snapshot_hash": expected})

    def test_finalizing_again_is_idempotent_and_an_open_or_malformed_month_is_refused(self):
        snapshot, _ = finalize("2026-11", now=AFTER)
        watch(self.first, datetime(2026, 11, 10, tzinfo=UTC))  # cannot happen in production; still changes nothing
        again, created = finalize("2026-11", now=AFTER + timedelta(days=3))
        self.assertEqual((again.snapshot_id, again.snapshot_hash, created), (snapshot.snapshot_id,
                                                                             snapshot.snapshot_hash, False))
        self.assertEqual((ViewsSnapshot.objects.count(), len(outbox())), (1, 1))
        for period, now in (("2026-12", AFTER), ("2026-11", AFTER - timedelta(microseconds=1))):
            with self.assertRaises(SnapshotRefused) as refused:
                finalize(period, now=now)
            self.assertEqual(refused.exception.code, "period_open")
        for period in ("2026-13", "26-11", "2026-1", None):
            with self.assertRaises(SnapshotRefused):
                finalize(period, now=AFTER)
        self.assertEqual(month_bounds("2026-12"), (datetime(2026, 12, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC)))

    def test_an_empty_month_is_still_a_finalized_snapshot(self):
        snapshot, created = finalize("2026-09", now=AFTER)
        self.assertEqual((created, snapshot.row_count, snapshot.total_views), (True, 0, 0))
        self.assertEqual(snapshot.snapshot_hash, digest(snapshot.snapshot_id, "2026-09", RULE_VERSION, []))

    def read(self, snapshot_id, caller="finance", body=b"{}", query=""):
        request = RequestFactory().post("/internal/engagement/views-snapshots/x" + query, body,
                                        content_type="application/json")
        request.service_caller = caller
        response = snapshot_rows(request, snapshot_id)
        return response.status_code, json.loads(response.content)

    def test_finance_alone_reads_the_rows_and_they_reproduce_the_signed_hash(self):
        snapshot, _ = finalize("2026-11", now=AFTER)
        status, body = self.read(snapshot.snapshot_id)
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"snapshot_id", "period", "rule_version", "snapshot_hash", "rows"})
        rows = [(UUID(row["creator_account_id"]), row["qualified_views"]) for row in body["rows"]]
        self.assertEqual(digest(body["snapshot_id"], body["period"], body["rule_version"], rows),
                         outbox()[0][2]["data"]["snapshot_hash"])
        self.assertEqual(self.read(snapshot.snapshot_id, caller="gateway")[0], 403)
        self.assertEqual(self.read(snapshot.snapshot_id, body=b'{"x":1}')[0], 400)
        self.assertEqual(self.read(snapshot.snapshot_id, query="?period=2026-11")[0], 400)
        self.assertEqual(self.read(uuid4())[0], 404)


class ViewsSnapshotDispatchTests(SimpleTestCase):
    def test_the_fact_goes_signed_for_finance_to_its_pre_provisioned_queue(self):
        task_name, queue, options = events._destination(events.VIEWS_SNAPSHOT_FINALIZED)
        self.assertEqual((task_name, queue.name), ("kolovibe.finance.domain_event.v1", "kolovibe.finance"))
        self.assertEqual(options, {"exchange": "kolovibe.finance", "routing_key": "kolovibe.finance"})
        self.assertTrue(queue.no_declare and queue.exchange.no_declare)
        app, db = MagicMock(), MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        envelope = {"event_id": "d37b09c2-934f-4b69-ad5f-d41f4a3d8096", "type": events.VIEWS_SNAPSHOT_FINALIZED}
        cursor.fetchone.return_value = (UUID(envelope["event_id"]), events.VIEWS_SNAPSHOT_FINALIZED, envelope)
        with patch.object(events, "connection", db), patch.object(events.transaction, "atomic",
                                                                    return_value=nullcontext()), \
                patch.object(events, "domain_wire_args", return_value=["signed"]) as signed:
            self.assertTrue(events.dispatch_one(app))
        signed.assert_called_once_with(envelope, audience="finance")
        self.assertEqual(app.send_task.call_args.kwargs["args"], ["signed"])


# The cross-service contract vector: Finance's tests assert the same digest from snapshots.views_digest
# (services/finance/tests/test_views_snapshot_contract.py). Change both together or not at all.
def load_contract_vector():
    """The shared views-snapshot vector (packages/contracts/vectors/views_snapshot_v1.json)."""
    path = Path(__file__).resolve().parents[3] / "packages/contracts/vectors/views_snapshot_v1.json"
    data = json.loads(path.read_text())
    return data["snapshot_id"], data["period"], data["rule_version"], [tuple(r) for r in data["rows"]], data["sha256"]


CONTRACT_VECTOR = load_contract_vector()


class ViewsSnapshotContractTests(SimpleTestCase):
    def test_the_digest_matches_finances_verification_rule_on_the_shared_vector(self):
        snapshot_id, period, rule, rows, expected = CONTRACT_VECTOR
        self.assertEqual(digest(UUID(snapshot_id), period, rule, [(UUID(a), v) for a, v in rows]), expected)
        self.assertEqual(RULE_VERSION, rule)
