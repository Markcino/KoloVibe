from django.test import SimpleTestCase

from service import security_audit


class AuditContractTests(SimpleTestCase):
    def test_every_kind_and_subject_advertising_can_emit_is_accepted_by_audit(self):
        """The two services keep separate lists; this fails the build if they drift (Audit would reject with 400)."""
        import ast
        from pathlib import Path
        tree = ast.parse((Path(__file__).resolve().parents[2] / "audit" / "service" / "events.py").read_text())
        found = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in ("PRODUCER_KINDS", "SUBJECT_TYPES"):
                found[node.targets[0].id] = node.value
        kinds = {k.value: ast.literal_eval(v) for k, v in zip(found["PRODUCER_KINDS"].keys,
                                                              found["PRODUCER_KINDS"].values)
                 if isinstance(v, (ast.Set, ast.Dict))}
        self.assertEqual(security_audit.KINDS, kinds["advertising"])
        self.assertLessEqual(security_audit.SUBJECT_TYPES, ast.literal_eval(found["SUBJECT_TYPES"]))
