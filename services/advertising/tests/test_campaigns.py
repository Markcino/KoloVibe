"""AD E3 campaigns, team side: verified advertisers only, object-level authorization, lifecycle and fail-closed policy."""
from uuid import uuid4

from django.test import override_settings

from service.models import Advertiser, AuditEvent, Campaign, CampaignStateEvent

from .support import POLICY, CampaignTestCase, future, proof

CLOSE = "p2_post_advertisers_id_close"


class CampaignDraftTests(CampaignTestCase):
    def test_owner_and_manager_create_drafts_and_every_member_reads_them(self):
        mine = self.create_campaign()
        self.assertEqual((mine["state"], mine["review_state"], mine["version"], mine["creative_ids"]),
                         ("draft", "not_submitted", 1, []))
        self.assertEqual(mine["budget"], {"amount": "250.00", "currency": "USD"})
        self.assertEqual(set(mine), {"id", "state", "version", "name", "starts_at", "ends_at", "placement_id",
                                     "budget", "review_state", "creative_ids"})
        self.create_campaign(actor=self.manager)
        for member in (self.owner, self.manager, self.analyst):
            status, body = self.call("campaign_list", {"advertiser_id": self.org}, actor=member)
            self.assertEqual((status, len(body["items"])), (200, 2))
            status, body = self.call("campaign_get", {"advertiser_id": self.org, "campaign_id": mine["id"]},
                                     actor=member)
            self.assertEqual((status, body["id"]), (200, mine["id"]))
        status, body = self.call("campaign_create", self.campaign_body(), actor=self.analyst)
        self.assertEqual((status, body["code"]), (404, "not_found"))
        history = CampaignStateEvent.objects.get(campaign_id=mine["id"])
        self.assertEqual((history.from_state, history.to_state, history.actor_account_id), ("", "draft", self.owner))
        self.assertEqual(AuditEvent.objects.filter(kind="advertising.campaign_created").count(), 2)

    def test_only_a_verified_advertiser_in_good_standing_prepares_campaigns(self):
        for state, code in (("pending_verification", "advertiser_not_verified"),
                            ("restricted", "advertiser_not_verified"), ("suspended", "advertiser_suspended"),
                            ("closed", "advertiser_closed")):
            Advertiser.objects.filter(pk=self.org).update(state=state)
            with self.subTest(state=state):
                status, body = self.call("campaign_create", self.campaign_body(), actor=self.owner)
                self.assertEqual((status, body["code"]), (409, code))
        self.assertFalse(Campaign.objects.exists())

    def test_the_client_cannot_set_state_owner_or_spend(self):
        for extra in ({"state": "active"}, {"review_state": "approved"}, {"advertiser": str(uuid4())},
                      {"spent": "0"}, {"created_by_account_id": str(uuid4())}):
            with self.subTest(extra=extra):
                status, _ = self.call("campaign_create", self.campaign_body(**extra), actor=self.owner)
                self.assertEqual(status, 400)

    def test_budget_is_exact_bounded_and_from_policy(self):
        cases = [({"amount": "250.001", "currency": "USD"}, 400, "invalid_request"),
                 ({"amount": "250", "currency": "LRD"}, 400, "invalid_request"),
                 ({"amount": "-5", "currency": "USD"}, 400, "invalid_request"),
                 ({"amount": 250, "currency": "USD"}, 400, "invalid_request"),
                 ({"amount": "9.99", "currency": "USD"}, 409, "budget_out_of_bounds"),
                 ({"amount": "100000.01", "currency": "USD"}, 409, "budget_out_of_bounds")]
        for budget, status_code, code in cases:
            with self.subTest(budget=budget):
                status, body = self.call("campaign_create", self.campaign_body(budget=budget), actor=self.owner)
                self.assertEqual((status, body["code"]), (status_code, code))
        self.assertEqual(self.create_campaign(budget={"amount": "10", "currency": "USD"})["budget"]["amount"], "10.00")
        self.assertEqual(Campaign.objects.get().budget_total_minor, 1000)

    def test_schedule_and_placement_rules(self):
        cases = [({"starts_at": future(-1)}, "schedule_invalid"),
                 ({"starts_at": future(100), "ends_at": future(50)}, "schedule_invalid"),
                 ({"ends_at": future(48 + 31 * 24)}, "schedule_invalid"),
                 ({"placement_id": str(uuid4())}, "placement_not_approved")]
        for extra, code in cases:
            with self.subTest(extra=extra):
                status, body = self.call("campaign_create", self.campaign_body(**extra), actor=self.owner)
                self.assertEqual((status, body["code"]), (409, code))
        status, _ = self.call("campaign_create", self.campaign_body(starts_at="2027-01-01T10:00:00"),
                              actor=self.owner)
        self.assertEqual(status, 400)  # a naive time is refused

    def test_missing_or_malformed_policy_fails_closed(self):
        broken = [("campaign_currencies", None), ("campaign_max_flight_days", None),
                  ("approved_placement_ids", None), ("approved_placement_ids", ["not-a-uuid"]),
                  ("campaign_currencies", [{"code": "usd", "exponent": 2, "min_total_minor": 1,
                                            "max_total_minor": 2}]),
                  ("campaign_currencies", [{"code": "USD", "exponent": 2, "min_total_minor": 5,
                                            "max_total_minor": 4}])]
        for name, value in broken:
            policy = {k: v for k, v in POLICY.items() if k != name}
            if value is not None:
                policy[name] = value
            with self.subTest(name=name, value=value), override_settings(ADVERTISING_POLICY=policy):
                status, body = self.call("campaign_create", self.campaign_body(), actor=self.owner)
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        self.assertFalse(Campaign.objects.exists())

    def test_update_edits_drafts_only_at_the_current_version(self):
        campaign = self.create_campaign()
        data = self.campaign_body(campaign_id=campaign["id"], version=campaign["version"], name="Rainy season sale")
        status, updated = self.call("campaign_update", data, actor=self.manager)
        self.assertEqual((status, updated["name"], updated["version"]), (200, "Rainy season sale", 2))
        status, body = self.call("campaign_update", data, actor=self.manager)  # a new request at the old version
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        Campaign.objects.filter(pk=campaign["id"]).update(state="in_review")
        status, body = self.call("campaign_update", {**data, "version": 2}, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))


class CampaignLifecycleTests(CampaignTestCase):
    def test_submit_needs_a_submitted_creative_and_the_lead_time(self):
        campaign = self.create_campaign()
        status, body = self.submit_campaign(campaign)
        self.assertEqual((status, body["code"]), (409, "creative_required"))
        self.create_creative(campaign)  # a draft version is not enough
        self.assertEqual(self.submit_campaign(campaign)[1]["code"], "creative_required")
        self.submitted_creative(campaign)
        soon = self.create_campaign(starts_at=future(2))
        self.submitted_creative(soon)
        status, body = self.submit_campaign(soon)
        self.assertEqual((status, body["code"]), (409, "schedule_invalid"))  # DR-AD-23 lead time from policy
        status, body = self.submit_campaign(campaign, actor=self.manager)
        self.assertEqual((status, body["state"], body["review_state"]), (202, "in_review", "submitted"))
        self.assertEqual(Campaign.objects.get(pk=campaign["id"]).submitted_by_account_id, self.manager)
        self.assertEqual(self.submit_campaign(campaign)[1]["code"], "state_conflict")
        self.assertEqual(self.call("campaign_submit", {"advertiser_id": self.org, "campaign_id": campaign["id"],
                                                       "version": 1}, actor=self.owner)[1]["code"], "stale_version")

    def test_submission_rechecks_policy_and_standing(self):
        campaign = self.create_campaign()
        self.submitted_creative(campaign)
        with override_settings(ADVERTISING_POLICY={**POLICY, "approved_placement_ids": [str(uuid4())]}):
            self.assertEqual(self.submit_campaign(campaign)[1]["code"], "placement_not_approved")
        Advertiser.objects.filter(pk=self.org).update(state="restricted")
        self.assertEqual(self.submit_campaign(campaign)[1]["code"], "advertiser_not_verified")

    def test_cancel_is_owner_only_and_from_draft_or_approved(self):
        campaign = self.create_campaign()
        data = {"advertiser_id": self.org, "campaign_id": campaign["id"], "version": 1, "reason_code": "plans_changed"}
        status, body = self.call("campaign_cancel", data, actor=self.manager)
        self.assertEqual((status, body["code"]), (404, "not_found"))
        status, body = self.call("campaign_cancel", {**data, "reason_code": "Plans Changed"}, actor=self.owner)
        self.assertEqual(status, 400)
        status, body = self.call("campaign_cancel", data, actor=self.owner)
        self.assertEqual((status, body["state"]), (202, "cancelled"))
        history = CampaignStateEvent.objects.filter(campaign_id=campaign["id"]).order_by("created_at").last()
        self.assertEqual((history.to_state, history.reason_code), ("cancelled", "plans_changed"))
        status, body = self.call("campaign_cancel", {**data, "version": body["version"]}, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        other = self.create_campaign()
        self.submitted_creative(other)
        self.submit_campaign(other)
        status, body = self.call("campaign_cancel", {**data, "campaign_id": other["id"],
                                                     "version": self.get_campaign(other)["version"]}, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))  # in review: not cancellable

    def test_state_commands_replay_and_refuse_a_reused_key(self):
        campaign = self.create_campaign()
        data = {"advertiser_id": self.org, "campaign_id": campaign["id"], "version": 1, "reason_code": "plans_changed"}
        first = self.call("campaign_cancel", data, actor=self.owner, key="cancel-key-0000000001")
        again = self.call("campaign_cancel", data, actor=self.owner, key="cancel-key-0000000001")
        self.assertEqual(first, again)
        status, body = self.call("campaign_cancel", {**data, "reason_code": "other"}, actor=self.owner,
                                 key="cancel-key-0000000001")
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))
        self.assertEqual(CampaignStateEvent.objects.filter(to_state="cancelled").count(), 1)

    def test_advertiser_cannot_close_around_an_open_campaign(self):
        campaign = self.create_campaign()
        self.submitted_creative(campaign)
        self.submit_campaign(campaign)
        version = Advertiser.objects.get(pk=self.org).version
        data = {"advertiser_id": self.org, "version": version}
        status, body = self.call("advertiser_close", data, actor=self.owner, step_up=proof(CLOSE, self.org, data))
        self.assertEqual((status, body["code"]), (409, "campaigns_open"))


class CampaignObjectAuthorizationTests(CampaignTestCase):
    """AC-AD-015: no campaign is reachable through another advertiser, and strangers learn nothing."""

    def test_cross_advertiser_ids_are_404_for_every_campaign_operation(self):
        mine = self.create_campaign()
        rival_owner, rival = self.register(name="Rival Ltd")
        Advertiser.objects.filter(pk=rival["id"]).update(state="verified")
        status, theirs = self.call("campaign_create", {**self.campaign_body(), "advertiser_id": rival["id"]},
                                   actor=rival_owner)
        self.assertEqual(status, 202)
        probes = {
            "campaign_get": {}, "campaign_update": {**self.campaign_body(), "version": 1},
            "campaign_submit": {"version": 1}, "campaign_cancel": {"version": 1, "reason_code": "x"},
            "creative_create": {"headline": "Hi", "destination": {"kind": "event", "ref": str(uuid4())}},
        }
        for name, extra in probes.items():
            with self.subTest(operation=name):
                # My advertiser in the path, their campaign id: unknown to me.
                status, body = self.call(name, {**extra, "advertiser_id": self.org, "campaign_id": theirs["id"]},
                                         actor=self.owner)
                self.assertEqual((status, body["code"]), (404, "not_found"))
                # Their advertiser in the path: I am not a member.
                status, body = self.call(name, {**extra, "advertiser_id": rival["id"], "campaign_id": mine["id"]},
                                         actor=self.owner)
                self.assertEqual((status, body["code"]), (404, "not_found"))
        self.assertEqual(Campaign.objects.get(pk=theirs["id"]).version, 1)

    def test_a_removed_member_loses_access_at_once(self):
        campaign = self.create_campaign()
        member = Advertiser.objects.get(pk=self.org).memberships.get(account_id=self.analyst)
        member.state = "removed"
        member.save()
        status, body = self.call("campaign_get", {"advertiser_id": self.org, "campaign_id": campaign["id"]},
                                 actor=self.analyst)
        self.assertEqual((status, body["code"]), (404, "not_found"))

    def test_staff_roles_cannot_use_team_operations(self):
        campaign = self.create_campaign()
        for role in ("moderator", "administrator"):
            status, _ = self.call("campaign_get", {"advertiser_id": self.org, "campaign_id": campaign["id"]},
                                  actor=self.owner, role=role, mfa=True)
            self.assertEqual(status, 403)
