"""Events ticket issuance and check-in under real concurrency, on a disposable, TLS-only PostgreSQL (issue 320).

SQLite cannot show row-lock or unique-index races; this can. Events is not yet part of the shared PostgreSQL fixture
(infra/postgres/schema_isolation.sql has no `events` schema or roles), so this script starts its own disposable
cluster with one `events` schema whose owner login both migrates and runs the tests. It therefore proves concurrency
behaviour, not the least-privilege role split; adding Events to the shared fixture is a separate infrastructure task.

Run as an unprivileged OS user with PostgreSQL tools (initdb, pg_ctl) and openssl on PATH:
    python scripts/test_events_postgres.py
The Finance signing key, the ticket credential keys and the policy values are generated test data only.
"""
import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "services" / "events"


def _run(command, **kwargs):
    subprocess.run(command, check=True, **kwargs)


def _secret(path, value):
    path.touch(mode=0o600)
    path.write_text(value)


def _ed25519():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"key_id": "finance-pg-1", "private_key": base64.b64encode(seed).decode()}, base64.b64encode(public).decode()


@contextmanager
def disposable_events_database():
    import psycopg
    from psycopg import sql
    tools = {tool: shutil.which(tool) for tool in ("initdb", "pg_ctl", "openssl")}
    missing = [name for name, path in tools.items() if path is None]
    if missing:
        raise RuntimeError("Missing PostgreSQL integration tools: " + ", ".join(missing))
    with tempfile.TemporaryDirectory(prefix="kolovibe-events-pg-") as directory:
        base = Path(directory)
        data, admin_password = base / "data", secrets.token_urlsafe(32)
        _secret(base / "admin-password", admin_password)
        certificate, key = base / "server.crt", base / "server.key"
        _run([tools["openssl"], "req", "-new", "-x509", "-nodes", "-days", "1", "-newkey", "rsa:2048",
              "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
              "-keyout", str(key), "-out", str(certificate)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        key.chmod(0o600)
        _run([tools["initdb"], "-D", str(data), "-U", "kolovibe_ci_admin", "--no-locale", "--encoding=UTF8",
              "--auth-local=trust", "--auth-host=scram-sha-256", "--pwfile", str(base / "admin-password")],
             stdout=subprocess.DEVNULL)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (data / "postgresql.conf").open("a") as config:
            config.write(f"\nlisten_addresses='127.0.0.1'\nport={port}\nssl=on\nssl_cert_file='{certificate}'\n"
                         f"ssl_key_file='{key}'\nunix_socket_directories='{base}'\nmax_connections=60\n")
        (data / "pg_hba.conf").write_text("hostssl all all 127.0.0.1/32 scram-sha-256\n"
                                          "hostnossl all all 127.0.0.1/32 reject\n")
        _run([tools["pg_ctl"], "-D", str(data), "-l", str(base / "postgres.log"), "-w", "start"],
             stdout=subprocess.DEVNULL)
        try:
            admin = dict(host="127.0.0.1", port=port, user="kolovibe_ci_admin", password=admin_password,
                         sslmode="verify-full", sslrootcert=str(certificate))
            password = secrets.token_urlsafe(32)
            _secret(base / "events-password", password)
            with psycopg.connect(dbname="postgres", autocommit=True, **admin) as db:
                db.execute("CREATE DATABASE kolovibe_events_ci")
                db.execute(sql.SQL("CREATE ROLE ci_events LOGIN PASSWORD {}").format(sql.Literal(password)))
            with psycopg.connect(dbname="kolovibe_events_ci", autocommit=True, **admin) as db:
                db.execute("REVOKE CREATE ON DATABASE kolovibe_events_ci FROM PUBLIC")
                db.execute("CREATE SCHEMA events AUTHORIZATION ci_events")
            finance_key, finance_public = _ed25519()
            (base / "policy.json").write_text(json.dumps(_test_policy()))
            ticket_keys = {"active_key_id": "tk-pg", "keys": {"tk-pg": base64.b64encode(secrets.token_bytes(32))
                                                                       .decode()}}
            _secret(base / "ticket-keys.json", json.dumps(ticket_keys))
            environment = dict(
                {name: value for name, value in os.environ.items() if not name.startswith("KOLOVIBE_")},
                KOLOVIBE_ENV="local", DJANGO_SECRET_KEY=secrets.token_urlsafe(48), KOLOVIBE_SERVICE_NAME="events",
                KOLOVIBE_DB_NAME="kolovibe_events_ci", KOLOVIBE_DB_USER="ci_events", KOLOVIBE_DB_HOST="127.0.0.1",
                KOLOVIBE_DB_PORT=str(port), KOLOVIBE_DB_PASSWORD_FILE=str(base / "events-password"),
                KOLOVIBE_DB_SSLROOTCERT=str(certificate), KOLOVIBE_EVENTS_POLICY_FILE=str(base / "policy.json"),
                KOLOVIBE_EVENTS_TICKET_KEYS_FILE=str(base / "ticket-keys.json"),
                KOLOVIBE_EVENT_SIGNING_KEY=json.dumps(finance_key),
                KOLOVIBE_EVENT_TRUST=json.dumps({"finance": {"finance-pg-1": finance_public}}),
                PYTHONPATH=os.pathsep.join((str(ROOT / "services"), os.environ.get("PYTHONPATH", ""))))
            _run([sys.executable, "manage.py", "migrate", "--noinput"], cwd=SERVICE, env=environment,
                 stdout=subprocess.DEVNULL)
            yield environment
        finally:
            _run([tools["pg_ctl"], "-D", str(data), "-m", "fast", "-w", "stop"], stdout=subprocess.DEVNULL)


def _test_policy():
    """The Events test-suite policy (test data, not owner values) plus a test check-in window."""
    import ast
    tree = ast.parse((SERVICE / "tests" / "support.py").read_text())
    policy = next(ast.literal_eval(node.value) for node in tree.body
                  if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "POLICY")
    return {**policy, "checkin_opens_minutes_before_start": 120, "checkin_closes_minutes_after_end": 60}


def tests():
    sys.path.insert(0, str(SERVICE))
    os.environ["DJANGO_SETTINGS_MODULE"] = "service.settings"
    import django
    django.setup()
    from datetime import timedelta

    from django.db import connection
    from django.test import RequestFactory
    from django.utils import timezone

    from service.api import dispatch  # first: it registers every operation module in order
    from service import discovery, event_signing, finance_facts
    from service.models import (CheckinAttempt, Event, EventRevision, FinanceFact, Order, Organizer,
                                OrganizerMembership, Reservation, Ticket, TicketType)

    def call(operation, data, actor, key=None):
        body = {"actor_id": str(actor), "role": "viewer", "mfa_verified": False, "email_verified": True,
                "idempotency_key": key or f"pg-{uuid4().hex}", "origin": None, "data": data, "step_up": None}
        request = RequestFactory().post("/internal/events/" + operation, json.dumps(body),
                                        content_type="application/json")
        request.service_caller = "gateway"
        response = dispatch(request, operation)
        connection.close()
        return response.status_code, (json.loads(response.content) if response.content else None)

    def parallel(jobs):
        results, barrier = [None] * len(jobs), threading.Barrier(len(jobs))

        def run(index, job):
            barrier.wait()
            try:
                results[index] = job()
            except Exception as error:  # noqa: BLE001 - reported to the assertion, never swallowed
                results[index] = error
            finally:
                connection.close()
        threads = [threading.Thread(target=run, args=(i, job)) for i, job in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        return results

    def fact(order, kind=finance_facts.SUCCEEDED, payment=None, event_id=None):
        data = {"order_id": order["id"], "payment_id": payment}
        data |= ({"journal_id": str(uuid4()), "money": order["total"]} if kind == finance_facts.SUCCEEDED
                 else {"reason_code": "sandbox_declined"})
        envelope = event_signing.domain_envelope(event_id or uuid4(), kind, producer="finance", aggregate_id=payment,
                                                 aggregate_version=2, data=data)
        return event_signing.domain_wire_args(envelope, audience="events")

    class EventsPostgres(unittest.TestCase):
        def setUp(self):
            now = timezone.now()
            self.owner, self.buyer = uuid4(), uuid4()
            organizer = Organizer.objects.create(display_name="Pg Live", state="verified",
                                                 verification_state="approved", created_by_account_id=self.owner)
            OrganizerMembership.objects.create(organizer=organizer, account_id=self.owner, role="owner",
                                               granted_by_account_id=self.owner)
            event = Event.objects.create(organizer=organizer, state="published", created_by_account_id=self.owner)
            revision = EventRevision.objects.create(
                event=event, number=1, state="approved", submitted_by_account_id=self.owner,
                candidate={"title": "Pg Night", "timezone": "Africa/Monrovia",
                           "starts_at": (now + timedelta(minutes=30)).isoformat(),
                           "ends_at": (now + timedelta(hours=3)).isoformat()})
            discovery.refresh(event, revision)
            self.event = str(event.id)
            self.ticket_type = TicketType.objects.create(event=event, name="General", currency="USD",
                                                         price_minor=1000, quantity_total=10)

        def order(self, quantity=3, buyer=None):
            buyer = buyer or self.buyer
            status, held = call("reservation_create", {"event_id": self.event, "items": [
                {"ticket_type_id": str(self.ticket_type.id), "quantity": quantity}]}, buyer)
            self.assertEqual(status, 202, held)
            status, order = call("order_create", {"event_id": self.event, "reservation_id": held["id"]}, buyer)
            self.assertEqual(status, 202, order)
            return order

        def stock(self):
            row = TicketType.objects.get(pk=self.ticket_type.pk)
            return row.quantity_reserved, row.quantity_sold

        def test_runs_on_postgresql(self):
            self.assertEqual(connection.vendor, "postgresql")

        def test_one_fact_delivered_concurrently_issues_one_set_of_tickets(self):
            order = self.order()
            args = fact(order, payment=str(uuid4()))
            results = parallel([lambda: finance_facts.receive(*args)] * 8)
            self.assertEqual(sorted(results), ["applied"] + ["duplicate"] * 7, results)
            self.assertEqual(Ticket.objects.filter(order_id=order["id"]).count(), 3)
            self.assertEqual(FinanceFact.objects.filter(order_id=order["id"]).count(), 1)
            self.assertEqual(self.stock(), (0, 3))

        def test_distinct_facts_for_one_payment_race_to_one_issuance(self):
            order, payment = self.order(), str(uuid4())
            results = parallel([lambda: finance_facts.receive(*fact(order, payment=payment)) for _ in range(6)])
            self.assertEqual(sorted(results), ["already_applied"] * 5 + ["applied"], results)
            self.assertEqual(sorted(Ticket.objects.filter(order_id=order["id"]).values_list("sequence", flat=True)),
                             [1, 2, 3])
            self.assertEqual(self.stock(), (0, 3))

        def test_success_and_failure_for_one_payment_never_both_apply(self):
            for _ in range(3):
                order, payment = self.order(quantity=1, buyer=uuid4()), str(uuid4())
                results = parallel([lambda: finance_facts.receive(*fact(order, payment=payment)),
                                    lambda: finance_facts.receive(*fact(order, finance_facts.FAILED, payment))])
                self.assertIn(sorted(results), (["applied", "contradictory"], ["contradictory", "recorded"]), results)
                self.assertEqual(Order.objects.get(pk=order["id"]).state, "exception")
                self.assertLessEqual(Ticket.objects.filter(order_id=order["id"]).count(), 1)

        def test_a_fact_racing_a_buyer_cancel_never_oversells_or_strands_stock(self):
            for _ in range(4):
                buyer = uuid4()
                order = self.order(quantity=2, buyer=buyer)
                results = parallel([
                    lambda: finance_facts.receive(*fact(order, payment=str(uuid4()))),
                    lambda: call("order_cancel", {"order_id": order["id"], "version": 1,
                                                  "reason_code": "changed_mind"}, buyer)])
                applied, cancelled = results[0], results[1][0]
                state = Order.objects.get(pk=order["id"]).state
                tickets = Ticket.objects.filter(order_id=order["id"]).count()
                if applied == "applied":
                    self.assertEqual((cancelled, state, tickets), (409, "paid", 2))
                else:
                    self.assertEqual((applied, cancelled, state, tickets), ("late_exception", 202, "exception", 0))
                self.assertEqual(Reservation.objects.get(pk=order["reservation_id"]).state in
                                 ("converted", "released"), True)
            reserved, sold = self.stock()
            self.assertEqual(reserved, 0)
            self.assertEqual(sold, Ticket.objects.filter(ticket_type=self.ticket_type).count())

        def test_concurrent_scans_of_one_credential_admit_exactly_once(self):
            from service import credentials
            order = self.order(quantity=1)
            self.assertEqual(finance_facts.receive(*fact(order, payment=str(uuid4()))), "applied")
            ticket = Ticket.objects.get(order_id=order["id"])
            credential = credentials.issue(ticket)
            results = parallel([lambda i=i: call("checkin", {"event_id": self.event, "credential": credential,
                                                             "gate": f"gate_{i}"}, self.owner) for i in range(8)])
            outcomes = sorted(body["result"] for status, body in results)
            self.assertEqual(outcomes, ["admitted"] + ["already_admitted"] * 7, results)
            first = Ticket.objects.get(pk=ticket.pk)
            self.assertEqual({(body["admitted_at"], body["gate"]) for _, body in results},
                             {(first.admitted_at.isoformat(), first.admitted_gate)})
            self.assertEqual(CheckinAttempt.objects.filter(ticket=ticket).count(), 8)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(EventsPostgres)
    sys.exit(0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1)


def main():
    with disposable_events_database() as environment:
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--run"], check=True, env=environment,
                       cwd=SERVICE)


if __name__ == "__main__":
    tests() if "--run" in sys.argv else main()
