-- PostgreSQL schema and message ledgers; execute with DBA privileges against
-- the KoloVibe database, never as a service login. Application credentials are
-- provisioned outside Git.
--
-- Ownership model (D11-002 / R-01). Per service there are TWO NOLOGIN roles:
--   kolovibe_<svc>      OWNS the schema, its tables, sequences and triggers. Only the migration login may use it.
--   kolovibe_<svc>_rt   runtime role: USAGE on the schema and SELECT/INSERT/UPDATE/DELETE on its tables, USAGE/SELECT/
--                       UPDATE on its sequences. No ownership, no CREATE, no TRUNCATE, no REFERENCES/TRIGGER.
-- The service's RUNTIME login is granted kolovibe_<svc>_rt ONLY. A separate MIGRATION login (used by the migration job,
-- never by the running service) is granted kolovibe_<svc> and connects with KOLOVIBE_DB_MIGRATION_ROLE=kolovibe_<svc>
-- so every object it creates is owned by the owner role. A runtime login that can act as the owner could disable the
-- append-only triggers of the ledger and audit stores, so it must never be a member of kolovibe_<svc>.
--
-- Finance is the approved exception to broad service DML: its journal and evidence tables are append-only, while a
-- bounded set of current workflow tables needs explicit UPDATE columns. Finance receives SELECT/INSERT on its service
-- tables, INSERT/SELECT/DELETE on the request nonce table, SELECT only on its migration history (readiness), and
-- USAGE/SELECT (not UPDATE) on sequences. Re-run this file after Finance migrations so grants can be applied to the
-- concrete tables and columns. No direct-SQL Finance readback role is created: approved Finance reads remain audited
-- through the service, and no separate database reader is approved. Finance runtime also has no TEMPORARY database
-- privilege: temporary shadow objects must not be available to a principal that writes guarded ledger rows.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
DO $do$
DECLARE svc text; rolename text; runtime text; relation regclass;
BEGIN
  EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
  FOREACH svc IN ARRAY ARRAY['gateway','identity','creators','content','engagement','points','moderation','audit',
                             'business','finance','events','advertising'] LOOP
    rolename := 'kolovibe_' || svc;
    runtime := rolename || '_rt';
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = rolename) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', rolename);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = runtime) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', runtime);
    END IF;
    -- Preserve the historical TEMP privilege for every reviewed service except Finance runtime, whose role is
    -- explicitly denied. A global PUBLIC revocation above avoids an inherited bypass of this role-specific revocation.
    EXECUTE format('GRANT TEMPORARY ON DATABASE %I TO %I', current_database(), rolename);
    IF svc = 'finance' THEN
      EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM %I', current_database(), runtime);
    ELSE
      EXECUTE format('GRANT TEMPORARY ON DATABASE %I TO %I', current_database(), runtime);
    END IF;
    EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I AUTHORIZATION %I', svc, rolename);
    EXECUTE format('REVOKE ALL ON SCHEMA %I FROM PUBLIC', svc);
    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM PUBLIC', svc);
    EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM PUBLIC', svc);
    EXECUTE format('CREATE TABLE IF NOT EXISTS %I.internal_request_nonce (caller text NOT NULL, nonce text NOT NULL, received_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (caller,nonce))', svc);
    EXECUTE format('CREATE TABLE IF NOT EXISTS %I.event_outbox (id uuid PRIMARY KEY, event_type text NOT NULL, payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), published_at timestamptz, attempts integer NOT NULL DEFAULT 0)', svc);
    EXECUTE format('CREATE TABLE IF NOT EXISTS %I.event_inbox (id uuid PRIMARY KEY, event_type text NOT NULL, received_at timestamptz NOT NULL DEFAULT now())', svc);
    EXECUTE format('ALTER TABLE %I.internal_request_nonce OWNER TO %I', svc, rolename);
    EXECUTE format('ALTER TABLE %I.event_outbox OWNER TO %I', svc, rolename);
    EXECUTE format('ALTER TABLE %I.event_inbox OWNER TO %I', svc, rolename);
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', svc, runtime);
    IF svc = 'finance' THEN
      -- Replace broad/default grants defensively, including if this file was applied by an older draft.
      EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM %I', svc, runtime);
      EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM %I', svc, runtime);
      EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA %I FROM PUBLIC', svc);
      EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL ON TABLES FROM %I',
                     rolename, svc, runtime);
      EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL ON SEQUENCES FROM %I',
                     rolename, svc, runtime);
      EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC',
                     rolename, svc);

      -- Every Finance model is read/insert-only by default. Existing objects receive the same repair as future ones.
      EXECUTE format('GRANT SELECT, INSERT ON TABLE %I.internal_request_nonce TO %I', svc, runtime);
      EXECUTE format('GRANT SELECT, INSERT, UPDATE (payload, published_at, attempts) ON TABLE %I.event_outbox TO %I',
                     svc, runtime);
      EXECUTE format('GRANT SELECT, INSERT ON TABLE %I.event_inbox TO %I', svc, runtime);
      FOR relation IN
        SELECT c.oid::regclass
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = svc AND c.relkind IN ('r', 'p') AND c.relname LIKE 'service\_%' ESCAPE '\'
      LOOP
        EXECUTE format('GRANT SELECT, INSERT ON TABLE %s TO %I', relation, runtime);
      END LOOP;
      EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA %I TO %I', svc, runtime);
      EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT SELECT, INSERT ON TABLES TO %I',
                     rolename, svc, runtime);
      EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT USAGE, SELECT ON SEQUENCES TO %I',
                     rolename, svc, runtime);

      -- Explicit mutable columns in the code that currently exists. Append-only journal/evidence and immutable setup
      -- tables receive no UPDATE; PostgreSQL book-chain serialization uses a transaction advisory lock instead.
      IF to_regclass(format('%I.%I', svc, 'service_period')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (state, closed_at) ON TABLE %I.service_period TO %I', svc, runtime);
      END IF;
      IF to_regclass(format('%I.%I', svc, 'service_balanceprojection')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (balance_minor, as_of_seq) ON TABLE %I.service_balanceprojection TO %I',
                       svc, runtime);
      END IF;
      IF to_regclass(format('%I.%I', svc, 'service_payment')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (state, version, journal_id, failure_code, settled_at) ON TABLE %I.service_payment TO %I',
                       svc, runtime);
      END IF;
      IF to_regclass(format('%I.%I', svc, 'service_paymentfact')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (published_at) ON TABLE %I.service_paymentfact TO %I', svc, runtime);
      END IF;
      -- Issue 319: a refund's outcome columns, a refund ticket's `open` flag and a refund fact's `published_at`.
      -- Migration 0012 triggers still refuse every other change, and a terminal refund never changes again.
      IF to_regclass(format('%I.%I', svc, 'service_refund')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (state, version, journal_id, failure_class, settled_at) ON TABLE %I.service_refund TO %I',
                       svc, runtime);
      END IF;
      IF to_regclass(format('%I.%I', svc, 'service_refundticket')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (open) ON TABLE %I.service_refundticket TO %I', svc, runtime);
      END IF;
      IF to_regclass(format('%I.%I', svc, 'service_refundfact')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (published_at) ON TABLE %I.service_refundfact TO %I', svc, runtime);
      END IF;
      IF to_regclass(format('%I.%I', svc, 'service_revenuerecord')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (state) ON TABLE %I.service_revenuerecord TO %I', svc, runtime);
      END IF;
      IF to_regclass(format('%I.%I', svc, 'service_sharingpolicyversion')) IS NOT NULL THEN
        EXECUTE format('GRANT UPDATE (status, approver_id, independent_evidence_ref, effective_from, effective_until, approved_at) '
                       'ON TABLE %I.service_sharingpolicyversion TO %I', svc, runtime);
      END IF;
      EXECUTE format('GRANT DELETE ON TABLE %I.internal_request_nonce TO %I', svc, runtime);
      -- D-05 (local control test, 20 December 2026): readiness (staging_runtime/health.py) refuses to report ready
      -- while a migration is pending, which needs a READ of the migration history. SELECT only: the runtime can
      -- neither write nor delete history rows, so it still cannot hide or fake a migration.
      IF to_regclass(format('%I.%I', svc, 'django_migrations')) IS NOT NULL THEN
        EXECUTE format('GRANT SELECT ON TABLE %I.django_migrations TO %I', svc, runtime);
      END IF;
    ELSE
      -- Existing services retain their reviewed broad DML contract.
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO %I', svc, runtime);
      EXECUTE format('GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA %I TO %I', svc, runtime);
      EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
                     rolename, svc, runtime);
      EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO %I',
                     rolename, svc, runtime);
    END IF;
  END LOOP;
  -- D-02: the privileged console's own schema, with the same two-role model. `kolovibe_web` owns `web` and its
  -- tables (the console migration job's login is its only member and connects with
  -- KOLOVIBE_WEB_DB_MIGRATION_ROLE=kolovibe_web); `kolovibe_web_rt` reads and writes the console's tables
  -- (sessions, encrypted credentials, migration history) and is the only role granted to the runtime login
  -- kolovibe_web_app. The console has no event outbox, inbox or internal request nonces.
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kolovibe_web') THEN
    CREATE ROLE kolovibe_web NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kolovibe_web_rt') THEN
    CREATE ROLE kolovibe_web_rt NOLOGIN;
  END IF;
  CREATE SCHEMA IF NOT EXISTS web AUTHORIZATION kolovibe_web;
  REVOKE ALL ON SCHEMA web FROM PUBLIC;
  REVOKE ALL ON ALL TABLES IN SCHEMA web FROM PUBLIC;
  REVOKE ALL ON ALL SEQUENCES IN SCHEMA web FROM PUBLIC;
  GRANT USAGE ON SCHEMA web TO kolovibe_web_rt;
  GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA web TO kolovibe_web_rt;
  GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA web TO kolovibe_web_rt;
  ALTER DEFAULT PRIVILEGES FOR ROLE kolovibe_web IN SCHEMA web
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO kolovibe_web_rt;
  ALTER DEFAULT PRIVILEGES FOR ROLE kolovibe_web IN SCHEMA web GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO kolovibe_web_rt;
END $do$;
-- DBA must provision distinct LOGIN roles: one RUNTIME login per service granted exactly
-- kolovibe_<service>_rt, and one MIGRATION login per service granted exactly kolovibe_<service>. The console's are
-- kolovibe_web_app (granted kolovibe_web_rt) and kolovibe_web_migrator (granted kolovibe_web).
-- Revoke database CREATE and cross-service privileges from PUBLIC/other principals before
-- production use. For a database whose tables are already owned by a login, see
-- r01_ownership_remediation.sql (reviewed, not executed by any automation).
