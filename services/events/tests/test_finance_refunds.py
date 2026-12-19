"""Issue 319 slice B: Events delivers approved refunds to Finance and answers Finance's purpose-limited read.

Events sends no amount and moves no money; Finance accepts a refund only after reading it back here."""
import io
import json
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

from django.core.management import call_command
from django.test import RequestFactory

from service import finance_refunds
from service.models import Order, RefundRequest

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

    def send_to_finance(self, answer=None, error=None):
        sent = []

        def finance(audience, path, **kwargs):
            sent.append((audience, path, kwargs["method"], json.loads(kwargs["payload"])))
            if error is not None:
                raise error
            body = sent[-1][3]
            return answer(body) if answer else _Answer({"id": body["refund_request_id"], "state": "created"})
        with patch("service.finance_refunds.internal_client.signed_internal_request", side_effect=finance):
            result = finance_refunds.deliver_due()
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

    def test_a_refusal_or_an_outage_leaves_it_approved_and_counts_an_attempt(self):
        refund = self.approved()
        for error in (HTTPError("u", 409, "conflict", {}, None), OSError("down"), ValueError("bad")):
            with self.subTest(error):
                self.assertEqual(self.send_to_finance(error=error)[0], (0, 1))
        self.assertEqual(self.send_to_finance(answer=lambda body: _Answer({"id": str(uuid4())}))[0], (0, 1))
        self.assertEqual(self.send_to_finance(answer=lambda body: _Answer({"code": "x"}, status=503))[0], (0, 1))
        refund.refresh_from_db()
        self.assertEqual((refund.state, refund.delivery_attempts, refund.version), ("approved", 5, 1))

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
