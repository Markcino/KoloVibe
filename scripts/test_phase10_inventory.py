"""Regression checks for inventories used to plan full-product acceptance."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import phase10_inventory as inventory


class InventoryTests(unittest.TestCase):
    def test_committed_inventories_match_current_sources(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(inventory.main(["--check"]), 0,
                             "Run python scripts/phase10_inventory.py and review the generated changes")

    def test_authentication_preserves_inheritance_alternatives_and_signed_peers(self):
        spec = {"security": [{"bearerAuth": []}], "paths": {
            "/account": {"get": {"operationId": "account"}},
            "/public": {"get": {"security": [], "operationId": "public"}},
            "/peer": {"post": {"security": [{"caller": [], "signature": []}],
                                 "operationId": "peer"}},
            "/callback": {"post": {"security": [{"providerSignature": []}],
                                     "x-implementation": "planned", "operationId": "callback"}},
            "/optional": {"get": {"security": [{}, {"bearerAuth": []}], "operationId": "optional"}},
        }}
        with patch.object(inventory.yaml, "safe_load", return_value=spec):
            result = inventory.api()
        self.assertIn("| GET | /account |", result)
        self.assertIn("caller + signature", result)
        self.assertIn("providerSignature", result)
        self.assertIn("anonymous OR bearerAuth", result)
        self.assertIn("planned", result)
        self.assertNotIn("bearer-authenticated", result)

    def test_migrations_include_every_approved_service_without_claiming_execution(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(inventory, "ROOT", Path(tmp)):
            for name in ("finance", "events", "advertising"):
                directory = Path(tmp) / "services" / name / "service/migrations"
                directory.mkdir(parents=True)
                (directory / "0001_initial.py").touch()
            result = inventory.migrations()
        for name in ("finance", "events", "advertising"):
            self.assertIn(f"| {name} | 1 | 0001 initial |", result)
        self.assertIn("| gateway |", result)
        self.assertNotIn("is clean", result)
        self.assertNotIn("every migration is applied", result)

    def test_mobile_inventory_includes_sparse_routes_and_marks_them_as_declarations(self):
        result = inventory.screens()
        for route in ("M-153", "M-158", "M-220", "M-420", "M-423"):
            self.assertIn(route, result)
        self.assertNotIn("| M-155 |", result)
        self.assertNotIn("There are **no** screens", result)
        self.assertIn("not evidence of implementation or acceptance", result)

    def test_console_inventory_does_not_invent_security_verification(self):
        result = inventory.console()
        self.assertIn("/admin/event-replay/", result)
        self.assertIn("/admin/privacy-requests/", result)
        self.assertNotIn("behaviour is proven", result)
        self.assertIn("not evidence of", result)

    def test_check_reports_stale_files_without_writing_and_generation_is_repeatable(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(inventory, "ROOT", Path(tmp)), \
                patch.object(inventory, "OUT", Path(tmp)), \
                patch.object(inventory, "FILES", {"example.md": lambda: "current\n"}), \
                contextlib.redirect_stdout(io.StringIO()):
            path = Path(tmp) / "example.md"
            path.write_text("stale\n")
            self.assertEqual(inventory.main(["--check"]), 1)
            self.assertEqual(path.read_text(), "stale\n")
            self.assertEqual(inventory.main([]), 0)
            self.assertEqual(inventory.main(["--check"]), 0)
            original = path.read_bytes()
            self.assertEqual(inventory.main([]), 0)
            self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
