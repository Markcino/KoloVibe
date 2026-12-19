"""Events ticket issuance and check-in under real concurrency, on a disposable, TLS-only PostgreSQL (issue 320).

SQLite cannot show row-lock or unique-index races; this can. Every race is repeated `KOLOVIBE_EVENTS_PG_ROUNDS` times
(default 20) with real threads released together by a barrier, each on its own connection, and the final database
state is asserted after every round.

How to run (the same tools and user as `scripts/test_business_postgres.py` in CI):
    export PATH="$(pg_config --bindir):$PATH"
    python scripts/test_events_postgres.py
It needs `initdb`, `pg_ctl` and `openssl` on PATH, the locked Python dependencies from requirements-dev.txt (Django,
psycopg, cryptography, PyYAML) and an unprivileged OS user (initdb refuses root). It starts its own cluster on a free
127.0.0.1 port in a temporary directory, migrates Events, runs the tests through `python -m unittest` in a child
process with the fixture's environment, then stops and deletes the cluster. No network access, no shared database.

Collected by `python -m unittest discover -s scripts` as well: without the fixture's environment every test here is
reported as SKIPPED (never as passed), with the command above as the reason.

Events is not yet in the shared fixture (`infra/postgres/schema_isolation.sql` has no `events` schema or roles), so the
cluster has one `events` schema whose owner login both migrates and runs the tests. This proves concurrency behaviour,
not the least-privilege role split; adding Events to the shared fixture is separate infrastructure work. The Finance
signing key, the ticket credential keys and the policy values are generated test data only.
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
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "services" / "events"
FIXTURE = "KOLOVIBE_EVENTS_PG_FIXTURE"
FIXTURE_PREFIX = "kolovibe-events-pg-"
DATABASE = "kolovibe_events_ci"
ROUNDS = int(os.environ.get("KOLOVIBE_EVENTS_PG_ROUNDS", "20"))


# ---- the disposable cluster -------------------------------------------------------------------------------------------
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


def _test_policy():
    """The Events test-suite policy (test data) plus the DEC-P2-27 O3 check-in window and ticket key lifecycle and the
    O2 refund values."""
    import ast
    tree = ast.parse((SERVICE / "tests" / "support.py").read_text())
    policy = next(ast.literal_eval(node.value) for node in tree.body
                  if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "POLICY")
    return {**policy, "checkin_opens_minutes_before_start": 180, "checkin_closes_minutes_after_end": 120,
            "ticket_key_rotation_days": 90, "ticket_retired_key_verifies_days_after_last_signed_event": 7,
            # DEC-P2-27 O2 (issue 319).
            "refund_until_minimum_hours_before_start": 24,
            "refund_second_approver_above_minor": {"USD": 10000, "LRD": 2000000},
            # DEC-P2-30 P4 and P5, and the O2 dispute outcomes and target (issue 319 slice B).
            "events_refunds_policy_version": "events_refunds_2026_12",
            "refund_request_reason_codes": ["cannot_attend", "event_changed", "duplicate_purchase", "other"],
            "refund_review_outcome_codes": ["within_terms", "organizer_exception", "outside_terms",
                                            "fraud_suspected"],
            "dispute_reason_codes": ["not_admitted", "not_as_described", "charged_incorrectly", "other"],
            "dispute_outcomes": ["dismiss", "refund", "reinstate"], "dispute_target_days": 14,
            "organizer_single_ticket_revocation": False, "ticket_revocation_staff_grant": "fraud_review"}


def _credential(credentials, ticket):
    """Sign the ticket's credential as the credential read does: the key's use is recorded in one transaction."""
    from django.db import transaction
    from service.tickets import _schedule
    with transaction.atomic():
        return credentials.issue(ticket, _schedule(ticket.event_id)[2])


@contextmanager
def disposable_events_database():
    import psycopg
    from psycopg import sql
    tools = {tool: shutil.which(tool) for tool in ("initdb", "pg_ctl", "openssl")}
    missing = [name for name, path in tools.items() if path is None]
    if missing:
        raise RuntimeError("Missing PostgreSQL integration tools: " + ", ".join(missing))
    with tempfile.TemporaryDirectory(prefix=FIXTURE_PREFIX) as directory:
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
                db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
                db.execute(sql.SQL("CREATE ROLE ci_events LOGIN PASSWORD {}").format(sql.Literal(password)))
            with psycopg.connect(dbname=DATABASE, autocommit=True, **admin) as db:
                db.execute(sql.SQL("REVOKE CREATE ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DATABASE)))
                db.execute("CREATE SCHEMA events AUTHORIZATION ci_events")
            finance_key, finance_public = _ed25519()
            (base / "policy.json").write_text(json.dumps(_test_policy()))
            ticket_keys = {"active_key_id": "tk-pg",
                           "keys": {"tk-pg": {"secret": base64.b64encode(secrets.token_bytes(32)).decode(),
                                              "activated_at": datetime.now(timezone.utc).isoformat()}}}
            _secret(base / "ticket-keys.json", json.dumps(ticket_keys))
            environment = dict(
                {name: value for name, value in os.environ.items() if not name.startswith("KOLOVIBE_")},
                KOLOVIBE_ENV="local", DJANGO_SECRET_KEY=secrets.token_urlsafe(48), KOLOVIBE_SERVICE_NAME="events",
                KOLOVIBE_DB_NAME=DATABASE, KOLOVIBE_DB_USER="ci_events", KOLOVIBE_DB_HOST="127.0.0.1",
                KOLOVIBE_DB_PORT=str(port), KOLOVIBE_DB_PASSWORD_FILE=str(base / "events-password"),
                KOLOVIBE_DB_SSLROOTCERT=str(certificate), KOLOVIBE_EVENTS_POLICY_FILE=str(base / "policy.json"),
                KOLOVIBE_EVENTS_TICKET_KEYS_FILE=str(base / "ticket-keys.json"),
                KOLOVIBE_EVENT_SIGNING_KEY=json.dumps(finance_key),
                KOLOVIBE_EVENT_TRUST=json.dumps({"finance": {"finance-pg-1": finance_public}}),
                KOLOVIBE_EVENTS_PG_ROUNDS=str(ROUNDS), **{FIXTURE: str(base)},
                PYTHONPATH=os.pathsep.join((str(ROOT / "services"), os.environ.get("PYTHONPATH", ""))))
            _run([sys.executable, "manage.py", "migrate", "--noinput"], cwd=SERVICE, env=environment,
                 stdout=subprocess.DEVNULL)
            yield environment
        finally:
            _run([tools["pg_ctl"], "-D", str(data), "-m", "fast", "-w", "stop"], stdout=subprocess.DEVNULL)


# ---- the tests ----------------------------------------------------------------------------------------------------------
SKIP_REASON = ("Needs the disposable Events PostgreSQL fixture: "
               'export PATH="$(pg_config --bindir):$PATH"; python scripts/test_events_postgres.py')


def _require_fixture():
    """Run only inside the disposable cluster this script starts; never against any other database."""
    path = Path(os.environ[FIXTURE])
    if (not path.name.startswith(FIXTURE_PREFIX) or not (path / "data" / "postmaster.pid").is_file()
            or os.environ.get("KOLOVIBE_DB_NAME") != DATABASE or os.environ.get("KOLOVIBE_DB_HOST") != "127.0.0.1"):
        raise RuntimeError("Events PostgreSQL tests require the disposable database fixture")
    if str(SERVICE) not in sys.path:
        sys.path.insert(0, str(SERVICE))
    os.environ["DJANGO_SETTINGS_MODULE"] = "service.settings"
    import django
    django.setup()
    import service.api  # noqa: F401  (first: it registers every operation module in order)


def _call(operation, data, actor, key=None):
    from django.db import connection
    from django.test import RequestFactory
    from service.api import dispatch
    body = {"actor_id": str(actor), "role": "viewer", "mfa_verified": False, "email_verified": True,
            "idempotency_key": key or f"pg-{uuid4().hex}", "origin": None, "data": data, "step_up": None}
    request = RequestFactory().post("/internal/events/" + operation, json.dumps(body), content_type="application/json")
    request.service_caller = "gateway"
    response = dispatch(request, operation)
    connection.close()
    return response.status_code, (json.loads(response.content) if response.content else None)


def _stagger(round_number):
    """Start delays for a two-sided race: rounds alternate which side is held back, by 0, 4, 8 ... 16 ms, so each side
    wins in some rounds while both still contend for the same locks (round 0 and every tenth start together)."""
    delay = (round_number // 2 % 5) * 0.004
    return [delay, 0] if round_number % 2 else [0, delay]


def _parallel(jobs, delays=None):
    """Run every job at once on its own thread and connection; exceptions are returned, never swallowed.
    `delays` optionally holds back individual jobs by a few milliseconds after the common start."""
    from django.db import connection
    results, barrier = [None] * len(jobs), threading.Barrier(len(jobs))
    delays = delays or [0] * len(jobs)

    def run(index, job):
        try:
            barrier.wait(30)
            if delays[index]:
                time.sleep(delays[index])
            results[index] = job()
        except Exception as error:  # noqa: BLE001 - reported to the assertion
            results[index] = error
        finally:
            connection.close()
    threads = [threading.Thread(target=run, args=(i, job)) for i, job in enumerate(jobs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    return results


def _fact(order, payment, kind="kolovibe.finance.payment.succeeded.v1", version=2, occurred=None):
    from service import event_signing
    data = {"order_id": order["id"], "payment_id": payment}
    data |= ({"journal_id": str(uuid4()), "money": order["total"]} if kind.endswith("succeeded.v1")
             else {"reason_code": "sandbox_declined"})
    envelope = event_signing.domain_envelope(uuid4(), kind, producer="finance", aggregate_id=payment,
                                             aggregate_version=version, data=data, now=occurred)
    return event_signing.domain_wire_args(envelope, audience="events")


def _receive(args):
    from service import finance_facts
    return finance_facts.receive(*args)


class EventsPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get(FIXTURE):
            _require_fixture()

    def setUp(self):
        if not os.environ.get(FIXTURE):
            self.skipTest(SKIP_REASON)  # each test is collected and reported as skipped, never as passed
        from django.utils import timezone
        from service import discovery
        from service.models import Event, EventRevision, Organizer, OrganizerMembership, TicketType
        now = timezone.now()
        self.owner = uuid4()
        organizer = Organizer.objects.create(display_name="Pg Live", state="verified",
                                             verification_state="approved", created_by_account_id=self.owner)
        self.organizer = str(organizer.id)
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
        self.ticket_type = TicketType.objects.create(event=event, name="General", currency="USD", price_minor=1000,
                                                     quantity_total=10_000)

    # helpers
    def order(self, quantity=2):
        buyer = uuid4()  # a fresh buyer per order keeps every per-account limit and budget out of the way
        status, held = _call("reservation_create", {"event_id": self.event, "items": [
            {"ticket_type_id": str(self.ticket_type.id), "quantity": quantity}]}, buyer)
        self.assertEqual(status, 202, held)
        status, order = _call("order_create", {"event_id": self.event, "reservation_id": held["id"]}, buyer)
        self.assertEqual(status, 202, order)
        order["buyer"] = buyer
        return order

    def tickets(self, order):
        from service.models import Ticket
        return Ticket.objects.filter(order_id=order["id"])

    def assert_stock_consistent(self):
        """Nothing is held once every race is over, and every sold unit is exactly one ticket."""
        from service.models import Reservation, Ticket, TicketType
        row = TicketType.objects.get(pk=self.ticket_type.pk)
        active = sum(item.quantity for reservation in Reservation.objects.filter(event_id=self.event, state="active")
                     for item in reservation.items.all())
        self.assertEqual(row.quantity_reserved, active)
        self.assertEqual(row.quantity_sold, Ticket.objects.filter(ticket_type=self.ticket_type).count())
        self.assertLessEqual(row.quantity_reserved + row.quantity_sold, row.quantity_total)

    def paid_ticket(self):
        from service.models import Ticket
        order = self.order(quantity=1)
        self.assertEqual(_receive(_fact(order, str(uuid4()))), "applied")
        return Ticket.objects.get(order_id=order["id"])

    # races
    def test_runs_on_postgresql(self):
        from django.db import connection
        self.assertEqual(connection.vendor, "postgresql")

    def test_one_fact_delivered_concurrently_issues_one_set_of_tickets(self):
        from service.models import FinanceFact
        for _ in range(ROUNDS):
            order = self.order(quantity=3)
            args = _fact(order, str(uuid4()))
            results = _parallel([lambda: _receive(args)] * 6)
            self.assertEqual(sorted(results), ["applied"] + ["duplicate"] * 5, results)
            self.assertEqual(sorted(self.tickets(order).values_list("sequence", flat=True)), [1, 2, 3])
            self.assertEqual(FinanceFact.objects.filter(order_id=order["id"]).count(), 1)
        self.assert_stock_consistent()

    def test_distinct_facts_for_one_payment_race_to_one_issuance(self):
        for _ in range(ROUNDS):
            order, payment = self.order(), str(uuid4())
            results = _parallel([lambda: _receive(_fact(order, payment)) for _ in range(4)])
            self.assertEqual(sorted(results), ["already_applied"] * 3 + ["applied"], results)
            self.assertEqual(self.tickets(order).count(), 2)
        self.assert_stock_consistent()

    def test_stale_and_newer_facts_for_one_payment_issue_once(self):
        for _ in range(ROUNDS):
            order, payment = self.order(), str(uuid4())
            results = _parallel([lambda: _receive(_fact(order, payment, version=1)),
                                 lambda: _receive(_fact(order, payment, version=2))])
            self.assertIn(sorted(results), (["already_applied", "applied"], ["applied", "stale"]), results)
            self.assertEqual(self.tickets(order).count(), 2)
        self.assert_stock_consistent()

    def test_success_and_failure_for_one_payment_never_both_apply(self):
        from service.models import Order, Reservation
        for _ in range(ROUNDS):
            order, payment = self.order(), str(uuid4())
            results = _parallel([lambda: _receive(_fact(order, payment)),
                                 lambda: _receive(_fact(order, payment, "kolovibe.finance.payment.failed.v1"))])
            self.assertIn(sorted(results), (["applied", "contradictory"], ["contradictory", "recorded"]), results)
            self.assertEqual(Order.objects.get(pk=order["id"]).state, "exception")
            issued = self.tickets(order).count()
            self.assertEqual(issued, 2 if "applied" in results else 0)
            hold = Reservation.objects.get(pk=order["reservation_id"]).state
            self.assertEqual(hold, "converted" if issued else "expired")  # never left holding stock
        self.assert_stock_consistent()

    def test_a_fact_racing_a_buyer_cancel_never_oversells_or_strands_stock(self):
        from service.models import Order, Reservation
        outcomes = set()
        for round_number in range(ROUNDS):
            order = self.order()
            args = _fact(order, str(uuid4()))
            results = _parallel([
                lambda: _receive(args),
                lambda: _call("order_cancel", {"order_id": order["id"], "version": 1,
                                               "reason_code": "changed_mind"}, order["buyer"])],
                delays=_stagger(round_number))
            applied, (cancelled, _) = results
            state = Order.objects.get(pk=order["id"]).state
            hold = Reservation.objects.get(pk=order["reservation_id"]).state
            if applied == "applied":
                self.assertEqual((cancelled, state, hold, self.tickets(order).count()), (409, "paid", "converted", 2))
            else:
                self.assertEqual((applied, cancelled, state, hold, self.tickets(order).count()),
                                 ("late_exception", 202, "exception", "released", 0))
            outcomes.add(applied)
        self.assert_stock_consistent()
        print(f"\n  buyer cancel race outcomes over {ROUNDS} rounds: {sorted(map(str, outcomes))}", file=sys.stderr)

    def test_a_fact_racing_hold_expiry_either_sells_or_expires_never_both(self):
        """Finance settled before the hold's end, but the fact arrives once the hold is due: the sweep and the fact
        race for the same locks. Whichever wins decides; stock is never sold twice or left held."""
        from django.utils import timezone
        from service import ticketing
        from service.models import Order, Reservation
        outcomes = set()
        for round_number in range(ROUNDS):
            order = self.order()
            due = timezone.now() - timedelta(seconds=1)
            Reservation.objects.filter(pk=order["reservation_id"]).update(expires_at=due)
            Order.objects.filter(pk=order["id"]).update(expires_at=due)
            args = _fact(order, str(uuid4()), occurred=due - timedelta(seconds=1))
            fact, swept = _parallel([lambda: _receive(args), lambda: ticketing.expire_due(self.event)],
                                    delays=_stagger(round_number))
            state = Order.objects.get(pk=order["id"]).state
            hold = Reservation.objects.get(pk=order["reservation_id"]).state
            if fact == "applied":
                self.assertEqual((swept, state, hold, self.tickets(order).count()), (0, "paid", "converted", 2))
            else:
                self.assertEqual((fact, swept, state, hold, self.tickets(order).count()),
                                 ("late_exception", 1, "exception", "expired", 0))
            outcomes.add(fact)
        self.assert_stock_consistent()
        print(f"\n  hold expiry race outcomes over {ROUNDS} rounds: {sorted(map(str, outcomes))}", file=sys.stderr)

    def test_removing_an_assignment_and_a_scan_are_ordered(self):
        """Whichever commits first decides: a scan that admitted finished before the removal; after the removal the
        member's scan is refused with 404 and nothing is recorded."""
        from service import credentials
        from service.models import CheckinAssignment, CheckinAttempt, OrganizerMembership, Ticket
        member = uuid4()
        OrganizerMembership.objects.create(organizer_id=self.organizer, account_id=member, role="checkin",
                                           granted_by_account_id=self.owner)
        assignment = {"organizer_id": self.organizer, "event_id": self.event, "account_id": str(member)}
        outcomes = set()
        for round_number in range(ROUNDS):
            ticket = self.paid_ticket()
            credential = _credential(credentials, ticket)
            self.assertEqual(_call("checkin_staff_assign", assignment, self.owner)[0], 202)
            scanned, removed = _parallel([
                lambda: _call("checkin", {"event_id": self.event, "credential": credential}, member),
                lambda: _call("checkin_staff_remove", assignment, self.owner)], delays=_stagger(round_number))
            self.assertEqual(removed[0], 204, removed)
            ticket = Ticket.objects.get(pk=ticket.pk)
            row = CheckinAssignment.objects.filter(account_id=member).latest("assigned_at")
            if scanned[0] == 202:
                self.assertEqual((scanned[1]["result"], ticket.state), ("admitted", "admitted"))
                self.assertLessEqual(ticket.admitted_at, row.removed_at)  # the scan was ordered before the removal
                outcomes.add("admitted")
            else:
                self.assertEqual((scanned[0], scanned[1]["code"], ticket.state), (404, "not_found", "issued"))
                self.assertFalse(CheckinAttempt.objects.filter(ticket=ticket).exists())
                outcomes.add("refused")
        print(f"\n  assignment removal race outcomes over {ROUNDS} rounds: {sorted(outcomes)}", file=sys.stderr)

    def test_concurrent_refund_requests_for_one_ticket_open_exactly_one(self):
        """Issue 319: one open refund per ticket (EV-R-060), under the order row lock and a partial unique index."""
        from service.models import RefundRequest
        for _ in range(ROUNDS):
            ticket = self.paid_ticket()
            data = {"order_id": str(ticket.order_id), "ticket_ids": [str(ticket.id)], "reason_code": "cannot_attend"}
            results = _parallel([lambda: _call("refund_request", data, ticket.account_id)[0] for _ in range(4)])
            self.assertEqual(sorted(results), [202, 409, 409, 409], results)
            self.assertEqual(RefundRequest.objects.filter(order_id=ticket.order_id).count(), 1)

    def test_concurrent_disputes_for_one_ticket_open_exactly_one(self):
        """Issue 319 slice B: one open dispute per ticket, under the order row lock and a partial unique index."""
        from service.models import TicketDispute
        for _ in range(ROUNDS):
            ticket = self.paid_ticket()
            data = {"ticket_id": str(ticket.id), "reason_code": "not_admitted"}
            results = _parallel([lambda: _call("ticket_dispute_open", data, ticket.account_id)[0] for _ in range(4)])
            self.assertEqual(sorted(results), [202, 409, 409, 409], results)
            self.assertEqual(TicketDispute.objects.filter(ticket=ticket).count(), 1)

    def test_settled_and_failed_for_one_refund_never_both_apply(self):
        """Issue 319: the first terminal Finance refund fact wins; the other is contradictory and applies nothing."""
        from service import event_signing
        from service.models import Order, RefundRequest, Ticket
        outcomes = set()
        for _ in range(ROUNDS):
            ticket = self.paid_ticket()
            status, body = _call("refund_request", {"order_id": str(ticket.order_id), "ticket_ids": [str(ticket.id)],
                                                    "reason_code": "cannot_attend"}, ticket.account_id)
            self.assertEqual(status, 202, body)
            RefundRequest.objects.filter(pk=body["id"]).update(state="approved")  # as a reviewer would
            refund = RefundRequest.objects.get(pk=body["id"])

            def fact(kind, extra):
                data = {"order_id": str(refund.order_id), "refund_id": str(refund.id), **extra}
                envelope = event_signing.domain_envelope(uuid4(), kind, producer="finance", aggregate_id=str(refund.id),
                                                         aggregate_version=2, data=data)
                return event_signing.domain_wire_args(envelope, audience="events")
            settled = fact("kolovibe.finance.refund.settled.v1",
                           {"journal_id": str(uuid4()), "money": {"amount": "10.00", "currency": "USD"}})
            failed = fact("kolovibe.finance.refund.failed.v1", {"failure_class": "sandbox_declined"})
            results = _parallel([lambda: _receive(settled), lambda: _receive(failed)])
            self.assertEqual(sorted(results), ["applied", "contradictory"], results)
            refund.refresh_from_db()
            outcomes.add(refund.state)
            self.assertIn(refund.state, ("refunded", "failed"))
            self.assertEqual(Ticket.objects.get(pk=ticket.pk).state, "refunded" if refund.state == "refunded"
                             else "issued")
            self.assertEqual(Order.objects.get(pk=refund.order_id).state, "exception")  # the loser is reconciled
        print(f"\n  refund settle/fail race outcomes over {ROUNDS} rounds: {sorted(outcomes)}", file=sys.stderr)

    def test_concurrent_scans_of_one_credential_admit_exactly_once(self):
        from service import credentials
        from service.models import CheckinAttempt, Ticket
        for _ in range(ROUNDS):
            ticket = self.paid_ticket()
            credential = _credential(credentials, ticket)
            results = _parallel([lambda i=i: _call("checkin", {"event_id": self.event, "credential": credential,
                                                               "gate": f"gate_{i}"}, self.owner) for i in range(6)])
            self.assertEqual(sorted(body["result"] for _, body in results),
                             ["admitted"] + ["already_admitted"] * 5, results)
            first = Ticket.objects.get(pk=ticket.pk)
            self.assertEqual({(body["admitted_at"], body["gate"]) for _, body in results},
                             {(first.admitted_at.isoformat(), first.admitted_gate)})
            self.assertEqual(CheckinAttempt.objects.filter(ticket=ticket).count(), 6)


def main():
    with disposable_events_database() as environment:
        _run([sys.executable, "-m", "unittest", "-v", "scripts.test_events_postgres"], env=environment, cwd=ROOT)


if __name__ == "__main__":
    main()
