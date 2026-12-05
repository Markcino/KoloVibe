"""Make journals and postings append-only in the database itself (INV-02), and on PostgreSQL also check, at commit,
that every journal has at least two postings and balances per currency (INV-01).

The application already refuses these cases (service/ledger.py); the triggers stop a direct SQL write or a future
code path from doing what the ledger forbids. The Finance runtime privileges are configured by
infra/postgres/schema_isolation.sql; the separate owner/migration role remains mandatory for these triggers.

Corrected in place for #313: as first merged, this migration could not apply on PostgreSQL (the `%` in RAISE was read
as a query placeholder, and the CASE in finance_check_journal() failed on service_journal rows). Finance had never been
deployed, so no PostgreSQL database ever recorded it; the SQLite branch is unchanged. The SQL is therefore executed
with params=None, so it reaches PostgreSQL verbatim. Trigger function references are schema-qualified and the function
search paths are pinned: PostgreSQL implicitly searches pg_temp first, and a runtime temporary shadow table must never
stand in for a persistent Finance table.
"""
from django.db import migrations

TABLES = ("service_journal", "service_posting")

POSTGRES = """
CREATE FUNCTION finance.finance_refuse_change() RETURNS trigger LANGUAGE plpgsql
  SET search_path = pg_catalog, finance AS $$
BEGIN
  RAISE EXCEPTION 'finance ledger is append-only: % on % refused', TG_OP, TG_TABLE_NAME
    USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER finance_journal_append_only BEFORE UPDATE OR DELETE ON finance.service_journal
  FOR EACH ROW EXECUTE FUNCTION finance.finance_refuse_change();
CREATE TRIGGER finance_posting_append_only BEFORE UPDATE OR DELETE ON finance.service_posting
  FOR EACH ROW EXECUTE FUNCTION finance.finance_refuse_change();
CREATE FUNCTION finance.finance_check_journal() RETURNS trigger LANGUAGE plpgsql
  SET search_path = pg_catalog, finance AS $$
DECLARE
  journal uuid;
BEGIN
  -- Separate branches: PL/pgSQL plans a whole CASE expression, and service_journal rows have no journal_id field.
  IF TG_TABLE_NAME = 'service_journal' THEN
    journal := NEW.id;
  ELSE
    journal := NEW.journal_id;
  END IF;
  IF (SELECT count(*) FROM finance.service_posting WHERE journal_id = journal) < 2 THEN
    RAISE EXCEPTION 'finance journal % has fewer than two postings', journal
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF EXISTS (
    SELECT 1 FROM finance.service_posting WHERE journal_id = journal GROUP BY currency_id
    HAVING sum(CASE WHEN side = 'debit' THEN amount_minor ELSE -amount_minor END) <> 0
  ) THEN
    RAISE EXCEPTION 'finance journal % does not balance', journal
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER finance_journal_balanced AFTER INSERT ON finance.service_journal
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION finance.finance_check_journal();
CREATE CONSTRAINT TRIGGER finance_posting_balanced AFTER INSERT ON finance.service_posting
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION finance.finance_check_journal();
"""

POSTGRES_REVERSE = """
DROP TRIGGER finance_posting_balanced ON finance.service_posting;
DROP TRIGGER finance_journal_balanced ON finance.service_journal;
DROP FUNCTION finance.finance_check_journal();
DROP TRIGGER finance_posting_append_only ON finance.service_posting;
DROP TRIGGER finance_journal_append_only ON finance.service_journal;
DROP FUNCTION finance.finance_refuse_change();
"""


def _sqlite(table, operation):
    return (f"CREATE TRIGGER finance_{table}_no_{operation.lower()} BEFORE {operation} ON {table} "
            f"BEGIN SELECT RAISE(ABORT, 'finance ledger is append-only'); END")


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(POSTGRES, params=None)
        return
    for table in TABLES:
        for operation in ("UPDATE", "DELETE"):
            schema_editor.execute(_sqlite(table, operation))


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(POSTGRES_REVERSE, params=None)
        return
    for table in TABLES:
        for operation in ("UPDATE", "DELETE"):
            schema_editor.execute(f"DROP TRIGGER finance_{table}_no_{operation.lower()}")


class Migration(migrations.Migration):
    dependencies = [("service", "0002_internal_nonce")]
    operations = [migrations.RunPython(forwards, backwards)]
