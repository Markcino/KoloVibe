"""Issue 319 slice B: Events delivers approved refunds to Finance and answers Finance's purpose-limited read.

Events sends no amount and moves no money; Finance accepts a refund only after reading it back here."""
import io
import json
from datetime import timedelta
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

from django.core.management import CommandError, call_command
from django.test import RequestFactory, override_settings
from django.utils import timezone

from service import finance_refunds
from service.models import AuditEvent, Order, RefundRequest

from .test_refunds import RefundTestCase

SNAPSHOT = {"id", "order_id", "kind", "state", "reason_code", "tickets"}


class _Answer(io.BytesIO):
    def __init__(self, body, status=202):
        super().__init__(json.dumps(body).encode())
        self.status = status


class FinanceRefundTests(RefundTestCase):
    def approved(self, tickets=None):
        self.terms()
        status, body = self.ask(tickets or self.tickets[:1])
        self.assertEqual((status, body["state"]), (202, "approved"))
        return RefundRequest.objects.get(pk=body["id"])

    def read(self, refund_id, caller="finance"):
        request = RequestFactory().get(f"/internal/events/refund-requests/{refund_id}")
        request.service_caller = caller
        response = finance_refunds.refund_request_snapshot(request, refund_id)
        return response.status_code, json.loads(response.content)

    def test_finance_alone_reads_one_refund_request_without_amount_or_people(self):
        refund = self.approved()
        status, body = self.read(refund.id)
        self.assertEqual((status, set(body)), (200, SNAPSHOT))
        self.assertEqual((body["state"], body["kind"], body["tickets"]),
                         ("approved", "buyer_request", [{"ticket_id": str(self.tickets[0].id),
                                                         "ticket_type_id": str(self.tickets[0].ticket_type_id)}]))
        self.assertNotIn(str(self.buyer), json.dumps(body))
        for caller in ("gateway", "events", None):
            self.assertEqual(self.read(refund.id, caller)[0], 403)
        self.assertEqual(self.read(uuid4())[0], 404)

    def test_the_route_is_signed_finance_only(self):
        from django.urls import resolve

        from service.service_auth import CALLER_PATHS
        self.assertEqual(resolve(f"/internal/events/refund-requests/{uuid4()}").func,
                         finance_refunds.refund_request_snapshot)
        self.assertEqual(CALLER_PATHS["finance"], ("/internal/events/order-pricing/",
                                                   "/internal/events/refund-requests/"))

    def send_to_finance(self, answer=None, error=None, now=None):
        sent = []

        def finance(audience, path, **kwargs):
            sent.append((audience, path, kwargs["method"], json.loads(kwargs["payload"])))
            if error is not None:
                raise error
            body = sent[-1][3]
            return answer(body) if answer else _Answer({"id": body["refund_request_id"], "state": "created"})
        with patch("service.finance_refunds.internal_client.signed_internal_request", side_effect=finance):
            result = finance_refunds.deliver_due(now=now)
        return result, sent

    def test_an_approved_refund_is_sent_without_an_amount_and_moves_to_processing(self):
        refund = self.approved()
        (accepted, refused), sent = self.send_to_finance()
        self.assertEqual((accepted, refused), (1, 0))
        order = Order.objects.get(pk=self.paid["id"])
        self.assertEqual(sent, [("finance", "/internal/finance/refund-requests", "POST", {
            "order_id": str(order.id), "payment_id": str(order.payment_id), "refund_request_id": str(refund.id),
            "ticket_ids": [str(self.tickets[0].id)], "reason_code": "cannot_attend",
            "policy_id": str(order.refund_policy_id)})])
        refund.refresh_from_db()
        self.assertEqual((refund.state, refund.version), ("processing", 2))
        self.assertIsNotNone(refund.finance_accepted_at)
        self.assertEqual(order.state, "refund_pending")
        self.assertEqual(self.send_to_finance()[1], [])  # nothing approved is left
        self.assertEqual(self.deliver(self.settled(refund)), "applied")  # Finance's settled fact still applies
        refund.refresh_from_db()
        self.assertEqual(refund.state, "refunded")

    def test_a_transient_failure_counts_an_attempt_backs_off_and_never_stops(self):
        refund = self.approved()
        now = timezone.now()
        failures = ({"error": OSError("down")}, {"error": ValueError("bad")},
                    {"error": HTTPError("u", 503, "unavailable", {}, None)},
                    {"error": HTTPError("u", 429, "slow down", {}, None)},
                    {"error": HTTPError("u", 408, "timeout", {}, None)},
                    {"answer": lambda body: _Answer({"id": str(uuid4())})},
                    {"answer": lambda body: _Answer({"code": "x"}, status=503)})
        for attempt, failure in enumerate(failures, start=1):
            with self.subTest(attempt=attempt):
                self.assertEqual(self.send_to_finance(now=now, **failure)[0], (0, 1))
                refund.refresh_from_db()
                self.assertEqual((refund.state, refund.delivery_attempts, refund.delivery_refusals),
                                 ("approved", attempt, 0))
                self.assertIsNone(refund.delivery_failed_at)
                wait = finance_refunds.backoff(attempt)
                self.assertEqual(refund.delivery_next_at, now + wait)
                self.assertEqual(self.send_to_finance(now=now + wait - timedelta(seconds=1))[1], [])  # not yet due
                now += wait
        self.assertEqual(finance_refunds.backoff(1), timedelta(seconds=60))
        self.assertEqual(finance_refunds.backoff(2), timedelta(seconds=120))
        self.assertEqual(finance_refunds.backoff(50), timedelta(seconds=3600))  # capped
        self.assertEqual(self.send_to_finance(now=now)[0], (1, 0))  # Finance is back: the same request is taken
        refund.refresh_from_db()
        self.assertEqual((refund.state, refund.version, refund.delivery_next_at), ("processing", 2, None))

    def refusal(self, code="refund_amount_zero", status=409):
        body = io.BytesIO(json.dumps({"detail": "Refund refused", "code": code}).encode())
        return HTTPError("u", status, "refused", {}, body)

    def test_a_permanent_refusal_stops_after_the_configured_refusals_with_audit_and_ids_only_logs(self):
        refund = self.approved()
        now = timezone.now()
        with self.assertLogs("service.finance_refunds", level="WARNING") as logs:
            for refusal in range(1, 4):
                self.assertEqual(self.send_to_finance(now=now, error=self.refusal())[0], (0, 1))
                refund.refresh_from_db()
                self.assertEqual(refund.delivery_refusals, refusal)
                now = (refund.delivery_next_at or now) + timedelta(seconds=1)
        self.assertEqual((refund.state, refund.version, refund.delivery_failure_code, refund.delivery_next_at),
                         ("approved", 1, "refund_amount_zero", None))
        self.assertIsNotNone(refund.delivery_failed_at)
        self.assertEqual(self.send_to_finance(now=now + timedelta(days=30))[1], [])  # never retried on its own
        self.assertEqual(AuditEvent.objects.filter(kind="events.refund_delivery_failed",
                                                   subject_id=refund.organizer_id).count(), 1)
        for line in logs.output:
            self.assertIn(str(refund.id), line)
            self.assertNotIn(str(self.buyer), line)
            self.assertNotIn(str(refund.order.payment_id), line)
        self.assertIn("delivery stopped", logs.output[-1])

    @override_settings(EVENTS_REFUND_DELIVERY_MAX_REFUSALS=1)
    def test_the_refusal_bound_is_configurable_and_a_malformed_refusal_body_gets_the_generic_code(self):
        refund = self.approved()
        self.assertEqual(self.send_to_finance(error=HTTPError("u", 400, "bad", {}, io.BytesIO(b"<html>")))[0],
                         (0, 1))
        refund.refresh_from_db()
        self.assertEqual(refund.delivery_failure_code, "finance_refused")
        self.assertIsNotNone(refund.delivery_failed_at)
        self.assertEqual(self.send_to_finance(error=self.refusal(code="Bad Code!"))[1], [])

    def test_refusals_never_starve_newer_refunds(self):
        """More than one batch of refunds Finance refuses for good, then a newer one: the newer one is delivered at
        the next run, and the refused ones stop instead of being retried for ever."""
        template = self.approved()
        old = timezone.now() - timedelta(days=1)
        refused = RefundRequest.objects.bulk_create([RefundRequest(
            order=template.order, event_id=template.event_id, organizer_id=template.organizer_id,
            account_id=template.account_id, requested_by_account_id=template.requested_by_account_id,
            kind="buyer_request", state="approved", reason_code="cannot_attend", currency=template.currency,
            amount_minor=1, approved_by_rule=True, decided_at=old, created_at=old) for _ in range(60)])
        ids = {str(r.id) for r in refused} | {str(template.id)}

        def finance(body):
            if body["refund_request_id"] in ids:
                raise self.refusal()
            return _Answer({"id": body["refund_request_id"]})
        now = timezone.now()
        self.assertEqual(self.send_to_finance(now=now, answer=finance)[0], (0, 50))  # the oldest 50, all refused
        newer = self.approved_again()
        (accepted, refusals), sent = self.send_to_finance(now=now, answer=finance)
        # Never-tried requests come before ones waiting out a backoff: the 11 not reached yet, then the newer one.
        self.assertEqual([item[3]["refund_request_id"] for item in sent][-1], str(newer.id))
        self.assertEqual((accepted, refusals, len(sent)), (1, 11, 12))
        newer.refresh_from_db()
        self.assertEqual(newer.state, "processing")
        for _ in range(10):
            now += timedelta(hours=2)
            self.send_to_finance(now=now, answer=finance)
        self.assertEqual(RefundRequest.objects.filter(pk__in=ids, delivery_failed_at__isnull=False).count(), 61)
        self.assertEqual(self.send_to_finance(now=now + timedelta(days=1), answer=finance)[1], [])

    def approved_again(self):
        """A newer approved refund for another ticket of the same order."""
        status, body = self.ask(self.tickets[1:2])
        self.assertEqual((status, body["state"]), (202, "approved"))
        return RefundRequest.objects.get(pk=body["id"])

    def test_staff_see_the_delivery_state_and_an_operator_requeues_a_stopped_delivery(self):
        refund = self.approved()
        case = lambda: self.staff("refund_review_case", {"refund_id": str(refund.id)})  # noqa: E731
        self.assertEqual(case()[1]["delivery_state"], "pending")
        self.send_to_finance(error=OSError("down"))
        self.assertEqual(case()[1]["delivery_state"], "retrying")
        with override_settings(EVENTS_REFUND_DELIVERY_MAX_REFUSALS=1):
            self.send_to_finance(now=timezone.now() + timedelta(hours=1), error=self.refusal())
        status, body = case()
        self.assertEqual((status, body["state"], body["delivery_state"], body["delivery_failure_code"]),
                         (200, "approved", "delivery_failed", "refund_amount_zero"))
        status, page = self.staff("refund_review_queue", {"delivery": "failed"})
        self.assertEqual((status, [item["id"] for item in page["items"]]), (200, [str(refund.id)]))
        self.assertEqual(self.staff("refund_review_queue", {"delivery": "other"})[0], 400)
        out = io.StringIO()
        call_command("requeue_refund_delivery", str(refund.id), stdout=out)
        self.assertEqual(out.getvalue().strip(), f"Refund {refund.id} is due for delivery to Finance again")
        refund.refresh_from_db()
        self.assertEqual((refund.delivery_failed_at, refund.delivery_refusals, refund.delivery_failure_code),
                         (None, 0, ""))
        self.assertEqual(case()[1]["delivery_state"], "retrying")
        self.assertEqual(AuditEvent.objects.filter(kind="events.refund_delivery_requeued").count(), 1)
        for bad in (str(refund.id), str(uuid4()), "nope"):
            with self.assertRaises(CommandError):
                call_command("requeue_refund_delivery", bad, stdout=io.StringIO())
        self.assertEqual(self.send_to_finance()[0], (1, 0))
        self.assertNotIn("delivery_state", case()[1])  # processing: delivery is Finance's now

    def test_a_refund_that_moved_meanwhile_is_never_overwritten(self):
        refund = self.approved()

        def failed_meanwhile(body):
            RefundRequest.objects.filter(pk=refund.pk).update(state="failed")
            return _Answer({"id": body["refund_request_id"]})
        self.assertEqual(self.send_to_finance(answer=failed_meanwhile)[0], (0, 0))
        refund.refresh_from_db()
        self.assertEqual(refund.state, "failed")

    def test_refunds_under_review_are_not_sent_and_the_command_prints_counts_only(self):
        self.ask(self.tickets[:1])  # no terms: review
        out = io.StringIO()
        with patch("service.finance_refunds.internal_client.signed_internal_request") as finance:
            call_command("deliver_finance_refunds", stdout=out)
        finance.assert_not_called()
        self.assertEqual(out.getvalue().strip(), "Refund requests accepted by Finance: 0; not accepted: 0")
