"""#322 A7 sandbox billing facts (DEC-P2-30 P3): staff-set CPM rates and sandbox invoice lines; no money moves."""
from datetime import timedelta
from io import StringIO
from pathlib import Path
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from service import billing, flags, policy
from service.errors import ApiError
from service.models import (AdDecision, AdEvent, AdInvoiceLine, AdvertisingGrant, AdvertiserMembership, AuditEvent,
                            Campaign, CampaignRate)

from .support import proof
from .test_delivery import DELIVERY_POLICY, YAML
from .test_measurement import MeasurementTestCase

PURPOSE = "p2_post_admin_campaigns_id_rate"
PRICED = {**DELIVERY_POLICY, "pricing": YAML["advertising"]["pricing"]}


class PricingPolicyTests(SimpleTestCase):
    def test_the_live_keys_carry_exactly_the_owner_approved_p3_values(self):
        self.assertEqual(YAML["advertising"]["pricing"], YAML["dec_p2_30"]["advertising_pricing"])
        self.assertEqual(YAML["advertising"]["pricing"], policy.PRICING_FIXED)

    def test_any_other_answer_or_a_missing_block_is_policy_unavailable(self):
        for block in (None, {}, {**policy.PRICING_FIXED, "sandbox_only": False},
                      {**policy.PRICING_FIXED, "basis": "cpc"}, {**policy.PRICING_FIXED, "rounding": "half_even"},
                      {**policy.PRICING_FIXED, "extra": 1}, {**policy.PRICING_FIXED, "sandbox_only": 1}):
            with self.subTest(block=block), override_settings(ADVERTISING_POLICY={"pricing": block}):
                with self.assertRaises(ApiError) as caught:
                    policy.pricing()
                self.assertEqual(caught.exception.code, "policy_unavailable")

    def test_half_up_rounding_of_micro_minor_amounts(self):
        cases = {0: 0, 499_999: 0, 500_000: 1, 1_499_999: 1, 1_500_000: 2, 2_500_000: 3, 10 ** 18: 10 ** 12}
        for exact, minor in cases.items():
            self.assertEqual(billing.half_up_minor(exact), minor, exact)
        for bad in (-1, 1.5, "1"):
            with self.assertRaises(ValueError):
                billing.half_up_minor(bad)

    def test_the_module_moves_no_money_and_publishes_nothing(self):
        code = Path(billing.__file__).read_text().split('"""', 2)[2]
        for word in ("budget_total_minor", "outbox", "record_reply", "invoice.issued", "signed_internal_request",
                     "PAID_DELIVERY", "PAYMENT_CHANNELS"):
            self.assertNotIn(word, code)
        self.assertFalse(flags.PAID_DELIVERY)
        self.assertFalse(flags.PAYMENT_CHANNELS)


@override_settings(ADVERTISING_POLICY=PRICED)
class RateTests(MeasurementTestCase):
    def setUp(self):
        super().setUp()
        self.admin = uuid4()

    def rate_data(self, rate=2_000_000, version_number=None):
        current = Campaign.objects.get(pk=self.campaign["id"]).version
        return {"campaign_id": self.campaign["id"], "version": current if version_number is None else version_number,
                "micro_minor_per_impression": rate}

    def set_rate(self, data, actor=None, role="administrator", attest=True, **kwargs):
        return self.call("campaign_rate_set", data, actor=actor or self.admin, role=role, mfa=True,
                         step_up=proof(PURPOSE, data["campaign_id"], data) if attest else None, **kwargs)

    def test_an_administrator_sets_an_append_only_rate_in_the_campaign_currency_with_audit(self):
        status, body = self.set_rate(self.rate_data())
        self.assertEqual(status, 201)
        self.assertEqual((body["currency"], body["micro_minor_per_impression"]), ("USD", 2_000_000))
        status, _ = self.set_rate(self.rate_data(3_000_000))
        self.assertEqual(status, 201)
        self.assertEqual(list(CampaignRate.objects.order_by("set_at").values_list("micro_minor_per_impression",
                                                                                     flat=True)),
                         [2_000_000, 3_000_000])
        self.assertEqual(AuditEvent.objects.filter(kind="advertising.campaign_rate_set").count(), 2)

    def test_step_up_is_bound_to_the_exact_command(self):
        data = self.rate_data()
        self.assertEqual(self.set_rate(data, attest=False)[1]["code"], "step_up_required")
        other = {**data, "micro_minor_per_impression": 9}
        status, body = self.call("campaign_rate_set", other, actor=self.admin, role="administrator", mfa=True,
                                 step_up=proof(PURPOSE, data["campaign_id"], data))
        self.assertEqual((status, body["code"]), (403, "step_up_required"))
        self.assertFalse(CampaignRate.objects.exists())

    def test_a_moderator_needs_an_ad_billing_grant_and_members_never_price(self):
        moderator = uuid4()
        self.assertEqual(self.set_rate(self.rate_data(), actor=moderator, role="moderator")[1]["code"],
                         "billing_grant_required")
        self.assertEqual(self.set_rate(self.rate_data(), actor=self.reviewer, role="moderator")[1]["code"],
                         "billing_grant_required")  # an ad_review grant is not a billing grant
        AdvertisingGrant.objects.create(account_id=moderator, grant="ad_billing", scope_id=self.org,
                                        reason_code="billing_rota", requested_by_account_id=uuid4(),
                                        approved_by_account_id=uuid4())
        self.assertEqual(self.set_rate(self.rate_data(), actor=moderator, role="moderator")[0], 201)
        past = uuid4()
        AdvertiserMembership.objects.create(advertiser_id=self.org, account_id=past, role="analyst",
                                            state=AdvertiserMembership.State.REMOVED,
                                            granted_by_account_id=self.owner)
        self.assertEqual(self.set_rate(self.rate_data(), actor=past)[1]["code"], "reviewer_conflict")
        for customer in (self.owner, self.manager):
            self.assertEqual(self.call("campaign_rate_set", self.rate_data(), actor=customer, role="viewer",
                                       mfa=True)[0], 403)

    def test_bounds_versions_states_and_unknown_campaigns(self):
        for bad in (0, -1, 10 ** 9 + 1, 1.5, "100"):
            with self.subTest(rate=bad):
                self.assertEqual(self.set_rate(self.rate_data(bad))[0], 400)
        self.assertEqual(self.set_rate(self.rate_data(version_number=999))[1]["code"], "stale_version")
        missing = {**self.rate_data(), "campaign_id": str(uuid4())}
        self.assertEqual(self.set_rate(missing)[0], 404)
        Campaign.objects.filter(pk=self.campaign["id"]).update(state="cancelled")
        self.assertEqual(self.set_rate(self.rate_data())[1]["code"], "state_conflict")
        self.assertFalse(CampaignRate.objects.exists())

    def test_without_the_pricing_policy_no_rate_is_set(self):
        with override_settings(ADVERTISING_POLICY=DELIVERY_POLICY):
            status, body = self.set_rate(self.rate_data())
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_the_database_bounds_the_rate(self):
        campaign = Campaign.objects.get(pk=self.campaign["id"])
        for bad in (0, 10 ** 9 + 1):
            with self.subTest(rate=bad), self.assertRaises(IntegrityError), transaction.atomic():
                CampaignRate.objects.create(campaign=campaign, currency="USD", micro_minor_per_impression=bad,
                                            set_by_account_id=uuid4())


@override_settings(ADVERTISING_POLICY=PRICED)
class InvoiceLineTests(MeasurementTestCase):
    def setUp(self):
        super().setUp()
        self.row = Campaign.objects.get(pk=self.campaign["id"])
        self.now = timezone.now()

    def rate(self, micro, set_at):
        return CampaignRate.objects.create(campaign=self.row, currency="USD", micro_minor_per_impression=micro,
                                           set_by_account_id=uuid4(), set_at=set_at)

    def events(self, count, *, received, outcome="valid", kind="impression", held=False):
        decision = AdDecision.objects.filter(campaign=self.row).first() or AdDecision.objects.first()
        made = []
        for _ in range(count):
            other = AdDecision.objects.create(account_id=self.viewer, campaign=self.row,
                                              creative_version=decision.creative_version,
                                              placement_id=decision.placement_id, placement_key="feed_native",
                                              issued_at=received - timedelta(seconds=5),
                                              expires_at=received + timedelta(minutes=5))
            hold = None if outcome != "valid" else (received + timedelta(hours=24 if not held else 10 ** 4))
            made.append(AdEvent.objects.create(decision=other, kind=kind, received_at=received, outcome=outcome,
                                               reason_code="accepted" if outcome == "valid" else "excess_rate",
                                               hold_until=hold))
        return made

    def test_valid_impressions_past_their_hold_become_one_line_rounded_half_up_once(self):
        self.decide()
        self.rate(2_500, self.now - timedelta(days=3))  # a CPM of 2.5 minor units
        self.events(3, received=self.now - timedelta(days=2))
        [line] = billing.compute_lines(self.now)
        # 3 x 2,500 = 7,500 micro-minor: 0.0075 minor, rounded half-up once on the line (never per impression).
        self.assertEqual((line.book, line.currency, line.valid_impressions, line.amount_micro_minor,
                          line.amount_minor), ("sandbox", "USD", 3, 7_500, 0))
        self.events(197, received=self.now - timedelta(days=2))
        [second] = billing.compute_lines(self.now)
        self.assertEqual((second.valid_impressions, second.amount_micro_minor, second.amount_minor),
                         (197, 492_500, 0))
        self.events(201, received=self.now - timedelta(days=2))
        [third] = billing.compute_lines(self.now)
        self.assertEqual((third.amount_micro_minor, third.amount_minor), (502_500, 1))

    def test_invalid_held_click_still_on_hold_and_unpriced_impressions_are_never_counted(self):
        self.decide()
        self.events(2, received=self.now - timedelta(days=5))  # before any rate was in effect
        self.rate(1_000_000, self.now - timedelta(days=4))
        counted = self.events(2, received=self.now - timedelta(days=2))
        self.events(2, received=self.now - timedelta(days=2), outcome="invalid")
        self.events(1, received=self.now - timedelta(days=2), outcome="held")
        self.events(1, received=self.now - timedelta(days=2), kind="click")
        self.events(1, received=self.now - timedelta(days=2), held=True)
        [line] = billing.compute_lines(self.now)
        self.assertEqual((line.valid_impressions, line.amount_minor), (2, 2))
        self.assertEqual(set(AdEvent.objects.filter(invoice_line=line).values_list("id", flat=True)),
                         {event.id for event in counted})

    def test_each_impression_is_counted_once_at_the_rate_in_effect_when_it_was_received(self):
        self.decide()
        old = self.rate(1_000_000, self.now - timedelta(days=4))
        self.events(2, received=self.now - timedelta(days=3))
        new = self.rate(3_000_000, self.now - timedelta(days=2, hours=12))
        self.events(1, received=self.now - timedelta(days=2))
        lines = sorted(billing.compute_lines(self.now), key=lambda line: line.micro_minor_per_impression)
        self.assertEqual([(line.rate_id, line.valid_impressions, line.amount_minor) for line in lines],
                         [(old.id, 2, 2), (new.id, 1, 3)])
        self.assertEqual(billing.compute_lines(self.now), [])  # re-running counts nothing again
        self.assertEqual(AdInvoiceLine.objects.count(), 2)

    def test_the_database_keeps_lines_sandbox_exact_and_on_valid_impressions_only(self):
        self.decide()
        rate = self.rate(2_000_000, self.now - timedelta(days=4))
        base = dict(campaign=self.row, rate=rate, currency="USD", micro_minor_per_impression=2_000_000,
                    valid_impressions=1, amount_micro_minor=2_000_000, amount_minor=2, billable_before=self.now)
        for change in ({"book": "live"}, {"amount_micro_minor": 2_000_001}, {"amount_minor": 3},
                       {"valid_impressions": 0, "amount_micro_minor": 0, "amount_minor": 0}):
            with self.subTest(change=change), self.assertRaises(IntegrityError), transaction.atomic():
                AdInvoiceLine.objects.create(**{**base, **change})
        line = AdInvoiceLine.objects.create(**base)
        [invalid_event] = self.events(1, received=self.now - timedelta(days=2), outcome="invalid")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AdEvent.objects.filter(pk=invalid_event.pk).update(invoice_line=line)

    def test_the_job_refuses_without_the_pricing_policy_and_reports_its_count(self):
        self.decide()
        self.rate(1_000_000, self.now - timedelta(days=4))
        self.events(1, received=self.now - timedelta(days=2))
        with override_settings(ADVERTISING_POLICY=DELIVERY_POLICY), self.assertRaises(CommandError):
            call_command("compute_sandbox_invoice_lines", stdout=StringIO())
        self.assertFalse(AdInvoiceLine.objects.exists())
        out = StringIO()
        call_command("compute_sandbox_invoice_lines", stdout=out)
        self.assertIn("Sandbox invoice lines computed: 1", out.getvalue())

    def test_lines_touch_no_campaign_budget(self):
        self.decide()
        before = Campaign.objects.values_list("budget_total_minor", "version").get(pk=self.row.pk)
        self.rate(1_000_000, self.now - timedelta(days=4))
        self.events(5, received=self.now - timedelta(days=2))
        billing.compute_lines(self.now)
        self.assertEqual(Campaign.objects.values_list("budget_total_minor", "version").get(pk=self.row.pk), before)
