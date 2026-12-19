"""DEC-P2-30 P7 (#314): the eligible creator, checked against a provided Identity snapshot; no currency conversion,
no Points input, and payouts stay disabled."""
from datetime import date

from django.test import override_settings

from service import eligibility, policy

from .support import PAYEE_ELIGIBILITY, POLICY, LedgerTestCase

TODAY = date(2026, 12, 18)
ELIGIBLE = {"account_id": "00000000-0000-4000-8000-0000000000c1", "account_status": "active", "restrictions": [],
            "birth_date": "2008-12-18", "email_verified": True, "creator_agreement_accepted": True, "country": "LR"}


class EligibilityTests(LedgerTestCase):
    def reasons(self, **changes):
        return eligibility.check({**ELIGIBLE, **changes}, today=TODAY).reasons

    def test_an_eligible_creator_is_eligible_but_no_payout_is_enabled(self):
        result = eligibility.check(ELIGIBLE, today=TODAY)
        self.assertEqual((result.eligible, result.reasons, result.payouts_enabled), (True, (), False))
        self.assertFalse(eligibility.PAYOUTS_ENABLED)

    def test_each_condition_fails_on_its_own(self):
        for changes, expected in (
            ({"account_status": "deactivated"}, ("active",)),
            ({"account_status": "restricted"}, ("active", "not_restricted_or_suspended")),
            ({"account_status": "suspended"}, ("active", "not_restricted_or_suspended")),
            ({"restrictions": ["financial_hold"]}, ("not_restricted_or_suspended",)),
            ({"birth_date": "2008-12-19"}, ("age_18_or_over",)),  # 18 tomorrow
            ({"birth_date": None}, ("age_18_or_over",)),  # an unknown age is never eligible
            ({"email_verified": False}, ("verified_email",)),
            ({"creator_agreement_accepted": False}, ("creator_agreement_accepted",)),
            ({"country": "GH"}, ("jurisdiction",)),
            ({"country": None}, ("jurisdiction",)),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.reasons(**changes), expected)

    def test_a_malformed_or_extended_snapshot_is_unavailable_never_eligible(self):
        partial = {k: v for k, v in ELIGIBLE.items() if k != "email_verified"}
        for snapshot in (None, partial, {**ELIGIBLE, "points": 1000}, {**ELIGIBLE, "balance_minor": 10},
                         {**ELIGIBLE, "email_verified": "yes"}, {**ELIGIBLE, "birth_date": "18/12/2008"},
                         {**ELIGIBLE, "birth_date": 20081218}, {**ELIGIBLE, "account_id": "creator"},
                         {**ELIGIBLE, "account_status": "unknown"}, {**ELIGIBLE, "country": "lr"},
                         {**ELIGIBLE, "restrictions": "none"}):
            with self.subTest(snapshot=snapshot), self.assertRaises(eligibility.EligibilityUnavailable):
                eligibility.check(snapshot, today=TODAY)

    def test_the_identity_read_is_closed_by_default(self):
        with self.assertRaises(eligibility.EligibilityUnavailable) as raised:
            eligibility.identity_snapshot(ELIGIBLE["account_id"])
        self.assertEqual(raised.exception.code, "identity_read_unavailable")

    def test_earnings_are_paid_only_in_the_currency_earned(self):
        self.assertEqual(eligibility.payout_currency("LRD"), "LRD")
        self.assertEqual(eligibility.payout_currency("USD", "USD"), "USD")
        with self.assertRaises(eligibility.ConversionRefused):
            eligibility.payout_currency("LRD", "USD")
        with self.assertRaises(eligibility.ConversionRefused):
            eligibility.payout_currency("EUR")

    def test_without_the_eligibility_policy_nothing_is_eligible(self):
        for broken in (None, {**PAYEE_ELIGIBILITY, "conditions": PAYEE_ELIGIBILITY["conditions"][1:]},
                       {**PAYEE_ELIGIBILITY, "minimum_age_years": 17}, {**PAYEE_ELIGIBILITY, "jurisdictions": []},
                       {**PAYEE_ELIGIBILITY, "jurisdictions": ["Liberia"]},
                       {**PAYEE_ELIGIBILITY, "currency_conversion": "daily_rate"}):
            settings = {k: v for k, v in POLICY.items() if k != "payee_eligibility"}
            if broken is not None:
                settings["payee_eligibility"] = broken
            with self.subTest(broken=broken), override_settings(FINANCE_POLICY=settings):
                with self.assertRaises(policy.PolicyUnavailable):
                    eligibility.check(ELIGIBLE, today=TODAY)
                with self.assertRaises(policy.PolicyUnavailable):
                    eligibility.payout_currency("USD")
