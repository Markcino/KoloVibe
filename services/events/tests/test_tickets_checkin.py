"""E6: buyer tickets, signed QR credentials, assignments and replay-safe online check-in (EV-R-070 to EV-R-077).

The credential keys here are test data: the real keys come from a deployment file (Docker Swarm secret). The check-in
window and the key lifecycle are the DEC-P2-27 O3 values, read from the live `events` keys of the provisional policy
so a test fails if a value changes without its code.
"""
import base64
import secrets
from datetime import timedelta
from pathlib import Path

import yaml
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone

from service.models import (
    AuditEvent,
    CheckinAssignment,
    CheckinAttempt,
    Event,
    EventListing,
    OrganizerMembership,
    EventRevision,
    Order,
    Organizer,
    Ticket,
)

from .support import POLICY
from .test_finance_facts import FactTestCase


def key():
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


def entry(secret=None, activated=-1, retired=None):
    """A key-file entry activated (and optionally retired) the given number of days from now."""
    now = timezone.now()
    value = {"secret": secret or key(), "activated_at": (now + timedelta(days=activated)).isoformat()}
    if retired is not None:
        value["retired_at"] = (now + timedelta(days=retired)).isoformat()
    return value


def _live_events_policy():
    path = Path(__file__).resolve().parents[3] / "docs/architecture/PHASE-02_Provisional_Policy.yaml"
    return yaml.safe_load(path.read_text())


LIVE = _live_events_policy()["events"]
WINDOW = {name: LIVE[name] for name in ("checkin_opens_minutes_before_start", "checkin_closes_minutes_after_end")}
LIFECYCLE = {name: LIVE[name] for name in ("ticket_key_rotation_days",
                                           "ticket_retired_key_verifies_days_after_last_signed_event")}
KEYS = {"active_key_id": "tk-2026-12", "keys": {"tk-2026-12": entry()}}
# DEC-P2-30 P5: only staff with fraud_review revoke a ticket; organizers never do.
REVOCATION = {name: LIVE[name] for name in ("organizer_single_ticket_revocation", "ticket_revocation_staff_grant")}
CHECKIN_POLICY = {**POLICY, **WINDOW, **LIFECYCLE, **REVOCATION}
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
        self.assertEqual(body["expires_at"], (timezone.datetime.fromisoformat(ends) + timedelta(minutes=120)).isoformat())
        self.assertEqual(self.credential(ticket), body["credential"])  # deterministic for one credential version

    def test_credentials_fail_closed_without_keys_or_window_and_end_with_the_ticket(self):
        ticket = self.tickets[0]
        for keys in (None, {}, {"active_key_id": "x", "keys": {}}, {"active_key_id": "a", "keys": {"a": key()}},
                     {"active_key_id": "a", "keys": {"a": entry(secret="c2hvcnQ")}},
                     {"active_key_id": "b", "keys": {"a": entry()}}, {"active_key_id": "a.b", "keys": {"a.b": entry()}},
                     {"active_key_id": "a", "keys": {"a": entry(retired=0)}},  # the active key is retired
                     {"active_key_id": "a", "keys": {"a": entry(activated=1)}},  # not active yet
                     {"active_key_id": "a", "keys": {"a": entry(), "b": entry()}},  # b is neither active nor retired
                     {"active_key_id": "a", "keys": {"a": entry(), "b": entry(activated=-9, retired=1)}},  # future
                     {"active_key_id": "a", "keys": {"a": entry(), "b": entry(activated=-1, retired=-2)}},
                     {"active_key_id": "a", "keys": {"a": {**entry(), "activated_at": "2026-12-01T00:00:00"}}},
                     {"active_key_id": "a", "keys": {"a": {**entry(), "note": "x"}}}):
            with self.subTest(keys=keys), override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=keys):
                status, body = self.call("ticket_credential", {"ticket_id": str(ticket.id)}, actor=self.buyer)
                self.assertEqual((status, body["code"]), (503, "credential_unavailable"))
        for name in (*WINDOW, *LIFECYCLE):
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
        other_key = {"active_key_id": "rogue", "keys": {"rogue": entry()}}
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

    def test_key_rotation_overlaps_and_a_retired_key_verifies_only_inside_its_window(self):
        """DEC-P2-27 O3: a retired key verifies until 7 days after the end of the last event it signed, never later."""
        from service.models import TicketCredentialKeyUse
        self.happening()
        old_key = KEYS["keys"]["tk-2026-12"]
        old = self.credential(self.tickets[0])
        use = TicketCredentialKeyUse.objects.get(key_id="tk-2026-12")
        ends = timezone.datetime.fromisoformat(
            EventRevision.objects.filter(event_id=self.event).latest("number").candidate["ends_at"])
        self.assertEqual(use.last_event_ends_at, ends)
        rotated = {"active_key_id": "tk-2027-01",
                   "keys": {"tk-2026-12": {**old_key, "retired_at": timezone.now().isoformat()},
                            "tk-2027-01": entry(activated=0)}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=rotated):
            new = self.credential(self.tickets[1])
            self.assertIn(".tk-2027-01.", new)
            self.assertEqual(self.scan(old)[1]["result"], "admitted")  # inside the retired key's window
            self.assertEqual(self.scan(new)[1]["result"], "admitted")
            self.assertEqual(TicketCredentialKeyUse.objects.get(key_id="tk-2026-12").last_event_ends_at, ends)
            Ticket.objects.filter(pk=self.tickets[0].pk).update(state="issued", admitted_at=None,
                                                               admitted_by_account_id=None)
            # The last event the retired key signed for ended more than 7 days ago: it verifies nothing any more.
            TicketCredentialKeyUse.objects.filter(key_id="tk-2026-12").update(
                last_event_ends_at=timezone.now() - timedelta(days=7, minutes=1))
            self.assertEqual(self.scan(old)[1]["result"], "invalid")
            TicketCredentialKeyUse.objects.filter(key_id="tk-2026-12").update(
                last_event_ends_at=timezone.now() - timedelta(days=6, hours=23))
            self.assertEqual(self.scan(old)[1]["result"], "admitted")
        never_signed = {"active_key_id": "tk-2027-01",
                        "keys": {"tk-2027-01": rotated["keys"]["tk-2027-01"],
                                 "tk-unused": entry(secret=old_key["secret"], activated=-30, retired=-1)}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=never_signed):
            from service.credentials import _mac
            ticket = self.tickets[0]
            parts = ["kvt1", ticket.id.hex, ticket.event_id.hex, str(ticket.credential_version), "tk-unused"]
            authentic = ".".join(parts + [_mac(base64.urlsafe_b64decode(old_key["secret"] + "=" * (-len(old_key["secret"]) % 4)),
                                               *parts[1:3], ticket.credential_version, "tk-unused")])
            self.assertEqual(self.scan(authentic)[1]["result"], "invalid")  # a key that never signed verifies nothing
        removed = {"active_key_id": "tk-2027-01", "keys": {"tk-2027-01": rotated["keys"]["tk-2027-01"]}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=removed):
            Ticket.objects.filter(pk=self.tickets[0].pk).update(state="issued", admitted_at=None,
                                                               admitted_by_account_id=None)
            self.assertEqual(self.scan(old)[1]["result"], "invalid")  # a key no longer in the file verifies nothing

    def test_an_active_key_past_its_rotation_period_signs_nothing_but_still_verifies(self):
        self.happening()
        shown = self.credential(self.tickets[0])
        overdue = {"active_key_id": "tk-2026-12", "keys": {"tk-2026-12": {
            **KEYS["keys"]["tk-2026-12"], "activated_at": (timezone.now() - timedelta(days=90)).isoformat()}}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=overdue):
            status, body = self.call("ticket_credential", {"ticket_id": str(self.tickets[1].id)}, actor=self.buyer)
            self.assertEqual((status, body["code"]), (503, "credential_unavailable"))
            self.assertEqual(self.scan(shown)[1]["result"], "admitted")
        almost = {"active_key_id": "tk-2026-12", "keys": {"tk-2026-12": {
            **KEYS["keys"]["tk-2026-12"], "activated_at": (timezone.now() - timedelta(days=89, hours=23)).isoformat()}}}
        with override_settings(EVENTS_TICKET_CREDENTIAL_KEYS=almost):
            self.assertEqual(self.call("ticket_credential", {"ticket_id": str(self.tickets[1].id)},
                                       actor=self.buyer)[0], 200)

    def test_the_live_policy_keys_carry_the_dec_p2_27_o3_values(self):
        approved = _live_events_policy()["dec_p2_27"]["events_tickets"]
        self.assertEqual(WINDOW, {"checkin_opens_minutes_before_start": approved["checkin_opens_minutes_before_start"],
                                  "checkin_closes_minutes_after_end": approved["checkin_closes_minutes_after_end"]})
        self.assertEqual(LIFECYCLE, {
            "ticket_key_rotation_days": approved["key_rotation_days"],
            "ticket_retired_key_verifies_days_after_last_signed_event":
                approved["retired_key_verifies_days_after_last_signed_event"]})
        self.assertEqual((WINDOW["checkin_opens_minutes_before_start"], WINDOW["checkin_closes_minutes_after_end"],
                          LIFECYCLE["ticket_key_rotation_days"],
                          LIFECYCLE["ticket_retired_key_verifies_days_after_last_signed_event"]), (180, 120, 90, 7))
        from service import policy
        with override_settings(EVENTS_POLICY=CHECKIN_POLICY):
            self.assertEqual(policy.checkin_window(), (timedelta(minutes=180), timedelta(minutes=120)))
            self.assertEqual(policy.ticket_key_lifecycle(), (timedelta(days=90), timedelta(days=7)))
        for name, bad in (("ticket_key_rotation_days", 0), ("ticket_key_rotation_days", 367),
                          ("ticket_key_rotation_days", "90"), ("ticket_key_rotation_days", True),
                          ("ticket_retired_key_verifies_days_after_last_signed_event", -1),
                          ("ticket_retired_key_verifies_days_after_last_signed_event", 91)):
            with self.subTest(name=name, bad=bad), override_settings(EVENTS_POLICY={**CHECKIN_POLICY, name: bad}):
                with self.assertRaises(Exception) as caught:
                    policy.ticket_key_lifecycle()
                self.assertEqual(caught.exception.code, "policy_unavailable")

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
        cases = [({"starts": 4, "ends": 6}, None),  # opens 180 minutes before a start 4 hours away
                 ({"starts": -6, "ends": -3}, None),  # closed 120 minutes after an end 3 hours ago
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
        self.happening(starts=2, ends=3)  # two hours before the start is inside the 180-minute opening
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


class CheckinAssignmentListTests(CheckinTestCase):
    """A check-in-only member finds the events they are assigned to; the team list shows the name they chose."""

    def mine(self, actor, **data):
        return self.call("checkin_assignment_list_mine", data, actor=actor, key=None)

    def test_a_checkin_member_lists_only_their_own_active_assignments_with_public_listing_fields(self):
        member, joined = self.add_member(self.owner, self.org, "checkin")
        self.assertEqual(self.mine(member), (200, {"items": [], "next_cursor": None}))
        self.assertEqual(self.assign(member)[0], 202)
        other_member, _ = self.add_member(self.owner, self.org, "checkin")
        self.assign(other_member)
        status, body = self.mine(member)
        self.assertEqual(status, 200)
        [item] = body["items"]
        listing = Event.objects.get(pk=self.event).listing
        self.assertEqual(item, {
            "id": str(CheckinAssignment.objects.get(account_id=member).id), "event_id": self.event,
            "organizer_id": self.org, "organizer_display_name": Organizer.objects.get(pk=self.org).display_name,
            "event_state": "published", "title": listing.title, "starts_at": listing.starts_at.isoformat(),
            "ends_at": listing.ends_at.isoformat(), "timezone": listing.timezone,
            "assigned_at": item["assigned_at"]})
        self.assertEqual(self.mine(uuid4()), (200, {"items": [], "next_cursor": None}))
        # Removal of the assignment, or of the membership, takes the event off the list at once.
        self.call("checkin_staff_remove", {"organizer_id": self.org, "event_id": self.event,
                                           "account_id": str(member)}, actor=self.owner)
        self.assertEqual(self.mine(member)[1]["items"], [])
        self.assign(member)
        OrganizerMembership.objects.filter(account_id=member).update(state="removed")
        self.assertEqual(self.mine(member)[1]["items"], [])

    def test_an_unpublished_event_shows_no_draft_content(self):
        member, _ = self.add_member(self.owner, self.org, "checkin")
        self.assign(member)
        EventListing.objects.filter(event_id=self.event).delete()
        Event.objects.filter(pk=self.event).update(state="approved")
        [item] = self.mine(member)[1]["items"]
        self.assertEqual((item["event_state"], item["title"], item["starts_at"], item["ends_at"], item["timezone"]),
                         ("approved", None, None, None, None))

    def test_unknown_query_fields_are_refused(self):
        self.assertEqual(self.mine(self.owner, account_id=str(uuid4()))[0], 400)

    def test_a_member_may_choose_the_name_their_team_sees(self):
        status, body = self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"}, actor=self.owner)
        account = uuid4()
        for bad in ("", " " * 3, "x" * 81, "line\nbreak", 5):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("invitation_redeem", {"code": body["code"], "display_name": bad},
                                           actor=account)[0], 400)
        status, member = self.call("invitation_redeem", {"code": body["code"], "display_name": "  Gate volunteer "},
                                   actor=account)
        self.assertEqual((status, member["display_name"]), (202, "Gate volunteer"))
        names = {item["account_id"]: item["display_name"]
                 for item in self.call("member_list", {"organizer_id": self.org}, actor=self.owner, key=None)[1]["items"]}
        self.assertEqual(names[str(account)], "Gate volunteer")
        self.assertIsNone(names[str(self.owner)])
        self.assertEqual(self.assign(account)[1]["display_name"], "Gate volunteer")
