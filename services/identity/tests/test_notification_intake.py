"""FP-NT: Identity turns another service's verified fact into notices, only as the owner's signed answer says."""
import ast
import json
import uuid
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from django.test import TestCase
from django.utils import timezone

from service import notification_intake as intake, notifications
from service.delivery_policy import TransientError
from service.models import (Account, LoginSession, Notification, NotificationDelivery, NotificationDevice,
                            NotificationPreferences)

SERVICE = Path(__file__).resolve().parent.parent / "service"
CREATED = "kolovibe.engagement.comment.created.v1"
FOLLOW = "kolovibe.engagement.follow.created.v1"


def next_quiet_evening():
    """The next 22:30 UTC still ahead: inside the test's quiet hours, after every row the test creates, and less than a
    day away (sessions and tokens made at the real time stay valid). Today's 22:30 alone is in the past after 22:30."""
    now = timezone.now()
    evening = now.replace(hour=22, minute=30, second=0, microsecond=0)
    return evening if evening > now else evening + timedelta(days=1)


class Answer:
    def __init__(self, body, status=200):
        self.status, self.raw = status, body if isinstance(body, bytes) else json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        return self.raw[:limit]


class IntakeTests(TestCase):
    def setUp(self):
        self.person = Account.objects.create_user("person@example.test", "a-long-password-1", "Person")
        self.other = Account.objects.create_user("other@example.test", "a-long-password-2", "Other")
        self.event_id, self.comment = str(uuid.uuid4()), str(uuid.uuid4())
        self.envelope = {"aggregate_id": self.comment, "aggregate_version": 1}
        self.inbox = set()
        self.enterContext(patch.object(intake, "accept_once", side_effect=self._accept))
        self.answers, self.asked = [], []

    def _accept(self, event_id, event_type):
        if event_id in self.inbox:
            return False
        self.inbox.add(event_id)
        return True

    def _request(self, audience, path, **kwargs):
        self.asked.append((audience, path, kwargs["method"], json.loads(kwargs["payload"])))
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def row(self, account, key="NT-CM", target_type="comment", **changes):
        return {"account_id": str(account.id if hasattr(account, "id") else account), "category": "activity",
                "template_key": key, "target": {"type": target_type, "id": self.comment,
                                                "context": {"video_id": str(uuid.uuid4())}}, **changes}

    def answer(self, rows, event_type=CREATED, **changes):
        now = timezone.now()
        return Answer({"event_id": self.event_id, "event_type": event_type, "resource_id": self.comment,
                       "aggregate_version": 1, "recipient_page": rows, "next_cursor": None,
                       "resolved_at": now.isoformat(), "expires_at": (now + timedelta(minutes=15)).isoformat(),
                       **changes})

    def receive(self, *answers, event_type=CREATED, producer="engagement"):
        self.answers = list(answers)
        with patch("service.internal_client.signed_internal_request", side_effect=self._request):
            return intake.receive(self.event_id, event_type, self.envelope, producer)

    def test_each_named_account_gets_one_notice_and_the_owner_is_asked_by_signed_post(self):
        self.assertTrue(self.receive(self.answer([self.row(self.person), self.row(self.other), self.row(self.person)])))
        self.assertEqual(self.asked, [("engagement", "/internal/engagement/notification-context/" + self.comment,
                                       "POST", {"event_id": self.event_id, "event_type": CREATED,
                                                "aggregate_version": 1, "cursor": None})])
        self.assertEqual(sorted(n.account_id for n in Notification.objects.all()), sorted([self.person.id,
                                                                                          self.other.id]))
        item = Notification.objects.get(account=self.person)
        self.assertEqual((item.key, item.target_type, str(item.target_id), str(item.event_id)),
                         ("NT-CM", "comment", self.comment, self.event_id))
        self.assertTrue(NotificationDelivery.objects.filter(notification=item, channel="push").exists())

    def test_source_provenance_and_target_context_survive_storage(self):
        row = self.row(self.person)
        self.receive(self.answer([row]))
        item = Notification.objects.get()
        self.assertEqual(item.target_context, row["target"]["context"])
        self.assertEqual(notifications.item_view(item)["target"], row["target"])
        self.assertEqual(item.source_context, {"producer": "engagement", "event_type": CREATED,
                                              "aggregate_id": self.comment, "aggregate_version": 1})

    def test_delivery_rechecks_current_owner_entitlement_and_rejects_changed_targets(self):
        row = self.row(self.person)
        self.receive(self.answer([row]))
        item = Notification.objects.get()
        for rows, allowed in (([row], True), ([], False), ([self.row(self.other)], False),
                              ([{**row, "target": {**row["target"], "context": {}}}], False)):
            with self.subTest(rows=rows):
                self.answers = [self.answer(rows)]
                with patch("service.internal_client.signed_internal_request", side_effect=self._request):
                    self.assertIs(intake.delivery_allowed(item), allowed)

    def test_missing_or_malformed_source_never_authorizes_a_source_owned_notice(self):
        row = self.row(self.person)
        self.receive(self.answer([row]))
        item = Notification.objects.get()
        for source in ({}, {"producer": "engagement"}, {"producer": "identity", "event_type": CREATED,
                                                        "aggregate_id": self.comment, "aggregate_version": 1}):
            item.source_context = source
            with self.subTest(source=source), self.assertRaises(intake.ContractViolation):
                intake.delivery_allowed(item)

    def dispatch(self, answer, provider_outcome="ok", now=None):
        providers = Mock()
        providers.push.send.return_value = provider_outcome
        self.answers = [answer]
        with patch("service.internal_client.signed_internal_request", side_effect=self._request):
            counts = notifications.dispatch_due(providers, now=now)
        return counts, providers

    def device(self):
        session = LoginSession.objects.create(account=self.person, refresh_digest=uuid.uuid4().hex,
                                               expires_at=timezone.now() + timedelta(days=1))
        return NotificationDevice.objects.create(account=self.person, session=session, token="fixture-token",
                                                  token_digest=notifications.token_digest("fixture-token"),
                                                  platform="android", app_version="1", locale="en")

    def test_dispatch_uses_fresh_signed_resolution_before_a_generic_push(self):
        row = self.row(self.person)
        self.receive(self.answer([row]))
        self.device()
        counts, providers = self.dispatch(self.answer([row]))
        self.assertEqual(counts, {"delivered": 1})
        item = Notification.objects.get()
        providers.push.send.assert_called_once_with("fixture-token", "android", item.title,
                                                    {"notification_id": str(item.id), "key": "NT-CM"})
        providers.email.send.assert_not_called()
        self.assertEqual(len(self.asked), 2)  # once at intake, once at dispatch

    def test_owner_outage_delays_without_sending_then_a_revoked_recipient_is_suppressed(self):
        self.receive(self.answer([self.row(self.person)]))
        self.device()
        counts, providers = self.dispatch(OSError("fixture owner unavailable"))
        self.assertEqual(counts, {"queued": 1})
        providers.push.send.assert_not_called()
        delivery = NotificationDelivery.objects.get()
        self.assertEqual((delivery.attempts, delivery.reason), (1, "source_unavailable"))
        counts, providers = self.dispatch(self.answer([]), now=delivery.next_attempt_at)
        self.assertEqual(counts, {"suppressed": 1})
        providers.push.send.assert_not_called()
        self.assertEqual(Notification.objects.count(), 1)

    def test_provider_retry_rechecks_entitlement_instead_of_reusing_an_old_answer(self):
        row = self.row(self.person)
        self.receive(self.answer([row]))
        self.device()
        self.assertEqual(self.dispatch(self.answer([row]), "transient")[0], {"queued": 1})
        delivery = NotificationDelivery.objects.get()
        counts, providers = self.dispatch(self.answer([]), now=delivery.next_attempt_at)
        self.assertEqual(counts, {"suppressed": 1})
        providers.push.send.assert_not_called()
        self.assertEqual(NotificationDelivery.objects.count(), 1)

    def test_invalid_owner_answer_fails_without_contacting_a_provider(self):
        self.receive(self.answer([self.row(self.person)]))
        self.device()
        counts, providers = self.dispatch(Answer({"unexpected": "fixture"}))
        self.assertEqual(counts, {"failed": 1})
        providers.push.send.assert_not_called()
        self.assertEqual(NotificationDelivery.objects.get().reason, "source_context_invalid")

    def test_opt_out_while_the_owner_lookup_is_in_flight_is_rechecked_before_send(self):
        self.receive(self.answer([self.row(self.person)]))
        self.device()
        providers = Mock()

        def owner_allows(*args, **kwargs):
            NotificationPreferences.objects.create(account=self.person, categories={
                "activity": {"inbox": True, "push": False, "email": False}})
            return True

        with patch.object(intake, "delivery_allowed", side_effect=owner_allows):
            self.assertEqual(notifications.dispatch_due(providers), {"suppressed": 1})
        providers.push.send.assert_not_called()

    def test_a_quiet_hold_resolves_again_at_release_and_suppresses_a_withdrawn_recipient(self):
        row = self.row(self.person)
        self.receive(self.answer([row]))
        self.device()
        now = next_quiet_evening()
        NotificationPreferences.objects.create(account=self.person, quiet_hours={
            "enabled": True, "timezone": "UTC", "start": "22:00", "end": "07:00"})
        providers = Mock()
        self.answers = []
        with patch("service.internal_client.signed_internal_request", side_effect=self._request):
            self.assertEqual(notifications.dispatch_due(providers, now=now), {"queued": 1})
        delivery = NotificationDelivery.objects.get()
        self.assertEqual((delivery.attempts, len(self.asked)), (0, 1))
        with patch("django.utils.timezone.now", return_value=delivery.next_attempt_at):
            answer = self.answer([])
        counts, providers = self.dispatch(answer, now=delivery.next_attempt_at)
        self.assertEqual(counts, {"suppressed": 1})
        providers.push.send.assert_not_called()
        self.assertEqual(len(self.asked), 2)

    def test_a_redelivered_fact_creates_nothing_twice(self):
        self.receive(self.answer([self.row(self.person)]))
        self.assertFalse(self.receive(self.answer([self.row(self.person)])))
        self.assertEqual(Notification.objects.count(), 1)

    def test_an_answer_that_breaks_the_contract_creates_nothing(self):
        stranger = str(uuid.uuid4())
        bad_rows = (self.row(self.person, key="NT-SEC"), self.row(self.person, key="NT-EN-FOLLOW"),
                    self.row(self.person, category="security"), self.row(self.person, target_type="payout"),
                    self.row(self.person, email="x"), self.row("not-an-id"), self.row(self.person, template_key=[]),
                    {**self.row(self.person), "target": {"type": [], "id": self.comment, "context": {}}},
                    {**self.row(self.person), "target": {"type": "comment", "id": self.comment,
                                                         "context": {"text": stranger}}})
        for row in bad_rows:
            with self.subTest(row=row), self.assertRaises(intake.ContractViolation):
                self.receive(self.answer([self.row(self.other), row]))
        past = timezone.now() - timedelta(minutes=1)
        for changes in ({"event_id": str(uuid.uuid4())}, {"resource_id": str(uuid.uuid4())},
                        {"aggregate_version": 2}, {"event_type": FOLLOW}, {"expires_at": past.isoformat()},
                        {"resolved_at": "2026-12-02T10:00:00"}, {"next_cursor": 5}, {"extra": 1},
                        {"recipient_page": [self.row(self.other)] * 101}):
            with self.subTest(changes=changes), self.assertRaises(intake.ContractViolation):
                self.receive(self.answer([self.row(self.other)], **changes))
        for answer in (Answer(b"not json"), Answer({}, status=204), Answer(b"x" * (intake.MAX_ANSWER_BYTES + 1))):
            with self.assertRaises(intake.ContractViolation):
                self.receive(answer)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.inbox, set())  # nothing was marked handled

    def test_an_owner_that_cannot_answer_is_retried_and_a_refusal_is_terminal(self):
        def failing(code):
            return HTTPError("u", code, "x", {}, BytesIO(b""))

        for error in (failing(503), failing(500), OSError(), RuntimeError("no key")):
            with self.subTest(error=error), self.assertRaises(TransientError):
                self.receive(error)
        for code in (404, 409):
            with self.assertRaises(intake.ContractViolation):
                self.receive(failing(code))
        self.assertFalse(Notification.objects.exists())

    def test_pages_are_followed_and_bounded(self):
        first = self.answer([self.row(self.person)], next_cursor="page-2")
        self.assertTrue(self.receive(first, self.answer([self.row(self.other)])))
        self.assertEqual([body["cursor"] for *_, body in self.asked], [None, "page-2"])
        self.assertEqual(Notification.objects.count(), 2)
        endless = [self.answer([], next_cursor="again") for _ in range(intake.MAX_PAGES)]
        with self.assertRaises(intake.ContractViolation):
            self.receive(*endless)

    def test_only_the_owning_service_may_raise_a_fact_and_erased_accounts_get_nothing(self):
        with self.assertRaises(intake.ContractViolation):
            self.receive(self.answer([self.row(self.person)]), producer="creators")
        self.person.is_active = False
        self.person.save()
        self.receive(self.answer([self.row(self.person), self.row(uuid.uuid4())]))
        self.assertFalse(Notification.objects.exists())

    def test_a_follow_names_the_creator_target_only(self):
        row = self.row(self.person, key="NT-EN-FOLLOW", target_type="creator")
        row["target"]["context"] = {}
        self.receive(self.answer([row], event_type=FOLLOW), event_type=FOLLOW)
        self.assertEqual(Notification.objects.get().key, "NT-EN-FOLLOW")


class NotifyWorkerShapeTests(TestCase):
    def test_the_worker_verifies_the_signed_fact_before_anything_else(self):
        tree = ast.parse((SERVICE / "notify_worker.py").read_text())
        task = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                    and node.name == "receive_event")
        first_call = next(node for statement in task.body for node in ast.walk(statement)
                          if isinstance(node, ast.Call))
        self.assertEqual(first_call.func.id, "verify_domain")
        self.assertEqual({k.arg: getattr(k.value, "value", None) for k in first_call.keywords}["audience"],
                         "identity")
        self.assertEqual(set(intake.PRODUCERS), set(intake.ROUTES))
        self.assertTrue(all(producers == frozenset({"engagement"}) for producers in intake.PRODUCERS.values()))
