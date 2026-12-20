"""Django database contract tests for the outbox and inbox primitives."""
from contextlib import nullcontext
from unittest.mock import MagicMock, patch
from uuid import UUID

from django.test import SimpleTestCase
from service import events

class EventContractTests(SimpleTestCase):
    def test_record_requires_atomic_business_transaction(self):
        with self.assertRaises(RuntimeError):
            events.record_event("engagement.received", {})
    def test_accept_requires_atomic_transaction(self):
        with self.assertRaises(RuntimeError):
            events.accept_once("2a31e65b-fb55-4f8f-ae99-f5b67a5617cb", "accepted")
    def test_event_payload_validation_requires_transaction_first(self):
        with self.assertRaises(RuntimeError):
            events.record_event("content.created", {"sample": True})


class OutboxPublishPermissionTests(SimpleTestCase):
    def dispatch(self, event_type):
        app = MagicMock()
        db = MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (
            UUID("d37b09c2-934f-4b69-ad5f-d41f4a3d8096"),
            event_type,
            {"video_id": "test-video"},
        )
        with patch.object(events, "connection", db), patch.object(
            events.transaction, "atomic", return_value=nullcontext()
        ):
            self.assertTrue(events.dispatch_one(app))
        return app, cursor

    def test_qualified_view_uses_preexisting_points_binding(self):
        app, cursor = self.dispatch(events.QUALIFIED_VIEW)
        options = app.send_task.call_args.kwargs
        queue = options["queue"]
        self.assertEqual(app.send_task.call_args.args[0], "kolovibe.points.event")
        self.assertEqual(queue.name, "kolovibe.points")
        self.assertEqual(queue.exchange.name, "kolovibe.points")
        self.assertEqual(queue.routing_key, "kolovibe.points")
        self.assertEqual(options["exchange"], "kolovibe.points")
        self.assertEqual(options["routing_key"], "kolovibe.points")
        self.assertEqual(queue.exchange.type, "direct")
        self.assertTrue(queue.no_declare)
        self.assertTrue(queue.exchange.no_declare)
        self.assertEqual(options["delivery_mode"], 2)
        self.assertEqual(options["task_id"], "d37b09c2-934f-4b69-ad5f-d41f4a3d8096")
        self.assertIn("published_at = now()", cursor.execute.call_args_list[-1].args[0])

    def test_qualified_view_actual_celery_publish_uses_named_exchange(self):
        """Exercise Celery's actual routing; a Queue object's metadata is not enough."""
        from celery import Celery
        from kombu.transport import memory

        app = Celery("kolovibe-publish-route-test", broker="memory://")
        app.conf.update(
            task_default_queue="kolovibe.engagement",
            task_serializer="json",
            task_ignore_result=True,
            result_backend=None,
        )
        db = MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (
            UUID("d37b09c2-934f-4b69-ad5f-d41f4a3d8096"),
            events.QUALIFIED_VIEW,
            {"creator_user_id": "test", "qualified_at": "test"},
        )
        published = []

        def reject_declaration(*args, **kwargs):
            raise AssertionError("Publisher must not declare or bind broker resources")

        def capture_publish(channel, message, **kwargs):
            published.append((kwargs.get("exchange"), kwargs.get("routing_key")))

        with (
            patch.object(events, "connection", db),
            patch.object(events.transaction, "atomic", return_value=nullcontext()),
            patch.object(memory.Channel, "queue_bind", new=reject_declaration),
            patch.object(memory.Channel, "exchange_declare", new=reject_declaration),
            patch.object(memory.Channel, "basic_publish", new=capture_publish),
        ):
            self.assertTrue(events.dispatch_one(app))

        self.assertEqual(published, [("kolovibe.points", "kolovibe.points")])

    def test_engagement_queue_uses_its_named_exchange_never_the_default(self):
        """Publishing through the default exchange routes by name to ANY queue, so the account could not be limited."""
        app, _ = self.dispatch("engagement.received")
        options = app.send_task.call_args.kwargs
        queue = options["queue"]
        self.assertEqual(app.send_task.call_args.args[0], events.TASK_NAME)
        self.assertEqual((queue.name, queue.exchange.name, queue.routing_key),
                         ("kolovibe.engagement",) * 3)
        self.assertEqual((options["exchange"], options["routing_key"]), ("kolovibe.engagement",) * 2)
        self.assertTrue(queue.no_declare and queue.exchange.no_declare)
        self.assertNotIn(options["exchange"], ("", "amq.default", "kolovibe.points"))

    def test_engagement_queue_actual_celery_publish_uses_named_exchange(self):
        """Celery's own routing (not just the Queue metadata) must not fall back to the default exchange."""
        from celery import Celery
        from kombu.transport import memory

        app = Celery("kolovibe-publish-route-test", broker="memory://")
        app.conf.update(task_default_queue="kolovibe.engagement", task_serializer="json",
                        task_ignore_result=True, result_backend=None)
        db = MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (UUID("d37b09c2-934f-4b69-ad5f-d41f4a3d8096"), "engagement.received", {})
        published = []

        def reject_declaration(*args, **kwargs):
            raise AssertionError("Publisher must not declare or bind broker resources")

        def capture_publish(channel, message, **kwargs):
            published.append((kwargs.get("exchange"), kwargs.get("routing_key")))

        with (
            patch.object(events, "connection", db),
            patch.object(events.transaction, "atomic", return_value=nullcontext()),
            patch.object(memory.Channel, "queue_bind", new=reject_declaration),
            patch.object(memory.Channel, "exchange_declare", new=reject_declaration),
            patch.object(memory.Channel, "basic_publish", new=capture_publish),
        ):
            self.assertTrue(events.dispatch_one(app))
        self.assertEqual(published, [("kolovibe.engagement", "kolovibe.engagement")])

    def test_failed_publish_does_not_acknowledge_outbox(self):
        app = MagicMock()
        app.send_task.side_effect = RuntimeError("broker publish rejected")
        db = MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (
            UUID("d37b09c2-934f-4b69-ad5f-d41f4a3d8096"),
            events.QUALIFIED_VIEW,
            {},
        )
        with patch.object(events, "connection", db), patch.object(
            events.transaction, "atomic", return_value=nullcontext()
        ):
            with self.assertRaises(RuntimeError):
                events.dispatch_one(app)
        self.assertEqual(cursor.execute.call_count, 1)


class ErasureConfirmationRoutingTests(SimpleTestCase):
    def test_confirmations_go_to_identity_through_its_named_exchange(self):
        task_name, queue, options = events._destination(events.ERASURE_CONFIRMED)
        self.assertEqual(task_name, "kolovibe.identity.event")
        self.assertEqual((queue.name, options), ("kolovibe.identity",
                                                 {"exchange": "kolovibe.identity", "routing_key": "kolovibe.identity"}))
        self.assertTrue(queue.no_declare)

    def test_export_parts_go_to_identity_too(self):
        self.assertEqual(events._destination(events.EXPORT_DELIVERED)[0], "kolovibe.identity.event")

    def test_privacy_only_dispatch_selects_confirmations_and_export_parts(self):
        app, db = MagicMock(), MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = None
        with patch.object(events, "connection", db), patch.object(events.transaction, "atomic",
                                                                    return_value=nullcontext()):
            self.assertFalse(events.dispatch_one(app, privacy_only=True))
        sql, parameters = cursor.execute.call_args.args
        self.assertIn("AND o.event_type IN (%s, %s) AND", sql)
        self.assertEqual(parameters[:3], [events.MAX_PREPARE_ATTEMPTS, events.ERASURE_CONFIRMED,
                                          events.EXPORT_DELIVERED])


class NotificationFactDispatchTests(SimpleTestCase):
    def test_facts_go_signed_to_identitys_notify_queue_through_its_named_exchange(self):
        task_name, queue, options = events._destination(events.FOLLOW_CREATED)
        self.assertEqual((task_name, queue.name), ("kolovibe.identity.domain_event.v1", "kolovibe.identity.notify"))
        self.assertEqual(options, {"exchange": "kolovibe.identity.notify", "routing_key": "kolovibe.identity.notify"})
        self.assertTrue(queue.no_declare and queue.exchange.no_declare)
        app, db = MagicMock(), MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        envelope = {"event_id": "d37b09c2-934f-4b69-ad5f-d41f4a3d8096", "type": events.FOLLOW_CREATED}
        cursor.fetchone.return_value = (UUID(envelope["event_id"]), events.FOLLOW_CREATED, envelope)
        with patch.object(events, "connection", db), patch.object(events.transaction, "atomic",
                                                                    return_value=nullcontext()), \
                patch.object(events, "domain_wire_args", return_value=["signed"]) as signed:
            self.assertTrue(events.dispatch_one(app, privacy_only=True, notify=True))
        signed.assert_called_once_with(envelope, audience="identity")
        self.assertEqual(app.send_task.call_args.kwargs["args"], ["signed"])
        sql, parameters = cursor.execute.call_args_list[0].args
        self.assertIn("AND o.event_type IN (%s, %s, %s, %s, %s) AND", sql)
        self.assertEqual(parameters[1:6], list(events.PRIVACY_REPLIES + events.NOTIFY_TYPES))

    def test_only_known_facts_are_recorded_and_only_inside_the_business_transaction(self):
        with self.assertRaises(ValueError):
            events.record_domain_event("kolovibe.engagement.like.created.v1", aggregate_id="x", aggregate_version=1,
                                       data={})
        with self.assertRaises(RuntimeError):
            events.record_domain_event(events.FOLLOW_CREATED, aggregate_id="x", aggregate_version=1, data={})


class OutboxIsolationTests(SimpleTestCase):
    """D-08 (local control test, 20 December 2026): one event that cannot be prepared never blocks the others."""

    EVENT = UUID("d37b09c2-934f-4b69-ad5f-d41f4a3d8096")

    def database(self, row):
        db = MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = row
        return db, cursor

    def test_a_signing_failure_is_this_events_own_and_nothing_is_published(self):
        app = MagicMock()
        envelope = {"event_id": str(self.EVENT), "type": events.FOLLOW_CREATED}
        db, cursor = self.database((self.EVENT, events.FOLLOW_CREATED, envelope))
        with patch.object(events, "connection", db), patch.object(events.transaction, "atomic",
                                                                    return_value=nullcontext()), \
                patch.object(events, "domain_wire_args", side_effect=RuntimeError("Event signing key is missing")):
            with self.assertRaises(events.EventPreparationError) as raised:
                events.dispatch_one(app, notify=True)
        self.assertEqual((raised.exception.event_id, raised.exception.event_type), (str(self.EVENT),
                                                                                     events.FOLLOW_CREATED))
        app.send_task.assert_not_called()
        self.assertEqual(cursor.execute.call_count, 1)  # the select only: the event is not acknowledged

    def test_a_broker_failure_is_not_counted_against_the_event(self):
        app = MagicMock()
        app.send_task.side_effect = OSError("broker down")
        db, _ = self.database((self.EVENT, events.QUALIFIED_VIEW, {}))
        with patch.object(events, "connection", db), patch.object(events.transaction, "atomic",
                                                                    return_value=nullcontext()), \
                patch.object(events, "record_failure") as failure:
            with self.assertRaises(OSError):
                events.dispatch_batch(app, 10)
        failure.assert_not_called()

    def test_the_batch_skips_a_failed_event_and_sends_the_ones_behind_it(self):
        other = "0b0c1d2e-3f40-4a5b-8c6d-7e8f90a1b2c3"
        outcomes = [events.EventPreparationError(self.EVENT, events.FOLLOW_CREATED), True, True, False]
        calls = []

        def dispatch(app, **options):
            calls.append(list(options["skip"]))
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        lines = []
        with patch.object(events, "dispatch_one", side_effect=dispatch), \
                patch.object(events, "record_failure", return_value=1) as failure:
            self.assertEqual(events.dispatch_batch(MagicMock(), 100, notify=True, log=lines.append), (2, 1, 0))
        failure.assert_called_once_with(str(self.EVENT))
        self.assertEqual(calls, [[], [str(self.EVENT)], [str(self.EVENT)], [str(self.EVENT)]])
        self.assertEqual(len(lines), 1)
        self.assertIn(f"id={self.EVENT} type={events.FOLLOW_CREATED}", lines[0])
        self.assertIn("attempts=1 parked=no", lines[0])
        self.assertNotIn(other, lines[0])

    def test_an_event_is_parked_after_the_bounded_attempts_and_the_log_carries_no_payload(self):
        error = events.EventPreparationError(self.EVENT, events.COMMENT_CREATED)
        error.__cause__ = RuntimeError("secret detail that must not be logged")
        lines = []
        with patch.object(events, "dispatch_one", side_effect=[error, False]), \
                patch.object(events, "record_failure", return_value=events.MAX_PREPARE_ATTEMPTS):
            self.assertEqual(events.dispatch_batch(MagicMock(), 100, log=lines.append), (0, 1, 1))
        self.assertIn("cause_type=RuntimeError", lines[0])
        self.assertIn("parked=yes", lines[0])
        self.assertNotIn("secret detail", lines[0])

    def test_a_batch_of_failures_is_bounded_by_the_limit(self):
        failures = [events.EventPreparationError(f"00000000-0000-4000-8000-{n:012d}", events.FOLLOW_CREATED)
                    for n in range(5)]
        with patch.object(events, "dispatch_one", side_effect=failures), \
                patch.object(events, "record_failure", return_value=1):
            self.assertEqual(events.dispatch_batch(MagicMock(), 3), (0, 3, 0))

    def test_the_selection_excludes_parked_and_skipped_events_and_closed_routes(self):
        sql, parameters = events.next_event_query(skip=[str(self.EVENT)])
        self.assertIn("o.published_at IS NULL AND o.attempts < %s", sql)
        self.assertEqual(parameters[0], events.MAX_PREPARE_ATTEMPTS)
        # Without notifications the facts for Identity stay in the outbox; they are never sent or counted.
        self.assertIn("o.event_type NOT IN (%s, %s, %s)", sql)
        self.assertEqual(parameters[1:4], list(events.NOTIFY_TYPES))
        self.assertIn("o.id NOT IN (%s)", sql)
        self.assertEqual(parameters[4], str(self.EVENT))
        self.assertTrue(sql.endswith("ORDER BY o.created_at FOR UPDATE SKIP LOCKED LIMIT 1"))
        sql, parameters = events.next_event_query(notify=True)
        self.assertNotIn("NOT IN", sql)

    def test_only_the_facts_of_one_comment_keep_their_order(self):
        sql, parameters = events.next_event_query(notify=True)
        self.assertIn("payload->>'aggregate_id' = o.payload->>'aggregate_id'", sql)
        self.assertEqual(parameters[-4:], [events.COMMENT_CREATED, events.COMMENT_REMOVED] * 2)
        self.assertEqual(sql.count("%s"), len(parameters))
        for options in ({}, {"privacy_only": True}, {"privacy_only": True, "notify": True}, {"skip": ["a", "b"]}):
            sql, parameters = events.next_event_query(**options)
            self.assertEqual(sql.count("%s"), len(parameters), options)


class DispatchCommandTests(SimpleTestCase):
    def test_release_parked_is_an_explicit_operator_action(self):
        from io import StringIO
        from django.core.management import call_command

        out = StringIO()
        with patch("service.management.commands.dispatch_engagement_events.release_parked", return_value=2) as release, \
                patch("service.management.commands.dispatch_engagement_events.dispatch_batch") as batch:
            call_command("dispatch_engagement_events", "--release-parked", "--event-type", events.FOLLOW_CREATED,
                         stdout=out)
        release.assert_called_once_with(events.FOLLOW_CREATED)
        batch.assert_not_called()
        self.assertIn("Released 2 parked engagement events", out.getvalue())

    def test_the_command_reports_failures_without_stopping(self):
        from io import StringIO
        from django.core.management import call_command

        out = StringIO()
        import sys
        from types import SimpleNamespace

        with patch.dict(sys.modules, {"service.celery_app": SimpleNamespace(app=MagicMock())}), \
                patch("service.management.commands.dispatch_engagement_events.dispatch_batch",
                      return_value=(4, 1, 0)) as batch:
            call_command("dispatch_engagement_events", "--limit", "10", stdout=out)
        self.assertEqual(batch.call_args.args[1], 10)
        self.assertIn("Dispatched 4 engagement events; 1 could not be prepared (0 parked)", out.getvalue())
