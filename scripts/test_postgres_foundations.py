"""Exercise foundation contracts against a disposable, TLS-only PostgreSQL."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from contextlib import contextmanager
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("gateway", "identity", "creators", "content", "engagement", "points",
            "moderation", "audit", "business", "finance", "events", "advertising")


def run(command, **kwargs):
    subprocess.run(command, check=True, **kwargs)


def secret_file(path, value):
    path.touch(mode=0o600)
    path.write_text(value)


@contextmanager
def postgres_fixture():
    import psycopg
    from psycopg import sql

    tools = {tool: shutil.which(tool) for tool in ("initdb", "pg_ctl", "openssl")}
    missing = [name for name, path in tools.items() if path is None]
    if missing:
        raise RuntimeError("Missing PostgreSQL integration tools: " + ", ".join(missing))
    with tempfile.TemporaryDirectory(prefix="kolovibe-pg-test-") as directory:
        base = Path(directory)
        data = base / "data"
        password = secrets.token_urlsafe(48)
        password_path = base / "admin-password"
        secret_file(password_path, password)
        certificate = base / "server.crt"
        key = base / "server.key"
        run([tools["openssl"], "req", "-new", "-x509", "-nodes", "-days", "1",
             "-newkey", "rsa:2048", "-subj", "/CN=localhost",
             "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
             "-keyout", str(key), "-out", str(certificate)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        key.chmod(0o600)
        run([tools["initdb"], "-D", str(data), "-U", "kolovibe_ci_admin",
             "--no-locale", "--encoding=UTF8", "--auth-local=trust",
             "--auth-host=scram-sha-256", "--pwfile", str(password_path)],
            stdout=subprocess.DEVNULL)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (data / "postgresql.conf").open("a") as config:
            config.write(f"\nlisten_addresses='127.0.0.1'\nport={port}\nssl=on\n"
                         f"ssl_cert_file='{certificate}'\nssl_key_file='{key}'\n"
                         f"unix_socket_directories='{base}'\n")
        (data / "pg_hba.conf").write_text(
            "hostssl all all 127.0.0.1/32 scram-sha-256\n"
            "hostnossl all all 127.0.0.1/32 reject\n")
        run([tools["pg_ctl"], "-D", str(data), "-l", str(base / "postgres.log"),
             "-w", "start"], stdout=subprocess.DEVNULL)
        try:
            parameters = dict(host="127.0.0.1", port=port, user="kolovibe_ci_admin",
                              password=password, sslmode="verify-full",
                              sslrootcert=str(certificate))
            for changes in ({"sslmode": "disable"},
                            {"host": "unapproved.example.test", "hostaddr": "127.0.0.1"}):
                try:
                    unsafe = psycopg.connect(dbname="postgres", **dict(parameters, **changes))
                except psycopg.OperationalError:
                    continue
                unsafe.close()
                raise AssertionError("PostgreSQL accepted an unprotected or wrong-host connection")
            print("TLS fixture rejects plaintext and wrong-host certificates", flush=True)
            with psycopg.connect(dbname="postgres", autocommit=True, **parameters) as db:
                db.execute("CREATE DATABASE kolovibe_ci")
            with psycopg.connect(dbname="kolovibe_ci", autocommit=True, **parameters) as db:
                db.execute((ROOT / "infra/postgres/schema_isolation.sql").read_text())
                db.execute("REVOKE CREATE ON DATABASE kolovibe_ci FROM PUBLIC")
                environments = {}
                for service in SERVICES:
                    credential = secrets.token_urlsafe(48)
                    credential_path = base / f"{service}-password"
                    secret_file(credential_path, credential)
                    # D11-002: the runtime login holds the DML-only role and can never act as the owner of its tables.
                    db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier("ci_" + service), sql.Literal(credential)))
                    db.execute(sql.SQL("GRANT {} TO {}").format(
                        sql.Identifier("kolovibe_" + service + "_rt"),
                        sql.Identifier("ci_" + service)))
                    # A separate login, used only by the migration job, acts as the owner role while it migrates.
                    migration_credential = secrets.token_urlsafe(48)
                    migration_path = base / f"{service}-migration-password"
                    secret_file(migration_path, migration_credential)
                    db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier("ci_" + service + "_mig"), sql.Literal(migration_credential)))
                    db.execute(sql.SQL("GRANT {} TO {}").format(
                        sql.Identifier("kolovibe_" + service),
                        sql.Identifier("ci_" + service + "_mig")))
                    environment = dict(
                        {name: value for name, value in os.environ.items()
                         if not name.startswith("KOLOVIBE_")},
                        KOLOVIBE_ENV="local", DJANGO_SECRET_KEY=secrets.token_urlsafe(48),
                        KOLOVIBE_DB_NAME="kolovibe_ci", KOLOVIBE_DB_USER="ci_" + service,
                        KOLOVIBE_DB_HOST="127.0.0.1", KOLOVIBE_DB_PORT=str(port),
                        KOLOVIBE_DB_PASSWORD_FILE=str(credential_path),
                        KOLOVIBE_DB_SSLROOTCERT=str(certificate),
                        KOLOVIBE_PG_FIXTURE=str(base),
                        KOLOVIBE_PG_MIGRATION_USER="ci_" + service + "_mig",
                        KOLOVIBE_PG_MIGRATION_PASSWORD_FILE=str(migration_path),
                        PYTHONPATH=os.pathsep.join((str(ROOT / "services"),
                                                   os.environ.get("PYTHONPATH", ""))),
                        KOLOVIBE_SERVICE_NAME=service)
                    environments[service] = environment
                    run([sys.executable, "manage.py", "migrate", "--noinput"],
                        cwd=ROOT / "services" / service,
                        env=dict(environment, KOLOVIBE_DB_USER="ci_" + service + "_mig",
                                 KOLOVIBE_DB_PASSWORD_FILE=str(migration_path),
                                 KOLOVIBE_DB_MIGRATION_ROLE="kolovibe_" + service))
            yield base, environments
        finally:
            run([tools["pg_ctl"], "-D", str(data), "-m", "fast", "-w", "stop"],
                stdout=subprocess.DEVNULL)


def migration_connection(alias="migrator"):
    """A Django connection that logs in as the service's MIGRATION login and acts as its owner role (D11-002).

    Tests that apply or reverse migrations must use this; the runtime connection cannot alter the schema, by design.
    """
    import copy
    from django.db import connections
    from staging_runtime import database_options
    service = os.environ["KOLOVIBE_SERVICE_NAME"]
    settings = copy.deepcopy(connections["default"].settings_dict)
    settings["USER"] = os.environ["KOLOVIBE_PG_MIGRATION_USER"]
    settings["PASSWORD"] = Path(os.environ["KOLOVIBE_PG_MIGRATION_PASSWORD_FILE"]).read_text().strip()
    with patch.dict(os.environ, {"KOLOVIBE_DB_MIGRATION_ROLE": "kolovibe_" + service}):
        settings["OPTIONS"]["options"] = database_options(service)
    connections.databases[alias] = settings
    return connections[alias]


def fixture():
    with postgres_fixture() as (_, environments):
        for service, environment in environments.items():
            run([sys.executable, str(Path(__file__).resolve()), "--service", service],
                env=environment)


def service_tests(service):
    if service not in SERVICES:
        raise ValueError("Unknown service")
    fixture_path = Path(os.environ["KOLOVIBE_PG_FIXTURE"])
    if (not fixture_path.name.startswith("kolovibe-pg-test-")
            or not (fixture_path / "data" / "postmaster.pid").is_file()
            or os.environ["KOLOVIBE_DB_NAME"] != "kolovibe_ci"
            or os.environ["KOLOVIBE_DB_HOST"] != "127.0.0.1"):
        raise RuntimeError("Integration tests require the disposable database fixture")
    sys.path.insert(0, str(ROOT / "services" / service))
    os.environ["DJANGO_SETTINGS_MODULE"] = "service.settings"
    import django
    from psycopg import sql
    django.setup()
    from django.db import DatabaseError, connection, transaction
    from django.http import HttpResponse
    from django.test import RequestFactory
    from service.service_auth import CALLER_PATHS, ServiceAuthMiddleware

    class Foundations(unittest.TestCase):
        def test_quiet_preference_update_cannot_miss_an_inflight_hold(self):
            """NT-R-010: preference writer and dispatcher share one lock order, with no lost wakeup."""
            from threading import Event, Thread, current_thread
            from types import SimpleNamespace
            from unittest.mock import Mock
            from django.utils import timezone
            from service import accounts, notifications
            from service.models import (Account, LoginSession, NotificationDelivery, NotificationDevice,
                                        NotificationPreferences)

            account = Account.objects.create(email=f"quiet-race-{uuid.uuid4()}@example.test",
                                             display_name="Quiet-hours fixture", password="!")
            held, release, writer_waiting, writer_done = Event(), Event(), Event(), Event()
            errors, responses = [], []
            now = timezone.now().replace(hour=22, minute=30, second=0, microsecond=0)
            original_lock, original_defer = notifications._lock_push_recipient, notifications._defer_quiet
            providers = SimpleNamespace(push=Mock(), email=Mock())
            providers.push.send.return_value = "ok"

            def lock(ident):
                if current_thread().name == "quiet-preferences":
                    writer_waiting.set()
                return original_lock(ident)

            def defer(*args):
                if current_thread().name == "quiet-dispatch" and not held.is_set():
                    held.set()
                    if not release.wait(timeout=10):
                        raise AssertionError("Quiet-hours fixture did not release dispatcher")
                return original_defer(*args)

            def dispatch():
                try:
                    responses.append(notifications.dispatch_due(providers, now=now))
                except Exception as error:
                    errors.append(error)
                finally:
                    connection.close()

            def preferences():
                try:
                    request = RequestFactory().post("/internal/auth/notification-preferences", json.dumps({
                        "access_token": token, "operation": "put", "categories": [], "version": 1,
                        "quiet_hours": {"enabled": False}, "idempotency_key": "quiet-race-change",
                    }), content_type="application/json")
                    response = notifications.preferences(request)
                    if response.status_code != 200:
                        raise AssertionError(f"Preference fixture refused: {response.status_code}")
                except Exception as error:
                    errors.append(error)
                finally:
                    writer_done.set()
                    connection.close()

            workers = [Thread(target=dispatch, name="quiet-dispatch"),
                       Thread(target=preferences, name="quiet-preferences")]
            try:
                session = LoginSession.objects.create(account=account, refresh_digest=secrets.token_hex(32),
                                                       authenticated_role=account.role,
                                                       expires_at=now + timedelta(days=2))
                token = accounts._issue(session)["access_token"]
                NotificationDevice.objects.create(account=account, session=session, token="quiet-race-fixture",
                                                    token_digest=notifications.token_digest("quiet-race-fixture"),
                                                    platform="android", app_version="1", locale="en")
                NotificationPreferences.objects.create(account=account, quiet_hours={
                    "enabled": True, "timezone": "UTC", "start": "22:00", "end": "07:00"})
                with transaction.atomic(), patch("django.utils.timezone.now", return_value=now):
                    item = notifications.enqueue(account.id, "NT-CR-UPLOAD", uuid.uuid4())
                with patch.object(notifications, "_lock_push_recipient", side_effect=lock), \
                        patch.object(notifications, "_defer_quiet", side_effect=defer), \
                        patch("django.utils.timezone.now", return_value=now):
                    try:
                        workers[0].start()
                        self.assertTrue(held.wait(timeout=10))
                        workers[1].start()
                        self.assertTrue(writer_waiting.wait(timeout=10))
                        self.assertFalse(writer_done.wait(timeout=0.1))
                    finally:
                        release.set()
                        for worker in workers:
                            if worker.ident is not None:
                                worker.join(timeout=15)
                    self.assertTrue(all(not worker.is_alive() for worker in workers))
                    self.assertEqual(errors, [])
                self.assertEqual(responses, [{"queued": 1}])
                delivery = NotificationDelivery.objects.get(notification=item)
                self.assertEqual((delivery.state, delivery.attempts, delivery.next_attempt_at), ("queued", 0, now))
                providers.push.send.assert_not_called()
                self.assertEqual(notifications.dispatch_due(providers, now=now), {"delivered": 1})
                providers.push.send.assert_called_once()
            finally:
                release.set()
                account.delete()

        def test_concurrent_notification_dispatch_cannot_exceed_the_recipient_cap(self):
            """#309 NT-R-011: two workers may own different rows for the same recipient."""
            from threading import Barrier, Lock
            from types import SimpleNamespace
            from unittest.mock import Mock
            from django.test import override_settings
            from django.utils import timezone
            from service import notifications
            from service.models import Account, LoginSession, NotificationDelivery, NotificationDevice

            account = Account.objects.create(email=f"notify-cap-{uuid.uuid4()}@example.test",
                                             display_name="Notification cap fixture", password="!")
            try:
                session = LoginSession.objects.create(account=account, refresh_digest=secrets.token_hex(32),
                                                       expires_at=timezone.now() + timedelta(hours=1))
                NotificationDevice.objects.create(account=account, session=session, token="cap-fixture",
                                                    token_digest=notifications.token_digest("cap-fixture"),
                                                    platform="android", app_version="1", locale="en")
                with transaction.atomic():
                    for _ in range(2):
                        notifications.enqueue(account.id, "NT-CR-UPLOAD", uuid.uuid4())
                # Both workers begin before the first provider call. Keeping that call open exposes an unlocked
                # count-then-send race; the lock must serialize the entire decision, not only the final update.
                started = Barrier(2)
                sent, guard = [], Lock()

                def send(*args):
                    time.sleep(0.1)
                    with guard:
                        sent.append(args)
                    return "ok"

                providers = SimpleNamespace(push=Mock(side_effect=None), email=Mock())
                providers.push.send = send

                def dispatch():
                    try:
                        started.wait(timeout=10)
                        return notifications.dispatch_due(providers)
                    finally:
                        connection.close()

                with override_settings(NOTIFICATIONS_MAX_PUSH_PER_HOUR=1), ThreadPoolExecutor(max_workers=2) as workers:
                    results = list(workers.map(lambda _: dispatch(), range(2)))
                self.assertEqual(len(sent), 1, results)
                states = list(NotificationDelivery.objects.filter(notification__account=account)
                              .order_by("state").values_list("state", "reason"))
                self.assertEqual(states, [("delivered", ""), ("suppressed", "rate_limited")])
            finally:
                account.delete()

        def test_notification_delivery_reauthorizes_with_persisted_context(self):
            """#309: runtime-role JSON roundtrip and entitlement recheck on real PostgreSQL."""
            from types import SimpleNamespace
            from unittest.mock import Mock
            from django.utils import timezone
            from service import notifications
            from service.models import Account, LoginSession, Notification, NotificationDevice

            account = Account.objects.create(email=f"notify-{uuid.uuid4()}@example.test",
                                             display_name="Notification fixture", password="!")
            try:
                session = LoginSession.objects.create(account=account, refresh_digest=secrets.token_hex(32),
                                                       expires_at=timezone.now() + timedelta(hours=1))
                NotificationDevice.objects.create(account=account, session=session, token="notification-fixture",
                                                    token_digest=notifications.token_digest("notification-fixture"),
                                                    platform="android", app_version="1", locale="en")
                target = {"type": "comment", "id": str(uuid.uuid4()), "context": {"video_id": str(uuid.uuid4())}}
                source = {"producer": "engagement", "event_type": "kolovibe.engagement.comment.created.v1",
                          "aggregate_id": target["id"], "aggregate_version": 1}
                for entitled in (True, False):
                    with transaction.atomic():
                        item = notifications.enqueue(account.id, "NT-CM", uuid.uuid4(), target,
                                                     source_context=source)
                    item = Notification.objects.get(pk=item.pk)
                    self.assertEqual((item.source_context, item.target_context), (source, target["context"]))
                    now = timezone.now()
                    answer = {"event_id": str(item.event_id), "event_type": source["event_type"],
                              "resource_id": target["id"], "aggregate_version": 1, "next_cursor": None,
                              "resolved_at": now.isoformat(), "expires_at": (now + timedelta(minutes=1)).isoformat(),
                              "recipient_page": [{"account_id": str(account.id), "category": "activity",
                                                  "template_key": "NT-CM", "target": target}] if entitled else []}
                    providers = SimpleNamespace(push=Mock(), email=Mock())
                    providers.push.send.return_value = "ok"
                    with patch("service.notification_intake._page", return_value=answer):
                        result = notifications.dispatch_due(providers)
                    self.assertEqual(result, {"delivered" if entitled else "suppressed": 1})
                    self.assertEqual(providers.push.send.call_count, int(entitled))
                    providers.email.send.assert_not_called()
            finally:
                account.delete()

        def test_actual_cross_service_sql_access_is_denied(self):
            with connection.cursor() as cursor:
                cursor.execute("SELECT rolsuper,rolcreatedb,rolcreaterole "
                               "FROM pg_roles WHERE rolname=current_user")
                self.assertEqual(cursor.fetchone(), (False, False, False))
                cursor.execute("SELECT count(*) FROM event_inbox")
            for other in SERVICES:
                if other == service:
                    continue
                for query in (
                    sql.SQL("SELECT * FROM {}.event_inbox").format(sql.Identifier(other)),
                    sql.SQL("DELETE FROM {}.event_inbox").format(sql.Identifier(other)),
                ):
                    with self.subTest(other=other, query=query):
                        with self.assertRaises(DatabaseError):
                            with transaction.atomic(), connection.cursor() as cursor:
                                cursor.execute(query)

        def test_the_runtime_login_does_not_own_or_control_its_tables(self):
            """D11-002 / R-01: the login the service runs as can read and write rows, but it can neither act as the
            role that owns the tables nor switch off the append-only triggers, alter the schema, or truncate."""
            with connection.cursor() as cursor:
                cursor.execute("SELECT c.relname, pg_has_role(current_user, c.relowner, 'USAGE') FROM pg_class c "
                               "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s "
                               "AND c.relkind IN ('r', 'p', 'S')", [service])
                controlled = [name for name, controls in cursor.fetchall() if controls]
                self.assertEqual(controlled, [], "runtime login owns or inherits the owner of: " + ", ".join(controlled))
                cursor.execute("SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                               "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s "
                               "AND NOT t.tgisinternal", [service])
                guarded = sorted({row[0] for row in cursor.fetchall()})
                cursor.execute("SELECT has_schema_privilege(current_user, %s, 'CREATE')", [service])
                self.assertFalse(cursor.fetchone()[0], "runtime login may create objects in its schema")
            for table in guarded:
                for statement in ("ALTER TABLE {} DISABLE TRIGGER USER", "ALTER TABLE {} OWNER TO CURRENT_USER",
                                  "TRUNCATE {}", "DROP TABLE {}"):
                    with self.subTest(table=table, statement=statement):
                        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                            cursor.execute(sql.SQL(statement).format(sql.Identifier(table)).as_string(cursor.cursor))
            with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("CREATE TABLE d11_002_probe (id integer)")

        def test_signed_identity_replay_expiry_and_wrong_audience(self):
            key = secrets.token_urlsafe(48)
            # Use the first caller this service's policy admits; the gateway admits none.
            caller = next(iter(CALLER_PATHS), "identity")
            with tempfile.TemporaryDirectory(prefix="kolovibe-auth-test-") as directory:
                keys = Path(directory) / "keys.json"
                secret_file(keys, json.dumps({caller: key}))
                middleware = ServiceAuthMiddleware(lambda request: HttpResponse(status=200))

                def request(audience=service, stamp=None):
                    stamp = str(int(time.time()) if stamp is None else stamp)
                    nonce = secrets.token_urlsafe(24)
                    canonical = "\n".join((caller, audience, stamp, nonce,
                                            "POST", "/internal/probe",
                                            hashlib.sha256(b"{}").hexdigest()))
                    signature = hmac.new(key.encode(), canonical.encode(),
                                         hashlib.sha256).hexdigest()
                    return RequestFactory().post("/internal/probe", data=b"{}",
                        content_type="application/json", HTTP_X_KOLOVIBE_CALLER=caller,
                        HTTP_X_KOLOVIBE_NONCE=nonce, HTTP_X_KOLOVIBE_TIMESTAMP=stamp,
                        HTTP_X_KOLOVIBE_SIGNATURE=signature)

                with patch.dict(os.environ, KOLOVIBE_CALLER_KEYS_FILE=str(keys),
                                KOLOVIBE_SERVICE_NAME=service):
                    valid = request()
                    if not CALLER_PATHS:
                        self.assertEqual(middleware(valid).status_code, 403)
                        return
                    self.assertEqual(middleware(valid).status_code, 200)
                    self.assertEqual(middleware(valid).status_code, 403)
                    self.assertEqual(middleware(request(audience="wrongservice")).status_code, 403)
                    self.assertEqual(middleware(request(stamp=int(time.time()) - 120)).status_code, 403)

        def test_outbox_republish_and_transactional_inbox(self):
            if service not in ("points", "engagement"):
                return
            from service import events
            delivered = []

            class Publisher:
                crash = True

                def send_task(self, name, **kwargs):
                    delivered.append((name, kwargs))
                    if self.crash:
                        raise RuntimeError("Simulated crash after broker accepted delivery")

            publisher = Publisher()
            with transaction.atomic():
                event_id = events.record_event("foundation.test", {"fixture": True})
            with self.assertRaises(RuntimeError):
                events.dispatch_one(publisher)
            publisher.crash = False
            self.assertTrue(events.dispatch_one(publisher))
            self.assertFalse(events.dispatch_one(publisher))
            self.assertEqual(delivered[0], delivered[1])
            self.assertEqual(delivered[1][1]["task_id"], event_id)
            with self.assertRaises(RuntimeError):
                with transaction.atomic():
                    self.assertTrue(events.accept_once(event_id, "foundation.test"))
                    raise RuntimeError("Simulated business transaction rollback")
            with transaction.atomic():
                self.assertTrue(events.accept_once(event_id, "foundation.test"))
                self.assertFalse(events.accept_once(event_id, "foundation.test"))

        def test_qualified_view_reaches_the_points_queue(self):
            from django.utils import timezone
            from service import events
            from service.watch import progress, start

            now = timezone.now()
            data = {"account_id": uuid.uuid4(), "video_id": uuid.uuid4(),
                    "creator_user_id": uuid.uuid4(), "duration_ms": 3000, "revision": 1}
            with patch("service.watch.timezone.now", return_value=now):
                session = uuid.UUID(json.loads(start(data).content)["session_id"])
            sample = data | {"session_id": session, "position_ms": 2500}
            accepted_at = now + timedelta(seconds=3)
            with patch("service.watch.timezone.now", return_value=accepted_at):
                for _ in range(2):
                    self.assertEqual(json.loads(progress(sample).content), {"qualified": True})

            delivered = []

            class Publisher:
                def send_task(self, name, **kwargs):
                    delivered.append((name, kwargs))

            self.assertTrue(events.dispatch_one(Publisher()))
            self.assertFalse(events.dispatch_one(Publisher()))
            name, message = delivered[0]
            self.assertEqual(name, "kolovibe.points.event")
            queue = message["queue"]
            self.assertEqual(queue.name, "kolovibe.points")
            self.assertEqual(queue.exchange.name, "kolovibe.points")
            self.assertEqual(queue.exchange.type, "direct")
            self.assertEqual(queue.routing_key, "kolovibe.points")
            self.assertEqual(message["exchange"], "kolovibe.points")
            self.assertEqual(message["routing_key"], "kolovibe.points")
            self.assertTrue(queue.no_declare)
            self.assertTrue(queue.exchange.no_declare)
            self.assertEqual(message["args"], [message["task_id"], events.QUALIFIED_VIEW, {
                "creator_user_id": str(data["creator_user_id"]), "qualified_at": accepted_at.isoformat(),
            }])

        def test_one_unsendable_event_never_blocks_the_engagement_outbox(self):
            """D-08 regression on PostgreSQL: unsigned facts are counted and parked, a qualified view behind them
            still goes, one comment's facts keep their order, and a released fact goes once the key exists."""
            import base64
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from service import events

            delivered = []

            class Publisher:
                def send_task(self, name, **kwargs):
                    delivered.append(kwargs["task_id"])

            def attempts(ident):
                with connection.cursor() as cursor:
                    cursor.execute("SELECT attempts, published_at IS NOT NULL FROM event_outbox WHERE id = %s",
                                   [ident])
                    return cursor.fetchone()

            comment = uuid.uuid4()
            with transaction.atomic():
                follow = events.record_domain_event(events.FOLLOW_CREATED, aggregate_id=uuid.uuid4(),
                                                    aggregate_version=1,
                                                    data={"follower_id": str(uuid.uuid4()), "creator_id": "x"})
            with transaction.atomic():
                created = events.record_domain_event(events.COMMENT_CREATED, aggregate_id=comment, aggregate_version=1,
                                                     data={"comment_id": str(comment)})
            with transaction.atomic():
                removed = events.record_domain_event(events.COMMENT_REMOVED, aggregate_id=comment, aggregate_version=2,
                                                     data={"comment_id": str(comment)})
            with transaction.atomic():
                view = events.record_event(events.QUALIFIED_VIEW, {"fixture": "d08"})
            mine = {follow, created, removed, view}
            unsigned = {name: value for name, value in os.environ.items()
                        if name not in ("KOLOVIBE_EVENT_SIGNING_KEY_FILE", "KOLOVIBE_EVENT_SIGNING_KEY")}
            with patch.dict(os.environ, unsigned, clear=True):
                sent, failed, parked = events.dispatch_batch(Publisher(), 100, notify=True)
                self.assertEqual([ident for ident in delivered if ident in mine], [view])
                self.assertEqual((failed, parked), (2, 0))
                self.assertEqual(attempts(follow), (1, False))
                self.assertEqual(attempts(created), (1, False))
                self.assertEqual(attempts(removed), (0, False))  # held behind its comment's earlier fact
                for _ in range(events.MAX_PREPARE_ATTEMPTS - 1):
                    events.dispatch_batch(Publisher(), 100, notify=True)
                self.assertEqual(attempts(follow), (events.MAX_PREPARE_ATTEMPTS, False))
                self.assertEqual(events.dispatch_batch(Publisher(), 100, notify=True), (0, 0, 0))  # parked
            seed = Ed25519PrivateKey.generate().private_bytes(
                serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
            with tempfile.TemporaryDirectory() as directory:
                key = Path(directory) / "signing.json"
                key.write_text(json.dumps({"key_id": "d08", "private_key": base64.urlsafe_b64encode(seed).decode()}))
                with patch.dict(os.environ, dict(unsigned, KOLOVIBE_EVENT_SIGNING_KEY_FILE=str(key)), clear=True):
                    self.assertGreaterEqual(events.release_parked(), 2)
                    delivered.clear()
                    events.dispatch_batch(Publisher(), 100, notify=True)
            self.assertEqual([ident for ident in delivered if ident in mine], [follow, created, removed])
            self.assertTrue(all(attempts(ident)[1] for ident in mine))

        def test_concurrent_awards_stay_within_daily_cap(self):
            from datetime import UTC
            from django.utils import timezone
            from service.models import DailyAwardCount, PointsEntry
            from service.pilot_points import apply_qualified_view

            creator = uuid.uuid4()
            now = timezone.now()
            day = now.astimezone(UTC).date()
            DailyAwardCount.objects.create(creator_user_id=creator, day=day, awards=99)
            payload = {"creator_user_id": str(creator), "qualified_at": now.isoformat()}
            events = [uuid.uuid4() for _ in range(6)]

            def receive(event):
                try:
                    return apply_qualified_view(event, payload)
                finally:
                    connection.close()

            with ThreadPoolExecutor(max_workers=6) as executor:
                outcomes = list(executor.map(receive, events))
            self.assertEqual(sum(outcomes), 1)
            self.assertEqual(DailyAwardCount.objects.get(creator_user_id=creator, day=day).awards, 100)
            self.assertEqual(PointsEntry.objects.filter(creator_user_id=creator).count(), 1)
            self.assertTrue(all(not apply_qualified_view(event, payload) for event in events))

        def test_concurrent_copyright_duplicates_cannot_both_bypass_review(self):
            from concurrent.futures import ThreadPoolExecutor
            from django.utils import timezone
            from service.models import Video, MediaUpload, OriginalityAttestation, PrescreenResult
            from service.copyright import route, ATTESTATION_VERSION
            videos = [Video.objects.create(creator_id=uuid.uuid4(), title="Concurrent copyright fixture") for _ in range(2)]
            uploads = []
            for video in videos:
                upload = MediaUpload.objects.create(id=uuid.uuid4(), video=video, expected_bytes=10,
                    expires_at=timezone.now() + timedelta(minutes=5))
                uploads.append(upload.id)
                OriginalityAttestation.objects.create(upload_id=upload.id, video=video, account_id=uuid.uuid4(),
                    version=ATTESTATION_VERSION, review_policy={"trusted": True, "sample_percent": 0, "policy_version": "fixture-approved-v1"})
            digest = hashlib.sha256(uuid.uuid4().bytes).hexdigest()

            def screen(ident):
                try:
                    with transaction.atomic():
                        upload = MediaUpload.objects.get(pk=ident)
                        video = Video.objects.select_for_update().get(pk=upload.video_id)
                        return route(video, upload, {"sha256": digest, "fingerprint": "b" * 64, "audio": "clear"})
                finally:
                    connection.close()

            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(screen, uploads))
            self.assertEqual(sum(results), 1)
            self.assertEqual(PrescreenResult.objects.filter(upload_id__in=uploads, disposition="flagged").count(), 1)
            from service.models import RightsEvent
            with self.assertRaises(DatabaseError), transaction.atomic():
                RightsEvent.objects.filter(video_id=videos[0].id).update(reason="rewritten")
            with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("TRUNCATE service_rightsevent")

    names = ["test_actual_cross_service_sql_access_is_denied",
             "test_the_runtime_login_does_not_own_or_control_its_tables",
             "test_signed_identity_replay_expiry_and_wrong_audience"]
    if service in ("points", "engagement"):
        names.append("test_outbox_republish_and_transactional_inbox")
    if service == "engagement":
        names.append("test_qualified_view_reaches_the_points_queue")
        names.append("test_one_unsendable_event_never_blocks_the_engagement_outbox")
    suite = unittest.TestSuite(Foundations(name) for name in names)
    if service == "identity":
        suite.addTest(Foundations("test_notification_delivery_reauthorizes_with_persisted_context"))
        suite.addTest(Foundations("test_concurrent_notification_dispatch_cannot_exceed_the_recipient_cap"))
        suite.addTest(Foundations("test_quiet_preference_update_cannot_miss_an_inflight_hold"))
    if service in {"content", "moderation"}:
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName("tests.test_copyright"))
    if service == "content":
        suite.addTest(Foundations("test_concurrent_copyright_duplicates_cannot_both_bypass_review"))
    if service in {"creators", "content"}:
        # D11-007: evidence is written by the runtime login, append-only at the database and delivered unchanged.
        prefix = "Creator" if service == "creators" else "Content"
        for case in ("AuditEvidenceTests", "AuditDeliveryTests"):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromName(f"tests.test_audit_evidence.{prefix}{case}"))
    if service == "creators":
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName("tests.test_copyright_policy"))
    if service == "points":
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName("tests.test_ledger"))
        # The concurrent integration test commits ledger entries to the disposable database.
        suite.addTest(Foundations("test_concurrent_awards_stay_within_daily_cap"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    connection.close()
    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--service":
        service_tests(sys.argv[2])
    elif len(sys.argv) == 1:
        fixture()
    else:
        raise SystemExit("Usage: test_postgres_foundations.py [--service SERVICE]")
