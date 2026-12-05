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
- `reconcile_sandbox_payments <YYYY-MM-DD>` creates immutable `matching`, `unmatched` and `exception` records. It
  never repairs state or posts a journal. Repeated identical input is a no-op; changed input for the same sandbox day
  is refused.
- New submission, outcome, webhook-receipt and reconciliation tables are append-only on SQLite and PostgreSQL.

No provider, fee, currency, amount, credential, webhook key, production route, live adapter or deployment behavior was
selected by this slice.

## Focused evidence

- Finance suite: **139 run, OK, 1 skipped**.
- Finance PostgreSQL script: **9 run, OK**, including migration 0008 and round-trip preservation of the provider
  record append-only triggers.
- `manage.py makemigrations --check --dry-run`: no changes.
- Provider tests cover deterministic submission, duplicate and contradictory terminal outcomes, mismatched amount,
  currency and reference, bad signatures, authoritative retrieve disagreement, signed replay, all reconciliation
  result states, changed daily input refusal, and absence of duplicate journals.

## Remaining gates

Provider selection, provider protocol review, credentials, production webhook routing and live activation remain
blocked on owner decisions and external review. This record is local development evidence only.
