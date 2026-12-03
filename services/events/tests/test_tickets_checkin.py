"""E6: buyer tickets, signed QR credentials, assignments and replay-safe online check-in (EV-R-070 to EV-R-077).

The credential keys and check-in window here are test data: the real keys come from a deployment file and the window
is an owner value that is not recorded yet (both fail closed).
"""
import base64
import secrets
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone

from service.models import (
    AuditEvent,
    CheckinAssignment,
    CheckinAttempt,
    Event,
    EventRevision,
    Order,
    Organizer,
    Ticket,
)

from .support import POLICY
from .test_finance_facts import FactTestCase


def key():
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


KEYS = {"active_key_id": "tk-2026-12", "keys": {"tk-2026-12": key()}}
WINDOW = {"checkin_opens_minutes_before_start": 120, "checkin_closes_minutes_after_end": 60}
CHECKIN_POLICY = {**POLICY, **WINDOW}
P2_TICKET = {"id", "state", "version", "event_id", "order_id", "ticket_type_id", "event_title", "starts_at",
             "admission_state"}


@override_settings(EVENTS_POLICY=CHECKIN_POLICY, EVENTS_TICKET_CREDENTIAL_KEYS=KEYS)
class CheckinTestCase(FactTestCase):
    def setUp(self):
        super().setUp()
        self.paid = self.ordered()
        self.assertEqual(self.deliver(self.fact(self.paid)), "applied")
        self.tickets = list(Ticket.objects.filter(order_id=self.paid["id"]).order_by("sequence"))

    def happening(self, event_id=None, starts=-1, ends=3):
        """Move the event's approved schedule around now (hours), so the check-in window is open."""
        for revision in EventRevision.objects.filter(event_id=event_id or self.event):
            now = timezone.now()
            revision.candidate = {**revision.candidate, "starts_at": (now + timedelta(hours=starts)).isoformat(),
                                  "ends_at": (now + timedelta(hours=ends)).isoformat()}
            revision.save(update_fields=["candidate"])

    def credential(self, ticket, actor=None):
        status, body = self.call("ticket_credential", {"ticket_id": str(ticket.id)}, actor=actor or self.buyer)
        self.assertEqual(status, 200, body)
        return body["credential"]

    def scan(self, credential, actor=None, event=None, gate=None, key="auto"):
        data = {"event_id": event or self.event, "credential": credential}
        if gate is not None:
            data["gate"] = gate
        return self.call("checkin", data, actor=actor or self.owner, key=key)

    def assign(self, account, actor=None, event=None):
        return self.call("checkin_staff_assign", {"organizer_id": self.org, "event_id": event or self.event,
                                                  "account_id": str(account)}, actor=actor or self.owner)


class BuyerTicketTests(CheckinTestCase):
    def test_buyers_list_and_read_only_their_own_tickets(self):
        status, page = self.call("ticket_list", {}, actor=self.buyer)
        self.assertEqual((status, len(page["items"]), page["next_cursor"]), (200, 3, None))
        for item in page["items"]:
            self.assertEqual(set(item), P2_TICKET)
            self.assertEqual((item["state"], item["admission_state"], item["event_title"], item["order_id"]),
                             ("issued", "not_admitted", "Harbour Jazz Night", self.paid["id"]))
        status, page = self.call("ticket_list", {"limit": 2}, actor=self.buyer)
        self.assertEqual((len(page["items"]), page["next_cursor"] is not None), (2, True))
        status, rest = self.call("ticket_list", {"cursor": page["next_cursor"]}, actor=self.buyer)
        self.assertEqual(len(rest["items"]), 1)
        ticket = self.tickets[0]
        self.assertEqual(self.call("ticket_get", {"ticket_id": str(ticket.id)}, actor=self.buyer)[0], 200)
        for operation in ("ticket_get", "ticket_credential"):
            for actor in (uuid4(), self.owner):  # another buyer and the organizer alike
                with self.subTest(operation=operation):
                    status, body = self.call(operation, {"ticket_id": str(ticket.id)}, actor=actor)
                    self.assertEqual((status, body["code"]), (404, "not_found"))
        self.assertEqual(self.call("ticket_list", {}, actor=self.owner)[1]["items"], [])
        self.assertEqual(self.call("ticket_get", {"ticket_id": "nope"}, actor=self.buyer)[0], 400)

    def test_the_credential_is_signed_versioned_and_holds_no_personal_data(self):
        ticket = self.tickets[0]
        status, body = self.call("ticket_credential", {"ticket_id": str(ticket.id)}, actor=self.buyer)
        self.assertEqual(status, 200, body)
        self.assertEqual(set(body), {"ticket_id", "event_id", "credential", "expires_at"})
        parts = body["credential"].split(".")
        self.assertEqual((parts[0], parts[1], parts[2], parts[3], parts[4]),
                         ("kvt1", ticket.id.hex, ticket.event_id.hex, "1", "tk-2026-12"))
        self.assertNotIn(self.buyer.hex, body["credential"])
        self.assertNotIn(str(self.buyer), body["credential"])
        ends = EventRevision.objects.filter(event_id=self.event).latest("number").candidate["ends_at"]
        self.assertEqual(body["expires_at"], (timezone.datetime.fromisoformat(ends) + timedelta(minutes=60)).isoformat())
        self.assertEqual(self.credential(ticket), body["credential"])  # deterministic for one credential version

    def test_credentials_fail_closed_without_keys_or_window_and_end_with_the_ticket(self):
        ticket = self.tickets[0]
        for keys in (None, {}, {"active_key_id": "x", "keys": {}}, {"active_key_id": "a", "keys": {"a": "c2hvcnQ"}},
                     {"active_key_id": "b", "keys": {"a": key()}}, {"active_key_id": "a.b", "keys": {"a.b": key()}}):
            with self.subTest(keys=keys), override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=keys):
                status, body = self.call("ticket_credential", {"ticket_id": str(ticket.id)}, actor=self.buyer)
                self.assertEqual((status, body["code"]), (503, "credential_unavailable"))
        for name in WINDOW:
            with override_settings(EVENTS_POLICY={k: v for k, v in CHECKIN_POLICY.items() if k != name}):
                status, body = self.call("ticket_credential", {"ticket_id": str(ticket.id)}, actor=self.buyer)
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        for state in ("revoked", "refunded"):
            Ticket.objects.filter(pk=ticket.pk).update(state=state)
            status, body = self.call("ticket_credential", {"ticket_id": str(ticket.id)}, actor=self.buyer)
            self.assertEqual((status, body["code"]), (409, "ticket_not_valid"))
        Order.objects.filter(pk=self.paid["id"]).update(state="exception")  # an issued ticket of an order in exception
        status, body = self.call("ticket_credential", {"ticket_id": str(self.tickets[1].id)}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "ticket_not_valid"))

    def test_only_approved_content_is_ever_shown_or_used(self):
        self.happening()
        credential = self.credential(self.tickets[0])
        EventRevision.objects.filter(event_id=self.event).update(state="draft")  # no approved revision remains
        for operation in ("ticket_get", "ticket_credential"):
            status, body = self.call(operation, {"ticket_id": str(self.tickets[0].id)}, actor=self.buyer)
            self.assertEqual((status, body["code"]), (503, "service_unavailable"), operation)
        self.assertEqual(self.scan(credential)[1], {"result": "not_open"})


class CheckinTests(CheckinTestCase):
    def test_the_first_scan_admits_and_every_later_one_reports_it(self):
        self.happening()
        credential = self.credential(self.tickets[0])
        status, body = self.scan(credential, gate="north_gate")
        self.assertEqual(status, 202, body)
        self.assertEqual((body["result"], body["gate"]), ("admitted", "north_gate"))
        ticket = Ticket.objects.select_related("ticket_type").get(pk=self.tickets[0].pk)
        self.assertEqual((ticket.state, ticket.admitted_by_account_id, ticket.version), ("admitted", self.owner, 2))
        # EV-R-076: the door sees the ticket type, and only the DOC-205 P2CheckinResult fields.
        ticket_type = {"id": str(ticket.ticket_type_id), "name": ticket.ticket_type.name}
        self.assertEqual(body["ticket_type"], ticket_type)
        self.assertEqual(set(body), {"result", "admitted_at", "gate", "ticket_type"})
        for gate in ("south_gate", None):
            status, again = self.scan(credential, actor=self.manager, gate=gate)
            self.assertEqual((status, again), (202, {"result": "already_admitted", "admitted_at": body["admitted_at"],
                                                     "gate": "north_gate", "ticket_type": ticket_type}))
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).admitted_at.isoformat(), body["admitted_at"])
        status, ticket_view = self.call("ticket_get", {"ticket_id": str(ticket.id)}, actor=self.buyer)
        self.assertEqual((ticket_view["state"], ticket_view["admission_state"]), ("admitted", "admitted"))
        # The scan answer never names the buyer, the order or the ticket.
        self.assertNotIn(str(self.buyer), str(body) + str(again))
        self.assertNotIn(str(ticket.id), str(body) + str(again))

    def test_an_idempotent_retry_replays_the_answer_without_a_second_scan(self):
        self.happening()
        credential = self.credential(self.tickets[0])
        first = self.scan(credential, key="retry-key-0123456789")
        self.assertEqual(self.scan(credential, key="retry-key-0123456789"), first)
        self.assertEqual(first[1]["result"], "admitted")
        self.assertEqual(CheckinAttempt.objects.count(), 1)
        status, body = self.call("checkin", {"event_id": self.event, "credential": "other"}, actor=self.owner,
                                 key="retry-key-0123456789")
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))

    def test_forged_altered_superseded_and_unknown_credentials_never_admit(self):
        self.happening()
        ticket = self.tickets[0]
        good = self.credential(ticket)
        parts = good.split(".")
        other_key = {"active_key_id": "rogue", "keys": {"rogue": key()}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=other_key):
            forged_key = self.credential(ticket)
        forged = [
            "", "kvt1", "x" * 300, good + "A", good.upper(),
            ".".join(parts[:5] + [parts[5][:-2] + ("AA" if parts[5][-2:] != "AA" else "BB")]),  # altered MAC
            ".".join([parts[0], self.tickets[1].id.hex] + parts[2:]),  # another ticket, this MAC
            ".".join(parts[:3] + ["2"] + parts[4:]),  # a raised credential version, this MAC
            ".".join(["kvt2"] + parts[1:]),
            forged_key,  # well-formed, but signed with a key this service does not hold
        ]
        for text in forged:
            with self.subTest(text=text[:40]):
                status, body = self.scan(text or " ")
                self.assertEqual((status, body), (202, {"result": "invalid"}))
        Ticket.objects.filter(pk=ticket.pk).update(credential_version=2)  # superseded: the old one stops at once
        self.assertEqual(self.scan(good)[1], {"result": "invalid"})
        self.assertEqual(self.scan(self.credential(ticket))[1]["result"], "admitted")
        self.assertEqual(CheckinAttempt.objects.filter(result="invalid").count(), len(forged) + 1)
        self.assertFalse(CheckinAttempt.objects.filter(result="invalid", ticket__isnull=False).exists())
        status, body = self.call("checkin", {"event_id": self.event, "credential": 7}, actor=self.owner)
        self.assertEqual((status, body["code"]), (400, "invalid_request"))
        status, body = self.call("checkin", {"event_id": self.event, "credential": good, "gate": "Main Gate!"},
                                 actor=self.owner)
        self.assertEqual((status, body["code"]), (400, "invalid_request"))

    def test_key_rotation_overlaps_and_a_retired_key_stops_verifying(self):
        self.happening()
        old = self.credential(self.tickets[0])
        rotated = {"active_key_id": "tk-2027-01", "keys": {**KEYS["keys"], "tk-2027-01": key()}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=rotated):
            new = self.credential(self.tickets[1])
            self.assertIn(".tk-2027-01.", new)
            self.assertEqual(self.scan(old)[1]["result"], "admitted")
        retired = {"active_key_id": "tk-2027-01", "keys": {"tk-2027-01": rotated["keys"]["tk-2027-01"]}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=retired):
            self.assertEqual(self.scan(self.credential(self.tickets[2]))[1]["result"], "admitted")
            self.assertEqual(self.scan(new)[1]["result"], "admitted")
            Ticket.objects.filter(pk=self.tickets[0].pk).update(state="issued", admitted_at=None,
                                                               admitted_by_account_id=None)
            self.assertEqual(self.scan(old)[1]["result"], "invalid")

    def test_without_keys_a_scan_is_refused_before_anything_is_judged_or_recorded(self):
        self.happening()
        credential = self.credential(self.tickets[0])
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=None):
            status, body = self.scan(credential)
        self.assertEqual((status, body["code"]), (503, "credential_unavailable"))
        self.assertFalse(CheckinAttempt.objects.exists())
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "issued")

    def test_a_ticket_for_another_event_is_wrong_event_even_for_the_same_team(self):
        self.happening()
        status, other = self.call("event_create", {"organizer_id": self.org, "title": "Second Night",
                                                   "starts_at": (timezone.now() + timedelta(hours=1)).isoformat(),
                                                   "ends_at": (timezone.now() + timedelta(hours=4)).isoformat(),
                                                   "timezone": "Africa/Monrovia"}, actor=self.manager)
        self.assertEqual(status, 202, other)
        Event.objects.filter(pk=other["id"]).update(state="published")
        status, body = self.scan(self.credential(self.tickets[0]), event=other["id"])
        self.assertEqual((status, body), (202, {"result": "wrong_event"}))
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "issued")

    def test_revoked_refunded_and_exception_tickets_never_admit(self):
        self.happening()
        credentials = [self.credential(ticket) for ticket in self.tickets]
        Ticket.objects.filter(pk=self.tickets[0].pk).update(state="revoked")
        Ticket.objects.filter(pk=self.tickets[1].pk).update(state="refunded")
        self.assertEqual(self.scan(credentials[0])[1], {"result": "revoked"})
        self.assertEqual(self.scan(credentials[1])[1], {"result": "refunded"})
        Order.objects.filter(pk=self.paid["id"]).update(state="exception")
        self.assertEqual(self.scan(credentials[2])[1], {"result": "revoked"})
        self.assertFalse(Ticket.objects.filter(state="admitted").exists())

    def test_outside_the_window_or_good_standing_the_answer_is_not_open(self):
        credential = self.credential(self.tickets[0])
        cases = [({"starts": 3, "ends": 6}, None),  # opens 120 minutes before a start 3 hours away
                 ({"starts": -6, "ends": -2}, None),  # closed 60 minutes after an end 2 hours ago
                 ({}, ("event", "suspended")), ({}, ("event", "cancelled")), ({}, ("event", "draft")),
                 ({}, ("organizer", "suspended")), ({}, ("organizer", "closed"))]
        for schedule, change in cases:
            with self.subTest(schedule=schedule, change=change):
                self.happening(**schedule)
                if change:
                    model = Event if change[0] == "event" else Organizer
                    model.objects.filter(pk=self.event if change[0] == "event" else self.org).update(state=change[1])
                self.assertEqual(self.scan(credential, actor=self.owner)[1], {"result": "not_open"})
                Event.objects.filter(pk=self.event).update(state="published")
                Organizer.objects.filter(pk=self.org).update(state="verified")
        self.happening(starts=1, ends=3)  # an hour before the start is inside the 120-minute opening
        Event.objects.filter(pk=self.event).update(state="approved")  # unpublished after sales still admits
        self.assertEqual(self.scan(credential)[1]["result"], "admitted")
        with override_settings(EVENTS_POLICY=POLICY):  # no window in policy: fail closed
            status, body = self.scan(credential)
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_every_scan_is_recorded_with_audit_evidence_and_no_credential(self):
        self.happening()
        credential = self.credential(self.tickets[0])
        self.scan(credential, gate="north_gate")
        self.scan(credential)
        self.scan("garbage")
        attempts = list(CheckinAttempt.objects.order_by("created_at").values_list("result", "gate", "ticket_id",
                                                                                  "scanner_account_id"))
        self.assertEqual(attempts, [("admitted", "north_gate", self.tickets[0].id, self.owner),
                                    ("already_admitted", "", self.tickets[0].id, self.owner),
                                    ("invalid", "", None, self.owner)])
        kinds = list(AuditEvent.objects.filter(kind__startswith="events.checkin_").values_list("kind", "subject_id"))
        self.assertEqual(sorted(kinds), sorted([("events.checkin_admitted", Organizer.objects.get().id)]
                                               + [("events.checkin_refused", Organizer.objects.get().id)] * 2))
        stored = " ".join(str(value) for row in CheckinAttempt.objects.values() for value in row.values())
        self.assertNotIn(credential.split(".")[-1], stored)


class ScannerAuthorizationTests(CheckinTestCase):
    def test_only_the_team_or_an_assigned_checkin_member_may_scan(self):
        self.happening()
        checkin_member, _ = self.add_member(self.owner, self.org, "checkin")
        credential = self.credential(self.tickets[0])
        other_owner, other = self.register(name="Other Org")
        for actor in (uuid4(), self.buyer, checkin_member, other_owner):
            with self.subTest(actor=actor):
                status, body = self.scan(credential, actor=actor)
                self.assertEqual((status, body["code"]), (404, "not_found"))
                status, body = self.call("checkin_summary", {"event_id": self.event}, actor=actor)
                self.assertEqual((status, body["code"]), (404, "not_found"))
        # A malformed body is still a 404 for someone who may not scan: authorization comes first.
        status, body = self.call("checkin", {"event_id": self.event, "junk": 1}, actor=checkin_member)
        self.assertEqual((status, body["code"]), (404, "not_found"))
        self.assertEqual(self.call("checkin", {"event_id": str(uuid4()), "credential": credential},
                                   actor=self.owner)[0], 404)
        self.assertFalse(CheckinAttempt.objects.exists())
        status, member = self.assign(checkin_member, actor=self.manager)
        self.assertEqual(status, 202, member)
        self.assertEqual((member["account_id"], member["role"], member["state"]), (str(checkin_member), "checkin",
                                                                                     "active"))
        self.assertEqual(self.scan(credential, actor=checkin_member)[1]["result"], "admitted")
        status, _ = self.call("checkin_staff_remove", {"organizer_id": self.org, "event_id": self.event,
                                                       "account_id": str(checkin_member)}, actor=self.owner)
        self.assertEqual(status, 204)
        self.assertEqual(self.scan(self.credential(self.tickets[1]), actor=checkin_member)[0], 404)
        self.assertEqual(CheckinAssignment.objects.get().state, "removed")

    def test_assignments_are_for_active_checkin_members_of_the_organizer_only(self):
        checkin_member, _ = self.add_member(self.owner, self.org, "checkin")
        other_owner, other = self.register(name="Other Org")
        outsider, _ = self.add_member(other_owner, other["id"], "checkin")
        for account in (self.manager, uuid4(), outsider):
            with self.subTest(account=account):
                status, body = self.assign(account)
                self.assertEqual((status, body["code"]), (409, "not_checkin_member"))
        self.assertEqual(self.assign(checkin_member)[0], 202)
        status, body = self.assign(checkin_member)
        self.assertEqual((status, body["code"]), (409, "already_assigned"))
        status, body = self.assign(checkin_member, actor=checkin_member)
        self.assertEqual((status, body["code"]), (404, "not_found"))  # a checkin member cannot assign
        status, body = self.call("checkin_staff_remove", {"organizer_id": self.org, "event_id": self.event,
                                                          "account_id": str(uuid4())}, actor=self.owner)
        self.assertEqual((status, body["code"]), (404, "not_found"))
        Event.objects.filter(pk=self.event).update(state="cancelled")
        status, body = self.call("checkin_staff_remove", {"organizer_id": self.org, "event_id": self.event,
                                                          "account_id": str(checkin_member)}, actor=self.owner)
        self.assertEqual(status, 204)  # removal is always allowed
        status, body = self.assign(checkin_member)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        kinds = set(AuditEvent.objects.values_list("kind", flat=True))
        self.assertLessEqual({"events.checkin_staff_assigned", "events.checkin_staff_removed"}, kinds)

    def test_entitlement_is_checked_before_any_replay_or_body_validation(self):
        self.happening()
        checkin_member, _ = self.add_member(self.owner, self.org, "checkin")
        self.assign(checkin_member)
        credential = self.credential(self.tickets[0])
        first = self.scan(credential, actor=checkin_member, key="member-key-0123456789")
        self.assertEqual(first[1]["result"], "admitted")
        self.call("checkin_staff_remove", {"organizer_id": self.org, "event_id": self.event,
                                           "account_id": str(checkin_member)}, actor=self.owner)
        # The same key and body would replay the stored answer; after removal the caller learns nothing at all.
        status, body = self.scan(credential, actor=checkin_member, key="member-key-0123456789")
        self.assertEqual((status, body), (404, {"detail": "Not found", "code": "not_found"}))
        status, body = self.call("checkin", {"event_id": self.event, "credential": "x"}, actor=checkin_member,
                                 key="member-key-0123456789")  # a different payload under the same key: not 409
        self.assertEqual((status, body["code"]), (404, "not_found"))
        for event_id in ("not-a-uuid", None, str(uuid4())):
            status, body = self.call("checkin", {"event_id": event_id, "credential": credential}, actor=uuid4())
            self.assertEqual((status, body["code"]), (404, "not_found"), event_id)
        self.assertEqual(CheckinAttempt.objects.count(), 1)

    def test_a_removed_member_loses_their_assignment_at_once(self):
        self.happening()
        checkin_member, membership = self.add_member(self.owner, self.org, "checkin")
        self.assign(checkin_member)
        from service.authz import remove_membership
        from service.models import OrganizerMembership
        remove_membership(OrganizerMembership.objects.get(pk=membership["id"]))
        status, body = self.scan(self.credential(self.tickets[0]), actor=checkin_member)
        self.assertEqual((status, body["code"]), (404, "not_found"))

    def test_the_summary_is_counts_only(self):
        self.happening()
        checkin_member, _ = self.add_member(self.owner, self.org, "checkin")
        self.assign(checkin_member)
        self.scan(self.credential(self.tickets[0]))
        self.scan("garbage")
        Ticket.objects.filter(pk=self.tickets[2].pk).update(state="revoked")
        status, body = self.call("checkin_summary", {"event_id": self.event}, actor=checkin_member)
        self.assertEqual(status, 200, body)
        self.assertEqual(set(body), {"as_of", "counts"})
        self.assertEqual(body["counts"], {"issued": 1, "admitted": 1, "revoked": 1, "refunded": 0,
                                          "scans_refused": 1})
        status, body = self.call("checkin_summary", {"event_id": self.event, "x": 1}, actor=checkin_member)
        self.assertEqual(status, 400)
