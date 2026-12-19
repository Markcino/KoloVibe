"""#322 A4: sponsored-item selection (DEC-P2-27 O4 and O5).

The flags stay closed in the code; these tests open LIVE_DELIVERY and wire a consent reader only inside a patch, to
exercise the path that will run once both are approved. Policy values for delivery come from the committed policy
YAML (the live `advertising.delivery` block), plus test-only deployment values (placement ids, decision lifetime).
"""
from datetime import timedelta
from pathlib import Path
from unittest import mock
from uuid import uuid4

import yaml
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from service import consent, delivery, flags, policy
from service.errors import ApiError
from service.models import AdDecision, Advertiser, Campaign

from .support import PLACEMENT, POLICY, CampaignTestCase

ROOT = Path(__file__).resolve().parents[3]
YAML = yaml.safe_load((ROOT / "docs/architecture/PHASE-02_Provisional_Policy.yaml").read_text())
EXPLORE = "3d0d4f0e-2b8a-4c55-8a51-7f7b1f2e9a10"
# Test-only deployment values: placement ids are configuration. The decision lifetime is the committed DEC-P2-30 P1 value.
DELIVERY = {**YAML["advertising"]["delivery"], "placements": {"feed_native": PLACEMENT, "explore_native": EXPLORE}}
DELIVERY_POLICY = {**POLICY, "approved_placement_ids": [PLACEMENT, EXPLORE], "delivery": DELIVERY}


def consenting(*accounts, version=1, purposes=consent.PURPOSES):
    allowed = {str(a) for a in accounts}

    def reader(account_id, purpose):
        return {"granted": str(account_id) in allowed and purpose in purposes, "version": version}
    return mock.patch.object(consent, "READER", reader)


def live():
    return mock.patch.object(flags, "LIVE_DELIVERY", True)


class PolicyValueTests(SimpleTestCase):
    def test_live_keys_carry_exactly_the_owner_approved_o4_values(self):
        approved = YAML["dec_p2_27"]["advertising_delivery"]
        block = YAML["advertising"]["delivery"]
        for key in ("first_ad_after_organic_items", "max_one_ad_per_items", "per_campaign_per_account_daily_cap",
                    "per_campaign_per_account_weekly_cap", "impression_visible_percent", "impression_visible_ms",
                    "click_min_dwell_ms", "billable_hold_hours", "targeting", "advertising_id",
                    "automatic_account_penalty", "unavailable_slot", "consent"):
            self.assertEqual(block[key], approved[key], key)
        self.assertEqual(policy.DELIVERY_PLACEMENT_KEYS, tuple(approved["placements"]))
        # DEC-P2-30 P1: a served decision expires after 5 minutes (AD-Policies 3.1).
        self.assertEqual(block["decision_ttl_seconds"], YAML["dec_p2_30"]["advertising_delivery"]["decision_ttl_seconds"])
        self.assertEqual(block["decision_ttl_seconds"], 300)
        # Not an owner value: the deployment supplies placement ids, so the committed block alone fails closed.
        self.assertEqual(block["placements"], {})
        self.assertEqual(set(block), policy.DELIVERY_KEYS)

    def test_the_committed_block_alone_fails_closed(self):
        with override_settings(ADVERTISING_POLICY={**DELIVERY_POLICY, "delivery": YAML["advertising"]["delivery"]}):
            with self.assertRaises(ApiError) as caught:
                policy.delivery()
        self.assertEqual(caught.exception.code, "policy_unavailable")

    def test_a_restated_fixed_answer_or_extra_key_is_refused(self):
        for change in ({"targeting": "behavioural"}, {"advertising_id": True}, {"automatic_account_penalty": True},
                       {"unavailable_slot": "placeholder"}, {"extra": 1}, {"max_one_ad_per_items": 1},
                       {"per_campaign_per_account_daily_cap": 11},
                       {"placements": {"feed_native": PLACEMENT, "profile_banner": EXPLORE}},
                       {"placements": {"feed_native": str(uuid4())}}):
            with self.subTest(change=change), override_settings(
                    ADVERTISING_POLICY={**DELIVERY_POLICY, "delivery": {**DELIVERY, **change}}):
                with self.assertRaises(ApiError):
                    policy.delivery()
        with override_settings(ADVERTISING_POLICY=DELIVERY_POLICY):
            self.assertEqual(policy.delivery()["per_campaign_per_account_daily_cap"], 3)


@override_settings(ADVERTISING_POLICY=DELIVERY_POLICY)
class DeliveryTestCase(CampaignTestCase):
    def setUp(self):
        super().setUp()
        self.viewer = uuid4()

    def active_campaign(self, placement=PLACEMENT, **extra):
        campaign = self.create_campaign(placement_id=placement, **extra)
        self.approved_creative(campaign)
        status, submitted = self.submit_campaign(campaign)
        assert status == 202, (status, submitted)
        self.review("campaign", submitted["id"])
        now = timezone.now()
        Campaign.objects.filter(pk=campaign["id"]).update(state="active", starts_at=now - timedelta(hours=1),
                                                          ends_at=now + timedelta(days=5))
        return campaign

    def ask(self, actor=None, placement=PLACEMENT, **extra):
        body = {"placement_id": placement, "consent_version": 1, "format": "native", "organic_position": 4,
                "organic_since_last_sponsored": None, **extra}
        return self.call("ad_decision", body, actor=actor or self.viewer)


class ClosedFlagTests(DeliveryTestCase):
    def test_the_flag_is_closed_and_every_slot_collapses_without_storing_anything(self):
        self.assertFalse(flags.LIVE_DELIVERY)
        self.active_campaign()
        with consenting(self.viewer):
            self.assertEqual(self.ask(), (204, None))
        self.assertFalse(AdDecision.objects.exists())

    def test_a_malformed_request_is_still_400(self):
        for change in ({"format": "banner"}, {"organic_position": -1}, {"placement_id": "x"}, {"unknown": 1},
                       {"consent_version": 0}, {"advertising_id": "abc"}):
            with self.subTest(change=change):
                self.assertEqual(self.ask(**change)[0], 400)

    def test_only_signed_in_customers_with_a_verified_email_may_ask(self):
        self.assertEqual(self.call("ad_decision", {}, actor=self.viewer, role="moderator", mfa=True)[0], 403)
        self.assertEqual(self.call("ad_decision", {}, actor=self.viewer, verified=False)[0], 403)


class SelectionTests(DeliveryTestCase):
    def test_a_consenting_viewer_gets_one_labelled_item_without_price_campaign_or_destination(self):
        campaign = self.active_campaign()
        with live(), consenting(self.viewer):
            status, body = self.ask()
        self.assertEqual(status, 202)
        self.assertEqual(set(body), {"decision_id", "mac", "expires_at", "advertiser_name", "headline", "body",
                                     "label"})
        self.assertEqual((body["label"], body["advertiser_name"]), ("Sponsored", "Monrovia Live"))
        row = AdDecision.objects.get(pk=body["decision_id"])
        self.assertEqual((str(row.campaign_id), row.account_id, row.placement_key),
                         (campaign["id"], self.viewer, "feed_native"))
        self.assertTrue(delivery.mac_matches(row, self.viewer, body["mac"]))
        self.assertFalse(delivery.mac_matches(row, uuid4(), body["mac"]))
        self.assertEqual(row.expires_at - row.issued_at, timedelta(seconds=300))

    def test_without_consent_no_sponsored_item_is_shown(self):
        self.active_campaign()
        with live():
            self.assertEqual(self.ask(), (204, None))  # Identity unreachable here: not granted (fails closed)
            with consenting(uuid4()):
                self.assertEqual(self.ask(), (204, None))  # someone else's consent
            with consenting(self.viewer, purposes=(consent.MEASUREMENT,)):
                self.assertEqual(self.ask(), (204, None))  # the wrong purpose
            with consenting(self.viewer, version=2):
                self.assertEqual(self.ask(), (204, None))  # consent to another wording version
            with mock.patch.object(consent, "READER", side_effect=RuntimeError, new_callable=mock.Mock):
                self.assertEqual(self.ask(), (204, None))  # the authority is failing
        self.assertFalse(AdDecision.objects.exists())

    def test_withdrawal_applies_to_the_next_request(self):
        self.active_campaign()
        with live():
            with consenting(self.viewer):
                self.assertEqual(self.ask()[0], 202)
            with consenting():
                self.assertEqual(self.ask(), (204, None))

    def test_density_first_after_the_fourth_organic_item_and_at_most_one_in_six(self):
        self.active_campaign()
        with live(), consenting(self.viewer):
            self.assertEqual(self.ask(organic_position=3)[0], 204)
            self.assertEqual(self.ask(organic_position=9, organic_since_last_sponsored=4)[0], 204)
            self.assertEqual(self.ask(organic_position=4)[0], 202)
            self.assertEqual(self.ask(organic_position=10, organic_since_last_sponsored=5)[0], 202)

    def test_only_native_cards_on_the_approved_feed_and_explore_placements(self):
        self.active_campaign()
        explore = self.active_campaign(placement=EXPLORE)
        with live(), consenting(self.viewer):
            self.assertEqual(self.ask(format="video")[0], 204)
            self.assertEqual(self.ask(format="image")[0], 204)
            self.assertEqual(self.ask(placement=str(uuid4()))[0], 404)
            status, body = self.ask(placement=EXPLORE)
        self.assertEqual(status, 202)
        row = AdDecision.objects.get(pk=body["decision_id"])
        self.assertEqual((str(row.campaign_id), row.placement_key), (explore["id"], "explore_native"))

    def test_caps_three_a_day_and_ten_a_week_per_campaign_per_account(self):
        self.active_campaign()

        def age(days):
            AdDecision.objects.filter(account_id=self.viewer).update(issued_at=timezone.now() - timedelta(days=days))

        with live(), consenting(self.viewer):
            for _ in range(3):
                self.assertEqual(self.ask()[0], 202)
            self.assertEqual(self.ask(), (204, None))  # 3 in 24 hours
            other = uuid4()
            with consenting(other):
                self.assertEqual(self.ask(actor=other)[0], 202)  # another account has its own cap
            age(2)  # out of the daily window, still in the weekly one
            for _ in range(3):
                self.assertEqual(self.ask()[0], 202)
            age(2)
            for _ in range(3):
                self.assertEqual(self.ask()[0], 202)
            age(2)
            self.assertEqual(self.ask()[0], 202)  # the 10th in 7 days
            age(2)
            self.assertEqual(self.ask(), (204, None))  # 10 in the week: no 11th
            self.assertEqual(AdDecision.objects.filter(account_id=self.viewer).count(), 10)
            age(8)
            self.assertEqual(self.ask()[0], 202)

    def test_caps_are_per_campaign_and_pacing_picks_the_least_delivered_campaign(self):
        first = self.active_campaign()
        second = self.active_campaign()
        with live(), consenting(self.viewer):
            served = [AdDecision.objects.get(pk=self.ask()[1]["decision_id"]).campaign_id for _ in range(6)]
            self.assertEqual(self.ask(), (204, None))
        self.assertEqual(sorted(str(c) for c in set(served)), sorted([first["id"], second["id"]]))
        self.assertEqual([served.count(c) for c in set(served)], [3, 3])

    def test_ineligible_campaigns_are_never_served(self):
        campaign = self.active_campaign()
        cases = [
            ("approved, not active", {"state": "approved"}),
            ("paused", {"state": "paused"}),
            ("suspended", {"state": "suspended"}),
            ("not started", {"starts_at": timezone.now() + timedelta(hours=1)}),
            ("ended", {"ends_at": timezone.now() - timedelta(minutes=1)}),
        ]
        original = Campaign.objects.filter(pk=campaign["id"]).values("state", "starts_at", "ends_at")[0]
        with live(), consenting(self.viewer):
            for label, change in cases:
                with self.subTest(label):
                    Campaign.objects.filter(pk=campaign["id"]).update(**{**original, **change})
                    self.assertEqual(self.ask(), (204, None))
            Campaign.objects.filter(pk=campaign["id"]).update(**original)
            Advertiser.objects.filter(pk=self.org).update(state="suspended")
            self.assertEqual(self.ask(), (204, None))
            Advertiser.objects.filter(pk=self.org).update(state="verified")
            # The advertiser's own team is never served its own ad.
            for member in (self.owner, self.manager, self.analyst):
                with consenting(member):
                    self.assertEqual(self.ask(actor=member), (204, None))
            self.assertEqual(self.ask()[0], 202)

    def test_no_approved_creative_means_no_item(self):
        campaign = self.active_campaign()
        from service.models import CreativeVersion
        CreativeVersion.objects.filter(creative__campaign_id=campaign["id"]).update(state="suspended")
        with live(), consenting(self.viewer):
            self.assertEqual(self.ask(), (204, None))

    def test_a_replayed_request_returns_the_same_decision_and_counts_once(self):
        self.active_campaign()
        with live(), consenting(self.viewer):
            body = {"placement_id": PLACEMENT, "consent_version": 1, "format": "native", "organic_position": 4}
            first = self.call("ad_decision", body, actor=self.viewer, key="replay-key-0000000001")
            again = self.call("ad_decision", body, actor=self.viewer, key="replay-key-0000000001")
        self.assertEqual(first, again)
        self.assertEqual(AdDecision.objects.count(), 1)

    def test_missing_lifetime_is_policy_unavailable_not_a_guess(self):
        self.active_campaign()
        with override_settings(ADVERTISING_POLICY={**DELIVERY_POLICY,
                                                   "delivery": {**DELIVERY, "decision_ttl_seconds": None}}):
            with live(), consenting(self.viewer):
                status, body = self.ask()
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_the_selection_reads_no_personal_or_behavioural_input(self):
        code = Path(delivery.__file__).read_text().split('"""', 2)[2].lower()  # the code after the docstring
        for word in ("watch", "engagement", "points", "location", "device", "advertising_id", "fields[\"context"):
            self.assertNotIn(word, code)
