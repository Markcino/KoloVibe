# P9-F0 and P9-F1 results: Finance service shell and sandbox ledger core

**Status: Development complete for the backend ledger core. Not deployed, not accepted. No money moves.** 2 December 2026, from `main` at `87b399a`.

**Authority:**
- The owner's accelerated development authorization of 2 December 2026, which covers the sandbox ledger with simulators only (DEC-P2-25).
- DR-FIN-01/02, DR-FIN-03 (structure), DR-FIN-06 and DR-FIN-07, as approved in the FIN owner-decision record.
- External assurance item EA-01: "None for sandbox ledger build and tests."

DEC-P2-17 also asks for an independent accounting review "before Finance implementation". The later DEC-P2-25 and EA-01 make that review a release gate. It is still mandatory and **not satisfied**. This slice builds only the mechanism: it contains no chart of accounts, posting template, rate, share, rounding mode, tax or FX value. The independent accounting review (DR-FIN-04) must sign off the chart, templates and every policy before any of them is used.

## What was built

| Area | Change |
| --- | --- |
| New service `services/finance` | Fail-closed settings, shared service identity (`gateway` may call `/internal/probe` only), health. **No business route**: the ledger has no HTTP surface yet |
| Data (`0001_initial`, `0002_internal_nonce`, `0003_append_only_ledger`) | `Currency`, `Book` (the database permits `sandbox` only, DR-FIN-07), `Account`, `Period`, `Journal` (gap-free `seq`, `prev_hash`/`hash` chain, unique idempotency key per book, unique `reverses`), `Posting` (positive integer minor units, explicit side), `BalanceProjection` (non-authoritative) |
| Append-only in the database | Triggers refuse UPDATE and DELETE on journals and postings (SQLite and PostgreSQL). PostgreSQL also has deferred constraint triggers that refuse, at commit, a journal with fewer than two postings or one that does not balance per currency |
| `ledger.py` | `post` checks four things atomically under a book lock: book membership, side, amount, and balance per currency. It also checks the period is not closed, applies the idempotency key once (a same-content replay returns the original journal; different content is refused), extends the hash chain and updates the projection. `reverse` writes the exact contra once, and a reversal cannot itself be reversed. Periods go `open → closing → closed` and never reopen or overlap |
| `money.py` | Decimal strings to and from integer minor units. Floats, signs, exponents and extra precision are refused; nothing is rounded, because the rounding mode is unapproved |
| `policy.py` | The currency list and exponents come only from `KOLOVIBE_FINANCE_POLICY_FILE` and fail closed. An exponent cannot change once a currency exists |
| Verifier | `verify.py` and `manage.py verify_ledger` recompute each book's sequence, chain, content digest and hash, the balance of each journal, the currency of each posting, each reversal's exactness, and each projection against the posting sums. Output carries ids only, never amounts |
| Wiring | Structure check, local launcher (policy file), service-identity lists in every service, staging runtime and capability table (Finance carries none), cluster table, CI loop |

## Invariants covered by tests

INV-01, INV-02, INV-03, INV-04, INV-05 (an AST scan; the verbatim service-identity copies are excluded), INV-07 (journal idempotency), INV-08, INV-09, INV-19 (a scan for any Points reference), INV-20 (no live book), and INV-21 for the journal chain.

## Held back, with the reason

| Item | Why |
| --- | --- |
| Chart of accounts and posting templates T1 to T11 | They need the independent accountant's sign-off (DR-FIN-04, EA-01). Tests use clearly labelled fixture accounts |
| Business-event inbox, revenue records, reconciliation (F2) | They need DR-FIN-10 to 12, 20 and 30, and signed producer events |
| Policy versions and approvals, allocation, holds (F3) | They need DR-FIN-04 and 05 and the step-up proofs |
| Period close approval | The approval binding arrives with F3 (DR-FIN-05). `advance_period` exists but no actor can call it yet |
| Audit producer registration | No actor-facing operation exists yet. It is registered with the first one |
| External digest anchor (DR-FIN-08), INSERT-only runtime role (DR-EV-06 model) | These are deployment decisions and tasks |
| PostgreSQL run of the deferred balance triggers | Not run here because PostgreSQL won't start in this container. CI's PostgreSQL job does not cover Finance yet, so this stays NOT RUN. *Update, 3 December 2026 (#313):* the first PostgreSQL run showed that migration 0003 could not apply there, and that `finance_check_journal()` failed on every journal insert. Both were fixed in place (Finance was never deployed), and `scripts/test_finance_postgres.py` now runs in CI's PostgreSQL step |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/finance` (money, ledger, guards, tampering through a trigger bypass, verifier command, migrations round trip, service identity, signing keys, health) | 52 run, PASS, 1 skipped (inherited) |
| `tests.test_service_identity` in all twelve services | PASS |
| `python -m unittest discover -s scripts` | 675 run, PASS, 4 skipped (pre-existing) |
| `scripts/check_structure.py` | "Structure OK: 12 services" |
| `makemigrations --check` for finance | No changes |
| Bandit on `services/finance/service` | No findings |

Nothing is deployed, no provider is contacted, and no live book can be created.
