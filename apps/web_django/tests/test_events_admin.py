"""Events administration (audit WC-04, WC-05): review queues with claim and decision, enforcement and grants.

Every write is a real Gateway call with an Idempotency-Key from a signed intent; a decision always passes a
confirmation step; a step-up write sends exactly one Identity proof for the DOC-205 operationId, the path resource and
the Events action digest of the exact command it forwards. Refusals are fixed copy, never the service's words.
"""

import uuid

from django.urls import reverse

from tests.staff_support import PROOF, SERVICE_DETAIL, StaffConsoleTestCase, digest
from tests.test_event_review import refund, ticket


def verification_case(**extra):
    return {"id": str(uuid.uuid4()), "organization_id": str(uuid.uuid4()), "state": "submitted", "version": 2,
            "claimed_by": None, "evidence": [{"kind": "registration_certificate", "reference": "doc-<1>"}],
            "reason_code": None, **extra}


def revision(**extra):
    return {"id": str(uuid.uuid4()), "event_id": str(uuid.uuid4()), "revision": 1, "state": "submitted",
            "candidate": {"title": "Harbour concert", "starts_at": "2027-02-01T18:00:00+00:00",
                          "ends_at": "2027-02-01T22:00:00+00:00", "timezone": "Africa/Monrovia"},
            "submitted_by": str(uuid.uuid4()), "claimed_by": None, "version": 1, **extra}


def dispute(**extra):
    return {"id": str(uuid.uuid4()), "subject_type": "ticket", "subject_id": str(uuid.uuid4()), "state": "open",
            "reason_code": "not_admitted", "version": 1, "claimed_by": None,
            "created_at": "2026-12-18T10:00:00+00:00", "due_at": "2027-01-01T10:00:00+00:00", "outcome": None,
            **extra}


def organizer(organizer_id, **extra):
    return {"id": organizer_id, "state": "suspended", "version": 5, "display_name": "Harbour Events",
            "description": "", "membership_role": None, "verification_state": "approved", **extra}


def event(event_id, **extra):
    return {"id": event_id, "state": "cancelled", "version": 4, "title": "Harbour concert", "description": "",
            "starts_at": "2027-02-01T18:00:00+00:00", "ends_at": "2027-02-01T22:00:00+00:00",
            "timezone": "Africa/Monrovia", "revision_id": str(uuid.uuid4()), "review_state": "approved", **extra}


def grant(**extra):
    return {"id": str(uuid.uuid4()), "account_id": str(uuid.uuid4()), "grant": "refund_review", "scope_id": None,
            "state": "active", "requested_by": str(uuid.uuid4()), "approved_by": str(uuid.uuid4()),
            "expires_at": None, "version": 1, **extra}


class EventsHubAndQueueTests(StaffConsoleTestCase):
    def test_the_hub_makes_no_gateway_call_and_shows_grants_only_to_administrators(self):
        response, calls = self.call("get", reverse("events"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [])
        for name in ("events-refunds", "events-disputes", "events-organizer-verification", "events-review",
                     "events-enforcement"):
            self.assertContains(response, f'href="{reverse(name)}"')
        self.assertNotContains(response, f'href="{reverse("events-grants")}"')
        self.sign_in("administrator")
        self.assertContains(self.call("get", reverse("events"))[0], f'href="{reverse("events-grants")}"')

    def test_a_queue_lists_valid_items_and_passes_only_validated_filters(self):
        items = [verification_case(), verification_case(state="claimed", claimed_by=self.account["id"])]
        response, calls = self.call("get", reverse("events-organizer-verification") + "?assignment=me", table={
            ("GET", "/admin/organizers/verification?assignment=me"): (200, {"items": items, "next_cursor": None})})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c[1] for c in calls], ["/admin/organizers/verification?assignment=me"])
        for item in items:
            self.assertContains(response, reverse("events-organizer-verification-case", args=[item["id"]]))
        self.assertNotContains(response, "doc-")  # evidence is never shown in the queue

    def test_bad_queries_are_refused_before_any_gateway_call(self):
        for query in ("?assignment=all", "?cursor=nope", "?cursor=a&cursor=b", "?limit=5", "?find=x"):
            with self.subTest(query=query):
                response, calls = self.call("get", reverse("events-disputes") + query)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(calls, [])

    def test_a_malformed_queue_answer_or_refusal_is_fixed_copy(self):
        bad = {"items": [dispute(buyer_account_id=str(uuid.uuid4()))], "next_cursor": None}
        response, _ = self.call("get", reverse("events-disputes"), table={("GET", "/admin/disputes"): (200, bad)})
        self.assertEqual(response.status_code, 503)
        for status in (403, 404):
            response, _ = self.call("get", reverse("events-review"), table={
                ("GET", "/admin/events/review"): (status, {"detail": SERVICE_DETAIL})})
            self.assertEqual(response.status_code, 403)
            self.assertContains(response, "event_review", status_code=403)
            self.assertNotContains(response, SERVICE_DETAIL, status_code=403)

    def test_a_viewer_reaches_no_events_page(self):
        self.account["roles"] = ["viewer"]  # Identity now answers a non-privileged role for this session
        for url in (reverse("events"), reverse("events-disputes"), reverse("events-enforcement")):
            response, calls = self.call("get", url)
            self.assertIn(response.status_code, (302, 403))
            self.assertEqual(calls, [])


class ReviewDecisionTests(StaffConsoleTestCase):
    def case_page(self, url, path, item):
        response, _ = self.call("get", url, table={("GET", path): (200, item)})
        self.assertEqual(response.status_code, 200)
        return response

    def test_claiming_an_organizer_case_sends_the_read_version_with_an_idempotency_key(self):
        item = verification_case()
        url = reverse("events-organizer-verification-case", args=[item["id"]])
        path = f"/admin/organizers/verification/{item['id']}"
        page = self.case_page(url, path, item)
        self.assertEqual(self.fields(page, "op"), ["claim"])
        claimed = {**item, "state": "claimed", "claimed_by": self.account["id"], "version": 3}
        response, calls = self.call("post", url, {"intent": self.field(page, "intent"), "op": "claim"},
                                    table={("POST", path + "/claim"): (202, claimed)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], url)
        write = self.write_call(calls, path + "/claim")
        self.assertEqual(write["data"], {"version": 2})
        self.assertGreaterEqual(len(write["idempotency_key"]), 16)
        self.assertIsNone(write["step_up_token"])
        self.assertFalse([c for c in calls if c[1] == "/me/step-up"])

    def test_a_claim_answer_naming_another_reviewer_is_not_accepted(self):
        item = verification_case()
        url = reverse("events-organizer-verification-case", args=[item["id"]])
        path = f"/admin/organizers/verification/{item['id']}"
        page = self.case_page(url, path, item)
        claimed = {**item, "state": "claimed", "claimed_by": str(uuid.uuid4()), "version": 3}
        response, _ = self.call("post", url, {"intent": self.field(page, "intent"), "op": "claim"},
                                table={("POST", path + "/claim"): (202, claimed)})
        self.assertEqual(response.status_code, 503)

    def test_an_organizer_decision_is_confirmed_then_sent_with_the_cited_policy_version(self):
        item = verification_case(state="claimed", claimed_by=self.account["id"], version=3)
        url = reverse("events-organizer-verification-case", args=[item["id"]])
        path = f"/admin/organizers/verification/{item['id']}"
        page = self.case_page(url, path, item)
        self.assertEqual(self.fields(page, "op"), ["decision"])
        form = {"intent": self.field(page, "intent"), "op": "decision", "outcome": "approve",
                "reason_code": "documents_checked", "policy_version": "verification_2026_12"}
        confirm, calls = self.call("post", url, form)
        self.assertEqual(confirm.status_code, 200)
        self.assertEqual(calls, [])
        self.assertNotContains(confirm, 'name="current_password"')
        decided = {**item, "state": "approved", "version": 4}
        response, calls = self.call("post", url, {"confirmation": self.field(confirm, "confirmation"),
                                                  "op": "decision"},
                                    table={("POST", path + "/decision"): (202, decided)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("events-organizer-verification"))
        self.assertEqual(self.write_call(calls, path + "/decision")["data"], {
            "outcome": "approve", "version": 3, "reason_code": "documents_checked",
            "policy_version": "verification_2026_12"})

    def test_a_decision_is_not_offered_for_a_case_another_reviewer_holds(self):
        item = verification_case(state="claimed", claimed_by=str(uuid.uuid4()))
        page = self.case_page(reverse("events-organizer-verification-case", args=[item["id"]]),
                              f"/admin/organizers/verification/{item['id']}", item)
        self.assertEqual(self.fields(page, "op"), [])
        self.assertContains(page, "No action available")

    def test_invalid_decision_fields_and_altered_forms_send_nothing(self):
        item = revision(state="claimed", claimed_by=self.account["id"])
        url = reverse("events-review-case", args=[item["id"]])
        path = f"/admin/events/review/{item['id']}"
        page = self.case_page(url, path, item)
        intent = self.field(page, "intent")
        base = {"intent": intent, "op": "decision", "outcome": "approve", "reason_code": "ok",
                "policy_version": "review_2026"}
        for change in ({"outcome": "publish"}, {"reason_code": "Bad Code"}, {"policy_version": ""}):
            with self.subTest(change=change):
                response, calls = self.call("post", url, {**base, **change}, table={("GET", path): (200, item)})
                self.assertEqual(response.status_code, 400)
                self.assertEqual([c[0] for c in calls], ["GET"])
        for altered in ({**base, "op": "claim"}, {**base, "intent": intent[:-2] + "xx"}, {**base, "extra": "1"}):
            with self.subTest(altered=altered):
                response, calls = self.call("post", url, altered)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(calls, [])
        other = revision(state="claimed", claimed_by=self.account["id"])
        response, calls = self.call("post", reverse("events-review-case", args=[other["id"]]), base)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])

    def test_a_dispute_decision_takes_a_step_up_proof_for_the_exact_command(self):
        item = dispute(state="investigating", claimed_by=self.account["id"], version=2)
        url = reverse("events-dispute", args=[item["id"]])
        path = f"/admin/disputes/{item['id']}"
        page = self.case_page(url, path, item)
        self.assertNotContains(page, 'name="reason_code"')  # P2DisputeDecision has no reason code
        confirm, calls = self.call("post", url, {"intent": self.field(page, "intent"), "op": "decision",
                                                 "outcome": "refund", "policy_version": "events_refunds_2026_12"})
        self.assertEqual(calls, [])
        self.assertContains(confirm, 'name="current_password"')
        confirmation = self.field(confirm, "confirmation")
        decided = {**item, "state": "resolved", "outcome": "refund", "version": 3}
        operation = "p2_post_admin_disputes_id_decision"
        response, calls = self.call("post", url, {"confirmation": confirmation, "op": "decision",
                                                  "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation), ("POST", path + "/decision"): (202, decided)})
        self.assertEqual(response.status_code, 302)
        command = {"outcome": "refund", "version": 2, "policy_version": "events_refunds_2026_12"}
        self.assertEqual(self.step_up_call(calls), {
            "current_password": self.secret, "purpose": operation, "resource_id": item["id"],
            "action_digest": digest(operation, {**command, "dispute_id": item["id"]})})
        write = self.write_call(calls, path + "/decision")
        self.assertEqual(write["data"], command)
        self.assertEqual(write["step_up_token"], PROOF)
        self.assertEqual([c[1] for c in calls], ["/me/step-up", path + "/decision"])

    def test_a_failed_step_up_or_missing_password_sends_no_write(self):
        item = dispute(state="investigating", claimed_by=self.account["id"])
        url = reverse("events-dispute", args=[item["id"]])
        page = self.case_page(url, f"/admin/disputes/{item['id']}", item)
        confirm, _ = self.call("post", url, {"intent": self.field(page, "intent"), "op": "decision",
                                             "outcome": "dismiss", "policy_version": "events_refunds_2026_12"})
        confirmation = self.field(confirm, "confirmation")
        response, calls = self.call("post", url, {"confirmation": confirmation, "op": "decision"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])
        response, calls = self.call("post", url, {"confirmation": confirmation, "op": "decision",
                                                  "current_password": self.secret},
                                    table={("POST", "/me/step-up"): (403, {"detail": SERVICE_DETAIL})})
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "could not be confirmed", status_code=403)
        self.assertEqual([c[1] for c in calls], ["/me/step-up"])

    def test_refund_claim_needs_step_up_and_a_step_up_refusal_reads_as_fixed_copy(self):
        item = refund()
        url = reverse("events-refund", args=[item["id"]])
        path = f"/admin/refunds/{item['id']}"
        page = self.case_page(url, path, item)
        self.assertEqual(self.fields(page, "op"), ["claim", "decision"])
        intent = self.fields(page, "intent")[0]
        confirm, calls = self.call("post", url, {"intent": intent, "op": "claim"})
        self.assertEqual(calls, [])
        self.assertContains(confirm, 'name="current_password"')
        operation = "p2_post_admin_refunds_id_claim"
        response, calls = self.call("post", url, {"confirmation": self.field(confirm, "confirmation"), "op": "claim",
                                                  "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("POST", path + "/claim"): (403, {"detail": SERVICE_DETAIL, "code": "step_up_required"})})
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Confirm your password again", status_code=403)
        self.assertNotContains(response, SERVICE_DETAIL, status_code=403)
        self.assertEqual(self.step_up_call(calls)["action_digest"],
                         digest(operation, {"version": 2, "refund_id": item["id"]}))

    def test_refund_approval_is_sent_with_step_up_and_verified(self):
        item = refund()
        url = reverse("events-refund", args=[item["id"]])
        path = f"/admin/refunds/{item['id']}"
        page = self.case_page(url, path, item)
        intent = self.fields(page, "intent")[1]
        confirm, _ = self.call("post", url, {"intent": intent, "op": "decision", "outcome": "approve",
                                             "reason_code": "event_cancelled",
                                             "policy_version": "events_refunds_2026_12"})
        operation = "p2_post_admin_refunds_id_decision"
        decided = {**item, "state": "approved", "version": 3, "approvals": 1}
        response, calls = self.call("post", url, {"confirmation": self.field(confirm, "confirmation"),
                                                  "op": "decision", "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation), ("POST", path + "/decision"): (202, decided)})
        self.assertEqual(response.status_code, 302)
        command = {"outcome": "approve", "version": 2, "reason_code": "event_cancelled",
                   "policy_version": "events_refunds_2026_12"}
        self.assertEqual(self.step_up_call(calls)["action_digest"],
                         digest(operation, {**command, "refund_id": item["id"]}))
        self.assertEqual(self.write_call(calls, path + "/decision")["data"], command)
        response, _ = self.call("post", url, {"confirmation": self.field(confirm, "confirmation"), "op": "decision",
                                              "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("POST", path + "/decision"): (202, {**decided, "id": str(uuid.uuid4())})})
        self.assertEqual(response.status_code, 503)


class EnforcementTests(StaffConsoleTestCase):
    def confirm(self, action, target, **fields):
        page, calls = self.call("get", reverse("events-enforcement"))
        self.assertEqual(calls, [])
        intents = dict(zip(self.fields(page, "action"), self.fields(page, "intent")))
        response, calls = self.call("post", reverse("events-enforcement"), {
            "intent": intents[action], "action": action, "target_id": target, **fields})
        self.assertEqual(calls, [])
        return response

    def test_suspending_an_organizer_needs_confirmation_and_step_up_for_the_exact_command(self):
        target = str(uuid.uuid4())
        confirm = self.confirm("organizer-suspend", target.upper(), version="4", reason_code="fraud_signals")
        self.assertEqual(confirm.status_code, 200)
        self.assertContains(confirm, 'name="current_password"')
        operation = "p2_post_admin_organizers_id_suspend"
        path = f"/admin/organizers/{target}/suspend"
        response, calls = self.call("post", reverse("events-enforcement"), {
            "confirmation": self.field(confirm, "confirmation"), "action": "organizer-suspend",
            "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation), ("POST", path): (202, organizer(target))})
        self.assertEqual(response.status_code, 302)
        command = {"version": 4, "reason_code": "fraud_signals"}
        self.assertEqual(self.step_up_call(calls), {
            "current_password": self.secret, "purpose": operation, "resource_id": target,
            "action_digest": digest(operation, {**command, "organizer_id": target})})
        write = self.write_call(calls, path)
        self.assertEqual((write["data"], write["step_up_token"]), (command, PROOF))
        page, _ = self.call("get", reverse("events-enforcement"))
        self.assertContains(page, "The organizer is now suspended (version 5)")

    def test_invalid_enforcement_fields_are_refused_before_any_call(self):
        for target, fields in (("nope", {"version": "1", "reason_code": "x"}),
                               (str(uuid.uuid4()), {"version": "0", "reason_code": "x"}),
                               (str(uuid.uuid4()), {"version": "2", "reason_code": "Not A Code"})):
            with self.subTest(fields=fields):
                response = self.confirm("event-cancel", target, **fields)
                self.assertEqual(response.status_code, 400)
                self.assertContains(response, "Cancel an event: enter", status_code=400)

    def test_a_cancel_answer_for_another_event_is_not_accepted_and_a_stale_version_is_fixed_copy(self):
        target = str(uuid.uuid4())
        confirm = self.confirm("event-cancel", target, version="3", reason_code="safety_risk")
        self.assertContains(confirm, "opens one full refund per paid order")
        operation, path = "p2_post_admin_events_id_cancel", f"/admin/events/{target}/cancel"
        form = {"confirmation": self.field(confirm, "confirmation"), "action": "event-cancel",
                "current_password": self.secret}
        response, _ = self.call("post", reverse("events-enforcement"), form, table={
            ("POST", "/me/step-up"): self.proof(operation), ("POST", path): (202, event(str(uuid.uuid4())))})
        self.assertEqual(response.status_code, 503)
        response, _ = self.call("post", reverse("events-enforcement"), form, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("POST", path): (409, {"code": "stale_version", "detail": SERVICE_DETAIL})})
        self.assertEqual(response.status_code, 409)
        self.assertContains(response, "It changed since you opened it", status_code=409)
        self.assertNotContains(response, SERVICE_DETAIL, status_code=409)

    def test_the_ticket_page_links_a_prefilled_revocation_that_is_sent_with_step_up(self):
        target = str(uuid.uuid4())
        page, _ = self.call("get", reverse("events-ticket", args=[target]),
                            table={("GET", f"/admin/tickets/{target}"): (200, ticket(target))})
        link = f"{reverse('events-enforcement')}?action=ticket-revoke&amp;target={target}&amp;version=3"
        self.assertContains(page, link)
        prefilled, calls = self.call("get", link.replace("&amp;", "&"))
        self.assertEqual(calls, [])
        self.assertContains(prefilled, f'value="{target}"')
        confirm = self.confirm("ticket-revoke", target, version="3", reason_code="duplicate_sale")
        operation, path = "p2_post_admin_tickets_id_revoke", f"/admin/tickets/{target}/revoke"
        response, calls = self.call("post", reverse("events-enforcement"), {
            "confirmation": self.field(confirm, "confirmation"), "action": "ticket-revoke",
            "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("POST", path): (202, ticket(target, state="revoked", version=4, admission_state="revoked"))})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.step_up_call(calls)["action_digest"],
                         digest(operation, {"version": 3, "reason_code": "duplicate_sale", "ticket_id": target}))
        for bad in ("?action=ticket-revoke&target=x&version=3", "?action=delete&target=" + target + "&version=3"):
            self.assertEqual(self.call("get", reverse("events-enforcement") + bad)[0].status_code, 400)


class GrantTests(StaffConsoleTestCase):
    role = "administrator"

    def test_a_moderator_is_refused_on_the_grant_page_before_any_gateway_call(self):
        self.sign_in("moderator")
        for method in ("get", "post"):
            response, calls = self.call(method, reverse("events-grants"))
            self.assertEqual(response.status_code, 403)
            self.assertEqual(calls, [])

    def test_reading_the_grant_list_takes_a_step_up_proof_with_no_resource(self):
        page, calls = self.call("get", reverse("events-grants"))
        self.assertEqual(calls, [])
        intents = dict(zip(self.fields(page, "form"), self.fields(page, "intent")))
        items = [grant(), grant(state="revoked")]
        operation = "p2_get_admin_event_grants"
        response, calls = self.call("post", reverse("events-grants"), {
            "intent": intents["list"], "form": "list", "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof(operation),
            ("GET", "/admin/event-grants"): (200, {"items": items, "next_cursor": None})})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.step_up_call(calls), {"current_password": self.secret, "purpose": operation,
                                                    "action_digest": digest(operation, {})})
        read = [c for c in calls if c[1] == "/admin/event-grants"][0][2]
        self.assertEqual(read["step_up_token"], PROOF)
        self.assertContains(response, items[0]["id"])
        self.assertEqual(self.fields(response, "grant_id"), [items[0]["id"]])  # only the active one is revocable

    def test_creating_a_grant_is_confirmed_and_sent_with_step_up(self):
        page, _ = self.call("get", reverse("events-grants"))
        intents = dict(zip(self.fields(page, "form"), self.fields(page, "intent")))
        account, scope = str(uuid.uuid4()), str(uuid.uuid4())
        form = {"intent": intents["create"], "form": "create", "account_id": account, "grant": "dispute_review",
                "scope_id": scope, "expires_at": "", "reason_code": "staff_rota"}
        confirm, calls = self.call("post", reverse("events-grants"), form)
        self.assertEqual(calls, [])
        operation = "p2_post_admin_event_grants"
        command = {"account_id": account, "grant": "dispute_review", "reason_code": "staff_rota", "scope_id": scope}
        created = grant(account_id=account, grant="dispute_review", scope_id=scope, approved_by=self.account["id"])
        response, calls = self.call("post", reverse("events-grants"), {
            "confirmation": self.field(confirm, "confirmation"), "form": "create", "current_password": self.secret},
            table={("POST", "/me/step-up"): self.proof(operation), ("POST", "/admin/event-grants"): (202, created)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.step_up_call(calls)["action_digest"], digest(operation, command))
        self.assertNotIn("resource_id", self.step_up_call(calls))
        self.assertEqual(self.write_call(calls, "/admin/event-grants")["data"], command)

    def test_invalid_or_self_grants_send_nothing(self):
        page, _ = self.call("get", reverse("events-grants"))
        intents = dict(zip(self.fields(page, "form"), self.fields(page, "intent")))
        base = {"intent": intents["create"], "form": "create", "account_id": str(uuid.uuid4()),
                "grant": "refund_review", "scope_id": "", "expires_at": "", "reason_code": "staff_rota"}
        for change, status in (({"grant": "finance_admin"}, 400), ({"expires_at": "tomorrow"}, 400),
                               ({"grant": "organizer_registration", "scope_id": str(uuid.uuid4())}, 400),
                               ({"account_id": self.account["id"]}, 409)):
            with self.subTest(change=change):
                response, calls = self.call("post", reverse("events-grants"), {**base, **change})
                self.assertEqual(response.status_code, status)
                self.assertEqual(calls, [])

    def test_revoking_a_grant_sends_a_delete_with_a_proof_for_that_grant(self):
        page, _ = self.call("get", reverse("events-grants"))
        intents = dict(zip(self.fields(page, "form"), self.fields(page, "intent")))
        target = str(uuid.uuid4())
        confirm, calls = self.call("post", reverse("events-grants"), {"intent": intents["revoke"], "form": "revoke",
                                                                      "grant_id": target})
        self.assertEqual(calls, [])
        operation, path = "p2_delete_admin_event_grants_id", f"/admin/event-grants/{target}"
        response, calls = self.call("post", reverse("events-grants"), {
            "confirmation": self.field(confirm, "confirmation"), "form": "revoke", "current_password": self.secret},
            table={("POST", "/me/step-up"): self.proof(operation), ("DELETE", path): (204, {})})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.step_up_call(calls), {"current_password": self.secret, "purpose": operation,
                                                    "resource_id": target,
                                                    "action_digest": digest(operation, {"grant_id": target})})
        self.assertEqual(self.write_call(calls, path)["step_up_token"], PROOF)
