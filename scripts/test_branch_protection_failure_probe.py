import unittest


class BranchProtectionFailureProbeTests(unittest.TestCase):
    def test_required_status_failure_probe(self):
        self.fail("Intentional #142 branch-protection probe; this change must never be merged.")
