"""The business-event inbox (P9-F2a): signed producers only, contract checks, fail-closed templates, exactly once.

The chart, the book label and the template below are test data, not an approved chart or mapping (DR-FIN-04,
DR-FIN-11, DR-FIN-12, DEC-P2-17).
"""
import copy
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import RequestFactory, override_settings

from service import inbox, ledger
from service.models import BusinessEvent, Journal, Period, Posting

from .support import POLICY, LedgerTestCase

TEMPLATE = {"book": "sandbox-test", "kind": "ticket_sale", "template": "TEST-T1", "lines": [
    {"account": "1200", "side": "debit", "amount": "gross"},
    {"account": "2100", "side": "credit", "amount": "organizer_payable"},
    {"account": "4100", "side": "credit", "amount": "platform_fee"},
]}
NAME = "events.ticket_sale_captured.v1"
INBOX_POLICY = {**POLICY, "business_event_templates": {NAME: TEMPLATE}}
PATH = "/internal/finance/business-events"


def event(**changes):
    body = {"producer": "events", "event_id": str(uuid.uuid4()), "type": "ticket_sale_captured", "version": 1,
            "occurred_at": "2026-12-01T12:00:00Z", "currency": "USD",
            "amounts": {"gross": 1000, "organizer_payable": 900, "platform_fee": 100}, "reference": "order-test-1"}
    body.update(changes)
    return body


@override_settings(FINANCE_POLICY=INBOX_POLICY)
class InboxTests(LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.payable = self.account("2100", "liability")
        self.factory = RequestFactory()

    def send(self, body, caller="events"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        request = self.factory.post(PATH, data=raw, content_type="application/json")
        request.service_caller = caller
        response = inbox.receive(request)
        return response.status_code, json.loads(response.content)

    def assert_refused(self, body, status, code, caller="events"):
        before = (Journal.objects.count(), BusinessEvent.objects.count())
        self.assertEqual(self.send(body, caller), (status, {"detail": "Business event refused", "code": code}))
        self.assertEqual((Journal.objects.count(), BusinessEvent.objects.count()), before)

    def test_a_sale_posts_one_balanced_journal_from_the_template(self):
        body = event()
        status, answer = self.send(body)
        self.assertEqual((status, answer["state"], answer["replayed"]), (202, "posted", False))
        journal = Journal.objects.get(pk=answer["journal_id"])
        self.assertEqual((journal.kind, journal.template, journal.source_ref), ("ticket_sale", "TEST-T1", "order-test-1"))
        self.assertEqual(journal.idempotency_key, f"business-event:events:{body['event_id']}")
        self.assertEqual(len(journal.policy_hashes), 1)
        lines = {(p.account.code, p.side, p.amount_minor) for p in Posting.objects.filter(journal=journal)}
        self.assertEqual(lines, {("1200", "debit", 1000), ("2100", "credit", 900), ("4100", "credit", 100)})
        self.assertEqual((ledger.balance(self.receivable), ledger.balance(self.payable)), (1000, -900))
        record = BusinessEvent.objects.get()
        self.assertEqual((record.producer, str(record.event_id), record.journal_id), ("events", body["event_id"],
                                                                                    journal.id))

    def test_replay_answers_the_same_journal_and_writes_nothing(self):
        body = event()
        _, first = self.send(body)
        # Key order and whitespace do not make a different event.
        reordered = json.dumps(dict(reversed(list(body.items()))), indent=2).encode()
        status, again = self.send(reordered)
        self.assertEqual((status, again), (200, {**first, "replayed": True}))
        self.assertEqual((Journal.objects.count(), BusinessEvent.objects.count()), (1, 1))

    def test_the_same_event_id_with_another_body_is_a_conflict(self):
        body = event()
        self.send(body)
        changed = copy.deepcopy(body)
        changed["amounts"] = {"gross": 2000, "organizer_payable": 1800, "platform_fee": 200}
        self.assert_refused(changed, 409, "event_conflict")
        self.assert_refused({**body, "reference": "order-test-2"}, 409, "event_conflict")

    def test_a_lost_race_answers_with_the_winners_journal(self):
        body = event()
        _, first = self.send(body)
        real_filter = BusinessEvent.objects.filter
        calls = {"n": 0}

        def late_filter(*args, **kwargs):
            calls["n"] += 1  # the first lookup misses, as if the winner had not committed yet
            return BusinessEvent.objects.none() if calls["n"] == 1 else real_filter(*args, **kwargs)

        with patch.object(BusinessEvent.objects, "filter", side_effect=late_filter):
            status, again = self.send(body)
        self.assertEqual((status, again["journal_id"], again["replayed"]), (200, first["journal_id"], True))
        self.assertEqual((Journal.objects.count(), BusinessEvent.objects.count()), (1, 1))

    def test_the_database_allows_one_record_per_event(self):
        body = event()
        _, answer = self.send(body)
        journal = Journal.objects.get(pk=answer["journal_id"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            BusinessEvent.objects.create(producer="events", event_id=body["event_id"], type="ticket_sale_captured",
                                         version=1, payload_digest="0" * 64, journal=journal)

    def test_the_inbox_is_append_only(self):
        self.send(event())
        for sql in ("UPDATE service_businessevent SET payload_digest = 'x'", "DELETE FROM service_businessevent"):
            with self.subTest(sql=sql), self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as c:
                c.execute(sql)
        self.assertEqual(BusinessEvent.objects.count(), 1)

    def test_only_allowlisted_producers_and_only_as_themselves(self):
        self.assert_refused(event(), 403, "producer_not_allowed", caller="advertising")
        self.assert_refused(event(), 403, "producer_not_allowed", caller=None)
        self.assert_refused(event(producer="advertising"), 400, "invalid_event")

    def test_the_contract_refuses_malformed_events(self):
        good = event()
        cases = {
            "not json": b"{",
            "not an object": b"[]",
            "extra field": {**good, "account": "1200"},
            "missing field": {k: v for k, v in good.items() if k != "reference"},
            "unknown type": {**good, "type": "ticket_refunded"},
            "unknown version": {**good, "version": 2},
            "boolean version": {**good, "version": True},
            "bad type text": {**good, "type": "Ticket-Sale"},
            "bad id": {**good, "event_id": "not-a-uuid"},
            "uppercase id": {**good, "event_id": good["event_id"].upper()},
            "naive time": {**good, "occurred_at": "2026-12-01T12:00:00"},
            "future time": {**good, "occurred_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()},
            "time not text": {**good, "occurred_at": 1764756000},
            "lower currency": {**good, "currency": "usd"},
            "float amount": {**good, "amounts": {"gross": 10.0, "organizer_payable": 9, "platform_fee": 1}},
            "string amount": {**good, "amounts": {"gross": "1000", "organizer_payable": 900, "platform_fee": 100}},
            "negative amount": {**good, "amounts": {"gross": 0, "organizer_payable": 100, "platform_fee": -100}},
            "huge amount": {**good, "amounts": {"gross": 2 ** 62, "organizer_payable": 2 ** 62, "platform_fee": 0}},
            "missing amount": {**good, "amounts": {"gross": 1000, "organizer_payable": 1000}},
            "extra amount": {**good, "amounts": {**good["amounts"], "tax": 0}},
            "amounts do not add up": {**good, "amounts": {"gross": 1000, "organizer_payable": 900, "platform_fee": 50}},
            "empty reference": {**good, "reference": ""},
            "long reference": {**good, "reference": "r" * 129},
        }
        for label, body in cases.items():
            with self.subTest(label):
                self.assert_refused(body, 400, "invalid_event")
        self.assert_refused({**good, "reference": "r" * 5000}, 400, "invalid_event")  # over the body limit

    def test_a_zero_line_is_skipped_and_the_rest_balances(self):
        status, answer = self.send(event(amounts={"gross": 500, "organizer_payable": 500, "platform_fee": 0}))
        self.assertEqual(status, 202)
        lines = {(p.account.code, p.side, p.amount_minor) for p in Posting.objects.filter(journal=answer["journal_id"])}
        self.assertEqual(lines, {("1200", "debit", 500), ("2100", "credit", 500)})

    def test_an_all_zero_sale_is_refused_by_the_ledger(self):
        self.assert_refused(event(amounts={"gross": 0, "organizer_payable": 0, "platform_fee": 0}), 409,
                            "posting_count")

    def test_templates_fail_closed(self):
        broken = {
            "no templates": {k: v for k, v in INBOX_POLICY.items() if k != "business_event_templates"},
            "no template for the event": {**INBOX_POLICY, "business_event_templates": {}},
            "bad side": {**INBOX_POLICY, "business_event_templates": {NAME: {**TEMPLATE, "lines": [
                {**TEMPLATE["lines"][0], "side": "both"}, *TEMPLATE["lines"][1:]]}}},
            "one line": {**INBOX_POLICY, "business_event_templates": {NAME: {**TEMPLATE, "lines": TEMPLATE["lines"][:1]}}},
            "extra key": {**INBOX_POLICY, "business_event_templates": {NAME: {**TEMPLATE, "live": True}}},
            "unknown amount": {**INBOX_POLICY, "business_event_templates": {NAME: {**TEMPLATE, "lines": [
                *TEMPLATE["lines"][:2], {"account": "4100", "side": "credit", "amount": "tax"}]}}},
            "unknown book": {**INBOX_POLICY, "business_event_templates": {NAME: {**TEMPLATE, "book": "live"}}},
            "unknown account": {**INBOX_POLICY, "business_event_templates": {NAME: {**TEMPLATE, "lines": [
                *TEMPLATE["lines"][:2], {"account": "9999", "side": "credit", "amount": "platform_fee"}]}}},
        }
        for label, policy in broken.items():
            with self.subTest(label), override_settings(FINANCE_POLICY=policy):
                self.assert_refused(event(), 503, "policy_unavailable")

    def test_an_unbalanced_template_is_refused_by_the_ledger(self):
        lines = [TEMPLATE["lines"][0], {**TEMPLATE["lines"][1], "side": "debit"}, TEMPLATE["lines"][2]]
        policy = {**INBOX_POLICY, "business_event_templates": {NAME: {**TEMPLATE, "lines": lines}}}
        with override_settings(FINANCE_POLICY=policy):
            self.assert_refused(event(), 409, "journal_unbalanced")

    def test_a_currency_without_an_account_or_approval_is_refused(self):
        self.assert_refused(event(currency="LRD"), 503, "policy_unavailable")  # no LRD 1200 or 2100 in the chart
        self.assert_refused(event(currency="EUR"), 409, "currency_not_approved")

    def test_no_open_period_means_no_posting(self):
        self.assert_refused(event(occurred_at="2025-01-01T00:00:00Z"), 409, "period_unavailable")
        Period.objects.filter(pk=self.period.pk).update(state=Period.State.CLOSED)
        self.assert_refused(event(), 409, "period_unavailable")


@override_settings(FINANCE_POLICY=INBOX_POLICY)
class SignedInboxTests(LedgerTestCase):
    """End to end through the service-identity middleware: only a signed Events request reaches the inbox."""

    def setUp(self):
        super().setUp()
        self.account("2100", "liability")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        keyfile = Path(temp.name) / "callers.json"
        self.keys = {name: secrets.token_urlsafe(48) for name in ("gateway", "events", "advertising")}
        keyfile.write_text(json.dumps(self.keys))
        environment = {"KOLOVIBE_ENV": "contract-test", "KOLOVIBE_SERVICE_NAME": "finance",
                       "KOLOVIBE_CALLER_KEYS_FILE": str(keyfile), "KOLOVIBE_CALLER_GATEWAY_KEY": "",
                       "KOLOVIBE_CALLER_MODERATION_KEY": ""}
        patcher = patch.dict(os.environ, environment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, caller, body, key=None):
        raw = json.dumps(body).encode()
        stamp, nonce = str(int(time.time())), secrets.token_urlsafe(24)
        canonical = "\n".join((caller, "finance", stamp, nonce, "POST", PATH, hashlib.sha256(raw).hexdigest()))
        signature = hmac.new((key or self.keys[caller]).encode(), canonical.encode(), hashlib.sha256).hexdigest()
        return self.client.generic("POST", PATH, raw, content_type="application/json",
                                   HTTP_X_KOLOVIBE_CALLER=caller, HTTP_X_KOLOVIBE_TIMESTAMP=stamp,
                                   HTTP_X_KOLOVIBE_NONCE=nonce, HTTP_X_KOLOVIBE_SIGNATURE=signature)

    def test_events_signed_request_posts(self):
        self.assertEqual(self.post("events", event()).status_code, 202)
        self.assertEqual(Journal.objects.count(), 1)

    def test_other_callers_and_forged_signatures_never_reach_the_inbox(self):
        self.assertEqual(self.post("gateway", event()).status_code, 403)
        self.assertEqual(self.post("advertising", event(producer="advertising")).status_code, 403)
        self.assertEqual(self.post("events", event(), key=self.keys["gateway"]).status_code, 403)
        self.assertEqual(self.client.post(PATH, json.dumps(event()), content_type="application/json").status_code,
                         403)
        self.assertEqual(Journal.objects.count(), 0)

    def test_only_post_is_accepted(self):
        stamp, nonce = str(int(time.time())), secrets.token_urlsafe(24)
        canonical = "\n".join(("events", "finance", stamp, nonce, "GET", PATH, hashlib.sha256(b"").hexdigest()))
        signature = hmac.new(self.keys["events"].encode(), canonical.encode(), hashlib.sha256).hexdigest()
        response = self.client.generic("GET", PATH, HTTP_X_KOLOVIBE_CALLER="events", HTTP_X_KOLOVIBE_TIMESTAMP=stamp,
                                       HTTP_X_KOLOVIBE_NONCE=nonce, HTTP_X_KOLOVIBE_SIGNATURE=signature)
        self.assertEqual(response.status_code, 405)
