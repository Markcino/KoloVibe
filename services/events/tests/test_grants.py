"""Administrator Events grants (EV-R-001, EV-R-081; DEC-P2-24 O-E02-3)."""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from service.models import EventsGrant

from .support import EventsTestCase, proof

LIST, CREATE, REVOKE = "p2_get_admin_event_grants", "p2_post_admin_event_grants", "p2_delete_admin_event_grants_id"


class GrantTests(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.admin = uuid4()

    def create(self, data, *, actor=None, role="administrator", mfa=True, attest=True):
        return self.call("grant_create", data, actor=actor or self.admin, role=role, mfa=mfa,
                         step_up=proof(CREATE, None, data) if attest else None)

    def test_only_mfa_administrators_with_step_up(self):
        data = {"account_id": str(uuid4()), "grant": "organizer_registration", "reason_code": "pilot_cohort"}
        self.assertEqual(self.create(data, role="moderator")[0], 403)
        self.assertEqual(self.create(data, mfa=False)[0], 403)
        self.assertEqual(self.create(data, role="viewer")[0], 403)
        status, body = self.create(data, attest=False)
        self.assertEqual((status, body["code"]), (403, "step_up_required"))
        status, body = self.create(data)
        self.assertEqual((status, body["state"], body["approved_by"]), (202, "active", str(self.admin)))

    def test_a_registration_grant_entitles_registration_until_revoked(self):
        account = uuid4()
        _, grant = self.create({"account_id": str(account), "grant": "organizer_registration", "reason_code": "pilot"})
        self.assertEqual(self.call("organizer_register", {"display_name": "Granted"}, actor=account)[0], 202)
        data = {"grant_id": grant["id"]}
        self.assertEqual(self.call("grant_revoke", data, actor=uuid4(), role="administrator", mfa=True,
                                   step_up=proof(REVOKE, grant["id"], data))[0], 204)
        self.assertEqual(self.call("organizer_register", {"display_name": "Again"}, actor=account)[1]["code"],
                         "registration_grant_required")

    def test_an_expired_grant_does_not_entitle(self):
        account = uuid4()
        self.entitle(account)
        EventsGrant.objects.filter(account_id=account).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.call("organizer_register", {"display_name": "Late"}, actor=account)[0], 403)

    def test_separation_of_duties(self):
        status, body = self.create({"account_id": str(self.admin), "grant": "event_review", "reason_code": "x_y"})
        self.assertEqual((status, body["code"]), (409, "self_grant"))
        owner, organizer = self.register()
        status, body = self.create({"account_id": str(owner), "grant": "organizer_review", "reason_code": "assign",
                                    "scope_id": organizer["id"]})
        self.assertEqual((status, body["code"]), (409, "reviewer_conflict"))
        status, body = self.create({"account_id": str(owner), "grant": "event_review", "reason_code": "assign"})
        self.assertEqual((status, body["code"]), (409, "reviewer_conflict"))
        status, _ = self.create({"account_id": str(uuid4()), "grant": "organizer_registration",
                                 "reason_code": "pilot", "scope_id": organizer["id"]})
        self.assertEqual(status, 400)

    def test_duplicates_conflict_and_bad_input_is_refused(self):
        data = {"account_id": str(uuid4()), "grant": "fraud_review", "reason_code": "assign"}
        self.assertEqual(self.create(data)[0], 202)
        self.assertEqual(self.create(data)[1]["code"], "grant_exists")
        for bad in ({**data, "grant": "superuser"}, {**data, "reason_code": "Bad Code"},
                    {**data, "expires_at": (timezone.now() - timedelta(days=1)).isoformat()}, {**data, "extra": 1}):
            self.assertEqual(self.create(bad)[0], 400, bad)

    def test_any_administrator_may_revoke_any_grant_and_revocation_is_recorded(self):
        _, grant = self.create({"account_id": str(uuid4()), "grant": "event_review", "reason_code": "assign"})
        data = {"grant_id": grant["id"]}
        self.assertEqual(self.call("grant_revoke", data, role="moderator", mfa=True,
                                   step_up=proof(REVOKE, grant["id"], data))[0], 403)
        self.assertEqual(self.call("grant_revoke", data, role="administrator", mfa=True)[1]["code"], "step_up_required")
        status, _ = self.call("grant_revoke", data, role="administrator", mfa=True,
                              step_up=proof(REVOKE, grant["id"], data))
        self.assertEqual(status, 204)
        revoked = EventsGrant.objects.get(pk=grant["id"])
        self.assertEqual((revoked.state, revoked.revoked_reason_code, revoked.reason_code),
                         ("revoked", "administrator_revoked", "assign"))

    def test_list_needs_step_up_and_shows_expiry(self):
        _, grant = self.create({"account_id": str(uuid4()), "grant": "dispute_review", "reason_code": "assign"})
        EventsGrant.objects.filter(pk=grant["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.call("grant_list", {}, actor=self.admin, role="administrator", mfa=True)[0], 403)
        status, body = self.call("grant_list", {}, actor=self.admin, role="administrator", mfa=True,
                                 step_up=proof(LIST, None, {}))
        self.assertEqual((status, body["items"][0]["state"]), (200, "expired"))
