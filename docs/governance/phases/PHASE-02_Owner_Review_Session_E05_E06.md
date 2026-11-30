# Owner architecture review session: P2-E05 and P2-E06

> **Status after DEC-P2-22 (30 November 2026, 12:40 UTC).** The owner reviewed merge commit `9d678135e91249faef01e60ca367a6e18d54fd92` (contract version 1.3.0-review) and gave his dispositions, recorded verbatim as [DEC-P2-22](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-22--owner-architecture-decision-on-p2-e05-and-p2-e06). Section 5 now holds the review record. P2-E05 and P2-E06 pass at the architecture-design level only once the owner confirms this record by approving the merge that adds it. The preparation text below is kept as it was reviewed.

**Prepared 30 November 2026 for Mark Allen Gbalazeh**, acting as architecture reviewer under DEC-P2-01. This is a **preparation pack**, not a review. It contains no signature or finding of yours, and it does not change any verdict. P2-E05 and P2-E06 stay **BLOCKED**, and the gate count stays **7 PASS / 16 BLOCKED / 0 FAIL**, until you review the exact revision below and record your decision. Phase 3, staging and production are unchanged.

## Revision under review

| Item | Value |
| --- | --- |
| Repository commit | `896a56114b541fd00795510e3d5e5b4bf2f06b99` (merge of PR #343). Post-merge CI on this commit: 16 succeeded, 4 conditional or manual skips, 0 failed, as you reported |
| Canonical OpenAPI | `docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml`, version 1.2.0-review, SHA-256 `28645f25d612156bb0b6d660ae071edb300934c615a1f0b08a3b931b3fb5f70a` |
| Canonical event catalogue | `packages/contracts/events/catalogue.yaml`, version 1.2.0-review, SHA-256 `9403df8e56a5607105c40ade134a0fe9056e5b12c507398ee54ba4d871711c02` |
| Provisional policy | `docs/architecture/PHASE-02_Provisional_Policy.yaml`, SHA-256 `823df56730782dd79d02a56ebdf6ce4a2eeb69a73263fd2700195b8e0c4820d3` |
| Supporting review | [Contract design review](../../architecture/PHASE-02_Contract_Design_Review_2026-11-30.md), SHA-256 `5535d4043156479796678c5fdc9df26df8142f7114de2dcc7754aa7c593b7208` |
| Contract reconciliation | `packages/contracts/README.md`, SHA-256 `07d6b2ee548784983b2ecdcca4137b9916bad27cd1c5cb12af8010f86a58df6e` |

If any of these files changes before you record your decision, the hashes no longer match and the pack must be refreshed.

**How to use this pack.**

1. Read the "Decisions you assess" items for each criterion. Each item says what to look at, where it is, and what I recommend.
2. For each item, record ACCEPT, ACCEPT WITH CONDITION or REJECT, in your own words.
3. Then answer the open choices in section 3.

Items marked **Later runtime** are obligations that DEC-P2-15-A has already moved to named later gates. You confirm that they are correctly placed; you do not test them now.

## 1. P2-E05: canonical OpenAPI contract baseline

**Scope as measured on this revision:** 416 paths and 480 operations, made up of:

- 293 `planned` operations (design only; absent from the deployed Gateway);
- 173 `local` operations;
- 9 `staging-gated` and 3 `local-only` operations;
- 2 health checks under the default `gated` value.

Every planned operation carries an `x-operation-policy` with the same 13 keys. All 212 Phase 2 object schemas are closed (`additionalProperties: false`).

### Decisions you assess

| # | Topic | What to assess | Where (DOC-205 unless stated) | Recommendation | Design now / later runtime |
| --- | --- | --- | --- | --- | --- |
| E05-1 | Authorization evaluation | All conditions are combined with AND: role, `grants_all`, `grants_any`, membership, object or assignment scope, verified email, MFA, step-up, lifecycle or policy. An empty grant list never bypasses object rules. Role and grant denials return 403 before object lookup; object denial returns 404 | `x-operation-policy-profiles.evaluation` and `.private` (line 48450) | ACCEPT. It is deny-by-default and avoids leaking whether objects exist | Design now. Later runtime: Phase 3–8 route-negative tests, Phase 10 #155 |
| E05-2 | Role distribution | Planned operations by role: 127 viewer/creator, 65 administrator, 59 moderator/administrator, 20 service, 12 all signed-in, 4 creator, 4 anonymous, 2 provider. MFA is required on 124 and step-up on 57 | `x-operation-policy` on each operation | ACCEPT, provided every `/admin` operation requires MFA (it does: the 30 November review measured 0 exceptions) | Design now |
| E05-3 | Anonymous access | `GET /event-categories`, `/events`, `/events/{event}` and `/events/{event}/ticket-types` allow signed-out callers and return a public projection only. They trace to EV-R-020..024. These are app API reads, not a public website | `/events` (line 14541) | ACCEPT WITH CONDITION: public projection only, rate-limited, no account or exact-stock fields. This stays within "no public consumer or advertiser website" | Design now. Later runtime: abuse and rate-limit tests |
| E05-4 | Object ownership | Object rules, by count: scoped active grant (68); account owns resource with every nested id resolved within its parent (65); Finance resource with the payee excluded from their own approval (53); advertiser membership (32); organizer membership (31); exact source event match for notification contexts (9). Body ids never replace authenticated ownership | `x-operation-policy.object`; `x-operation-policy-profiles.private` | ACCEPT. The three corrections of 30 November (payout step-up, three distinct accounts for finance grants, no self-grant for event and ad grants) are included | Design now. Later runtime: BOLA/IDOR negatives per service |
| E05-5 | Privacy | 274 operations are `private_no_store` with allowlisted fields and owner-policy erasure, hold and export; 9 notification contexts return typed ids only; 5 financial-eligibility reads return no date of birth or identity document; 4 public projections. Errors never echo input or reveal existence | `x-governance.privacy`; `x-operation-policy-profiles.errors` | ACCEPT | Design now. Later runtime: log and response leakage tests |
| E05-6 | State transitions | Of the 159 planned writes, 152 are atomic version-checked commands, 5 are version-checked creator or configuration commands, and 2 are provider callbacks that stay BLOCKED. All 134 planned reads cause no transition. Ten resource lifecycles are defined: organizer, event, reservation, order, ticket, campaign, creative, policy, payout and comment. Commands are candidates intersected with each lifecycle and never act as permission across resource types. Only a Finance-verified payment can mark an order paid. A late payment after expiry becomes an exception or refund and never oversells | `x-resource-lifecycles` (line 48515); `x-state-transition-review` | ACCEPT. Review the order and payout lifecycles closely, because they carry money | Design now. Later runtime: Phase 6 saga races #319/#320 |
| E05-7 | Idempotency | 157 of 159 planned writes take `P2Idempotency`. The scope is actor + operation + resource ids + key, with a canonical request digest. The same key with a different body returns 409. The stored response is replayed and the caller is re-authorized on replay. One-time secrets are never replayed. The 2 exceptions are the provider and store webhooks, which deduplicate on the provider's event id instead | `x-governance.idempotency`; `x-operation-policy-profiles.idempotency` | ACCEPT. **Open choice O-1** (retention) applies | Design now. Later runtime: duplicate and changed-body tests |
| E05-8 | Financial integrity | Finance is the only ledger. Amounts are decimal strings converted to checked integer minor units, with no float and no default rounding. Inbox, journal and outbox commit in one transaction. Points supply weights only. Ticket face value is an organizer liability. Missing policy refuses with 503 rather than defaulting | `x-financial-integrity` (line 48645); `x-provisional-policy` | ACCEPT the design. The policy values themselves wait for the independent accountant (E01/E16/E20) and are not part of this review | Design now. Later runtime: Phase 5 #315–318 |
| E05-9 | Compatibility | The existing wire stays unchanged. Planned operations stay absent from the Gateway until a reviewed promotion with consumer and migration tests. New required fields or authorization semantics need a versioned capability or a new major version. Unknown enums fail closed | `x-governance.versioning`; `x-operation-policy-profiles.compatibility` | ACCEPT | Design now. Later runtime: Phase 10 contract-consumer suite #155 |
| E05-10 | Implementation status | `planned` never means implemented. Capability flags stay closed by default; grants and step-up fail closed | `x-contract-status`; `x-governance.planned-activation`; `x-default-implementation` | ACCEPT | Design now |
| E05-11 | Provider wire | Payment and store callback shapes are deliberately BLOCKED until a provider is named with verified documentation (DEC-P2-03) | `/webhooks/payments/{provider}` (line 21638) | ACCEPT as a documented exception. This does not block the baseline, because the criterion text excludes provider wire | Later: when a provider is chosen (#315) |

## 2. P2-E06: canonical RabbitMQ event catalogue

**Scope as measured on this revision:** 68 producer-to-consumer routes over 41 event types.

- 21 routes are **built**. They use the legacy Celery envelope: the five-service privacy workflow plus `dec003.qualified_view`.
- 47 routes are **planned**. They use the signed `domain-v1` envelope.
- Audit uses signed HTTP, not RabbitMQ.

### Decisions you assess

| # | Topic | What to assess | Where (catalogue unless stated) | Recommendation | Design now / later runtime |
| --- | --- | --- | --- | --- | --- |
| E06-1 | Producer and consumer ownership | Every route names one of the 12 services as producer and consumer, an existing strict schema, and its own queue, exchange and routing key. Planned routes by producer: Finance 11, Identity 10, Events 6, Advertising 5, Engagement 3, Moderation 3, Content 3, Business 3, Creators 2, Points 1. Advertising never sends anything to Points | `events` (line 2188) | ACCEPT | Design now |
| E06-2 | **New planned privacy routes (12)** | `kolovibe.identity.privacy.erasure_requested.v1` and `.export_requested.v1`, from Identity to Finance, Events and Advertising (6 routes). `kolovibe.<service>.privacy.erasure_confirmed.v1` and `.export_delivered.v1`, from each of those services back to Identity's restricted `kolovibe.identity` queue (6 routes). These are kept apart from notification resolution | Routes from line 2969; schemas from line 1616 | ACCEPT. They close the gap where erasure could have been reported complete early (DEC-P2-18) | Design now. Later runtime: each service's erasure and export tests at its first release |
| E06-3 | Fan-out completeness and Points | Built participants: Engagement, Creators, Moderation, Content and Business. Planned participants: Finance, Events and Advertising. Points keeps its non-cash ledger under the erasure plan; pseudonymisation is still open. The `legacy_gaps` entry requires each planned service to join Identity's participant list in the release that first deploys it | `legacy_gaps` (line 3320); `docs/privacy/account-erasure-plan-PROPOSED.md` | ACCEPT. Note that the Points question belongs to the E19 privacy review, not to this one | Design now |
| E06-4 | Export payload exception | `export_delivered` carries the person's data through the broker. It is an explicit exception to the ids-only rule, restricted to Identity's privacy queue and per-category allowlists, and never includes other payees, buyers or counterparties | `transport.privacy` (line 21); export schemas | ACCEPT WITH CONDITION. **Open choice O-3** (dead-letter copies) applies | Design now |
| E06-5 | Message authentication | Planned routes carry a producer signature over the canonical envelope, audience, body digest, timestamp and key id, with overlapping key rotation. All routes use TLS with CA verification, per-producer write-only exchange ACLs and per-consumer read ACLs. The `producer` field is never trusted alone. Built legacy routes rely on TLS and ACLs only | `transport.security` (line 4) | ACCEPT. **Open choice O-4** (legacy migration) applies | Design now. Later runtime: Phase 9 broker ACL #146; key rotation tests |
| E06-6 | Retry and DLQ | DEC-P2-08 sets at most 10 attempts with exponential backoff and full jitter, and a proposed 14-day DLQ. Only transient failures retry. Schema, authentication, integrity, version and forbidden errors go straight to quarantine with an alert. An unknown monetary outcome is reconciled before any retry | `transport.retry_policy` (line 24); policy `rabbitmq` | ACCEPT. **Open choice O-2** (backoff base and cap) applies | Design now. Later runtime: Phase 3 #311 |
| E06-7 | Ordering | There is no global ordering. Domain events carry an aggregate id and a monotonic version. Consumers ignore verified stale versions and detect gaps, then ask the owner for a snapshot. Finance never posts out of order from unverified facts | `transport.ordering` (line 19) | ACCEPT | Design now. Later runtime: Phase 10 failure injection |
| E06-8 | Deduplication and replay | Messages are deduplicated by producer, event id and digest. The same id with a changed body is an integrity conflict. Replay is administrator-only and requires MFA, a single-use step-up bound to purpose and resource, current authorization, and an audited reason. It reuses the original id and digest and never reconstructs from logs | `transport.replay` (line 15); `retry_policy.replay` | ACCEPT | Design now. Later runtime: replay tests #311 |
| E06-9 | Recovery obligations | Delivery is at least once. The outbox commits with the effect, and the inbox commits with the consumer's effect. The ACK is sent after commit. The PostgreSQL obligation stays open until confirmed. A DLQ expiry never closes a financial, audit or privacy obligation, and the oldest open obligation raises an alert | `transport.guarantees`; `retry_policy.recovery` | ACCEPT | Design now. Later runtime: Phase 9 #146, Phase 10 |
| E06-10 | Known legacy gaps | Points and Engagement still publish some foundation events through the default exchange. Points uses `max_retries=None` for database errors. These are recorded, not hidden | `legacy_gaps` | ACCEPT as recorded debt. Fix it in Phase 3 #305/#311 before any new consumer depends on those paths | Later runtime |

## 3. Open design choices (your decision is needed)

| # | Choice | Options | Recommendation |
| --- | --- | --- | --- |
| O-1 | **Idempotency record retention.** It is currently unset, so planned writes stay unavailable (fail closed) | (a) Set a value now; (b) keep it unset until each capability is promoted | **(a), with this rule:** for financial operations, at least the longest open workflow the record protects (payment, refund, dispute or payout); for other writes, 24 hours. Record the exact numbers per capability at promotion |
| O-2 | **Retry backoff base and cap** | (a) Set starting values now; (b) leave configurable until Phase 3 measurement | **(a) Starting values of base 2 seconds and cap 15 minutes, configurable and re-measured in Phase 3.** ~~With 10 attempts the longest schedule is 2, 4 … 512 seconds, then 900, about 32 minutes in total before dead-lettering~~ [Correction under DEC-P2-21: that counted 10 redeliveries. With 10 total deliveries, including the first, there are 9 delays of at most 2, 4 … 512 seconds, so the worst case is 1,022 seconds, about 17 minutes, and the 900-second cap is not reached.] |
| O-3 | **Dead-letter copies of `export_delivered`** | (a) Keep full copies for the 14-day DLQ period; (b) dead-letter ids and digest only, and re-request the export from the owning service | **(b).** It keeps personal export data out of a 14-day side store. Recovery is still possible, because the catalogue already says to rehydrate from the authority |
| O-4 | **Legacy unsigned envelope on the built routes** | (a) Keep the legacy envelope with TLS and ACLs indefinitely; (b) migrate the built privacy and qualified-view routes to signed `domain-v1` in Phase 3, with a compatibility period | **(b).** Until then, the two envelopes coexist within the privacy workflow, which Identity must accept. Record it as Phase 3 work under #305 |
| O-5 | **DLQ retention of 14 days** | Already approved as "proposed" in DEC-P2-08 | No new decision. Confirm it stays as approved, subject to O-3 |

## 4. Review checklist

Tick only what you have personally checked on the revision above.

**E05**
- [ ] E05-1 authorization evaluation
- [ ] E05-2 role distribution and MFA on admin
- [ ] E05-3 anonymous event discovery
- [ ] E05-4 object ownership rules
- [ ] E05-5 privacy and errors
- [ ] E05-6 lifecycles, especially order and payout
- [ ] E05-7 idempotency, with O-1 decided
- [ ] E05-8 financial integrity design (policy values excluded)
- [ ] E05-9 compatibility
- [ ] E05-10 implementation status
- [ ] E05-11 provider wire exception
- [ ] Later-runtime obligations correctly placed (DEC-P2-15-A)

**E06**
- [ ] E06-1 ownership
- [ ] E06-2 the 12 new privacy routes
- [ ] E06-3 fan-out completeness and the Points position
- [ ] E06-4 export exception, with O-3 decided
- [ ] E06-5 authentication, with O-4 decided
- [ ] E06-6 retry and DLQ, with O-2 decided
- [ ] E06-7 ordering
- [ ] E06-8 deduplication and replay
- [ ] E06-9 recovery obligations
- [ ] E06-10 legacy gaps
- [ ] Later-runtime obligations correctly placed (DEC-P2-15-A)

## 5. Your decision record (recorded from DEC-P2-22)

| Field | E05 | E06 |
| --- | --- | --- |
| Reviewer and role | Mark Allen Gbalazeh, product owner and architecture reviewer (DEC-P2-01). Not independent assurance | Same |
| Exact commit and file hashes reviewed | `9d678135e91249faef01e60ca367a6e18d54fd92`; DOC-205 1.3.0-review `161a9a4c…c357`; policy `827eaac3…f47b`; contracts README `3e6495df…267a`; contract design review `5535d404…7208` (full hashes in section 6 and DEC-P2-22) | `9d678135e91249faef01e60ca367a6e18d54fd92`; catalogue 1.3.0-review `aae04553…9ef1`; policy `827eaac3…f47b` (full hashes in section 6 and DEC-P2-22) |
| Review date (UTC) | 2026-11-30 12:40 | 2026-11-30 12:40 |
| Verdict (PASS / FAIL / BLOCKED) | PASS at the architecture-design level, effective on the owner's confirmation of this record (merge approval) | PASS at the architecture-design level, effective on the owner's confirmation of this record (merge approval) |
| Items accepted, conditioned or rejected | ACCEPT: E05-1, 2, 4, 5, 9, 10. ACCEPT WITH CONDITION: E05-3, E05-6. ACCEPT under DEC-P2-21: E05-7. ACCEPT technical design, accounting approval mandatory: E05-8. ACCEPT documented exception: E05-11. None rejected | ACCEPT: E06-1, 2, 7, 8, 9. ACCEPT preserving E19: E06-3. ACCEPT WITH CONDITION: E06-4 (DEC-P2-21), E06-5. ACCEPT under DEC-P2-21: E06-6. ACCEPT as tracked debt: E06-10. None rejected |
| Open choices O-1 to O-5 | Decided by DEC-P2-21 (O-1) | Decided by DEC-P2-21 (O-2 to O-5) |
| Findings and severity | No defect recorded by the owner | No defect recorded by the owner |
| Conditions and due gate | E05-3 public projection, rate limit, no sensitive inventory or purchaser data (Events implementation); E05-6 Finance sole monetary authority, order and payout safeguards verified (runtime); E05-7 per-capability expiry before activation; E05-8 independent accounting (E01/E16, #141); E05-11 provider wire BLOCKED until a provider is named; all DEC-P2-15-A runtime gates | E06-3 Points privacy decision under E19; E06-4/E06-6 DEC-P2-21, failure injection in Phase 3 (#311); E06-5 signed-envelope migration in Phase 3 (#305); E06-10 remediation at the assigned gate; all DEC-P2-15-A runtime gates |
| Signature or decision reference | DEC-P2-22 (owner decision in words; no signature inserted) | DEC-P2-22 (owner decision in words; no signature inserted) |

Once you send your decision in words, it will be recorded as a DEC-P2 entry, any accepted open choice will be applied to the canonical sources, and only then will the criterion verdicts be re-evaluated. If a source changes as a result, the hashes above change, and the record will name the post-change revision as well.

## 6. Revision for your verdict after DEC-P2-21

You decided O-1 to O-5 on 30 November 2026 at 12:13 UTC. That direction is recorded as [DEC-P2-21](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-21--owner-decision-on-the-ee06-open-design-choices-o-1-to-o-5) and applied to the sources below. It is not your verdict: section 5 stays empty, and P2-E05 and P2-E06 stay **BLOCKED** until you record a verdict against this revision.

Because the sources changed, the section "Revision under review" no longer matches. Review these files instead. The repository commit is the merge commit of the pull request that applies DEC-P2-21; its SHA is known only after merge, so name it in your verdict. The file hashes below identify the content whatever the commit.

| Item | Path | SHA-256 |
| --- | --- | --- |
| Canonical OpenAPI, version 1.3.0-review | `docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml` | `161a9a4c754e2f6abb06481d672b33078af688755ca98ba2292a70a5ba89c357` |
| Canonical event catalogue, version 1.3.0-review | `packages/contracts/events/catalogue.yaml` | `aae04553c05a555aaf77d768988dcf44110516ba919206278e36cacd94339ef1` |
| Provisional policy | `docs/architecture/PHASE-02_Provisional_Policy.yaml` | `827eaac34b8c0b4ace0e93a50a527b2720591057262b22fd7ed65f945672f47b` |
| Contract reconciliation | `packages/contracts/README.md` | `3e6495df725493dae59dabbf9e3475540ff738f21de885f33f9de6a43746267a` |
| Supporting contract design review (unchanged) | `docs/architecture/PHASE-02_Contract_Design_Review_2026-11-30.md` | `5535d4043156479796678c5fdc9df26df8142f7114de2dcc7754aa7c593b7208` |

**What changed, by open choice:**

| Choice | Where | Change |
| --- | --- | --- |
| O-1 | DOC-205 `x-governance.idempotency-retention`; policy `idempotency` | At least 24 hours for nonfinancial writes. Financial records persist through the longest unresolved workflow, dispute, refund, payout, reconciliation and recordkeeping period. Per-capability expiry is unset, so those writes stay unavailable until it is documented |
| O-2 | catalogue `transport.retry_policy`; policy `rabbitmq` | 10 total delivery attempts, counting the initial delivery, so at most 9 redeliveries. Base 2 s, cap 900 s, full jitter. Corrected worst case is 1,022 s (about 17 minutes). Failure injection is required in Phase 3 #311 and is NOT RUN |
| O-3 | catalogue `transport.retry_policy.dlq_content`, `transport.privacy_export_recovery` | Dead-letter records hold opaque ids and integrity metadata only. Export recovery re-requests from the owning service under current rules |
| O-4 | catalogue `transport.legacy_signing_migration` | The 21 unsigned built routes migrate to signed domain-v1 in Phase 3, with a compatibility strategy, migration tests and explicit removal of unsigned acceptance. PLANNED, not built |
| O-5 | catalogue `transport.retry_policy.dlq_retention_days`; policy `rabbitmq.dead_letter_retention_days` | 14 days, approved; broker expiry never closes an authoritative obligation |

No route, operation, role, MFA rule, public projection or financial-integrity rule changed. Counts in sections 1 and 2 are unchanged.
