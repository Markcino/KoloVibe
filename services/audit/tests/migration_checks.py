"""Audit producer-migration round-trip checks (0006 business; 0007 events and advertising), shared by the SQLite
suite and the PostgreSQL integration script. Each check names the migration pair and the producer it adds."""
from uuid import uuid4

from django.db import DatabaseError
from django.db.migrations.executor import MigrationExecutor

PREVIOUS, HEAD = ("service", "0005_audit_read_grants"), ("service", "0006_business_producer")
DOMAIN = ("service", "0007_domain_producers")
EVENTS, ADVERTISING = (HEAD, DOMAIN, "events"), (HEAD, DOMAIN, "advertising")
LEAF = DOMAIN


def migrate(connection, target):
    MigrationExecutor(connection).migrate([target])
    return MigrationExecutor(connection).loader.project_state([target]).apps


def grants(apps):
    return apps.get_model("service", "AuditReadGrant").objects


def upgrade_and_rollback_over_existing_producers(test, connection, previous=PREVIOUS, head=HEAD, producer="business"):
    test.assertEqual(MigrationExecutor(connection).loader.graph.leaf_nodes("service")[0], LEAF)
    apps = migrate(connection, head)
    kept = grants(apps).create(administrator_id=uuid4(), producer="moderation")
    try:
        apps = migrate(connection, previous)
        test.assertEqual(grants(apps).filter(pk=kept.pk).count(), 1)
        apps = migrate(connection, head)
        test.assertEqual(grants(apps).filter(pk=kept.pk).count(), 1)
        extra = grants(apps).create(administrator_id=uuid4(), producer=producer)  # accepted again after the upgrade
        extra.delete()
    finally:
        grants(migrate(connection, LEAF)).filter(pk=kept.pk).delete()


def rollback_refused_and_lossless_while_a_business_grant_exists(test, connection, previous=PREVIOUS, head=HEAD,
                                                                 producer="business"):
    apps = migrate(connection, head)
    grant = grants(apps).create(administrator_id=uuid4(), producer=producer)
    try:
        with test.assertRaises(DatabaseError):
            migrate(connection, previous)
        test.assertIn(head, MigrationExecutor(connection).loader.applied_migrations)
        apps = MigrationExecutor(connection).loader.project_state([head]).apps
        test.assertEqual(grants(apps).filter(pk=grant.pk, producer=producer).count(), 1)
    finally:
        grants(migrate(connection, head)).filter(pk=grant.pk).delete()
    migrate(connection, previous)   # with the grant gone the rollback is clean
    migrate(connection, LEAF)
