"""No ad activity mints Points or allocates creator earnings, and live, paid and payment paths stay closed.

BR-001, FR-016, TM-030 and AD-R-045 forbid any route from advertising to Points or creator earnings; DEC-P2-25 keeps
live and paid advertising and payment channels closed. These tests check the code (statically) and a full campaign
and creative review journey (at run time).
"""
import ast
import re
import socket
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.test import SimpleTestCase

from service import flags, internal_client, security_audit
from service.api import OPERATIONS
from service.models import AuditEvent, Campaign

from .support import CampaignTestCase

SERVICE = Path(__file__).resolve().parents[1] / "service"
# "billable" left this list with #322: the A7 billing facts (DEC-P2-27 O4, 24-hour hold) are approved scope and stay
# behind the closed PAID_DELIVERY constant. Money movement, Points and earnings words stay forbidden everywhere.
FORBIDDEN = re.compile(r"(?i)^(points?|engagement|earnings?|payouts?|wallets?|rewards?|ledger|charges?|payments?|"
                       r"allocations?|revenue|spend|spent|reservations?)$")
DELIVERY_WORDS = ("decision", "impression", "click", "charge", "payment", "payout", "invoice", "billing", "points",
                  "earning", "reward", "activate", "schedule", "resume")
# #322: the delivery operations that exist. Each lives in a module that refuses while LIVE_DELIVERY is closed.
DELIVERY_OPERATIONS = {"ad_decision": "delivery.py", "ad_impression": "measurement.py", "ad_click": "measurement.py"}


def _words(text):
    return [word for word in re.split(r"[^A-Za-z]+", text) if word]


def _code_words(path):
    """Identifiers, attributes, imports and string constants of a module; docstrings and comments are prose."""
    tree = ast.parse(path.read_text())
    docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body
                  and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield from _words(node.id)
        elif isinstance(node, ast.Attribute):
            yield from _words(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                yield from _words(alias.name)
            if isinstance(node, ast.ImportFrom) and node.module:
                yield from _words(node.module)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield from _words(node.value)


class StaticGuardTests(SimpleTestCase):
    def test_flags_are_closed_constants(self):
        self.assertEqual((flags.LIVE_DELIVERY, flags.PAID_DELIVERY, flags.PAYMENT_CHANNELS,
                          flags.EXTERNAL_DESTINATIONS), (False, False, False, False))
        tree = ast.parse((SERVICE / "flags.py").read_text())
        # Nothing is imported or computed: no environment, setting or file can open a flag.
        self.assertFalse(any(isinstance(node, (ast.Import, ast.ImportFrom, ast.Call)) for node in ast.walk(tree)))
        assigned = [node for node in tree.body if isinstance(node, ast.Assign)]
        self.assertEqual(len(assigned), 4)
        self.assertTrue(all(isinstance(node.value, ast.Constant) and node.value.value is False for node in assigned))

    def test_no_code_reaches_points_earnings_spend_or_payment(self):
        for path in sorted(SERVICE.rglob("*.py")):
            if "migrations" in path.parts or path.name == "flags.py":  # flags.py names the closed channels
                continue
            with self.subTest(module=path.name):
                found = sorted({word for word in _code_words(path) if FORBIDDEN.match(word)})
                self.assertEqual(found, [], f"{path.name} names {found}")

    def test_no_delivery_billing_or_reward_operation_is_registered(self):
        for name in OPERATIONS:
            if name in DELIVERY_OPERATIONS:
                continue
            with self.subTest(operation=name):
                self.assertFalse(any(word in name for word in DELIVERY_WORDS), name)

    def test_each_delivery_operation_checks_the_closed_live_delivery_flag(self):
        for name, module in DELIVERY_OPERATIONS.items():
            with self.subTest(operation=name):
                self.assertIn(name, OPERATIONS)
                handler = OPERATIONS[name].handler
                self.assertEqual(Path(handler.__code__.co_filename).name, module)
                self.assertIn("flags.LIVE_DELIVERY", (SERVICE / module).read_text())

    def test_no_model_holds_points_earnings_or_spend(self):
        for model in apps.get_app_config("service").get_models():
            for field in model._meta.get_fields():
                with self.subTest(field=f"{model.__name__}.{field.name}"):
                    self.assertFalse(any(FORBIDDEN.match(word) for word in _words(field.name)))

    def test_audit_kinds_carry_no_reward_or_spend_fact(self):
        for kind in security_audit.KINDS:
            self.assertFalse(any(FORBIDDEN.match(word) for word in _words(kind)), kind)


class RuntimeGuardTests(CampaignTestCase):
    def test_a_full_review_journey_calls_no_other_service_and_moves_nothing(self):
        def refuse(*args, **kwargs):
            raise AssertionError("Advertising contacted another service during a request")

        with mock.patch.object(internal_client, "signed_internal_request", side_effect=refuse) as outbound, \
                mock.patch.object(socket.socket, "connect", side_effect=refuse):
            campaign = self.create_campaign()
            self.approved_creative(campaign)
            status, submitted = self.submit_campaign(campaign)
            self.assertEqual(status, 202)
            status, decided = self.review("campaign", submitted["id"])
            self.assertEqual((status, decided["state"]), (202, "approved"))
        outbound.assert_not_called()
        # The approved campaign is not scheduled or activated, and its whole budget is untouched (nothing is spent).
        row = Campaign.objects.get(pk=campaign["id"])
        self.assertEqual((row.state, row.budget_total_minor), ("approved", 25000))
        self.assertEqual(decided["budget"], {"amount": "250.00", "currency": "USD"})
        # Every recorded fact is Advertising's own audit evidence, ids only.
        self.assertTrue(all(kind.startswith("advertising.") for kind in AuditEvent.objects.values_list("kind",
                                                                                                     flat=True)))
