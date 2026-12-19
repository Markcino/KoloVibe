"""FP-NT (audit BE-24): Identity resolves the recipient of Finance's own committed payment and refund facts."""
import json
import uuid

from django.test import RequestFactory, override_settings

from service import fact_publisher, refunds
from service.models import PaymentFact, RefundFact
from service.notification_context import notification_context

from .test_payments import PaymentTestCase
from .test_refunds import POLICY, RefundMixin


@override_settings(FINANCE_POLICY=POLICY)
class NotificationContextTests(RefundMixin, PaymentTestCase):
    def resolve_for(self, resource_id, body, caller="identity", query=""):
        request = RequestFactory().post("/internal/finance/notification-context/x" + query, json.dumps(body),
                                        content_type="application/json")
        request.service_caller = caller
        response = notification_context(request, resource_id)
        self.assertIn("no-store", response["Cache-Control"])
        return response.status_code, json.loads(response.content)

    def body(self, fact, event_type=None, version=None):
        return {"event_id": str(fact.id), "event_type": event_type or fact.type,
                "aggregate_version": fact.aggregate_version if version is None else version, "cursor": None}

    def test_a_payment_fact_resolves_to_the_buyer_only_with_ids_and_no_money(self):
        payment = self.paid()
        fact = PaymentFact.objects.get(payment=payment)
        status, answer = self.resolve_for(payment.id, self.body(fact))
        self.assertEqual(status, 200)
        self.assertEqual((answer["event_id"], answer["event_type"], answer["resource_id"], answer["next_cursor"]),
                         (str(fact.id), fact_publisher.SUCCEEDED, str(payment.id), None))
        self.assertEqual(answer["recipient_page"], [{
            "account_id": str(payment.buyer_id), "category": "transactional", "template_key": "NT-EV",
            "target": {"type": "order", "id": str(payment.order_id), "context": {"event_id": str(payment.event_id)}}}])
        self.assertNotIn("amount", json.dumps(answer))
        self.assertLess(answer["resolved_at"], answer["expires_at"])

    def test_a_settled_refund_resolves_to_the_original_payer(self):
        payment = self.paid()
        refund = refunds.settle(self.accepted(payment, [self.a1]).id, "settled")
        fact = RefundFact.objects.get(refund=refund)
        status, answer = self.resolve_for(refund.id, self.body(fact))
        self.assertEqual(status, 200)
        self.assertEqual(answer["recipient_page"][0]["account_id"], str(payment.buyer_id))
        self.assertEqual(answer["recipient_page"][0]["target"]["type"], "refund")

    def test_unknown_mismatched_stale_and_unproduced_facts_resolve_to_nobody(self):
        payment = self.paid()
        fact = PaymentFact.objects.get(payment=payment)
        self.assertEqual(self.resolve_for(uuid.uuid4(), self.body(fact))[0], 404)                        # another payment
        self.assertEqual(self.resolve_for(payment.id, self.body(fact, fact_publisher.FAILED))[0], 404)  # another type
        self.assertEqual(self.resolve_for(payment.id, {**self.body(fact), "event_id": str(uuid.uuid4())})[0], 404)
        self.assertEqual(self.resolve_for(payment.id, self.body(fact, version=fact.aggregate_version + 1))[1]["code"],
                         "stale_version")
        for unproduced in ("kolovibe.finance.payout.state_changed.v1", "kolovibe.finance.statement.available.v1"):
            self.assertEqual(self.resolve_for(payment.id, self.body(fact, unproduced))[0], 404)

    def test_only_identity_may_ask_and_the_request_is_strict(self):
        payment = self.paid()
        fact = PaymentFact.objects.get(payment=payment)
        self.assertEqual(self.resolve_for(payment.id, self.body(fact), caller="events")[0], 403)
        for bad in ({**self.body(fact), "cursor": "x"}, {**self.body(fact), "aggregate_version": True},
                    {**self.body(fact), "event_type": "kolovibe.finance.refund.failed.v1"},
                    {**self.body(fact), "account_id": str(payment.buyer_id)}):
            self.assertEqual(self.resolve_for(payment.id, bad)[0], 400, bad)
        self.assertEqual(self.resolve_for(payment.id, self.body(fact), query="?event_id=x")[0], 400)
