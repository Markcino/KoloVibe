"""FP-NT: Creators answers which account owns a creator profile, to Engagement and Content only."""
import json
import uuid

from django.test import RequestFactory, TestCase
from django.utils import timezone

from service.models import CreatorProfile
from service.notification_recipient import notification_recipient
from service.service_auth import CALLER_PATHS


class NotificationRecipientTests(TestCase):
    def setUp(self):
        self.profile = CreatorProfile.objects.create(user_id=uuid.uuid4(), handle="ama_k", status="active",
                                                     reviewed_at=timezone.now())

    def ask(self, body, caller="engagement", query=""):
        request = RequestFactory().post("/internal/creators/notification-recipient" + query,
                                        json.dumps(body), content_type="application/json")
        request.service_caller = caller
        response = notification_recipient(request)
        return response.status_code, json.loads(response.content), response

    def test_answers_the_owning_account_and_nothing_else(self):
        for caller in ("engagement", "content"):
            status, body, response = self.ask({"creator_id": str(self.profile.id)}, caller=caller)
            self.assertEqual((status, body), (200, {"creator_id": str(self.profile.id),
                                                    "account_id": str(self.profile.user_id)}))
            self.assertIn("no-store", response["Cache-Control"])

    def test_only_engagement_and_content_and_only_a_clean_request(self):
        good = {"creator_id": str(self.profile.id)}
        for caller in ("gateway", "identity", "moderation", None):
            self.assertEqual(self.ask(good, caller=caller)[0], 403)
        for bad in ({}, {**good, "account_id": str(uuid.uuid4())}, {"creator_id": "nope"}, {"creator_id": 1}, []):
            self.assertEqual(self.ask(bad)[0], 400, bad)
        self.assertEqual(self.ask(good, query="?x=1")[0], 400)  # the query string is never signed
        self.assertEqual(self.ask({"creator_id": str(uuid.uuid4())})[0], 404)

    def test_an_erased_profile_kept_for_its_measures_is_nobody(self):
        CreatorProfile.objects.filter(pk=self.profile.pk).update(handle=f"erased-{self.profile.id.hex}",
                                                                 status="suspended", reviewed_at=None)
        self.assertEqual(self.ask({"creator_id": str(self.profile.id)})[0], 404)

    def test_the_grant_is_one_exact_path(self):
        for caller in ("engagement", "content"):
            self.assertEqual(CALLER_PATHS[caller], ("/internal/creators/notification-recipient",))
