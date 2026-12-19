"""NT-R-010: quiet hours defer activity delivery, including real timezone transitions."""
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from service import notifications
from service.models import Notification, NotificationDelivery, NotificationPreferences
from .test_notifications import Base, Email, Push, notification_providers_for


def next_quiet_evening():
    """The next 22:30 UTC still ahead: inside the test's quiet hours, after every row the test creates, and less than a
    day away (sessions and tokens made at the real time stay valid). Today's 22:30 alone is in the past after 22:30."""
    now = timezone.now()
    evening = now.replace(hour=22, minute=30, second=0, microsecond=0)
    return evening if evening > now else evening + timedelta(days=1)


class QuietWindowTests(SimpleTestCase):
    def row(self, zone="UTC", start="22:00", end="07:00"):
        return NotificationPreferences(quiet_hours={"enabled": True, "timezone": zone, "start": start, "end": end})

    def test_same_day_overnight_and_exact_boundaries(self):
        for row, now, expected in (
            (self.row(), "2026-12-06T22:00:00+00:00", "2026-12-07T07:00:00+00:00"),
            (self.row(), "2026-12-07T02:15:12+00:00", "2026-12-07T07:00:00+00:00"),
            (self.row(start="09:00", end="17:00"), "2026-12-06T12:30:00+00:00", "2026-12-06T17:00:00+00:00"),
            (self.row(zone="Asia/Kathmandu", start="12:00", end="13:00"),
             "2026-12-06T06:30:00+00:00", "2026-12-06T07:15:00+00:00"),
        ):
            with self.subTest(now=now):
                self.assertEqual(notifications.quiet_resume_at(row, datetime.fromisoformat(now)),
                                 datetime.fromisoformat(expected))
        for hour in (7, 12, 21):
            self.assertIsNone(notifications.quiet_resume_at(self.row(), datetime(2026, 12, 6, hour, tzinfo=UTC)))
        self.assertIsNone(notifications.quiet_resume_at(None, datetime.now(UTC)))

    def test_dst_gap_ends_at_the_first_real_minute_outside_the_window(self):
        # New York jumps from 01:59 to 03:00; 02:30 never occurs that day.
        self.assertEqual(notifications.quiet_resume_at(self.row("America/New_York", "23:00", "02:30"),
                                                       datetime(2026, 3, 8, 6, 55, tzinfo=UTC)),
                         datetime(2026, 3, 8, 7, 0, tzinfo=UTC))

    def test_both_dst_folds_use_the_current_local_window(self):
        row = self.row("America/New_York", "00:00", "01:30")
        for hour in (5, 6):
            with self.subTest(hour=hour):
                self.assertEqual(notifications.quiet_resume_at(row, datetime(2026, 11, 1, hour, 15, tzinfo=UTC)),
                                 datetime(2026, 11, 1, hour, 30, tzinfo=UTC))

    def test_invalid_stored_policy_is_refused(self):
        for quiet in (None, [], {"enabled": True}, {"enabled": True, "timezone": "not/a-zone",
                                              "start": "22:00", "end": "07:00"},
                      {"enabled": True, "timezone": "UTC", "start": "22:00", "end": "22:00"}):
            with self.subTest(quiet=quiet), self.assertRaises(ValueError):
                notifications.quiet_resume_at(NotificationPreferences(quiet_hours=quiet), datetime.now(UTC))


class QuietDeliveryTests(Base):
    def setUp(self):
        super().setUp()
        self.now = next_quiet_evening()
        self.providers = notification_providers_for(Push(), Email())
        self.prefs = NotificationPreferences.objects.create(account=self.person, quiet_hours={
            "enabled": True, "timezone": "UTC", "start": "22:00", "end": "07:00"})
        self.session.expires_at = self.now + timedelta(days=2)
        self.session.save(update_fields=["expires_at"])

    def queued(self, account=None):
        with patch("django.utils.timezone.now", return_value=self.now):
            if account is None:
                self.register()
            return self.notify(account=account)

    def test_a_hold_keeps_the_same_delivery_and_spends_no_attempt_then_sends_once(self):
        item = self.queued()
        delivery = item.deliveries.get()
        ident = delivery.id
        self.assertEqual(notifications.dispatch_due(self.providers, now=self.now), {"queued": 1})
        delivery.refresh_from_db()
        resume = (self.now + timedelta(days=1)).replace(hour=7, minute=0)
        self.assertEqual((delivery.state, delivery.reason, delivery.attempts, delivery.finished_at),
                         ("queued", "quiet_hours", 0, None))
        self.assertEqual(delivery.next_attempt_at, resume)
        self.assertEqual(self.providers.push.sent, [])
        self.assertEqual(notifications.dispatch_due(self.providers, now=resume - timedelta(seconds=1)), {})
        self.assertEqual(notifications.dispatch_due(self.providers, now=resume), {"delivered": 1})
        self.assertEqual(notifications.dispatch_due(self.providers, now=resume + timedelta(seconds=1)), {})
        delivery.refresh_from_db()
        self.assertEqual((delivery.id, delivery.attempts), (ident, 1))
        self.assertEqual((len(self.providers.push.sent), Notification.objects.count()), (1, 1))

    def test_security_and_transactional_notices_bypass_quiet_hours(self):
        self.queued()
        with patch("django.utils.timezone.now", return_value=self.now):
            self.notify(key="NT-SEC")
            self.notify(key="NT-EV")
        self.assertEqual(notifications.dispatch_due(self.providers, now=self.now), {"queued": 1, "delivered": 3})

    def test_successful_quiet_change_wakes_only_own_held_deliveries_and_replay_is_inert(self):
        mine = self.queued()
        NotificationPreferences.objects.create(account=self.other, quiet_hours=self.prefs.quiet_hours)
        other = self.queued(account=self.other)
        notifications.dispatch_due(self.providers, now=self.now)
        original_other = other.deliveries.get().next_attempt_at
        changed_at = self.now + timedelta(minutes=5)
        body = {"operation": "put", "categories": [], "quiet_hours": {"enabled": False},
                "version": 1, "idempotency_key": "quiet-update"}
        with patch("django.utils.timezone.now", return_value=changed_at):
            self.assertEqual(self.call(notifications.preferences, **body)[0], 200)
        self.assertEqual(mine.deliveries.get().next_attempt_at, changed_at)
        self.assertEqual(other.deliveries.get().next_attempt_at, original_other)
        with patch("django.utils.timezone.now", return_value=changed_at + timedelta(minutes=1)):
            self.assertEqual(self.call(notifications.preferences, **body)[0], 200)
        self.assertEqual(mine.deliveries.get().next_attempt_at, changed_at)
        self.assertEqual(notifications.dispatch_due(self.providers, now=changed_at), {"delivered": 1})

    def test_invalid_quiet_policy_fails_closed_without_a_provider_call(self):
        item = self.queued()
        self.prefs.quiet_hours = {"enabled": True}
        self.prefs.save(update_fields=["quiet_hours"])
        self.assertEqual(notifications.dispatch_due(self.providers, now=self.now), {"failed": 1})
        delivery = item.deliveries.get()
        self.assertEqual((delivery.reason, delivery.attempts), ("invalid_quiet_hours", 0))
        self.assertEqual(self.providers.push.sent, [])

    def test_a_slow_owner_lookup_entering_quiet_hours_does_not_spend_an_attempt(self):
        self.now = self.now.replace(hour=21, minute=59, second=59)
        item = self.queued()
        entered = self.now + timedelta(seconds=2)
        with patch("django.utils.timezone.now", return_value=self.now) as clock:
            def owner_allows(*args, **kwargs):
                clock.return_value = entered
                return True

            with patch("service.notification_intake.delivery_allowed", side_effect=owner_allows):
                self.assertEqual(notifications.dispatch_due(self.providers), {"queued": 1})
        delivery = item.deliveries.get()
        self.assertEqual((delivery.reason, delivery.attempts), ("quiet_hours", 0))
        self.assertEqual(self.providers.push.sent, [])

    def test_version_conflict_does_not_wake_a_hold(self):
        item = self.queued()
        notifications.dispatch_due(self.providers, now=self.now)
        deadline = item.deliveries.get().next_attempt_at
        self.assertEqual(self.call(notifications.preferences, operation="put", categories=[],
                                   quiet_hours={"enabled": False}, version=2,
                                   idempotency_key="stale-quiet-update")[0], 409)
        self.assertEqual(item.deliveries.get().next_attempt_at, deadline)
