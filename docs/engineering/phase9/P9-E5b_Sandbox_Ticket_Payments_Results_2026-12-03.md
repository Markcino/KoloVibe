# E5b results: sandbox ticket payments in Finance

**Status: Partial.** Finance's payment intent for an Events order, the Events pricing-snapshot read, the sandbox payment simulator, the journal on success and the outcome facts are development complete in the Finance and Events backends. Two things are **Missing** (E5c): sending the outcome facts to Events, and ticket issuance. Also Missing: the buyer-facing payment routes (`/orders/{id}/payment` and `/me/payments`) and Events asking for the intent when an order is created. Nothing calls the intent endpoint in a running system yet. No real provider, card or bank exists. Nothing is deployed or accepted. 3 December 2026, from `main` after #370.

**Authority:**
- The owner's choice of "Finance owns payment (DEC-P2-24)" on 3 December 2026: "Events makes the order and asks Finance to collect. Finance's sandbox simulator settles and posts the journal, then Events issues tickets. The sale route from #369 is removed."
- DEC-P2-24 and the catalogue's `transport.finance_to_events_outcomes`: Finance is the sole monetary authority.
- DEC-P2-25 (sandbox development).

**Not satisfied:**
- The accounting review (DEC-P2-17, DR-FIN-04, DR-FIN-11, DR-FIN-12) of the chart and of the template `finance.ticket_payment_succeeded.v1`.
- The DR-EV-21 fee values, in Finance's copy of the policy.

Without them every intent answers `503 policy_unavailable` and no payment can succeed.

## What was built

| Area | Change |
| --- | --- |
| Finance data (`0005_sandbox_payments`) | `Payment`: one per order. It stores the buyer, event and organizer ids, the amount split into organizer payable and platform fee, the fee policy id, the snapshot digest, state (`created`, `succeeded`, `failed`), version, expiry, the journal and a failure code. Database checks hold three rules: the provider is `sandbox` only, amount equals payable plus fee, and a journal exists exactly when the payment succeeded. `PaymentFact` is the outbox of outcome facts, one per payment version. The unused business-event inbox table (#369, never deployed, no rows) is dropped with its triggers |
| Finance endpoint | `POST /internal/finance/payment-intents` (DOC-205 `p2_post_internal_finance_payment_intents`). Only a signed `events` caller can reach it, and the route from #369 is gone |
| Snapshot check | Finance reads `/internal/events/order-pricing/{order}` from Events over the signed channel. It checks the order, buyer, event, digest and currency. It then recomputes gross, organizer payable and platform fee from `ticket_fee_policies[fee_policy_id]` in its own policy file, and refuses any total that differs (`409 pricing_mismatch`). An unreachable or malformed snapshot answers `503`, never a guess |
| Exactly once | The same request again answers the same payment (200). A different request for the same order gets `409 intent_conflict`, and a lost race answers with the winner |
| Simulator | `manage.py sandbox_payment_outcome <payment> succeeded\|failed [--reason-code]` is the only way a payment settles. Success posts one journal from the reviewed template `finance.ticket_payment_succeeded.v1`, under idempotency key `payment:<id>`, with amounts `gross`, `organizer_payable` and `platform_fee`. It also records `kolovibe.finance.payment.succeeded.v1` in the same transaction. Failure records `payment.failed.v1` with its reason code and posts nothing. A payment settles once: repeating the same outcome does nothing, and a different outcome gets `payment_settled` |
| Posting templates | The template mechanism from #369 moves to `service/posting.py` and is reused here (fail closed for the template, book and account) |
| Events | `GET /internal/events/order-pricing/{order}` (DOC-205 `p2_get_events_p2orderpricingsnapshot`) serves the frozen snapshot to the `finance` caller only. It holds ids, quantities, unit prices and policy ids, and never contact details. Events `CALLER_PATHS` allows `finance` only on this route |
| Contracts | 2 DOC-205 operations move from `planned` to `local`. The service-identity drift test records both new caller policies |

## Gaps and limits

| Item | Status |
| --- | --- |
| Delivering `PaymentFact` rows to Events (signed domain-v1 over RabbitMQ) and the Events inbox | Missing (E5c). Facts are recorded but not sent |
| Ticket issuance on `payment.succeeded`; late success goes to `exception` and starts a refund | Missing (E5c) |
| Events asking for the intent when an order is created; the buyer payment start route; `/me/payments` | Missing (E5b follow-up). The buyer-facing route needs a Finance route on the Gateway |
| Two copies of the fee formula (Events prices, Finance verifies) | By design: DEC-P2-24 makes Finance resolve the money itself. A mismatch is refused, never reconciled silently |
| `PaymentFact` publication worker and broker permissions | Missing. Broker permissions need an approved operations plan |
| Free orders | Refused by Events (E5a) |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/finance` (18 new tests in `test_payments.py`, covering: a verified intent with Finance's own split, replay and conflict, a lost race, database checks, 7 snapshot mismatches, 6 unreadable snapshots, 5 fail-closed fee policies, free lines with an organizer-borne fee, 14 malformed requests, the caller allowlist end to end, the removed route, a balanced journal plus one fact, settling once, failure with no journal, a missing template and a closed period, an unbalanced template, the simulator command, and rounding. The 17 inbox tests went with the inbox) | 70 run, PASS, 1 skipped (pre-existing) |
| `services/events` (2 new tests: Finance-only snapshot read, caller policy) | 172 run, PASS, 1 skipped (inherited) |
| `python -m unittest discover -s scripts` (identity drift with both new policies; the Finance fact-reader contract now accepts `local`) | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check` (Finance, Events), the migration round trip 0003 → 0005 → 0004 → 0005 on SQLite, `check_structure.py`, openapi-spec-validator, Bandit, Ruff on the new files | Clean |

Not run: PostgreSQL (triggers, row locks), a real signed Finance-to-Events call, staging. Nothing is deployed.
