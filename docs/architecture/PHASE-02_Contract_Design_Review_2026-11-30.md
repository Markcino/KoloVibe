# Contract design review: validation, authorization, lifecycle, idempotency, compatibility and recovery (30 November 2026)

Performed under DEC-P2-17 section 2, against DOC-205 1.2.0-review (`docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml`) and the RabbitMQ catalogue (`packages/contracts/events/catalogue.yaml`). The owner approved the twelve-service architecture, service ownership, the canonical OpenAPI approach, the event catalogue, PostgreSQL isolation and the stack. This is an **agent design review with automated checks**. It is not the owner's or an independent reviewer's signature, and nothing planned is implemented.

| Area | Check (all 293 planned operations unless stated) | Result |
| --- | --- | --- |
| Validation | Every `P2` object schema is closed (`additionalProperties: false`) | 212 of 212 closed |
| Validation | Mutating operations with a request body schema | 145 of 159; the other 14 are all `DELETE` operations whose input is the path |
| Authorization | Every operation has roles, object, grant, membership, MFA and step-up policy fields | 293 of 293 |
| Authorization | `/admin` operations require MFA and are closed to ordinary roles | 0 exceptions |
| Authorization | Operations with a path id have an object rule | 0 exceptions |
| Authorization | Destination-binding and grant actions | **2 defects corrected** (payout onboarding step-up; grant self-assignment). See the [STRIDE design review](PHASE-02_STRIDE_Design_Review_2026-11-30.md) |
| Lifecycle | Every operation declares `x-state-transition` and `x-event-contract` | 293 of 293 |
| Idempotency | Every mutating operation takes `Idempotency-Key` | 157 of 159. The 2 exceptions are the provider callbacks, which dedupe on the signed provider event id (BLOCKED until a provider is named) |
| Idempotency | Every mutating operation documents 409 for stale version or idempotency conflict | 159 of 159 |
| Abuse limits | Every operation documents 429 | 293 of 293 |
| Compatibility | Implemented wire preserved: existing Gateway route parity, default-deny and anonymous-access tests | PASS (`scripts/test_gateway_route_contract.py`) |
| Events | 56 catalogued events each name producer, consumer, envelope, schema, task, queue, exchange, routing key and effect | 56 of 56 |
| Events | No advertising event is consumed by Points (TM-030) | 0 paths |
| Recovery | Catalogue transport states at-least-once delivery with atomic outbox and inbox, ACK after commit, dedupe by id and digest, poison quarantine, bounded retry (DEC-P2-08: at most 10 attempts, 14-day DLQ) and administrator-only step-up replay. DLQ expiry never closes a financial, audit or privacy obligation | Present; runtime retry and DLQ remain #311 and are not built |

The new checks are encoded in `scripts/test_phase2_closure_contracts.py` (`SecurityDesignReviewTests`), so drift fails CI.

**Still required:** the owner's architecture-review decision on this revision (DEC-P2-01 names Mark Allen Gbalazeh as architecture reviewer), qualified independent security assurance (#140), and the later runtime gates under DEC-P2-15-A. Provider wire formats stay BLOCKED until a provider is named.
