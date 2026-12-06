"""FP-NT notifications in Identity: inbox, preferences, devices, delivery and administration (NT-R-001 to NT-R-016)."""
import ast
import json
import secrets
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pyotp
from django.db import transaction
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import access_export, accounts, erasure, notifications, step_up
from service.models import (Account, IdempotencyRecord, LoginSession, Notification, NotificationControl,
                            NotificationDelivery, NotificationDevice, NotificationPreferences, SecurityEvent,
                            TotpFactor)

SERVICE = Path(__file__).resolve().parent.parent / "service"


class Push:
    def __init__(self, outcome="ok"):
        self.outcome, self.sent = outcome, []

    def send(self, token, platform, title, data):
        self.sent.append((token, platform, title, data))
        return self.outcome(token) if callable(self.outcome) else self.outcome


class Email:
    def __init__(self, outcome="ok"):
        self.outcome, self.sent = outcome, []

    def send(self, address, title):
        self.sent.append((address, title))
        return self.outcome


class Base(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.password = secrets.token_urlsafe(24)
        self.person = Account.objects.create_user("person@example.test", self.password, "Person")
        self.other = Account.objects.create_user("other@example.test", self.password, "Other")
        self.session = self.new_session(self.person)
        self.token = accounts._issue(self.session)["access_token"]
        self.other_token = accounts._issue(self.new_session(self.other))["access_token"]

    def new_session(self, account, **fields):
        return LoginSession.objects.create(account=account, refresh_digest=secrets.token_hex(32),
                                           expires_at=timezone.now() + timedelta(days=1),
                                           authenticated_role=account.role, **fields)

    def call(self, view, access=None, **fields):
        response = view(self.factory.post("/internal/auth/test", json.dumps(
            {"access_token": access or self.token, **fields}), content_type="application/json"))
        return response.status_code, (json.loads(response.content) if response.content else None)

    def notify(self, account=None, key="NT-CR-UPLOAD", event=None, target=None):
        with transaction.atomic():
            return notifications.enqueue((account or self.person).id, key, event or uuid.uuid4(),
                                         target or {"type": "video", "id": str(uuid.uuid4()), "context": {}})

    def register(self, token=None, device_token="fcm-token-0001", key=None):
        return self.call(notifications.devices, token, operation="register", token=device_token, platform="android",
                         app_version="1.0.0", locale="en", idempotency_key=key or secrets.token_hex(8))


class CreationTests(Base):
    def test_one_item_per_event_recipient_and_key_under_redelivery(self):
        event = uuid.uuid4()
        first = self.notify(event=event)
        self.assertEqual(self.notify(event=event).id, first.id)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(list(NotificationDelivery.objects.values_list("channel", flat=True)), ["push"])
        self.assertEqual(first.title, notifications.TEMPLATES["NT-CR-UPLOAD"].title)

    def test_inactive_accounts_marketing_and_disabled_templates_create_nothing(self):
        Account.objects.filter(pk=self.other.pk).update(is_active=False)
        self.assertIsNone(self.notify(account=self.other))
        self.assertIsNone(self.notify(key="NT-MKT"))
        NotificationControl.objects.create(key="nt_cr_upload", kind="template", enabled=False, reason_code="test",
                                           changed_by=self.person.id)
        self.assertIsNone(self.notify())
        self.assertEqual(Notification.objects.count(), 0)

    def test_a_hidden_inbox_category_still_deduplicates_and_delivers_push(self):
        NotificationPreferences.objects.create(account=self.person, categories={
            "activity": {"inbox": False, "push": True, "email": False}})
        item = self.notify()
        self.assertIsNotNone(item.deleted_at)
        self.assertEqual(self.call(notifications.inbox, operation="unread_count")[1], {"unread_count": 0})
        self.assertEqual(item.deliveries.count(), 1)

    def test_enqueue_needs_a_known_target(self):
        with transaction.atomic(), self.assertRaises(ValueError):
            notifications.enqueue(self.person.id, "NT-CR-UPLOAD", uuid.uuid4(), {"type": "url", "id": "x"})

    def test_a_password_change_records_a_security_notice_by_inbox_and_email(self):
        status = accounts.change_password(self.factory.post("/x", json.dumps({
            "access_token": self.token, "current_password": self.password,
            "new_password": secrets.token_urlsafe(24)}), content_type="application/json")).status_code
        self.assertEqual(status, 204)
        item = Notification.objects.get(account=self.person)
        self.assertEqual((item.key, item.category, item.target_type), ("NT-SEC", "security", "account_security"))
        self.assertEqual(item.event_id, SecurityEvent.objects.get(kind="account.password_changed").id)
        self.assertEqual(list(item.deliveries.values_list("channel", flat=True)), ["email"])


class InboxTests(Base):
    def test_list_is_own_newest_first_and_paginates_with_an_opaque_cursor(self):
        now = timezone.now()
        for minutes in range(5):
            with patch("django.utils.timezone.now", return_value=now - timedelta(minutes=minutes)):
                self.notify()
        self.notify(account=self.other)
        status, page = self.call(notifications.inbox, operation="list", limit=2)
        self.assertEqual((status, len(page["items"])), (200, 2))
        seen = [item["id"] for item in page["items"]]
        while page["next_cursor"]:
            page = self.call(notifications.inbox, operation="list", limit=2, cursor=page["next_cursor"])[1]
            seen += [item["id"] for item in page["items"]]
        self.assertEqual(len(seen), 5)
        self.assertEqual(seen, [str(i) for i in Notification.objects.filter(account=self.person)
                                .order_by("-created_at", "-id").values_list("id", flat=True)])
        item = page["items"][0]
        self.assertEqual(set(item), {"id", "key", "created_at", "read_at", "title", "target"})
        self.assertEqual(set(item["target"]), {"type", "id", "context"})
        # A cursor is bound to its account and cannot be forged.
        cursor = self.call(notifications.inbox, operation="list", limit=1)[1]["next_cursor"]
        self.assertEqual(self.call(notifications.inbox, self.other_token, operation="list", cursor=cursor)[0], 400)
        self.assertEqual(self.call(notifications.inbox, operation="list", cursor="x" * 40)[0], 400)
        self.assertEqual(self.call(notifications.inbox, operation="list", limit=101)[0], 400)

    def test_items_past_the_inbox_window_are_hidden_and_purged(self):
        old = timezone.now() - timedelta(days=notifications.inbox_days() + 1)
        with patch("django.utils.timezone.now", return_value=old):
            self.notify()
        self.assertEqual(self.call(notifications.inbox, operation="list")[1]["items"], [])
        self.assertEqual(notifications.purge_expired(), 2)  # the item and its queued delivery

    def test_another_accounts_item_answers_404_and_is_never_changed(self):
        item = self.notify(account=self.other)
        for operation in ("get", "read", "delete"):
            fields = {} if operation == "get" else {"idempotency_key": "k1"}
            status, _ = self.call(notifications.inbox, operation=operation, id=str(item.id), **fields)
            self.assertEqual(status, 404, operation)
        item.refresh_from_db()
        self.assertIsNone(item.read_at)
        self.assertIsNone(item.deleted_at)

    def test_read_read_all_unread_count_and_delete(self):
        first, second, third = self.notify(), self.notify(), self.notify()
        self.assertEqual(self.call(notifications.inbox, operation="unread_count")[1], {"unread_count": 3})
        status, receipt = self.call(notifications.inbox, operation="read", id=str(first.id), idempotency_key="a")
        self.assertEqual((status, receipt["notification_id"]), (202, str(first.id)))
        status, receipt = self.call(notifications.inbox, operation="read_all", idempotency_key="b",
                                    through_created_at=second.created_at.isoformat())
        self.assertEqual(status, 202)
        self.assertEqual(receipt["updated_count"], 1 if second.created_at < third.created_at else 2)
        self.assertEqual(self.call(notifications.inbox, operation="delete", id=str(third.id),
                                   idempotency_key="c")[0], 204)
        self.assertEqual(self.call(notifications.inbox, operation="get", id=str(third.id))[0], 404)

    def test_idempotency_replays_the_answer_and_refuses_a_different_request_under_the_same_key(self):
        first, second = self.notify(), self.notify()
        answer = self.call(notifications.inbox, operation="read", id=str(first.id), idempotency_key="same")
        self.assertEqual(self.call(notifications.inbox, operation="read", id=str(first.id),
                                   idempotency_key="same"), answer)
        status, error = self.call(notifications.inbox, operation="read", id=str(second.id), idempotency_key="same")
        self.assertEqual((status, error["code"]), (409, "idempotency_conflict"))
        self.assertEqual(self.call(notifications.inbox, operation="read", id=str(second.id))[0], 400)

    def test_unauthenticated_and_malformed_requests(self):
        self.assertEqual(self.call(notifications.inbox, "not-a-token", operation="unread_count")[0], 401)
        self.assertEqual(self.call(notifications.inbox, operation="get", id="not-a-uuid")[0], 400)
        self.assertEqual(self.call(notifications.inbox, operation="list", extra=1)[0], 400)


class PreferenceTests(Base):
    def matrix(self, **changes):
        view = self.call(notifications.preferences, operation="get")[1]
        for item in view["categories"]:
            item.update(changes.get(item["category"], {}))
        return view

    def put(self, body, key=None):
        return self.call(notifications.preferences, operation="put", idempotency_key=key or secrets.token_hex(8),
                         **body)

    def test_defaults_mandatory_channels_and_marketing(self):
        view = self.call(notifications.preferences, operation="get")[1]
        self.assertEqual(view["version"], 1)
        rows = {item["category"]: item for item in view["categories"]}
        self.assertEqual(rows["security"], {"category": "security", "inbox": True, "push": False, "email": True})
        self.assertEqual(rows["marketing"], {"category": "marketing", "inbox": False, "push": False, "email": False})
        body = self.matrix(security={"email": False})
        self.assertEqual(self.put({k: body[k] for k in ("categories", "version")})[1]["code"], "mandatory_channel")
        body = self.matrix(account_safety={"inbox": False})
        self.assertEqual(self.put({k: body[k] for k in ("categories", "version")})[1]["code"], "mandatory_channel")
        body = self.matrix(marketing={"push": True})
        self.assertEqual(self.put({k: body[k] for k in ("categories", "version")})[1]["code"],
                         "marketing_unavailable")

    def test_a_change_needs_the_observed_version_and_bumps_it(self):
        body = self.matrix(activity={"push": False})
        status, view = self.put({"categories": body["categories"], "version": 1})
        self.assertEqual((status, view["version"]), (200, 2))
        status, error = self.put({"categories": body["categories"], "version": 1})
        self.assertEqual((status, error["code"]), (409, "version_conflict"))
        self.assertEqual(self.call(notifications.preferences, operation="get")[1]["version"], 2)
        self.assertEqual(SecurityEvent.objects.filter(kind="account.preferences_updated").count(), 1)
        self.notify()
        self.assertFalse(NotificationDelivery.objects.exists())  # activity push now off

    def test_quiet_hours_are_validated(self):
        for quiet in ({"enabled": True, "timezone": "Nowhere/Zone", "start": "22:00", "end": "07:00"},
                      {"enabled": True, "timezone": "Africa/Monrovia", "start": "22:00", "end": "22:00"},
                      {"enabled": True, "timezone": "Africa/Monrovia", "start": "24:00", "end": "07:00"},
                      {"enabled": True}):
            status, _ = self.put({"categories": [], "quiet_hours": quiet, "version": 1})
            self.assertEqual(status, 400, quiet)
        quiet = {"enabled": True, "timezone": "Africa/Monrovia", "start": "22:00", "end": "07:00"}
        status, view = self.put({"categories": [], "quiet_hours": quiet, "version": 1})
        self.assertEqual((status, view["quiet_hours"]), (200, quiet))
        self.assertEqual(len(view["categories"]), 5)  # untouched categories are echoed unchanged

    def test_duplicate_categories_are_refused(self):
        row = {"category": "activity", "inbox": True, "push": True, "email": False}
        self.assertEqual(self.put({"categories": [row, row], "version": 1})[0], 400)


@override_settings(NOTIFICATIONS_MAX_PUSH_PER_HOUR=2)
class DeliveryTests(Base):
    def providers(self, push="ok", email="ok"):
        return notification_providers_for(Push(push), Email(email))

    def test_preferences_changed_after_enqueue_prevent_push_and_email(self):
        self.register()
        self.notify(key="NT-CR-MEASURE")
        NotificationPreferences.objects.create(account=self.person, categories={
            "account_safety": {"inbox": True, "push": False, "email": False}})
        providers = self.providers()
        self.assertEqual(notifications.dispatch_due(providers), {"suppressed": 2})
        self.assertEqual((providers.push.sent, providers.email.sent), ([], []))
        self.assertEqual(set(NotificationDelivery.objects.values_list("reason", flat=True)), {"preference_disabled"})

    def test_disabling_a_template_after_enqueue_suppresses_both_channels(self):
        self.register()
        self.notify(key="NT-CR-MEASURE")
        NotificationControl.objects.create(key="nt_cr_measure", kind="template", enabled=False,
                                           reason_code="incident", changed_by=self.person.id)
        providers = self.providers()
        self.assertEqual(notifications.dispatch_due(providers), {"suppressed": 2})
        self.assertEqual((providers.push.sent, providers.email.sent), ([], []))

    def test_mandatory_security_email_survives_stored_category_and_template_disable(self):
        self.notify(key="NT-SEC")
        NotificationPreferences.objects.create(account=self.person, categories={
            "security": {"inbox": False, "push": False, "email": False}})
        NotificationControl.objects.create(key="nt_sec", kind="template", enabled=False,
                                           reason_code="incident", changed_by=self.person.id)
        providers = self.providers()
        self.assertEqual(notifications.dispatch_due(providers), {"delivered": 1})
        self.assertEqual(len(providers.email.sent), 1)

    def test_a_channel_switch_changed_during_the_batch_applies_to_the_next_delivery(self):
        self.register()
        self.notify()
        self.notify()

        def disable(_token):
            NotificationControl.objects.create(key="push", kind="channel", enabled=False,
                                               reason_code="incident", changed_by=self.person.id)
            return "ok"

        providers = self.providers(push=disable)
        self.assertEqual(notifications.dispatch_due(providers), {"delivered": 1, "suppressed": 1})
        self.assertEqual(len(providers.push.sent), 1)

    def test_push_reaches_live_sessions_only_with_a_generic_payload(self):
        self.register()
        self.register(self.other_token, "fcm-token-other")
        revoked = self.new_session(self.person)
        NotificationDevice.objects.create(account=self.person, session=revoked, token="revoked-token",
                                          token_digest=notifications.token_digest("revoked-token"),
                                          platform="ios", app_version="1", locale="en")
        LoginSession.objects.filter(pk=revoked.pk).update(revoked_at=timezone.now())
        item = self.notify()
        providers = self.providers()
        self.assertEqual(notifications.dispatch_due(providers), {"delivered": 1})
        self.assertEqual([sent[0] for sent in providers.push.sent], ["fcm-token-0001"])
        token, platform, title, data = providers.push.sent[0]
        self.assertEqual(data, {"notification_id": str(item.id), "key": "NT-CR-UPLOAD"})
        self.assertNotIn("Person", title)

    def test_an_invalid_token_is_deleted_and_a_transient_failure_retries_then_fails(self):
        self.register()
        self.notify()
        self.assertEqual(notifications.dispatch_due(self.providers(push="invalid_token")), {"suppressed": 1})
        self.assertFalse(NotificationDevice.objects.exists())
        self.register(device_token="fcm-token-0002")
        self.notify()
        now = timezone.now()
        for attempt in range(notifications.MAX_ATTEMPTS):
            notifications.dispatch_due(self.providers(push="transient"), now=now)
            now += timedelta(hours=2)
        delivery = NotificationDelivery.objects.get(state__in=("queued", "failed"), reason="provider_unavailable")
        self.assertEqual((delivery.state, delivery.attempts), ("failed", notifications.MAX_ATTEMPTS))
        self.assertEqual(Notification.objects.count(), 2)  # the inbox item stays through a provider outage

    def test_provider_outage_obeys_the_approved_ten_attempt_limit_and_jitter_bounds(self):
        self.register()
        self.notify()
        providers = self.providers(push="transient")
        now = timezone.now()
        for attempt in range(1, 11):
            notifications.dispatch_due(providers, now=now)
            delivery = NotificationDelivery.objects.get()
            self.assertEqual(delivery.attempts, attempt)
            if attempt < 10:
                self.assertEqual(delivery.state, "queued")
                delay = (delivery.next_attempt_at - now).total_seconds()
                self.assertGreaterEqual(delay, 0)
                self.assertLessEqual(delay, min(900, 2 * 2 ** (attempt - 1)))
                now = delivery.next_attempt_at
        self.assertEqual((delivery.state, len(providers.push.sent)), ("failed", 10))
        notifications.dispatch_due(providers, now=now + timedelta(days=1))
        self.assertEqual(len(providers.push.sent), 10)

    def test_activity_push_is_rate_limited_and_quiet_hours_suppress_activity_only(self):
        self.register()
        for _ in range(3):
            self.notify()
        notifications.dispatch_due(self.providers())
        self.assertEqual(sorted(NotificationDelivery.objects.values_list("state", "reason")),
                         [("delivered", ""), ("delivered", ""), ("suppressed", "rate_limited")])
        NotificationDelivery.objects.all().delete()
        NotificationPreferences.objects.create(account=self.person, quiet_hours={
            "enabled": True, "timezone": "UTC", "start": "00:00", "end": "23:59"})
        self.notify()
        self.notify(key="NT-MOD-OUTCOME")
        # The next noon UTC: inside the quiet hours, after the notifications were created and, whatever time the
        # suite runs, within the one-day test session (noon tomorrow is more than a day away before midday UTC, which
        # would expire the device's session and suppress the activity item as no_device instead).
        now = timezone.now()
        noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
        if noon <= now:
            noon += timedelta(days=1)
        with patch("django.utils.timezone.now", return_value=noon):
            notifications.dispatch_due(self.providers(), now=noon + timedelta(seconds=1))
        states = dict(NotificationDelivery.objects.values_list("notification__key", "reason"))
        self.assertEqual(states, {"NT-CR-UPLOAD": "quiet_hours", "NT-MOD-OUTCOME": ""})
        held = NotificationDelivery.objects.get(notification__key="NT-CR-UPLOAD")
        self.assertEqual((held.state, held.attempts, held.finished_at), ("queued", 0, None))

    def test_channel_kill_switch_and_email(self):
        NotificationControl.objects.create(key="push", kind="channel", enabled=False, reason_code="incident",
                                           changed_by=self.person.id)
        self.register()
        self.notify(key="NT-CR-MEASURE")
        providers = self.providers()
        notifications.dispatch_due(providers)
        self.assertEqual(dict(NotificationDelivery.objects.values_list("channel", "state")),
                         {"push": "suppressed", "email": "delivered"})
        self.assertEqual(providers.email.sent, [("person@example.test", notifications.TEMPLATES["NT-CR-MEASURE"].title)])
        self.assertEqual(providers.push.sent, [])

    def test_metrics_count_without_content(self):
        self.notify(key="NT-CR-MEASURE")
        result = notifications.metrics(timezone.now() + timedelta(seconds=1))
        self.assertEqual((result["queued"], result["delivered"]), (2, 0))
        self.assertIsNotNone(result["oldest_pending_at"])


def notification_providers_for(push, email):
    from service.notification_providers import Providers
    return Providers(push, email)


class DeviceTests(Base):
    def test_register_binds_to_the_session_moves_a_token_and_removes_only_own_devices(self):
        status, receipt = self.register()
        self.assertEqual((status, receipt["state"], receipt["platform"]), (202, "active", "android"))
        self.assertEqual(NotificationDevice.objects.get().session_id, self.session.id)
        self.register(self.other_token)  # the same token signed in under another account moves there
        self.assertEqual(NotificationDevice.objects.get().account_id, self.other.id)
        device = NotificationDevice.objects.get()
        self.assertEqual(self.call(notifications.devices, operation="remove", device_id=str(device.id),
                                   idempotency_key="r")[0], 404)
        self.assertEqual(self.call(notifications.devices, self.other_token, operation="remove",
                                   device_id=str(device.id), idempotency_key="r")[0], 204)

    def test_tokens_never_enter_replay_records_or_exports(self):
        self.register(device_token="secret-device-token")
        self.assertNotIn("secret-device-token", json.dumps(list(IdempotencyRecord.objects.values("response"))))
        exported = json.dumps(access_export.identity_part(self.person))
        self.assertNotIn("secret-device-token", exported)
        self.assertIn("notification_devices", exported)

    def test_invalid_registrations(self):
        for bad in ({"platform": "web"}, {"token": ""}, {"app_version": "x" * 41}):
            body = {"operation": "register", "token": "t", "platform": "ios", "app_version": "1", "locale": "en",
                    "idempotency_key": "k", **bad}
            self.assertEqual(self.call(notifications.devices, **body)[0], 400, bad)


class ErasureTests(Base):
    def test_erasure_removes_inbox_devices_and_replay_records(self):
        self.register()
        self.notify()
        with transaction.atomic():
            erasure.deidentify(self.person)
        for model in (Notification, NotificationDevice, IdempotencyRecord, NotificationDelivery):
            self.assertFalse(model.objects.filter(**({"notification__account": self.person}
                                                     if model is NotificationDelivery else
                                                     {"account": self.person})).exists(), model.__name__)


@override_settings(STAGING_PRIVILEGED=True)
class AdministrationTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = Account.objects.create_user("admin@example.test", self.password, "Admin")
        Account.objects.filter(pk=self.admin.pk).update(role="administrator", email_verified_at=timezone.now())
        self.admin.refresh_from_db()
        TotpFactor.objects.create(account=self.admin, encrypted_secret=pyotp.random_base32())
        self.admin_session = self.new_session(self.admin, mfa_verified_at=timezone.now())
        self.admin_token = accounts._issue(self.admin_session)["access_token"]

    def proof(self, purpose):
        response = step_up.issue(self.factory.post("/x", json.dumps({
            "access_token": self.admin_token, "current_password": self.password, "purpose": purpose}),
            content_type="application/json"))
        return json.loads(response.content)["step_up_token"]

    def control(self, operation, token=None, **fields):
        body = {"operation": operation, "key": "push", "enabled": True, "version": 1, "reason_code": "incident",
                "idempotency_key": secrets.token_hex(8), **fields}
        return self.call(notifications.administer, token or self.admin_token, **body)

    def test_only_an_administrator_with_mfa_may_administer(self):
        self.assertEqual(self.call(notifications.administer, operation="metrics")[0], 403)
        self.assertEqual(self.call(notifications.administer, self.admin_token, operation="metrics")[0], 200)
        self.assertTrue(SecurityEvent.objects.filter(kind="account.notification_admin_denied").exists())

    def test_disabling_a_channel_needs_no_proof_but_enabling_and_template_changes_do(self):
        status, view = self.control("channel", enabled=False)
        self.assertEqual((status, view["enabled"], view["version"]), (200, False, 2))
        status, error = self.control("channel", enabled=True, version=2)
        self.assertEqual((status, error["code"]), (403, "step_up_required"))
        status, view = self.control("channel", enabled=True, version=2,
                                    step_up_token=self.proof("identity.notification_channel"))
        self.assertEqual((status, view["enabled"]), (200, True))
        self.assertEqual(self.control("channel", enabled=False, version=2)[1]["code"], "version_conflict")
        proof = self.proof("identity.notification_template")
        status, view = self.control("template", key="nt_cr_upload", enabled=False, step_up_token=proof)
        self.assertEqual((status, view["key"], view["enabled"]), (200, "nt_cr_upload", False))
        self.assertEqual(SecurityEvent.objects.filter(kind="account.notification_control_changed").count(), 3)

    def test_security_notices_cannot_be_disabled_and_unknown_keys_are_404(self):
        proof = self.proof("identity.notification_template")
        status, error = self.control("template", key="nt_sec", enabled=False, step_up_token=proof)
        self.assertEqual((status, error["code"]), (409, "mandatory_template"))
        self.assertEqual(self.control("template", key="nt_unknown", enabled=False)[0], 404)
        self.assertEqual(self.control("channel", key="sms")[0], 404)


class BoundaryTests(TestCase):
    def test_only_the_dispatcher_imports_the_provider_module(self):
        """NT-R-001: no provider call exists outside the dispatcher."""
        importers = set()
        for path in SERVICE.rglob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                names = ([alias.name for alias in node.names] if isinstance(node, (ast.Import, ast.ImportFrom))
                         else [])
                module = getattr(node, "module", "") or ""
                if "notification_providers" in module or "notification_providers" in names:
                    importers.add(path.relative_to(SERVICE).as_posix())
        self.assertEqual(importers, {"management/commands/dispatch_notifications.py"})
