"""E1b restriction, suspension and restoration: step-up bound, reason-coded, restorer differs (EV-R-007; DR-EV-13)."""
from uuid import uuid4

from django.test import override_settings

from service.models import AuditEvent, Organizer, OrganizerEnforcement

from .support import POLICY, EventsTestCase, proof

PURPOSE = {"organizer_restrict": "p2_post_admin_organizers_id_restrict",
           "organizer_suspend": "p2_post_admin_organizers_id_suspend",
           "organizer_restore": "p2_post_admin_organizers_id_restore"}


class EnforcementTests(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, organizer = self.register()
        self.org = organizer["id"]
        self.staff = uuid4()

    def act(self, operation, actor=None, version=None, reason="policy_breach", attest=True):
        actor = actor or self.staff
        data = {"organizer_id": self.org, "version": version or Organizer.objects.get(pk=self.org).version,
                "reason_code": reason}
        step_up = proof(PURPOSE[operation], self.org, data) if attest else None
        return self.call(operation, data, actor=actor, role="moderator", mfa=True, step_up=step_up)

    def test_every_action_fails_closed_without_step_up(self):
        for operation in PURPOSE:
            status, body = self.act(operation, attest=False)
            self.assertEqual((status, body["code"]), (403, "step_up_required"), operation)
        data = {"organizer_id": self.org, "version": 1, "reason_code": "policy_breach"}
        wrong = proof(PURPOSE["organizer_restrict"], self.org, {**data, "reason_code": "fraud_signal"})
        status, body = self.call("organizer_restrict", data, actor=self.staff, role="moderator", mfa=True,
                                 step_up=wrong)
        self.assertEqual(body["code"], "step_up_required")

    def test_suspension_then_restoration_by_another_person(self):
        status, body = self.act("organizer_suspend")
        self.assertEqual((status, body["state"], body["membership_role"]), (202, "suspended", None))
        status, body = self.call("organizer_update", {"organizer_id": self.org, "display_name": "Renamed"},
                                 actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "organizer_suspended"))
        status, body = self.act("organizer_restore")
        self.assertEqual((status, body["code"]), (409, "separation_of_duties"))
        status, body = self.act("organizer_restore", actor=uuid4(), reason="appeal_upheld")
        self.assertEqual((status, body["state"]), (202, "pending_verification"))
        rows = list(OrganizerEnforcement.objects.order_by("created_at").values_list("action", "from_state", "to_state"))
        self.assertEqual(rows, [("suspend", "pending_verification", "suspended"),
                                ("restore", "suspended", "pending_verification")])
        self.assertEqual(AuditEvent.objects.filter(kind__in=["events.organizer_suspended",
                                                             "events.organizer_restored"]).count(), 2)

    def test_restoring_a_verified_organizer_returns_it_to_verified(self):
        Organizer.objects.filter(pk=self.org).update(state="verified", verification_state="approved")
        self.assertEqual(self.act("organizer_restrict")[1]["state"], "restricted")
        self.assertEqual(self.act("organizer_suspend")[1]["state"], "suspended")
        self.assertEqual(self.act("organizer_restore", actor=uuid4())[1]["state"], "verified")

    def test_transitions_versions_reasons_and_conflicts(self):
        self.assertEqual(self.act("organizer_restore")[1]["code"], "state_conflict")
        self.assertEqual(self.act("organizer_restrict", version=7)[1]["code"], "stale_version")
        self.assertEqual(self.act("organizer_restrict", reason="made_up")[0], 400)
        with override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items() if k != "enforcement_reason_codes"}):
            self.assertEqual(self.act("organizer_restrict")[1]["code"], "policy_unavailable")
        self.assertEqual(self.act("organizer_restrict", actor=self.owner)[1]["code"], "reviewer_conflict")
        Organizer.objects.filter(pk=self.org).update(state="closed")
        self.assertEqual(self.act("organizer_suspend")[1]["code"], "state_conflict")

    def test_unknown_organizer_is_404(self):
        data = {"organizer_id": str(uuid4()), "version": 1, "reason_code": "policy_breach"}
        status, _ = self.call("organizer_suspend", data, actor=self.staff, role="administrator", mfa=True,
                              step_up=proof(PURPOSE["organizer_suspend"], data["organizer_id"], data))
        self.assertEqual(status, 404)
