"""Audit BE-04: the three copies of the Advertising step-up table cannot drift apart.

Identity issues a proof for a purpose (services/identity/service/step_up.py ADVERTISING_PURPOSES), the Gateway
consumes and attests it for one operation and resource (services/gateway/service/advertising.py STEP_UP), and
Advertising requires it in the handler (services/advertising/tests/test_authorization_matrix.py MATRIX, which that
service's own tests keep equal to the handlers). Every step-up operation must appear in all three with the same
purpose, and a purpose takes a resource exactly when the Gateway names one. DOC-205 must declare the same purpose.
"""

import ast
from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


def literal(path, name):
    for node in ast.parse((ROOT / path).read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in {path}")


class AdvertisingStepUpParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.identity = literal("services/identity/service/step_up.py", "ADVERTISING_PURPOSES")
        cls.gateway = literal("services/gateway/service/advertising.py", "STEP_UP")
        matrix = literal("services/advertising/tests/test_authorization_matrix.py", "MATRIX")
        cls.service = {name: row[3] for name, row in matrix.items() if row[3] is not None}
        spec = yaml.safe_load((ROOT / "docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml").read_text())
        cls.contract = {operation["operationId"]: operation.get("x-operation-policy", {}).get("step_up")
                        for item in spec["paths"].values() for operation in item.values()
                        if isinstance(operation, dict) and "operationId" in operation}

    def test_every_service_step_up_operation_is_attested_by_the_gateway_for_its_purpose(self):
        self.assertEqual({name: purpose for name, (purpose, _) in self.gateway.items()}, self.service)

    def test_identity_issues_exactly_those_purposes_with_the_gateway_resource_rule(self):
        self.assertEqual(self.identity, {purpose: resource is not None for purpose, resource in self.gateway.values()})

    def test_doc205_declares_each_purpose_on_its_own_operation(self):
        for purpose in self.identity:
            with self.subTest(purpose):
                self.assertIn(purpose, self.contract)
                self.assertEqual((self.contract[purpose] or {}).get("purpose"), purpose)


if __name__ == "__main__":
    unittest.main()
