# P9-F4: provider-neutral sandbox payment contract and reconciliation

**Issue:** [#315](https://github.com/Markcino/KoloVibe/issues/315)
**Status:** Development implementation and local evidence complete; not deployed or accepted.
**Scope:** Finance only. No Gateway, Events, Advertising or Identity contract changed.

## Delivered slice

- A provider-neutral Finance boundary for payment submission, server-verified terminal outcomes and one-day
  reconciliation input.
- The deterministic sandbox adapter is the only loadable adapter. Every other name fails unavailable, and the
  database still permits only `sandbox`.
- The existing `sandbox_payment_outcome` command now records an explicit submission and terminal outcome before it
  changes the payment. Its successful path retains the existing idempotency key and posts at most one journal.
- Webhook processing exists as an un-routed Finance boundary for a future approved adapter. Signature verification is
  adapter-owned over raw bytes; the verified event must equal a server-side `retrieve`; event replay and payload
  conflicts are recorded fail closed. The sandbox itself has no webhook key or webhook transport.
- `reconcile_sandbox_payments <YYYY-MM-DD> <statement.json>` consumes an independently supplied, strict sandbox
  statement. It never derives the statement from accepted Finance outcomes. UTC settlement day comes from each
  provider line and is checked against the requested completed day; submission day is not used to classify a
  settlement, so a submission before midnight and outcome after midnight appears in exactly one day.
- Immutable `matching`, `unmatched` and `exception` records never repair state or post a journal. Matching verifies
  the accepted outcome, payment state/time/reason, and the actual journal book, kind, template, policy hash,
  idempotency key, source reference, period, postings, currency and amounts.
- Only completed UTC days are accepted. Identical statement bytes are an idempotent replay; changed bytes create a
  numbered immutable correction revision with a `supersedes` link. Current and future days create no run.
- New submission, outcome, webhook-receipt and reconciliation tables are append-only on SQLite and PostgreSQL.

No provider, fee, currency, amount, credential, webhook key, production route, live adapter or deployment behavior was
selected by this slice.

## Focused evidence

- Finance suite: **143 run, OK, 1 skipped**.
- Finance PostgreSQL script: **10 run, OK**, including migrations 0008/0009, update and delete refusal for every new
  append-only table, and round-trip preservation of the provider-record guards.
- `manage.py makemigrations --check --dry-run`: no changes.
- Provider tests cover deterministic submission, duplicate and contradictory terminal outcomes, repeated failure
  reason and timestamp comparison, pre-submission/future clock refusal, mismatched amount/currency/reference, bad
  signatures, authoritative retrieve disagreement, signed replay, cross-midnight settlement, independent statement
  validation, identical duplicate statement lines, all reconciliation result states, correction revisions, actual
  journal-contract checks and absence of duplicate journals.

## Remaining gates

Provider selection, provider protocol review, credentials, production webhook routing and live activation remain
blocked on owner decisions and external review. This record is local development evidence only.
