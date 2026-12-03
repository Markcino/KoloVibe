# F3a results: revenue records and creator-pool allocation from a Points snapshot (#314, slice 1)

**Status: Partial.** The domain core is development complete in the Finance backend: revenue records from signed producer events, finalized Points snapshots as verified weights, revenue-sharing policy versions with no defaults, and a deterministic, idempotent allocation engine. No real run can be computed yet, by design. Approval of a policy version fails closed (no Finance grants or step-up). The engine also refuses every run on its own, because the allocation period and ledger cut-off (DR-FIN-13) and the payee-eligibility snapshot (DR-FIN-16) do not exist. And no code path reconciles a revenue record yet (recognition rule DR-FIN-12 is open). Nothing calls the inbox in a running system (no RabbitMQ consumer), nothing is posted to the ledger, and nothing is deployed or accepted. 3 December 2026, from `main` at `caf2fa0`.

**Authority:**
- Decision J and ADR-FIN-001: allocation uses a finalized, immutable eligible-Points snapshot as a relative weight in an approved pool funded only from reconciled collected revenue. This supersedes the "never Points" basis in DR-FIN-15 and the original INV-19 wording.
- DEC-P2-05: creator 40%, platform 60% as configurable sandbox values (provisional owner direction).
- DEC-P2-17: largest-remainder allocation, exact integer minor units, separate currency pools, append-only runs, nothing guessed for tax, reserve, FX or recognition.
- FIN accounting design 5.1 to 5.3; FN-R-009, FN-R-020, FN-R-021, FN-R-030 to FN-R-034, FN-R-040.

**Not satisfied:** independent accounting review (DR-FIN-04, AC-04, AC-05); the recognition and shareability rules (DR-FIN-11, DR-FIN-12); pool formation, net revenue, reserve, tax, FX, holds and minimum allocation (DR-FIN-14, DR-FIN-17, DR-FIN-18); the pool rounding mode (`rounding_mode: null` in the provisional policy); Finance grants and Identity step-up (DR-FIN-06, DR-FIN-41).

## What was built

| Area | Change |
| --- | --- |
| Signing | `service/event_signing.py`, the identical shared copy (a Finance test checks it equals Identity's) |
| Inbox (`service/inbox.py`) | `receive(event_id, event_type, envelope, signature)` accepts a signed domain-v1 message only through `verify_domain`, addressed to `finance`, from the one allowed producer: `advertising` for `kolovibe.advertising.invoice.issued.v1`, `points` for `kolovibe.points.eligible_snapshot.finalized.v1`. The inbox row and its effect commit together, unique per (producer, event id). Replay answers `replayed`; a new event restating a known fact answers `duplicate`; any changed restatement is an `EventConflict` and writes nothing |
| Revenue records | An invoice creates one `RevenueRecord` (`direct_advertising`, chart 4200), unique per (producer, `invoice:<id>`), state `recorded`. The amount is exact: an amount finer than the currency, zero, negative or in an unapproved currency is refused, never rounded. No journal is posted (recognition is DR-FIN-12) |
| Points snapshots (`service/snapshots.py`) | The signed event records the snapshot id, period, rule version and hash. Rows (`account_id`, `eligible_points`) load once, only when they reproduce the signed hash. Points are weights: no money field, rate or conversion exists |
| Policy versions (`service/sharing_policy.py`) | Eleven required parameters, no defaults. Approval needs a submitted version, an approver other than the author, an independent-evidence reference, a future effective date and every parameter non-null, then the approver's Finance grant under step-up. That last check always refuses today (`approver_authority_unavailable`). Net revenue, reserve, tax, FX, holds and minimum allocation accept only an explicit `not_applicable` with a justification code; anything else is `parameter_unsupported` until the rule is approved and built. Only `sandbox_fixture` versions can exist. One version is in force at a time: approval supersedes the approved version, which applies until the new start (`effective_until`), and a new start must be later than the replaced one (`effective_overlap`); the engine refuses any version not in force (`policy_not_in_force`) |
| Allocation engine (`service/allocation.py`) | Per currency: revenue R from reconciled, shareable, unallocated records; creator pool = R x creator bps / 10000, rounded once in the policy's own mode; platform share is the complement; shares by largest remainder, ties by ascending account id. Every input is hashed (`inputs_hash`, `run_hash`); `recompute_hash` reproduces a stored run. One run per idempotency key; a record enters one run. Refusals: `policy_not_approved`, `policy_not_effective`, `policy_not_in_force`, `parameter_not_approved`, `snapshot_not_verified`, `period_cutoff_undecided`, `eligibility_snapshot_unavailable` (always, today), `revenue_not_shareable`, `currency_mismatch`, `revenue_out_of_range`, `no_revenue`, `zero_eligible_weight` and others |
| Data (`0006_revenue_records_and_allocation`) | Ten tables. Inbox events, snapshots, rows, loads, runs, lines and run-revenue links are append-only; revenue records and policy versions cannot be deleted, and their monetary and identifying columns (a policy's parameters, hash, author) never change. A revenue record's state moves only one step forward. A policy's status moves only draft, submitted, approved, superseded; once approved its approval columns never change, superseding sets only `effective_until`, and a superseded version is final. At most one version is approved. Database checks: positive revenue amounts, approved-version separation of duties, run conservation, line arithmetic |
| INV-19 scan | Narrowed to Decision J: only `models.py`, `inbox.py`, `snapshots.py` and `allocation.py` may name the snapshot; ledger, posting, payment, fee, money and policy code may not, and no module imports Points code. A second scan refuses any points-to-money identifier anywhere in Finance |
| Shared helper | The rounding division moves from `fees.py` to `money.divide` and is reused by both |

## Open decisions (recorded, not invented)

| Item | Owner input needed |
| --- | --- |
| Pool rounding mode | `rounding_mode` (DEC-P2-17, AC-04). The engine accepts only `half_up`, `half_even` or `down`, from the policy |
| Net revenue, reserve, tax, FX, holds, minimum allocation | DR-FIN-14, 17, 18; the provisional policy keeps them `null` |
| Shareable classes and recognition | DR-FIN-11, DR-FIN-12. Whether an advertising invoice is shareable, and when it is recognized |
| Points snapshot read contract | Points' `/internal/points/eligible-snapshots/{id}` is not in DOC-205 or built. Finance's proposed row digest (`snapshots.row_digest`) must be agreed with Points (integration owner) |
| Allocation period and ledger cut-off | DR-FIN-13. A run records the snapshot's period id; mapping to a Finance ledger period and a ledger cut-off is open |
| Payee financial eligibility snapshot | DR-FIN-16. Not part of a run yet |
| Policy approval authority | DR-FIN-06, DR-FIN-41 grants and step-up |

## Gaps and limits

| Item | Status |
| --- | --- |
| RabbitMQ consumer (`kolovibe.finance.domain_event.v1`, queue `kolovibe.finance`) calling `inbox.receive` | Missing. Needs broker grants; Finance is not in `scripts/test_event_signing.py` SERVICES (integration owner) |
| Recognition, collection and reconciliation of revenue records | Missing (F2 follow-up) |
| Run review, two-person approval and the T5 journal | Missing (F3 follow-up) |
| Console and API surfaces | None added; DOC-205 unchanged |

## Tests run

| Suite | Result |
| --- | --- |
| `services/finance` on SQLite, as CI runs it (`makemigrations --check`, then `manage.py test tests`): 48 new tests in `test_revenue_inbox.py` and `test_allocation.py`, 8 of them added for the independent review of PR #377 | 118 run, PASS, 1 skipped (pre-existing) |
| The same suite on a disposable TLS PostgreSQL 14.15 (local only, not in CI; 0003 patched only in a scratch copy, never in the repository) | The 48 new tests PASS, including every new trigger. Migration 0003 does not apply on PostgreSQL as merged (psycopg reads the `%` in its `RAISE` as a placeholder); with that worked around locally, 13 pre-existing ledger, payment and verifier tests fail on `finance_check_journal()` (`record "new" has no field "journal_id"`). Both are pre-existing P5-01 (#313) defects, reported and not fixed here |
| Bandit on the new modules | Clean |

Not run: Ruff (not installed locally), staging, a real broker delivery. Nothing is deployed.
