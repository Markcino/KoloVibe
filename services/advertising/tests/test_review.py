"""AD E3 staff review of creative versions and campaigns (AD-R-007, 012, 023; AC-AD-021, 051)."""
from uuid import uuid4

from django.test import override_settings

from service.models import (Advertiser, AdvertisingGrant, AuditEvent, Campaign, CampaignReviewDecision,
                            CreativeReviewDecision, CreativeVersion)

from .support import POLICY, CampaignTestCase


class CreativeReviewTests(CampaignTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = self.create_campaign()
        self.creative, self.submitted = self.submitted_creative(self.campaign)

    def decide(self, claimed, outcome="approve", actor=None, **extra):
        data = {"version_id": claimed["id"], "outcome": outcome, "reason_code": "policy_compliant",
                "policy_version": "ad_creative_review_v1", "version": claimed["version"], **extra}
        return self.staff("creative_review_decide", data, actor)

    def claim(self, row, actor=None):
        return self.staff("creative_review_claim", {"version_id": row["id"], "version": row["version"]}, actor)

    def test_submit_claim_approve_with_reason_and_audit(self):
        status, queue = self.staff("creative_review_queue", {})
        self.assertEqual((status, [row["id"] for row in queue["items"]]), (200, [self.submitted["id"]]))
        status, claimed = self.claim(self.submitted)
        self.assertEqual((status, claimed["state"], claimed["review_state"]), (202, "submitted", "claimed"))
        team_view = self.call("creative_get", {"advertiser_id": self.org, "campaign_id": self.campaign["id"],
                                               "creative_id": self.creative["id"]}, actor=self.owner)[1]
        self.assertEqual(team_view["review_state"], "claimed")
        self.assertNotIn(str(self.reviewer), str(team_view))  # the team never learns who reviews
        status, decided = self.decide(claimed)
        self.assertEqual((status, decided["state"], decided["reason_code"]), (202, "approved", "policy_compliant"))
        decision = CreativeReviewDecision.objects.get()
        self.assertEqual((decision.decided_by_account_id, decision.outcome, decision.policy_version),
                         (self.reviewer, "approve", "ad_creative_review_v1"))
        kinds = set(AuditEvent.objects.values_list("kind", flat=True))
        self.assertLessEqual({"advertising.creative_submitted", "advertising.creative_review_queue_read",
                              "advertising.creative_review_claimed", "advertising.creative_review_decided"}, kinds)
        self.assertEqual(set(AuditEvent.objects.values_list("subject_type", flat=True)), {"advertiser", "account"})

    def test_reject_with_a_reason_and_request_changes(self):
        status, rejected = self.decide(self.claim(self.submitted)[1], "reject", reason_code="misleading_claim")
        self.assertEqual((status, rejected["state"], rejected["review_state"], rejected["reason_code"]),
                         (202, "rejected", "rejected", "misleading_claim"))
        team = self.versions(self.campaign, self.creative)[0]
        self.assertEqual((team["state"], team["reason_code"]), ("rejected", "misleading_claim"))
        data = self.creative_body(self.campaign, creative_id=self.creative["id"], headline="Honest bread")
        status, newer = self.call("creative_version_create", data, actor=self.owner)
        self.assertEqual(status, 202)
        _, again = self.submit_version(self.campaign, self.creative, newer)
        status, changes = self.decide(self.claim(again)[1], "changes_requested", reason_code="impersonation")
        self.assertEqual((status, changes["state"]), (202, "changes_requested"))
        self.assertEqual(CreativeVersion.objects.get(pk=self.submitted["id"]).state, "rejected")  # kept as decided

    def test_a_decision_needs_my_claim_the_current_version_and_policy(self):
        self.assertEqual(self.decide(self.submitted)[1]["code"], "claim_required")
        claimed = self.claim(self.submitted)[1]
        other = uuid4()
        self.ad_review_grant(other)
        self.assertEqual(self.decide(claimed, actor=other)[1]["code"], "claim_required")
        self.assertEqual(self.claim(claimed, actor=other)[1]["code"], "state_conflict")
        self.assertEqual(self.decide(claimed, version=1)[1]["code"], "stale_version")
        self.assertEqual(self.decide(claimed, policy_version="ad_creative_review_v0")[1]["code"],
                         "policy_version_mismatch")
        self.assertEqual(self.decide(claimed, reason_code="made_up")[0], 400)
        for outcome in ("remove", "hold", "restore", "Approve"):
            self.assertEqual(self.decide(claimed, outcome)[0], 400, outcome)
        for name in ("creative_review_reason_codes", "creative_review_policy_version"):
            with override_settings(ADVERTISING_POLICY={k: v for k, v in POLICY.items() if k != name}):
                self.assertEqual(self.decide(claimed)[1]["code"], "policy_unavailable", name)
        status, decided = self.decide(claimed)
        self.assertEqual(status, 202)
        self.assertEqual(self.decide(decided)[1]["code"], "state_conflict")  # decided once
        self.assertEqual(CreativeReviewDecision.objects.count(), 1)

    def test_a_replayed_decision_is_recorded_once(self):
        claimed = self.claim(self.submitted)[1]
        data = {"version_id": claimed["id"], "outcome": "approve", "reason_code": "policy_compliant",
                "policy_version": "ad_creative_review_v1", "version": claimed["version"]}
        first = self.staff("creative_review_decide", data, key="decide-key-000000001")
        second = self.staff("creative_review_decide", data, key="decide-key-000000001")
        self.assertEqual(first, second)
        self.assertEqual(CreativeReviewDecision.objects.count(), 1)

    def test_reviewers_need_a_covering_grant_and_never_review_their_own_advertiser(self):
        outsider = uuid4()
        self.assertEqual(self.staff("creative_review_queue", {}, outsider)[1]["code"], "review_grant_required")
        self.assertEqual(self.staff("creative_review_case", {"version_id": self.submitted["id"]}, outsider)[0], 404)
        # An advertiser_review grant is not an ad_review grant.
        AdvertisingGrant.objects.create(account_id=outsider, grant="advertiser_review", reason_code="x",
                                        requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        self.assertEqual(self.staff("creative_review_case", {"version_id": self.submitted["id"]}, outsider)[0], 404)
        elsewhere = uuid4()
        self.ad_review_grant(elsewhere, scope=uuid4())
        self.assertEqual(self.staff("creative_review_queue", {}, elsewhere)[1]["items"], [])
        self.assertEqual(self.claim(self.submitted, actor=elsewhere)[0], 404)
        here = uuid4()
        self.ad_review_grant(here, scope=self.org)
        self.assertEqual(len(self.staff("creative_review_queue", {}, here)[1]["items"]), 1)
        # A current member with a grant (created around the registry's refusal) still sees nothing.
        self.ad_review_grant(self.manager)
        self.assertEqual(self.staff("creative_review_queue", {}, self.manager)[1]["items"], [])
        self.assertEqual(self.claim(self.submitted, actor=self.manager)[0], 404)
        # A revoked grant applies at once.
        AdvertisingGrant.objects.filter(account_id=self.reviewer).update(state="revoked")
        self.assertEqual(self.staff("creative_review_case", {"version_id": self.submitted["id"]})[0], 404)

    def test_the_submitter_cannot_decide_their_own_version(self):
        submitter = uuid4()
        self.ad_review_grant(submitter)
        CreativeVersion.objects.filter(pk=self.submitted["id"]).update(submitted_by_account_id=submitter)
        self.assertEqual(self.claim(self.submitted, actor=submitter)[0], 404)

    def test_drafts_are_not_visible_to_reviewers(self):
        draft = self.create_creative(self.campaign)
        row = self.versions(self.campaign, draft)[0]
        self.assertEqual(self.staff("creative_review_case", {"version_id": row["id"]})[0], 404)

    def test_approval_needs_a_verified_advertiser_and_todays_policy(self):
        claimed = self.claim(self.submitted)[1]
        Advertiser.objects.filter(pk=self.org).update(state="suspended")
        self.assertEqual(self.decide(claimed)[1]["code"], "advertiser_suspended")
        Advertiser.objects.filter(pk=self.org).update(state="verified")
        with override_settings(ADVERTISING_POLICY={**POLICY, "creative_reserved_terms": ["bread"]}):
            self.assertEqual(self.decide(claimed)[1]["code"], "reserved_term")
        status, body = self.decide(claimed, "reject", reason_code="prohibited_category")
        self.assertEqual((status, body["state"]), (202, "rejected"))  # rejecting needs no standing check

    def test_no_claim_or_approval_once_the_campaign_is_closed(self):
        Campaign.objects.filter(pk=self.campaign["id"]).update(state="cancelled")
        self.assertEqual(self.claim(self.submitted)[1]["code"], "campaign_closed")
        Campaign.objects.filter(pk=self.campaign["id"]).update(state="draft")
        claimed = self.claim(self.submitted)[1]
        for state in ("cancelled", "rejected"):
            Campaign.objects.filter(pk=self.campaign["id"]).update(state=state)
            self.assertEqual(self.decide(claimed)[1]["code"], "campaign_closed", state)
        status, body = self.decide(claimed, "reject", reason_code="prohibited_category")
        self.assertEqual((status, body["state"]), (202, "rejected"))  # the item can still be closed out

    def test_reviewers_need_mfa_and_a_verified_email(self):
        status, _ = self.call("creative_review_queue", {}, actor=self.reviewer, role="moderator", mfa=False)
        self.assertEqual(status, 403)
        status, body = self.staff("creative_review_queue", {}, verified=False)
        self.assertEqual((status, body["code"]), (403, "verified_email_required"))
        self.assertEqual(self.staff("creative_review_queue", {}, role="administrator")[0], 200)


class CampaignReviewTests(CampaignTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = self.create_campaign()

    def ready(self):
        """An approved creative and a submitted campaign."""
        self.approved_creative(self.campaign)
        status, body = self.submit_campaign(self.campaign)
        assert status == 202, (status, body)
        return body

    def test_approval_after_an_approved_creative_and_the_campaign_stays_approved(self):
        submitted = self.ready()
        status, queue = self.staff("campaign_review_queue", {})
        self.assertEqual([row["id"] for row in queue["items"]], [submitted["id"]])
        status, decided = self.review("campaign", submitted["id"])
        self.assertEqual((status, decided["state"], decided["review_state"]), (202, "approved", "approved"))
        decision = CampaignReviewDecision.objects.get()
        self.assertEqual((decision.outcome, decision.reason_code), ("approve", "policy_compliant"))
        # Delivery is closed: nothing schedules or activates an approved campaign.
        self.assertEqual(Campaign.objects.get(pk=submitted["id"]).state, "approved")
        self.assertEqual(self.staff("campaign_review_queue", {})[1]["items"], [])
        history = list(Campaign.objects.get(pk=submitted["id"]).history.order_by("created_at")
                       .values_list("from_state", "to_state"))
        self.assertEqual(history, [("", "draft"), ("draft", "in_review"), ("in_review", "approved")])

    def test_a_campaign_with_only_a_submitted_creative_cannot_be_approved(self):
        self.submitted_creative(self.campaign)
        self.submit_campaign(self.campaign)
        status, body = self.review("campaign", self.campaign["id"])
        self.assertEqual((status, body["code"]), (409, "creative_not_approved"))

    def test_changes_requested_returns_a_draft_and_reject_is_final(self):
        submitted = self.ready()
        status, back = self.review("campaign", submitted["id"], "changes_requested", "schedule_unrealistic")
        self.assertEqual((status, back["state"], back["review_state"]), (202, "draft", "changes_requested"))
        data = self.campaign_body(campaign_id=back["id"], version=back["version"], name="Shorter sale")
        status, edited = self.call("campaign_update", data, actor=self.owner)
        self.assertEqual(status, 200)
        status, again = self.submit_campaign(self.campaign)
        self.assertEqual((status, again["review_state"]), (202, "submitted"))
        status, rejected = self.review("campaign", submitted["id"], "reject", "prohibited_category")
        self.assertEqual((status, rejected["state"]), (202, "rejected"))
        self.assertEqual(self.submit_campaign(self.campaign)[1]["code"], "state_conflict")
        self.assertEqual(CampaignReviewDecision.objects.count(), 2)

    def test_approval_rechecks_standing_and_schedule(self):
        submitted = self.ready()
        Advertiser.objects.filter(pk=self.org).update(state="restricted")
        self.assertEqual(self.review("campaign", submitted["id"])[1]["code"], "advertiser_not_verified")
        Advertiser.objects.filter(pk=self.org).update(state="verified")
        with override_settings(ADVERTISING_POLICY={**POLICY, "campaign_min_start_lead_hours": 24 * 7}):
            case = self.staff("campaign_review_case", {"campaign_id": submitted["id"]})[1]
            status, body = self.staff("campaign_review_decide", {
                "campaign_id": submitted["id"], "outcome": "approve", "reason_code": "policy_compliant",
                "policy_version": "ad_campaign_review_v1", "version": case["version"]})
            self.assertEqual((status, body["code"]), (409, "schedule_invalid"))

    def test_independence_scope_and_hidden_drafts(self):
        self.assertEqual(self.staff("campaign_review_case", {"campaign_id": self.campaign["id"]})[0], 404)  # draft
        submitted = self.ready()
        member = self.analyst  # a grant created around the registry refusal gives a member nothing
        self.ad_review_grant(member)
        self.assertEqual(self.staff("campaign_review_queue", {}, member)[1]["items"], [])
        self.assertEqual(self.staff("campaign_review_case", {"campaign_id": submitted["id"]}, member)[0], 404)
        elsewhere = uuid4()
        self.ad_review_grant(elsewhere, scope=uuid4())
        self.assertEqual(self.staff("campaign_review_case", {"campaign_id": submitted["id"]}, elsewhere)[0], 404)
        status, body = self.staff("campaign_review_case", {"campaign_id": submitted["id"], "assignment": "me"})
        self.assertEqual(status, 404)
        self.assertEqual(self.staff("campaign_review_queue", {"assignment": "everyone"})[0], 400)
        self.assertFalse(AuditEvent.objects.filter(kind="advertising.campaign_review_case_read").exists())
