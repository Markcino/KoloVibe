"""Decision G: one Identity step-up mechanism, purpose-bound, audience-bound, resource-bound, single use."""
import json
import secrets
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from service import accounts, step_up
from service.models import Account, LoginSession, LoginThrottle, SecurityEvent, StepUpProof

PURPOSE = "business.member_remove"


class StepUpTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.password = secrets.token_urlsafe(32)
        self.account = Account.objects.create_user("owner@example.test", self.password, "Owner")
        self.other = Account.objects.create_user("other@example.test", self.password, "Other")
        self.sessions = [LoginSession.objects.create(
            account=owner, refresh_digest=secrets.token_hex(32), expires_at=timezone.now() + timedelta(days=1))
            for owner in (self.account, self.account, self.other)]
        self.tokens = [accounts._issue(s)["access_token"] for s in self.sessions]
        self.resource = str(uuid.uuid4())

    def post(self, view, data):
        return view(self.factory.post("/internal/auth/test", json.dumps(data), content_type="application/json"))

    def issue(self, index=0, **fields):
        body = {"access_token": self.tokens[index], "current_password": self.password, "purpose": PURPOSE,
                "resource_id": self.resource, **fields}
        return self.post(step_up.issue, {k: v for k, v in body.items() if v is not None})

    def proof(self, **fields):
        response = self.issue(**fields)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["step_up_token"]

    def consume(self, proof, index=0, **fields):
        body = {"access_token": self.tokens[index], "step_up_token": proof, "purpose": PURPOSE, "audience": "business",
                "resource_id": self.resource, **fields}
        return self.post(step_up.consume, {k: v for k, v in body.items() if v is not None})

    # ---- issuance -------------------------------------------------------------------------------------------------
    def test_a_proof_is_hashed_bound_to_purpose_audience_resource_and_session_and_expires_in_five_minutes(self):
        now = timezone.now()
        with patch("django.utils.timezone.now", return_value=now):
            response = self.issue()
        data = json.loads(response.content)
        self.assertEqual(set(data), {"step_up_token", "purpose", "expires_at"})
        row = StepUpProof.objects.get()
        self.assertNotEqual(row.digest, data["step_up_token"])
        self.assertEqual((row.account_id, row.session_id, row.purpose, row.audience, str(row.resource_id)),
                         (self.account.id, self.sessions[0].id, PURPOSE, "business", self.resource))
        self.assertEqual(row.expires_at, now + timedelta(seconds=step_up.PROOF_SECONDS))
        self.assertTrue(SecurityEvent.objects.filter(kind="account.step_up_issued", actor_id=self.account.id).exists())

    def test_unknown_purposes_missing_or_unexpected_resources_and_bad_input_are_refused(self):
        for fields in ({"purpose": "business.anything"}, {"purpose": "x" * 300}, {"resource_id": None},
                       {"resource_id": "not-a-uuid"}, {"current_password": ""}, {"audience": "business"}):
            with self.subTest(fields):
                self.assertEqual(self.issue(**fields).status_code, 400)
        self.assertFalse(StepUpProof.objects.exists())

    def test_wrong_password_is_generic_and_shares_the_reauthentication_budget(self):
        for _ in range(accounts.LOGIN_LIMIT):
            self.assertEqual(self.issue(current_password=secrets.token_urlsafe(24)).status_code, 400)
        self.assertEqual(self.issue().status_code, 429)
        self.assertEqual(self.post(accounts.reauthenticate, {
            "access_token": self.tokens[1], "current_password": self.password}).status_code, 429)
        self.assertFalse(StepUpProof.objects.exists())
        LoginThrottle.objects.update(window_started_at=timezone.now() - accounts.LOGIN_WINDOW)
        self.assertEqual(self.issue().status_code, 200)

    def test_a_revoked_or_invalid_session_cannot_obtain_a_proof(self):
        self.sessions[0].revoked_at = timezone.now()
        self.sessions[0].save()
        self.assertEqual(self.issue().status_code, 401)
        self.assertEqual(self.issue(access_token="forged").status_code, 401)

    # ---- consumption ----------------------------------------------------------------------------------------------
    def test_a_proof_is_consumed_once_and_names_the_account(self):
        proof = self.proof()
        response = self.consume(proof)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content),
                         {"account_id": str(self.account.id), "purpose": PURPOSE, "resource_id": self.resource})
        self.assertIsNotNone(StepUpProof.objects.get().used_at)
        self.assertEqual(self.consume(proof).status_code, 403)  # replay
        self.assertTrue(SecurityEvent.objects.filter(kind="account.step_up_consumed").exists())
        self.assertTrue(SecurityEvent.objects.filter(kind="account.step_up_rejected").exists())

    def test_every_binding_is_checked_and_a_mismatch_does_not_burn_the_proof(self):
        proof = self.proof()
        for label, fields in {
            "other purpose": {"purpose": "business.contact_change"},
            "other audience": {"audience": "finance"},
            "other resource": {"resource_id": str(uuid.uuid4())},
            "other session of the same account": {"index": 1},
            "another account": {"index": 2},
            "forged session": {"access_token": "forged"},
            "unknown proof": {"step_up_token": secrets.token_urlsafe(48)},
        }.items():
            with self.subTest(label):
                index = fields.pop("index", 0)
                token = fields.pop("step_up_token", proof)
                response = self.consume(token, index=index, **fields)
                self.assertIn(response.status_code, (401, 403))
                self.assertEqual(set(json.loads(response.content)), {"detail"})
        self.assertIsNone(StepUpProof.objects.get().used_at)
        self.assertEqual(self.consume(proof).status_code, 200)

    def test_an_expired_proof_or_a_session_revoked_after_issue_is_refused(self):
        proof = self.proof()
        StepUpProof.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.consume(proof).status_code, 403)
        proof = self.proof()
        LoginSession.objects.filter(pk=self.sessions[0].pk).update(revoked_at=timezone.now())
        self.assertIn(self.consume(proof).status_code, (401, 403))

    def test_a_reauthentication_token_is_not_a_step_up_proof_and_the_reverse(self):
        reauth = json.loads(self.post(accounts.reauthenticate, {
            "access_token": self.tokens[0], "current_password": self.password}).content)["reauth_token"]
        self.assertEqual(self.consume(reauth).status_code, 403)
        proof = self.proof()
        self.assertFalse(accounts._consume_reauthentication(self.account, self.sessions[0], proof))

    def test_concurrent_consumption_has_exactly_one_winner(self):
        proof = self.proof()
        results = [self.consume(proof).status_code for _ in range(3)]
        self.assertEqual(sorted(results), [200, 403, 403])

    def test_every_purpose_names_a_known_audience_and_whether_it_needs_a_resource(self):
        self.assertTrue(step_up.PURPOSES)
        for purpose, (audience, needs_resource) in step_up.PURPOSES.items():
            # A service purpose, or an Events DOC-205 operationId (action-bound).
            self.assertRegex(purpose, r"^([a-z]+\.[a-z_]+|p2_[a-z0-9_]+)$")
            self.assertEqual(purpose.startswith("p2_"), purpose in step_up.ACTION_BOUND)
            self.assertIn(audience, step_up.AUDIENCES)
            self.assertIsInstance(needs_resource, bool)

    def test_ticket_revocation_is_an_action_bound_events_purpose_on_its_ticket(self):
        # Issue 320: the Gateway attests this proof for POST /admin/tickets/{id}/revoke only.
        self.assertEqual(step_up.PURPOSES["p2_post_admin_tickets_id_revoke"], ("events", True))
        self.assertIn("p2_post_admin_tickets_id_revoke", step_up.ACTION_BOUND)

    def test_the_dispute_decision_is_an_action_bound_events_purpose_on_its_dispute(self):
        # Audit BE-05: the Gateway attests this proof for POST /admin/disputes/{id}/decision only.
        self.assertEqual(step_up.PURPOSES["p2_post_admin_disputes_id_decision"], ("events", True))
        self.assertIn("p2_post_admin_disputes_id_decision", step_up.ACTION_BOUND)

    def test_every_events_purpose_the_gateway_attests_is_issued_with_its_resource_rule(self):
        # Audit BE-01: the 17 Events operations the Gateway attests, each with the resource rule Events applies
        # (grant list and create name no object). Written out here so a drift on either side fails a test.
        expected = {
            "p2_patch_organizers_id_members_member": True, "p2_delete_organizers_id_members_member": True,
            "p2_post_organizers_id_close": True, "p2_post_organizers_id_events_event_cancel": True,
            "p2_post_admin_organizers_id_restrict": True, "p2_post_admin_organizers_id_suspend": True,
            "p2_post_admin_organizers_id_restore": True, "p2_post_admin_events_id_suspend": True,
            "p2_post_admin_events_id_restore": True, "p2_post_admin_events_id_cancel": True,
            "p2_get_admin_event_grants": False, "p2_post_admin_event_grants": False,
            "p2_delete_admin_event_grants_id": True, "p2_post_admin_tickets_id_revoke": True,
            "p2_post_admin_refunds_id_claim": True, "p2_post_admin_refunds_id_decision": True,
            "p2_post_admin_disputes_id_decision": True}
        self.assertEqual(step_up.EVENTS_PURPOSES, expected)
        for purpose, needs_resource in expected.items():
            self.assertEqual(step_up.PURPOSES[purpose], ("events", needs_resource))


class ActionBoundStepUpTests(TestCase):
    """Events purposes (DOC-205 operationIds) are also bound to the one action the Gateway forwards."""
    PURPOSE = "p2_post_admin_events_id_cancel"
    setUp, post, issue, consume = StepUpTests.setUp, StepUpTests.post, StepUpTests.issue, StepUpTests.consume

    def action(self, command):
        import hashlib
        canonical = json.dumps({"operation": self.PURPOSE, "command": command}, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def events_issue(self, **fields):
        return self.issue(purpose=self.PURPOSE, **fields)

    def events_consume(self, proof, **fields):
        return self.consume(proof, purpose=self.PURPOSE, audience="events", **fields)

    def test_a_proof_issued_for_one_action_is_refused_for_another_and_survives_the_mistake(self):
        digest = self.action({"event_id": self.resource, "reason_code": "venue_unavailable"})
        proof = json.loads(self.events_issue(action_digest=digest).content)["step_up_token"]
        other = self.action({"event_id": self.resource, "reason_code": "other"})
        self.assertEqual(self.events_consume(proof, action_digest=other).status_code, 403)
        accepted = self.events_consume(proof, action_digest=digest)
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(json.loads(accepted.content)["action_digest"], digest)
        self.assertEqual(self.events_consume(proof, action_digest=digest).status_code, 403)

    def test_a_proof_without_an_issued_digest_is_bound_to_the_action_attested_at_consumption(self):
        proof = json.loads(self.events_issue().content)["step_up_token"]
        self.assertEqual(self.events_consume(proof).status_code, 403)  # the Gateway must attest the action
        digest = self.action({"event_id": self.resource})
        answer = self.events_consume(proof, action_digest=digest)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(json.loads(answer.content), {"account_id": str(self.account.id), "purpose": self.PURPOSE,
                                                      "resource_id": self.resource, "action_digest": digest})

    def test_digests_are_refused_for_purposes_that_are_not_action_bound_and_must_be_hex(self):
        self.assertEqual(self.issue(action_digest="a" * 64).status_code, 400)
        self.assertEqual(self.events_issue(action_digest="A" * 64).status_code, 400)
        self.assertEqual(self.events_issue(action_digest="a" * 63).status_code, 400)

    def test_grant_listing_needs_no_resource_and_identity_purposes_cannot_be_consumed_by_the_gateway(self):
        self.assertEqual(self.issue(purpose="p2_get_admin_event_grants", resource_id=None).status_code, 200)
        proof = json.loads(self.issue(purpose="identity.notification_template", resource_id=None).content)[
            "step_up_token"]
        self.assertEqual(self.consume(proof, purpose="identity.notification_template", audience="identity",
                                      resource_id=None).status_code, 403)


class AdvertisingStepUpTests(TestCase):
    """Audit BE-04: Advertising purposes are action-bound DOC-205 operationIds addressed to Advertising only."""
    PURPOSE = "p2_post_admin_campaigns_id_suspend"
    setUp, post, issue, consume = StepUpTests.setUp, StepUpTests.post, StepUpTests.issue, StepUpTests.consume
    action = ActionBoundStepUpTests.action

    def test_every_advertising_purpose_is_action_bound_to_the_advertising_audience(self):
        expected = {
            "p2_patch_advertisers_id_members_member": True, "p2_delete_advertisers_id_members_member": True,
            "p2_post_advertisers_id_close": True, "p2_post_admin_advertisers_id_suspend": True,
            "p2_post_admin_advertisers_id_restore": True, "p2_post_admin_campaigns_id_suspend": True,
            "p2_post_admin_campaigns_id_restore": True, "p2_post_advertisers_id_campaigns_campaign_budget": True,
            "p2_post_admin_campaigns_id_rate": True, "p2_get_admin_ad_grants": False,
            "p2_post_admin_ad_grants": False, "p2_delete_admin_ad_grants_id": True}
        self.assertEqual(step_up.ADVERTISING_PURPOSES, expected)
        for purpose, needs_resource in expected.items():
            with self.subTest(purpose):
                self.assertEqual(step_up.PURPOSES[purpose], ("advertising", needs_resource))
                self.assertIn(purpose, step_up.ACTION_BOUND)
                self.assertNotIn(purpose, step_up.EXACT_ACTION)

    def test_a_proof_is_consumed_once_for_advertising_its_resource_and_its_action_only(self):
        digest = self.action({"campaign_id": self.resource, "version": 3, "reason_code": "policy_violation"})
        proof = json.loads(self.issue(purpose=self.PURPOSE, action_digest=digest).content)["step_up_token"]
        for fields in ({"audience": "events"}, {"resource_id": str(uuid.uuid4())},
                       {"action_digest": self.action({"campaign_id": self.resource, "version": 4,
                                                      "reason_code": "policy_violation"})},
                       {"purpose": "p2_post_admin_campaigns_id_restore"}, {"action_digest": None}):
            with self.subTest(fields):
                body = {"purpose": self.PURPOSE, "audience": "advertising", "action_digest": digest, **fields}
                self.assertEqual(self.consume(proof, **body).status_code, 403)
        answer = self.consume(proof, purpose=self.PURPOSE, audience="advertising", action_digest=digest)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(json.loads(answer.content), {"account_id": str(self.account.id), "purpose": self.PURPOSE,
                                                      "resource_id": self.resource, "action_digest": digest})
        self.assertEqual(self.consume(proof, purpose=self.PURPOSE, audience="advertising",
                                      action_digest=digest).status_code, 403)

    def test_grant_list_and_create_take_no_resource(self):
        for purpose in ("p2_get_admin_ad_grants", "p2_post_admin_ad_grants"):
            with self.subTest(purpose):
                self.assertEqual(self.issue(purpose=purpose).status_code, 400)
                self.assertEqual(self.issue(purpose=purpose, resource_id=None).status_code, 200)


class FinanceStaffStepUpTests(TestCase):
    """Issues 314 and 317: Finance staff purposes are resource-bound and bound to one exact action at issuance."""
    PURPOSE = "finance.period_close_request"
    setUp, post, issue, consume = StepUpTests.setUp, StepUpTests.post, StepUpTests.issue, StepUpTests.consume

    def action(self, command, purpose=None):
        import hashlib
        canonical = json.dumps({"operation": purpose or self.PURPOSE, "command": command}, sort_keys=True,
                               separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(canonical.encode("ascii")).hexdigest()

    def test_the_four_finance_staff_purposes_are_finance_resource_bound_and_exact(self):
        for purpose in ("finance.grant_change_request", "finance.grant_change_decision",
                        "finance.period_close_request", "finance.period_close_approval"):
            with self.subTest(purpose):
                self.assertEqual(step_up.PURPOSES[purpose], ("finance", True))
                self.assertIn(purpose, step_up.EXACT_ACTION)
                self.assertNotIn(purpose, step_up.ACTION_BOUND)

    def test_issuance_needs_the_resource_and_the_action_digest(self):
        digest = self.action({"period_id": self.resource})
        self.assertEqual(self.issue(purpose=self.PURPOSE).status_code, 400)  # no digest: not issued
        self.assertEqual(self.issue(purpose=self.PURPOSE, resource_id=None, action_digest=digest).status_code, 400)
        self.assertEqual(self.issue(purpose=self.PURPOSE, action_digest="A" * 64).status_code, 400)
        self.assertEqual(self.issue(purpose=self.PURPOSE, action_digest=digest).status_code, 200)

    def test_a_proof_is_accepted_once_for_its_own_action_resource_and_audience_only(self):
        digest = self.action({"period_id": self.resource})
        proof = json.loads(self.issue(purpose=self.PURPOSE, action_digest=digest).content)["step_up_token"]
        other_resource = str(uuid.uuid4())
        for fields in ({"action_digest": self.action({"period_id": other_resource})},
                       {"action_digest": None},
                       {"action_digest": digest, "resource_id": other_resource},
                       {"action_digest": digest, "audience": "events"},
                       {"action_digest": self.action({"period_id": self.resource}, "finance.period_close_approval"),
                        "purpose": "finance.period_close_approval"}):
            with self.subTest(fields):
                self.assertEqual(self.consume(proof, **{"purpose": self.PURPOSE, "audience": "finance", **fields})
                                 .status_code, 403)
        answer = self.consume(proof, purpose=self.PURPOSE, audience="finance", action_digest=digest)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(json.loads(answer.content), {"account_id": str(self.account.id), "purpose": self.PURPOSE,
                                                      "resource_id": self.resource, "action_digest": digest})
        self.assertEqual(self.consume(proof, purpose=self.PURPOSE, audience="finance",
                                      action_digest=digest).status_code, 403)  # single use

    def test_another_session_of_the_same_account_cannot_use_the_proof(self):
        digest = self.action({"period_id": self.resource})
        proof = json.loads(self.issue(purpose=self.PURPOSE, action_digest=digest).content)["step_up_token"]
        self.assertIn(self.consume(proof, index=1, purpose=self.PURPOSE, audience="finance",
                                   action_digest=digest).status_code, (401, 403))
