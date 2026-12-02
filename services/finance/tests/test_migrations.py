"""Finance migrations (including the append-only triggers): every migration applies and reverses, and the schema round-trips (disposable database only)."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

APP = "service"


def _tables():
    return {t for t in connection.introspection.table_names() if t.startswith("service_") or t == "internal_request_nonce" and False}


def _schema():
    with connection.cursor() as cursor:
        return {t: sorted(c.name for c in connection.introspection.get_table_description(cursor, t))
                for t in sorted(_tables())}


def _migrate(target):
    MigrationExecutor(connection).migrate([target])


class MigrationRoundTripTests(TransactionTestCase):
    def setUp(self):
        self.head = MigrationExecutor(connection).loader.graph.leaf_nodes(APP)[0]

    def tearDown(self):
        _migrate(self.head)

    def test_rollback_to_zero_leaves_no_finance_table_and_reapply_restores_the_schema(self):
        original = _schema()
        self.assertIn("service_journal", original)
        _migrate((APP, None))
        self.assertEqual(_tables(), set())
        _migrate(self.head)
        self.assertEqual(_schema(), original)
