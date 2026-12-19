"""Advertising administration (audit WC-06): review queues with claim and decision, the creative appeal decision,
enforcement and the sandbox rate with step-up, and Advertising grants. Nothing here charges or publishes."""

import uuid

from django.urls import reverse

from tests.staff_support import PROOF, SERVICE_DETAIL, StaffConsoleTestCase, digest
from tests.test_events_admin import grant, verification_case


def campaign(**extra):
    return {"id": str(uuid.uuid4()), "state": "in_review", "version": 3, "name": "Harbour <i>launch</i>",
            "starts_at": "2027-02-01T00:00:00+00:00", "ends_at": "2027-03-01T00:00:00+00:00",
            "placement_id": str(uuid.uuid4()), "budget": {"amount": "500.00", "currency": "LRD"},
            "review_state": "submitted", "creative_ids": [str(uuid.uuid4())], **extra}


def creative(**extra):
    return {"id": str(uuid.uuid4()), "state": "submitted", "version": 2, "headline": "Open late",
            "destination": {"kind": "external_https", "ref": "https://example.test/<x>"},
            "review_state": "submitted", **extra}


def advertiser(advertiser_id, **extra):
    return {"id": advertiser_id, "state": "verified", "version": 6, "display_name": "Harbour Ads",
            "membership_role": None, "verification_state": "approved", **extra}


class AdvertisingReviewTests(StaffConsoleTestCase):
    def page(self, url, path, item):
        response, calls = self.call("get", url, table={("GET", path): (200, item)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c[1] for c in calls], [path])
        return response

    def test_the_hub_makes_no_gateway_call_and_links_every_page(self):
        response, calls = self.call("get", reverse("advertising"))
        self.assertEqual(calls, [])
        for name in ("advertising-verification", "advertising-campaigns", "advertising-creatives",
                     "advertising-enforcement", "advertising-fraud"):
            self.assertContains(response, f'href="{reverse(name)}"')
        self.assertNotContains(response, f'href="{reverse("advertising-grants")}"')

    def test_claiming_an_advertiser_case_sends_the_read_version(self):
        item = verification_case()
        url, path = reverse("advertising-verification-case", args=[item["id"]]), \
            f"/admin/advertisers/verification/{item['id']}"
        page = self.page(url, path, item)
        claimed = {**item, "state": "claimed", "claimed_by": self.account["id"], "version": 3}
        response, calls = self.call("post", url, {"intent": self.field(page, "intent"), "op": "claim"},
                                    table={("POST", path + "/claim"): (202, claimed)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.write_call(calls, path + "/claim")["data"], {"version": 2})

    def test_a_campaign_is_claimed_then_decided_by_its_review_state(self):
        item = campaign()
        url, path = reverse("advertising-campaign", args=[item["id"]]), f"/admin/campaigns/review/{item['id']}"
        page = self.page(url, path, item)
        self.assertEqual(self.fields(page, "op"), ["claim"])
        self.assertContains(page, "Harbour &lt;i&gt;launch&lt;/i&gt;")
        claimed = {**item, "review_state": "claimed", "version": 4}
        page = self.page(url, path, claimed)
        self.assertEqual(self.fields(page, "op"), ["decision"])
        confirm, calls = self.call("post", url, {"intent": self.field(page, "intent"), "op": "decision",
                                                 "outcome": "changes_requested", "reason_code": "missing_disclosure",
                                                 "policy_version": "campaign_review_2026"})
        self.assertEqual(calls, [])
        decided = {**claimed, "state": "draft", "review_state": "changes_requested", "version": 5}
        response, calls = self.call("post", url, {"confirmation": self.field(confirm, "confirmation"),
                                                  "op": "decision"},
                                    table={("POST", path + "/decision"): (202, decided)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.write_call(calls, path + "/decision")["data"], {
            "outcome": "changes_requested", "version": 4, "reason_code": "missing_disclosure",
            "policy_version": "campaign_review_2026"})

    def test_a_campaign_answer_with_spend_or_another_field_is_not_shown(self):
        item = campaign(spend={"amount": "1.00", "currency": "LRD"})
        response, _ = self.call("get", reverse("advertising-campaign", args=[item["id"]]),
                                table={("GET", f"/admin/campaigns/review/{item['id']}"): (200, item)})
        self.assertEqual(response.status_code, 503)

    def test_the_appeal_decision_is_offered_to_administrators_only(self):
        item = creative(state="appealed", review_state="appealed")
        url, path = reverse("advertising-creative", args=[item["id"]]), f"/admin/creatives/review/{item['id']}"
        page = self.page(url, path, item)
        self.assertEqual(self.fields(page, "op"), [])
        self.assertContains(page, "https://example.test/&lt;x&gt;")
        self.assertNotContains(page, 'href="https://example.test')
        response, calls = self.call("post", url, {"intent": "x", "op": "appeal"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(calls, [])
        self.sign_in("administrator")
        page = self.page(url, path, item)
        self.assertEqual(self.fields(page, "op"), ["appeal"])
        confirm, _ = self.call("post", url, {"intent": self.field(page, "intent"), "op": "appeal", "outcome": "approve",
                                             "reason_code": "policy_misapplied",
                                             "policy_version": "creative_review_2026"})
        self.assertNotContains(confirm, 'name="current_password"')  # DOC-205: no step-up on the appeal decision
        appeals = f"/admin/creatives/appeals/{item['id']}/decision"
        decided = {**item, "state": "approved", "review_state": "approved", "version": 3}
        response, calls = self.call("post", url, {"confirmation": self.field(confirm, "confirmation"), "op": "appeal"},
                                    table={("POST", appeals): (202, decided)})
        self.assertEqual(response.status_code, 302)
        write = self.write_call(calls, appeals)
        self.assertEqual(write["data"], {"outcome": "approve", "version": 2, "reason_code": "policy_misapplied",
                                         "policy_version": "creative_review_2026"})
        self.assertIsNone(write["step_up_token"])


class AdvertisingEnforcementTests(StaffConsoleTestCase):
    def intents(self):
        page, calls = self.call("get", reverse("advertising-enforcement"))
        self.assertEqual(calls, [])
        return dict(zip(self.fields(page, "action"), self.fields(page, "intent")))

    def test_the_sandbox_rate_is_confirmed_and_sent_with_step_up(self):
        target = str(uuid.uuid4())
        confirm, calls = self.call("post", reverse("advertising-enforcement"), {
            "intent": self.intents()["campaign-rate"], "action": "campaign-rate", "target_id": target,
            "version": "3", "micro_minor_per_impression": "2500000"})
        self.assertEqual(calls, [])
        self.assertContains(confirm, "charges nothing")
        operation, path = "p2_post_admin_campaigns_id_rate", f"/admin/campaigns/{target}/rate"
        rate = {"rate_id": str(uuid.uuid4()), "campaign_id": target, "currency": "LRD",
                "micro_minor_per_impression": 2500000, "set_at": "2026-12-19T10:00:00+00:00"}
        response, calls = self.call("post", reverse("advertising-enforcement"), {
            "confirmation": self.field(confirm, "confirmation"), "action": "campaign-rate",
            "current_password": self.secret}, table={("POST", "/me/step-up"): self.proof(operation),
                                                     ("POST", path): (201, rate)})
        self.assertEqual(response.status_code, 302)
        command = {"version": 3, "micro_minor_per_impression": 2500000}
        self.assertEqual(self.step_up_call(calls), {
            "current_password": self.secret, "purpose": operation, "resource_id": target,
            "action_digest": digest(operation, {**command, "campaign_id": target})})
        write = self.write_call(calls, path)
        self.assertEqual((write["data"], write["step_up_token"]), (command, PROOF))

    def test_an_invalid_rate_is_refused_before_any_call(self):
        intents = self.intents()
        for value in ("0", "1000000001", "1.5", "-3", ""):
            with self.subTest(value=value):
                response, calls = self.call("post", reverse("advertising-enforcement"), {
                    "intent": intents["campaign-rate"], "action": "campaign-rate", "target_id": str(uuid.uuid4()),
                    "version": "3", "micro_minor_per_impression": value})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(calls, [])

    def test_a_restore_by_the_same_person_reads_as_fixed_copy(self):
        target = str(uuid.uuid4())
        confirm, _ = self.call("post", reverse("advertising-enforcement"), {
            "intent": self.intents()["advertiser-restore"], "action": "advertiser-restore", "target_id": target,
            "version": "6", "reason_code": "appeal_upheld"})
        operation, path = "p2_post_admin_advertisers_id_restore", f"/admin/advertisers/{target}/restore"
        response, calls = self.call("post", reverse("advertising-enforcement"), {
            "confirmation": self.field(confirm, "confirmation"), "action": "advertiser-restore",
            "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("POST", path): (409, {"code": "separation_of_duties", "detail": SERVICE_DETAIL})})
        self.assertEqual(response.status_code, 409)
        self.assertContains(response, "A different person must do this", status_code=409)
        self.assertNotContains(response, SERVICE_DETAIL, status_code=409)
        response, _ = self.call("post", reverse("advertising-enforcement"), {
            "confirmation": self.field(confirm, "confirmation"), "action": "advertiser-restore",
            "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation), ("POST", path): (202, advertiser(target, version=7))})
        self.assertEqual(response.status_code, 302)

    def test_a_confirmation_for_one_action_cannot_be_used_for_another(self):
        confirm, _ = self.call("post", reverse("advertising-enforcement"), {
            "intent": self.intents()["campaign-suspend"], "action": "campaign-suspend",
            "target_id": str(uuid.uuid4()), "version": "2", "reason_code": "policy_breach"})
        response, calls = self.call("post", reverse("advertising-enforcement"), {
            "confirmation": self.field(confirm, "confirmation"), "action": "campaign-restore",
            "current_password": self.secret})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])


class AdvertisingGrantTests(StaffConsoleTestCase):
    role = "administrator"

    def test_a_moderator_is_refused_before_any_gateway_call(self):
        self.sign_in("moderator")
        for method in ("get", "post"):
            response, calls = self.call(method, reverse("advertising-grants"))
            self.assertEqual(response.status_code, 403)
            self.assertEqual(calls, [])

    def test_the_list_takes_a_step_up_proof_and_only_advertising_grants_are_accepted(self):
        page, _ = self.call("get", reverse("advertising-grants"))
        intents = dict(zip(self.fields(page, "form"), self.fields(page, "intent")))
        operation = "p2_get_admin_ad_grants"
        response, calls = self.call("post", reverse("advertising-grants"), {
            "intent": intents["list"], "form": "list", "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("GET", "/admin/ad-grants"): (200, {"items": [grant(grant="ad_billing")], "next_cursor": None})})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.step_up_call(calls)["action_digest"], digest(operation, {}))
        response, _ = self.call("post", reverse("advertising-grants"), {
            "intent": intents["list"], "form": "list", "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("GET", "/admin/ad-grants"): (200, {"items": [grant(grant="refund_review")], "next_cursor": None})})
        self.assertEqual(response.status_code, 503)
        response, calls = self.call("post", reverse("advertising-grants"), {
            "intent": intents["create"], "form": "create", "account_id": str(uuid.uuid4()), "grant": "refund_review",
            "scope_id": "", "expires_at": "", "reason_code": "staff_rota"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])
