# P7-E6a results: ticket issuance, signed QR credentials and online check-in

**Status: Partial.** The Events backend now applies verified Finance payment facts, issues tickets, signs QR credentials and checks tickets in online. This is development complete in the Events backend only. Nothing calls it in a running system: Finance does not publish its facts yet, Events has no RabbitMQ worker, and the Gateway has no ticket or check-in routes. No money moves. Nothing is deployed or accepted. 3 December 2026, from `main` after #374. Issue #320.

**Authority:**
- DEC-P2-24 and the catalogue's `transport.finance_to_events_outcomes`. Finance is the only monetary authority, and a ticket is issued only from a verified `payment.succeeded` fact.
- The owner's choice "Finance owns payment (DEC-P2-24)" of 3 December 2026.
- DEC-P2-25 (sandbox development).
- DOC-205: the ticket and order lifecycles, and the planned ticket, credential, check-in-staff, check-in and summary operations.

**Not decided:** the work follows these recommendations, but none of them is recorded as an owner decision.
- DR-EV-40: credential design.
- DR-EV-41: no transfer.
- DR-EV-43: what a scan shows.

Two decisions are added to the Events decision register in this change:
- DR-EV-44: custody and rotation of the credential keys.
- DR-EV-45: the check-in window.

Both fail closed with 503.

## What was built

| Area | Change |
| --- | --- |
| Data (`0010_tickets_and_checkin`, additive) | **`FinanceFact`:** the Events inbox. It holds one row per producer and event id, with the type, payment, version, body digest, order and outcome, and never stores the envelope. **`Ticket`:** one row per unit with order, event, type, buyer account, sequence, state, version, credential version and admission time, gate and scanner. **`CheckinAssignment`** and the append-only **`CheckinAttempt`**. **`Order.paid_at`**. |
| Database checks | The database refuses each of these: a second ticket for the same `(order, sequence)`; a paid order without a payment id and paid time; an admitted ticket without its time and scanner; a duplicate inbox event id; more than one active assignment per event and account. The existing check that held plus sold stays within the total still applies. |
| Fact consumer (`finance_facts.receive`) | The first step verifies the signature with the shared `event_signing.verify_domain`. The producer must be `finance` and the audience `events`. The consumer then checks the data against the catalogue schema exactly, claims the inbox row, and applies the effect in one transaction. The lock order is the one every inventory path uses: ticket types in id order, then the hold, then the order. |
| Issuance | A success for a pending order with an active hold, settled before the hold ended, does four things at once: held units become sold, one ticket is issued per unit, the hold becomes `converted`, and the order becomes `paid` with its payment id. |
| Late, closed and contradictory facts | All of these move the order to `exception` and issue no tickets: a late success, a success for a cancelled or completed event, an amount or currency mismatch, and a success that contradicts the payment's earlier fact. Any hold still active on these paths ends at once (expired), under the same lock order, so its stock goes back immediately rather than at the sweep. Inventory is never reacquired. A stale version is ignored. A failure is recorded, and a failure after an applied success is contradictory. |
| Credentials (`credentials.py`) | The format is `kvt1.<ticket>.<event>.<credential version>.<key id>.<HMAC-SHA256>`, which holds identifiers only. The key comes from a deployment file and several keys can overlap. Without the file, no credential is shown or checked. |
| Buyer operations (3) | `ticket_list`, `ticket_get` and `ticket_credential`, on the buyer's own tickets only (DOC-205 P2TicketView and P2Credential). A credential expires at the event's end plus the closing window. A revoked or refunded ticket, or a ticket whose order is in `exception`, gets `409 ticket_not_valid`. Ticket details come only from the event's approved revision, never from unreviewed content; without one a read answers 503 and a scan `not_open`. |
| Team operations (2) | `checkin_staff_assign` and `checkin_staff_remove`, for owners and managers. Only an active `checkin` member can be assigned (`409 not_checkin_member`). Removing an assignment applies to the next scan. |
| Check-in operations (2) | `checkin` and `checkin_summary`. Owners and managers can use them, and so can a `checkin` member assigned to the event. Anyone else gets 404 from a dispatcher pre-gate, before the body, the idempotency key or a stored replay is looked at. Inside the transaction the entitlement is checked again with the membership and assignment rows locked, so a removal and a scan are ordered: whichever commits first decides. |
| Audit | `events.checkin_staff_assigned`, `events.checkin_staff_removed`, `events.checkin_admitted` and `events.checkin_refused` are added to the Audit allowlist and to the catalogue. |
| Engineering budget | `checkin`: 600 scans an hour per scanner account. This is the same starting value as `read` and `review`. It is a security default, not a measured value. |

## Rules enforced

1. **Only Finance issues tickets.**
   - The consumer rejects these messages as terminal (`UnverifiedEvent`) and changes nothing: unsigned, forged, tampered, wrong audience, wrong producer, unknown key, unknown type, or data that does not match the schema exactly.
   - No client call can issue a ticket.
2. **Exactly once.**
   - A redelivered event id is a no-op.
   - The same id with a different body is an integrity conflict and is never applied.
   - A new fact for a payment that was already applied returns `already_applied`.
   - The unique `(order, sequence)` constraint backs this up.
3. **No overselling.** Issuance converts units that are already held under the ticket-type row locks, and the database's no-oversell check still applies.
4. **Late or contradictory facts never sell.** If the hold ended, the order was cancelled, Finance settled after the hold's end, or the event is closed, the order goes to `exception`. Inventory is returned or stays returned. The refund itself is issue #319.
5. **Credentials.**
   - A credential is signed and versioned, and holds no personal data.
   - Raising `credential_version` invalidates earlier credentials at once.
   - A retired key stops verifying.
6. **Check-in** runs as one transaction under the ticket row lock.
   - The first valid scan admits. Every later scan answers `already_admitted` with the first admission's time and gate.
   - Results: `invalid` for a forged, altered or superseded credential; `wrong_event`; `revoked`; `refunded`; and `not_open`. `not_open` covers four cases: outside the window, an event that is not published or approved, a suspended or closed organizer, and a missing policy, which answers 503.
   - An order in `exception` refuses admission with `revoked` until reconciliation.
   - An idempotent retry replays the answer and records no second scan.
   - Every scan is recorded and audited, with ids and codes only.
7. **Privacy.**
   - A scan answer holds the result, plus the admission time and gate when the ticket was admitted. It never holds the buyer, order or ticket.
   - The summary holds counts only.
   - The organizer team cannot read tickets.

## Gaps and limits

| Item | Status |
| --- | --- |
| Finance publishing `PaymentFact` rows to Events (signed domain-v1 over RabbitMQ) and the Events worker for `kolovibe.events.domain_event.v1` | Missing. Needs a Finance publisher, Events broker and delivery-policy code, and broker grants under an approved operations plan (#305, #311). The catalogue routes stay `planned`. |
| Gateway routes for the 7 operations, and moving them from `planned` to `local` in DOC-205 | Missing. The DOC-205 entries are unchanged and stay `planned`. |
| Refund for a late success (the order is in `exception`), revocation on event cancellation (EV-R-016), and refunds and disputes | Missing (#319). Check-in already refuses `revoked` and `refunded` tickets. |
| `kolovibe.events.ticket.issued.v1` notification fact | Missing (needs an Events outbox). |
| EV-R-076 says a scan shows the ticket type, but DOC-205 `P2CheckinResult` has no field for it | Contract question for the integration owner. Not added. |
| Admission while the event is `approved` (unpublished after sales), and refusal while the organizer is suspended | These follow existing state semantics and need owner confirmation. |
| Free tickets (DR-EV-31) | Still refused at order creation (E5a). |
| `CheckinAttempt` is append-only in code only | A PostgreSQL trigger is not added. |
| Events in the shared PostgreSQL fixture (`schema_isolation.sql` roles) and CI wiring of `scripts/test_events_postgres.py` | Missing (infrastructure and CI belong to the integration owner). The script starts its own cluster with a single owner login. It needs what `test_business_postgres.py` needs in CI: `initdb`, `pg_ctl` and `openssl` on PATH (`export PATH="$(pg_config --bindir):$PATH"`), the locked requirements-dev.txt packages and an unprivileged user. Run it as `python scripts/test_events_postgres.py`. Under plain `unittest discover -s scripts` its 9 tests are collected and reported as SKIPPED. |

## Tests run (local)

| Suite | Result |
| --- | --- |
| `services/events`, the CI command (`makemigrations --check --dry-run`, then `manage.py test tests`) | 209 run, PASS, 1 skipped (inherited), run twice. 37 tests are new: 19 in `test_finance_facts.py` and 18 in `test_tickets_checkin.py`. The authorization matrix covers all 69 operations. |
| `services/audit` | 57 run, PASS, 1 skipped (pre-existing) |
| `scripts/test_events_postgres.py` (disposable TLS PostgreSQL) | 9 run, PASS, run twice (about 55 to 60 seconds each). Every race repeats `KOLOVIBE_EVENTS_PG_ROUNDS` times (default 20), with the final state asserted after each round. The races: 6 deliveries of one fact (1 applied, 5 duplicate); 4 distinct facts for one payment (one issuance); a stale fact against a newer one; success against failure (never both, and the hold never left active); a fact against a buyer cancel; a fact against hold expiry (`expire_due`); an assignment removal against that member's scan (an admission is always ordered before the removal); and 6 scans of one credential (1 admitted, 5 `already_admitted` with the same time and gate). In both runs both outcomes of each two-sided race were observed (fact against cancel, fact against expiry, removal against scan); rounds alternate a 0 to 16 ms start delay between the two sides so that each side wins sometimes. This is local evidence only until CI runs it. |
| `python -m unittest discover -s scripts -p 'test_*.py'` | 675 run, PASS, 3 skipped (pre-existing). The suite was collected before `test_events_postgres.py` was added; that script defines no module-level test case, so discovery adds nothing for it. |
| `check_structure.py`, Bandit on the new files | Clean. Bandit reports only low-severity `subprocess` notes in the script, as for the other PostgreSQL scripts. |

Not run: a real Finance-to-Events delivery, the Finance sandbox saga (catalogue `verification_required`), the Gateway, Flutter, staging and load. Nothing is deployed.
