-- KoloVibe PITR restore drill: read-only verification of a RESTORED copy (never run against production).
-- Each check prints one row: check name, result (PASS/FAIL) and a detail. The drill script fails on any FAIL.
\set ON_ERROR_STOP on
\pset format unaligned
\pset fieldsep '|'
\pset tuples_only on

-- 1. Every service schema exists.
SELECT 'schemas_present',
       CASE WHEN count(*) = 12 THEN 'PASS' ELSE 'FAIL' END,
       string_agg(nspname, ',' ORDER BY nspname)
FROM pg_namespace
WHERE nspname IN ('gateway','identity','creators','content','engagement','points','moderation','audit',
                  'business','finance','events','advertising');

-- 2. D11-002 ownership: every table and sequence in a service schema (and the console's `web` schema, D-02) is owned
--    by that schema's owner role.
SELECT 'ownership_d11_002',
       CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'FAIL' END,
       coalesce(string_agg(n.nspname || '.' || c.relname || '=' || pg_get_userbyid(c.relowner), ',' ), 'none wrong')
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('gateway','identity','creators','content','engagement','points','moderation','audit',
                    'business','finance','events','advertising','web')
  AND c.relkind IN ('r','p','S')
  AND pg_get_userbyid(c.relowner) <> 'kolovibe_' || n.nspname;

-- 3. The Finance ledger's append-only triggers survived the restore and are enabled.
SELECT 'finance_append_only_triggers',
       CASE WHEN count(*) >= 3 AND bool_and(t.tgenabled <> 'D') THEN 'PASS' ELSE 'FAIL' END,
       string_agg(t.tgname, ',' ORDER BY t.tgname)
FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'finance' AND NOT t.tgisinternal AND t.tgname LIKE '%append_only%';

-- 4. Finance tables are present and readable. Ledger balance and reconciliation invariants are proven by Finance's own
--    `verify_ledger` management command run against the restored copy (runbook section 9), not re-implemented here.
SELECT 'finance_tables_readable',
       CASE WHEN count(*) > 0 THEN 'PASS' ELSE 'FAIL' END,
       count(*)::text || ' finance tables'
FROM information_schema.tables WHERE table_schema = 'finance';

-- 5. Row counts per schema (evidence, compared by the operator with the source snapshot taken at the target time).
SELECT 'rows_' || n.nspname, 'INFO', sum(c.reltuples)::bigint::text || ' estimated rows (run ANALYZE first)'
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('identity','content','finance','audit','engagement','points') AND c.relkind = 'r'
GROUP BY n.nspname ORDER BY n.nspname;

-- 6. Recovery point evidence: the newest outbox row per schema (an RPO proxy: compare with the drill target time).
SELECT 'latest_outbox_' || s.schema, 'INFO', coalesce(s.latest::text, 'empty')
FROM (
  SELECT 'identity' AS schema, (SELECT max(created_at) FROM identity.event_outbox) AS latest
  UNION ALL SELECT 'content', (SELECT max(created_at) FROM content.event_outbox)
  UNION ALL SELECT 'finance', (SELECT max(created_at) FROM finance.event_outbox)
) s;
