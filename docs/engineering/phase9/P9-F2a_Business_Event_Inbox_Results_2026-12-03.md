# P9-F2a results: the Finance business-event inbox

> **Superseded later on 3 December 2026.** The owner chose "Finance owns payment (DEC-P2-24)". The Events-to-Finance inbox route, its `events` caller path and its table were removed in E5b ([results](P9-E5b_Sandbox_Ticket_Payments_Results_2026-12-03.md)). The posting-template mechanism stays, in `service/posting.py`. The record below is kept as history.

**Status: Partial.** The signed business-event inbox (AC-FN-003, INV-07) is development complete in the Finance backend. Revenue records, recognition rules and the revenue pages of P9-F2a are **Missing** (DR-FIN-10 to 12 and 30 are not decided). No producer sends events yet: Events orders (E5) are the first. Nothing is deployed or accepted. No money moves. 3 December 2026, from `main` after #368.

**Authority:**
- The owner's choice of "Finance posting API first" on 3 December 2026: "Build a signed Finance posting endpoint whose accounts and templates come only from a policy file (fail closed), then E5 orders and the sandbox adapter post to it."
- Owner ruling X-01 and decision J: Finance keeps the only ledger, and Events and Advertising post to it.
- DEC-P2-25 (sandbox development) and EA-01.

**Not satisfied:** DEC-P2-17's independent accounting review (DR-FIN-04) of the chart and posting templates, and DR-FIN-11 and 12 for the mapping. This slice holds no chart, account code, template, fee or share. Until a reviewed policy file supplies a template, every event is refused with `503 policy_unavailable` and nothing is written.

## What was built

| Area | Change |
| --- | --- |
| Data (`0004_business_event_inbox`, additive) | `BusinessEvent` stores the producer, event id, type, version, the payload digest and its journal (one to one). The database allows one row per producer and event id. Rows are append-only: a trigger refuses UPDATE and DELETE on PostgreSQL (reusing `finance_refuse_change()`) and on SQLite |
| Endpoint | `POST /internal/finance/business-events` (`service/inbox.py`). Only the shared service-identity verifier can reach it: signature, a key bound to the caller, a nonce, and a 60-second window. `CALLER_PATHS` gives `events` this one path and nothing else. The drift test records the new policy |
| Producer contracts (code) | `CONTRACTS` lists the event types and versions each producer may send, and the amounts each one carries. The first and only entry is `events` → `ticket_sale_captured` v1, with `gross`, `organizer_payable` and `platform_fee`, where gross must equal the other two added together |
| Posting templates (policy only) | `business_event_templates["<producer>.<type>.v<version>"]` in the Finance policy file names the sandbox book, the journal kind and template label, and 2 to 20 lines. Each line is an account code, a side and an amount name. The template, never the producer, decides accounts and sides |

## Rules enforced

1. **Allowlisted, authenticated producers only.**
   - A caller missing from `CONTRACTS` gets `403 producer_not_allowed`.
   - The `producer` in the body must be the authenticated caller.
   - Gateway, Advertising and unsigned or forged requests never reach the view (403 from the verifier).
2. **Strict envelope.** These are refused with `400 invalid_event`:
   - fields other than exactly the eight required ones;
   - an unknown type or version (a boolean version counts as unknown);
   - an event id that is not a canonical lower-case UUID;
   - a time with no zone, or one more than 5 minutes in the future;
   - a currency that is not three upper-case letters;
   - amounts that are not integer minor units from 0 up to 2^62, missing or extra amounts, or amounts that break the contract rule;
   - a reference of 0 or more than 128 characters;
   - a body over 4 KB.
3. **Policy fails closed.** Each of these answers `503 policy_unavailable` and writes nothing:
   - a missing or malformed template, or a template naming an amount the event lacks;
   - an unknown sandbox book;
   - an account that does not exist in that book and currency.
4. **The ledger keeps its checks.**
   - An unbalanced template gets `409 journal_unbalanced`.
   - An event whose lines are all zero gets `409 posting_count`.
   - An unapproved currency gets `409 currency_not_approved`.
   - When no open period covers `occurred_at`, the answer is `409 period_unavailable`.
   - A zero amount line is left out, and the rest must still balance.
5. **Exactly once (INV-07).**
   - The inbox row and the journal are written in one transaction.
   - The journal's idempotency key is `business-event:<producer>:<event id>`.
   - A replay with the same body, even with keys reordered or different whitespace, answers `200` with the original journal and `replayed: true`. A first delivery answers `202`.
   - A delivery that loses a race answers with the winner's journal.
   - The same id with a different body gets `409 event_conflict`.
6. **Traceable.**
   - The journal's `policy_hashes` holds the SHA-256 of the template used.
   - The journal's `source_ref` holds the producer's reference.
   - Answers carry the journal id only, never amounts.

## Gaps and limits

| Item | Status |
| --- | --- |
| Approved chart and template for `events.ticket_sale_captured.v1` | Blocked by approval (DR-FIN-04, DR-FIN-11, DR-FIN-12, DEC-P2-17). Tests use clearly marked test data |
| Transport | A signed HTTP call, per the owner's choice. The ERD's RabbitMQ outbox path can carry the same envelope later. The Events outbox and retry belong to E5 |
| Refused-event counts (ERD `outcome`) | Missing. Refusals are not stored, and no metric is emitted yet |
| `verify_ledger` cross-check from inbox row to journal key | Missing. The database constraint and the shared transaction already enforce the link |
| Revenue records, recognition rules, revenue pages (rest of P9-F2a) | Missing until DR-FIN-10 to 12 and 30 are decided |
| Advertising contracts | Missing until Advertising charging is approved |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/finance` (17 new tests in `test_inbox.py`, covering: the posted journal and its lines, replay, a conflicting body, a lost race, the database's one-row-per-event rule, the append-only inbox, producer allowlist and impersonation, 24 malformed envelopes, a zero line, an all-zero sale, 8 fail-closed template cases, an unbalanced template, unapproved currency and missing account, no open period or a closed one, and three end-to-end signed requests: Events posts, while other callers, a forged key and an unsigned request get 403, and GET gets 405) | 69 run, PASS, 1 skipped (pre-existing) |
| `python -m unittest discover -s scripts` (service-identity drift with the new Finance policy) | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check`, `check_structure.py`, Bandit on `services/finance/service`, Ruff on the new test file | Clean |

Not run: PostgreSQL (triggers and row-lock concurrency), staging and load. Nothing is deployed.
