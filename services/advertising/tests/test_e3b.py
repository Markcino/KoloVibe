"""AD E3b: creative appeals, campaign enforcement and owner-only budget commands."""
from uuid import uuid4

from django.test import override_settings

from service.models import (Advertiser, AdvertisingGrant, AuditEvent, Campaign, CampaignBudgetChange,
                            CampaignStateEvent, CreativeAppeal, CreativeAppealDecision, CreativeVersion,
                            AdvertiserMembership)

from .support import POLICY, CampaignTestCase, proof

BUDGET_PURPOSE = "p2_post_advertisers_id_campaigns_campaign_budget"
SUSPEND_PURPOSE = "p2_post_admin_campaigns_id_suspend"
RESTORE_PURPOSE = "p2_post_admin_campaigns_id_restore"


class BudgetChangeTests(CampaignTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = self.create_campaign()

    def command(self, amount="150.00", *, version_number=None, currency="USD"):
        return {"advertiser_id": self.org, "campaign_id": self.campaign["id"],
                "version": Campaign.objects.get(pk=self.campaign["id"]).version if version_number is None
                else version_number,
                "budget": {"amount": amount, "currency": currency}}

    def test_owner_can_lower_without_a_proof_and_every_change_is_append_only(self):
        data = self.command()
        status, body = self.call("campaign_budget_change", data, actor=self.owner)
        self.assertEqual((status, body["budget"], body["version"]),
                         (202, {"amount": "150.00", "currency": "USD"}, 2))
        change = CampaignBudgetChange.objects.get()
        self.assertEqual((change.from_minor, change.to_minor, change.changed_by_account_id),
                         (25000, 15000, self.owner))
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.campaign_updated").exists())

    def test_raise_requires_an_exact_action_bound_proof_and_replay_is_effect_once(self):
        data = self.command("500.00")
        self.assertEqual(self.call("campaign_budget_change", data, actor=self.owner)[1]["code"],
                         "step_up_required")
        wrong = proof(BUDGET_PURPOSE, self.campaign["id"], {**data, "budget": {"amount": "400.00",
                                                                              "currency": "USD"}})
        self.assertEqual(self.call("campaign_budget_change", data, actor=self.owner, step_up=wrong)[1]["code"],
                         "step_up_required")
        attestation = proof(BUDGET_PURPOSE, self.campaign["id"], data)
        first = self.call("campaign_budget_change", data, actor=self.owner, step_up=attestation,
                          key="budget-change-key-0001")
        replay = self.call("campaign_budget_change", data, actor=self.owner, step_up=None,
                           key="budget-change-key-0001")
        self.assertEqual(first, replay)
        self.assertEqual(CampaignBudgetChange.objects.count(), 1)
        changed = {**data, "budget": {"amount": "450.00", "currency": "USD"}}
        status, body = self.call("campaign_budget_change", changed, actor=self.owner,
                                 step_up=proof(BUDGET_PURPOSE, self.campaign["id"], changed),
                                 key="budget-change-key-0001")
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))

    def test_budget_changes_are_owner_only_and_keep_the_currency_and_current_version(self):
        for actor in (self.manager, self.analyst, uuid4()):
            with self.subTest(actor=actor):
                self.assertEqual(self.call("campaign_budget_change", self.command(), actor=actor)[0], 404)
        self.assertEqual(self.call("campaign_budget_change", self.command(currency="LRD"), actor=self.owner)[0],
                         400)
        self.assertEqual(
            self.call("campaign_budget_change", self.command(version_number=2), actor=self.owner)[1]["code"],
            "stale_version")
        self.assertEqual(
            self.call("campaign_budget_change", self.command("250.00"), actor=self.owner)[1]["code"],
            "budget_unchanged")
        self.assertFalse(CampaignBudgetChange.objects.exists())

    def test_budget_policy_and_campaign_state_fail_closed(self):
        without_policy = {key: value for key, value in POLICY.items() if key != "campaign_currencies"}
        with override_settings(ADVERTISING_POLICY=without_policy):
            self.assertEqual(self.call("campaign_budget_change", self.command(), actor=self.owner)[1]["code"],
                             "policy_unavailable")
        Campaign.objects.filter(pk=self.campaign["id"]).update(state="suspended")
        self.assertEqual(self.call("campaign_budget_change", self.command(), actor=self.owner)[1]["code"],
                         "state_conflict")
        self.assertFalse(CampaignBudgetChange.objects.exists())

    def test_cross_advertiser_campaigns_are_not_disclosed(self):
        rival_owner, rival = self.register(name="Rival")
        Advertiser.objects.filter(pk=rival["id"]).update(state="verified")
        rival_campaign = self.create_campaign(actor=rival_owner, advertiser_id=rival["id"])
        data = {"advertiser_id": self.org, "campaign_id": rival_campaign["id"], "version": 1,
                "budget": {"amount": "100.00", "currency": "USD"}}
        self.assertEqual(self.call("campaign_budget_change", data, actor=self.owner)[0], 404)


class CampaignEnforcementTests(CampaignTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = self.create_campaign()
        self.approved_creative(self.campaign)
        self.submit_campaign(self.campaign)
        status, self.approved = self.review("campaign", self.campaign["id"])
        self.assertEqual(status, 202, self.approved)

    def command(self, operation, actor, *, role="moderator", reason="policy_breach", attest=True):
        current = Campaign.objects.get(pk=self.campaign["id"])
        data = {"campaign_id": self.campaign["id"], "version": current.version, "reason_code": reason}
        purpose = SUSPEND_PURPOSE if operation == "campaign_suspend" else RESTORE_PURPOSE
        return self.call(operation, data, actor=actor, role=role, mfa=True,
                         step_up=proof(purpose, self.campaign["id"], data) if attest else None)

    def test_suspend_and_restore_need_step_up_grant_version_and_a_different_actor(self):
        self.assertEqual(self.command("campaign_suspend", self.reviewer, attest=False)[1]["code"],
                         "step_up_required")
        status, suspended = self.command("campaign_suspend", self.reviewer)
        self.assertEqual((status, suspended["state"]), (202, "suspended"))
        self.assertEqual(CampaignStateEvent.objects.filter(campaign_id=self.campaign["id"],
                                                           to_state="suspended").count(), 1)
        self.assertEqual(self.command("campaign_restore", self.reviewer)[1]["code"], "separation_of_duties")
        status, restored = self.command("campaign_restore", uuid4(), role="administrator")
        self.assertEqual((status, restored["state"]), (202, "approved"))
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.campaign_review_decided").exists())

    def test_moderator_grants_and_independence_are_rechecked_at_enforcement_time(self):
        outsider = uuid4()
        self.assertEqual(self.command("campaign_suspend", outsider)[1]["code"], "review_grant_required")
        self.assertEqual(self.command("campaign_suspend", self.manager)[1]["code"], "review_grant_required")
        self.ad_review_grant(self.manager)
        self.assertEqual(self.command("campaign_suspend", self.manager)[1]["code"], "reviewer_conflict")
        AdvertisingGrant.objects.filter(account_id=self.reviewer).update(state="revoked")
        self.assertEqual(self.command("campaign_suspend", self.reviewer)[1]["code"], "review_grant_required")

    def test_reason_policy_version_state_and_replay_are_enforced_once(self):
        self.assertEqual(self.command("campaign_suspend", self.reviewer, reason="made_up")[0], 400)
        current = self.get_campaign(self.campaign)
        data = {"campaign_id": self.campaign["id"], "version": current["version"], "reason_code": "policy_breach"}
        first = self.call("campaign_suspend", data, actor=self.reviewer, role="moderator", mfa=True,
                          step_up=proof(SUSPEND_PURPOSE, self.campaign["id"], data), key="suspend-key-000000001")
        replay = self.call("campaign_suspend", data, actor=self.reviewer, role="moderator", mfa=True,
                           key="suspend-key-000000001")
        self.assertEqual(first, replay)
        self.assertEqual(CampaignStateEvent.objects.filter(campaign_id=self.campaign["id"],
                                                           to_state="suspended").count(), 1)
        conflict_data = {**data, "reason_code": "appeal_upheld"}
        status, body = self.call("campaign_suspend", conflict_data, actor=self.reviewer, role="moderator", mfa=True,
                                 step_up=proof(SUSPEND_PURPOSE, self.campaign["id"], conflict_data),
                                 key="suspend-key-000000001")
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))

    def test_suspend_replay_rechecks_the_grant_before_returning_cached_state(self):
        current = Campaign.objects.get(pk=self.campaign["id"])
        data = {"campaign_id": self.campaign["id"], "version": current.version,
                "reason_code": "policy_breach"}
        first = self.call(
            "campaign_suspend", data, actor=self.reviewer, role="moderator", mfa=True,
            step_up=proof(SUSPEND_PURPOSE, self.campaign["id"], data), key="suspend-revoked-key-001")
        self.assertEqual(first[0], 202)
        AdvertisingGrant.objects.filter(account_id=self.reviewer, grant="ad_review").update(state="revoked")
        replay = self.call("campaign_suspend", data, actor=self.reviewer, role="moderator", mfa=True,
                           key="suspend-revoked-key-001")
        self.assertEqual((replay[0], replay[1]["code"]), (403, "review_grant_required"))
        self.assertEqual(CampaignStateEvent.objects.filter(campaign_id=self.campaign["id"],
                                                           to_state="suspended").count(), 1)

    def test_restore_replay_rechecks_current_or_past_membership_before_cached_state(self):
        self.command("campaign_suspend", self.reviewer)
        restorer = uuid4()
        self.ad_review_grant(restorer)
        current = Campaign.objects.get(pk=self.campaign["id"])
        data = {"campaign_id": self.campaign["id"], "version": current.version,
                "reason_code": "appeal_upheld"}
        first = self.call(
            "campaign_restore", data, actor=restorer, role="moderator", mfa=True,
            step_up=proof(RESTORE_PURPOSE, self.campaign["id"], data), key="restore-member-key-0001")
        self.assertEqual(first[0], 202)
        AdvertiserMembership.objects.create(
            advertiser_id=self.org, account_id=restorer, role=AdvertiserMembership.Role.MANAGER,
            state=AdvertiserMembership.State.REMOVED, granted_by_account_id=self.owner)
        replay = self.call("campaign_restore", data, actor=restorer, role="moderator", mfa=True,
                           key="restore-member-key-0001")
        self.assertEqual((replay[0], replay[1]["code"]), (409, "reviewer_conflict"))

    def test_restore_rechecks_advertiser_policy_and_approved_creative(self):
        self.command("campaign_suspend", self.reviewer)
        other = uuid4()
        CreativeVersion.objects.filter(creative__campaign_id=self.campaign["id"]).update(state="rejected")
        self.assertEqual(self.command("campaign_restore", other, role="administrator")[1]["code"],
                         "creative_not_approved")
        CreativeVersion.objects.filter(creative__campaign_id=self.campaign["id"]).update(state="approved")
        with override_settings(ADVERTISING_POLICY={key: value for key, value in POLICY.items()
                                                  if key != "campaign_currencies"}):
            self.assertEqual(self.command("campaign_restore", other, role="administrator")[1]["code"],
                             "policy_unavailable")

    def test_draft_campaigns_and_unknown_campaigns_cannot_be_suspended(self):
        draft = self.create_campaign()
        data = {"campaign_id": draft["id"], "version": 1, "reason_code": "policy_breach"}
        status, body = self.call("campaign_suspend", data, actor=self.reviewer, role="moderator", mfa=True,
                                 step_up=proof(SUSPEND_PURPOSE, draft["id"], data))
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        missing = str(uuid4())
        data = {"campaign_id": missing, "version": 1, "reason_code": "policy_breach"}
        status, body = self.call("campaign_suspend", data, actor=self.reviewer, role="moderator", mfa=True,
                                 step_up=proof(SUSPEND_PURPOSE, missing, data))
        self.assertEqual((status, body["code"]), (404, "not_found"))


class CreativeAppealTests(CampaignTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = self.create_campaign()
        self.creative, submitted = self.submitted_creative(self.campaign)
        status, self.rejected = self.review("creative", submitted["id"], "reject", "misleading_claim")
        self.assertEqual(status, 202, self.rejected)
        self.admin = uuid4()

    def command_data(self, *, reason="misleading_claim", version_number=None):
        current = CreativeVersion.objects.get(pk=self.rejected["id"])
        return {"advertiser_id": self.org, "campaign_id": self.campaign["id"], "creative_id": self.creative["id"],
                "version_id": self.rejected["id"], "version": current.version if version_number is None
                else version_number, "reason_code": reason}

    def command(self, *, actor=None, reason="misleading_claim", version_number=None, key="auto"):
        data = self.command_data(reason=reason, version_number=version_number)
        return data, self.call("creative_appeal", data, actor=actor or self.owner, key=key)

    def appeal(self, **kwargs):
        data, result = self.command(**kwargs)
        self.assertEqual(result[0], 202, result)
        return data, result[1]

    def decide(self, appealed, outcome="approve", actor=None, key="auto", **extra):
        data = {"version_id": appealed["id"], "outcome": outcome, "reason_code": "policy_compliant",
                "policy_version": "ad_creative_review_v1", "version": appealed["version"], **extra}
        return self.call("creative_appeal_decide", data, actor=actor or self.admin, role="administrator", mfa=True,
                         key=key)

    def test_owner_can_appeal_once_and_replay_is_effect_once(self):
        data, first = self.command(key="creative-appeal-key-001")
        replay = self.call("creative_appeal", data, actor=self.owner, key="creative-appeal-key-001")
        self.assertEqual(first, replay)
        appealed = first[1]
        self.assertEqual((appealed["state"], CreativeAppeal.objects.count()), ("appealed", 1))
        self.assertEqual(CreativeAppeal.objects.get().reason_code, "misleading_claim")
        current = CreativeVersion.objects.get(pk=appealed["id"])
        self.assertEqual(current.version, appealed["version"])
        status, body = self.call("creative_appeal", {**data, "reason_code": "policy_compliant"},
                                 actor=self.owner, key="creative-appeal-key-001")
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))
        _, result = self.command()
        self.assertEqual((result[0], result[1]["code"]), (409, "already_appealed"))
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.creative_review_decided").exists())

    def test_appeal_authorization_path_version_reason_and_policy_are_strict(self):
        data = self.command_data()
        self.assertEqual(self.call("creative_appeal", data, actor=self.manager)[0], 404)
        self.assertEqual(self.command(reason="made_up")[1][0], 400)
        self.assertEqual(self.command(version_number=self.rejected["version"] - 1)[1][1]["code"],
                         "stale_version")
        policy_without_reasons = {key: value for key, value in POLICY.items()
                                  if key != "creative_review_reason_codes"}
        with override_settings(ADVERTISING_POLICY=policy_without_reasons):
            self.assertEqual(self.command()[1][1]["code"], "policy_unavailable")
        rival_owner, rival = self.register(name="Rival")
        fields = {**self.command_data(), "advertiser_id": rival["id"]}
        self.assertEqual(self.call("creative_appeal", fields, actor=rival_owner)[0], 404)

    def test_administrator_decides_once_without_reviewer_identity_leaking_to_team(self):
        _, appealed = self.appeal()
        self.assertEqual(self.decide(appealed, actor=self.reviewer)[1]["code"], "separation_of_duties")
        first = self.decide(appealed, key="appeal-decision-key-0001")
        replay = self.decide(appealed, key="appeal-decision-key-0001")
        self.assertEqual(first, replay)
        status, approved = first
        self.assertEqual((status, approved["state"]), (202, "approved"))
        decision = CreativeAppealDecision.objects.get()
        self.assertEqual((decision.outcome, decision.decided_by_account_id), ("approve", self.admin))
        self.assertEqual(CreativeAppeal.objects.get().state, "approved")
        self.assertEqual(self.decide(appealed)[0], 404)
        self.assertNotIn(str(self.admin), str(approved))

    def test_rejected_appeal_stays_rejected_and_needs_current_policy_and_version(self):
        _, appealed = self.appeal()
        self.assertEqual(self.decide(appealed, "reject", policy_version="old")[1]["code"],
                         "policy_version_mismatch")
        self.assertEqual(self.decide(appealed, "reject", version=appealed["version"] - 1)[1]["code"],
                         "stale_version")
        status, rejected = self.decide(appealed, "reject")
        self.assertEqual((status, rejected["state"]), (202, "rejected"))
        self.assertEqual(CreativeAppeal.objects.get().state, "rejected")
        self.assertEqual(CreativeAppealDecision.objects.count(), 1)

    def test_approved_appeal_may_enter_the_campaign_review_path_without_delivery(self):
        _, appealed = self.appeal()
        status, approved = self.decide(appealed)
        self.assertEqual(status, 202)
        self.submit_campaign(self.campaign)
        status, reviewed = self.review("campaign", self.campaign["id"])
        self.assertEqual((status, reviewed["state"]), (202, "approved"))
        self.assertEqual(CreativeVersion.objects.get(pk=approved["id"]).state, "approved")

    def test_only_the_latest_rejected_version_can_be_appealed(self):
        newer = self.call("creative_version_create", self.creative_body(
            self.campaign, creative_id=self.creative["id"], headline="New honest bread"), actor=self.owner)
        self.assertEqual(newer[0], 202)
        submitted = self.submit_version(self.campaign, self.creative, newer[1])
        self.assertEqual(submitted[0], 202)
        rejected_newer = self.review("creative", submitted[1]["id"], "reject", "misleading_claim")
        self.assertEqual(rejected_newer[0], 202)
        old_data = self.command_data()
        status, body = self.call("creative_appeal", old_data, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "newer_version_exists"))
        self.assertEqual(CreativeAppeal.objects.count(), 0)

    def test_old_pending_appeal_cannot_supersede_a_newer_approved_version(self):
        _, appealed = self.appeal()
        newer = self.call("creative_version_create", self.creative_body(
            self.campaign, creative_id=self.creative["id"], headline="Replacement bread"), actor=self.owner)
        self.assertEqual(newer[0], 202)
        submitted = self.submit_version(self.campaign, self.creative, newer[1])
        self.assertEqual(submitted[0], 202)
        approved_newer = self.review("creative", submitted[1]["id"])
        self.assertEqual(approved_newer[0], 202)
        status, body = self.decide(appealed, "approve")
        self.assertEqual((status, body["code"]), (409, "newer_version_exists"))
        self.assertEqual(CreativeVersion.objects.get(pk=appealed["id"]).state, "appealed")
        self.assertEqual(CreativeVersion.objects.get(pk=approved_newer[1]["id"]).state, "approved")

    def test_appeal_and_campaign_enforcement_use_distinct_audit_kinds(self):
        _, appealed = self.appeal()
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.creative_appeal_filed").exists())
        self.assertFalse(AuditEvent.objects.filter(kind="advertising.creative_review_decided",
                                                   actor_id=self.owner).exists())
        self.decide(appealed)
        campaign = self.create_campaign()
        self.approved_creative(campaign)
        self.submit_campaign(campaign)
        self.review("campaign", campaign["id"])
        # Enforcement uses its own audited facts, rather than borrowing review-decision evidence.
        current = Campaign.objects.get(pk=campaign["id"])
        suspend = {"campaign_id": campaign["id"], "version": current.version, "reason_code": "policy_breach"}
        self.call("campaign_suspend", suspend, actor=self.reviewer, role="moderator", mfa=True,
                  step_up=proof(SUSPEND_PURPOSE, campaign["id"], suspend))
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.campaign_suspended").exists())
        current = Campaign.objects.get(pk=campaign["id"])
        restore = {"campaign_id": campaign["id"], "version": current.version, "reason_code": "appeal_upheld"}
        self.call("campaign_restore", restore, actor=uuid4(), role="administrator", mfa=True,
                  step_up=proof(RESTORE_PURPOSE, campaign["id"], restore))
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.campaign_restored").exists())
