"""Audit 0006 and 0007 (the `business`, `events` and `advertising` producers): upgrade, rollback, and the refusal to roll back over data it would orphan."""
from django.db import connection
from django.test import TransactionTestCase

from . import migration_checks as checks


class BusinessProducerMigrationTests(TransactionTestCase):
    def tearDown(self):
        checks.migrate(connection, checks.LEAF)

    def test_rolls_back_and_forward_over_existing_producers(self):
        checks.upgrade_and_rollback_over_existing_producers(self, connection)

    def test_rollback_is_refused_and_loses_nothing_while_a_business_grant_exists(self):
        checks.rollback_refused_and_lossless_while_a_business_grant_exists(self, connection)

    def test_domain_producers_roll_back_and_forward_over_existing_producers(self):
        for pair in (checks.EVENTS, checks.ADVERTISING):
            checks.upgrade_and_rollback_over_existing_producers(self, connection, *pair)

    def test_domain_rollback_is_refused_and_loses_nothing_while_a_domain_grant_exists(self):
        for pair in (checks.EVENTS, checks.ADVERTISING):
            checks.rollback_refused_and_lossless_while_a_business_grant_exists(self, connection, *pair)
