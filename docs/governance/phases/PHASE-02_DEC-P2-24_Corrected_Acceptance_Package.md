# DEC-P2-24 corrected acceptance package (E02, E04, E14, E17, E18, E21)

**Prepared 30 November 2026 for Mark Allen Gbalazeh**, for a formal owner review. It applies the owner's review directions of 30 November 2026, 13:30 UTC, recorded as [DEC-P2-24](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-24--owner-review-directions-for-e02-e04-e21-e17-e18-and-e14), to the baseline at merge commit `3ed6c2d74b977578cc7bea82c99f2a4dbb239e42` (PR #347).

This package holds no signature, review finding or verdict of yours. **No acceptance verdict changes. Phase 2 stays BLOCKED at 9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN.** Phase 3 is not started. No infrastructure is deployed, and no payment or advertisement is activated.

## Final revision

The revision for your review is the merge commit of the pull request that adds this package. Its SHA exists only after merge, so name it in your decision. Section 6 of each review pack lists the SHA-256 of every corrected file, and those hashes identify the content whatever the commit. Contract versions: DOC-205 **1.4.0-review**, event catalogue **1.4.0-review**.

## 1. Corrections applied (closure condition 1)

| Criterion | Direction | Where | What changed |
| --- | --- | --- | --- |
| E02 | O-E02-1 (a) | Catalogue `schemas`, `events`, `transport.finance_to_events_outcomes`; DOC-205 `x-resource-lifecycles.order`; ADR-EVT-001 | Two planned, signed domain-v1 routes from Finance to Events, each with a strict schema: `kolovibe.finance.refund.failed.v1` (order, refund, bounded failure class) and `kolovibe.finance.dispute.resolved.v1` (payment, dispute, hold, outcome `upheld`, `rejected` or `withdrawn`). The rules cover each delivery case. A **duplicate** goes through inbox dedupe, and the same id with a different hash is an integrity conflict. A **stale** fact is older than the Finance aggregate version, so it is recorded and ignored. A **reordered** fact or a gap is held, and Events asks Finance for a reconciliation snapshot. For a **delayed** fact, a late payment never reacquires inventory. For a **contradictory** fact, the first verified terminal fact wins; a later one is never applied automatically and moves the order to `exception` with an alert. On **recovery**, the PostgreSQL obligation outlives the dead-letter expiry. A failed refund moves the order to `exception`, a recoverable terminal outcome. Finance stays the sole monetary authority |
| E02 | O-E02-2 | Register | DEC-P2-23 confirmed and marked effective |
| E02 | O-E02-3 (a) | DOC-205 `DELETE /admin/event-grants/{id}` | Administrator only, with MFA, step-up, a version precondition and audit. A grant held by another administrator can be revoked |
| E02 | Ticket and admission rules | Catalogue `finance_to_events_outcomes`; DOC-205 ticket lifecycle | Tickets are issued only from verified `payment.succeeded`, and admission stays online only. These rules are restated and unchanged |
| E04 | O-E04-1 (a) | DOC-205 `P2ConsentPurpose`, `P2Consent`, `P2ConsentState`, `PUT /me/consents/{purpose}`, `x-governance.consent-authority`; ADR-NT-001 | The purpose comes from the path only, as one enum. The body holds only `version` and `granted`, and `evidence_ref` is removed. `version` must equal the current published wording. `P2ConsentState` is the one server-owned append-only record, with a server-generated evidence id, wording digest and source. The built `PUT /me/marketing-consent` is unchanged on the wire and writes through to the same authority once built. The purposes it maps to stay an open owner value, and no purpose is granted by inference |
| E04 | O-E04-2 (a) | DOC-205 template and channel `PUT`; new `P2StepUpWhenEnabling` header | Template and channel changes use a configuration object rule (administrator, MFA, version equal to stored version, audit of every change) instead of the reviewer-grant rule. Every template change, including publication, needs step-up, and so does enabling a channel. Disabling a channel needs no step-up and stays authenticated, MFA-checked, authorized and audited |
| E04 | O-E04-3 (a) | Catalogue `notification_resolution.provider_retry`; policy `notifications.provider_retry`; ADR-NT-001 | Uses the DEC-P2-21 bounds: 10 attempts, 2 s base, 900 s cap, full jitter. Provider rate limits and Retry-After are honoured, and permanent failures are never retried. The inbox item stays, the failed attempt is recorded, the same delivery id and collapse key are reused, and no duplicate notification is created. Verification is NOT RUN (#309, #158) |
| E04 | Isolation | Catalogue `notification_resolution.dispatcher_isolation` | The dispatcher still has no access to authentication secrets or to the Identity privacy queue (ADR-NT-001 is unchanged) |
| E21 | O-E21-1 (a) | DOC-207 and DOC-209 ADR-021 | Production HA uses Cloudflare Tunnel connectors on at least two managers terminating at host-installed Nginx, with an authenticated origin, no public 80/443 listener and no load-balancer service |
| E21 | O-E21-2 (a) | DOC-207 and DOC-209 ADR-012 | mTLS stays a proposed control until certificate issuance, renewal, rotation, revocation and failure tests are documented and reviewed |
| E17 | O-E17-1 (a) | DOC-205 `P2AssetIntent`, `P2ImageView`, `x-shared-image-pipeline`; policy `shared_images.purposes` | `avatar_profile` (5 MB) and `business_image` (10 MB) are planned purposes. Every purpose has a closed capability flag. Business authorizes business images. Avatar authorization has no owner in an approved requirement yet, so it fails closed |
| E17 | O-E17-2 (a), O-E17-3 (a) | Policy `shared_images`; pipeline design | The 16 pipeline key names are now the one schema, and the approved values are mapped onto them. The 8 unmeasured keys and worker concurrency are null, so they fail closed. The 512 MiB and concurrency 1 values are recorded as `benchmark_candidates`, not as staging capacity |
| E18 | F-E18-1 | Matrix (through E14) | Corrected through E14. Scope, test-mode ads, the no-ad-driven-Points rule and the exclusions are unchanged |
| E14 | O-E14-1 (b) | Traceability matrix, `Journey acceptance design` column | The 65 rows without a detailed set now carry numbered, measurable `Pass when` criteria. Each is taken from the requirement ids in the row's `Source requirement` column, and the column is quoted verbatim at the end. Where a row cites only a PRD capability, the criterion uses the SRS FR or module requirement that implements it and names it. No requirement or scope is added. The 71 rows, 28 columns, statuses, links, owners and risk traces are unchanged, and so are the 6 rows with detailed sets |

**Corrections found while applying.**
- Three DOC-209 rows (ADR-015, ADR-021, ADR-022) had been broken by unquoted commas in the PR #347 reconciliation. They are repaired, and a test now checks that DOC-207 and DOC-209 are well formed.
- The matrix contract-evidence text named the old contract versions. It now names 1.4.0-review and keeps the DEC-P2-22 baseline statement.

## 2. Recheck of schemas, compatibility and security boundaries (closure condition 2)

| Check | Result |
| --- | --- |
| DOC-205 validates as OpenAPI 3.1 (`openapi_spec_validator`) | PASS |
| Every catalogue schema is a valid, closed JSON Schema, and every route names an existing schema (`test_full_application_contracts`) | PASS |
| New Finance schemas accept a valid fact and reject a wrong producer, wrong type, version 0, a bad hash, an extra money field and an unknown dispute outcome | PASS |
| Compatibility. No built (`local`) operation changed on the wire, and `PUT /me/marketing-consent` keeps its request and response. Changes to planned request bodies only remove client-controlled fields. The two new routes and four purposes are additive and planned. The planned-operation count is still 293 | PASS |
| Security boundaries. Event-grant revocation narrows to administrators. The consent body can no longer carry evidence. Template and channel mutations gained step-up, and only the channel disable is exempt. No route or operation reaches Points from Advertising, the notification rule count is still 19, and no new Identity notification route was added | PASS |

## 3. Verification run on this revision (closure condition 4)

| Suite | Result |
| --- | --- |
| `scripts/test_phase2_closure_contracts.py` (adds `DecisionP2_24Tests` and `TraceabilityAcceptanceCriteriaTests`) | 71 passed |
| `scripts/test_full_application_contracts.py` | 12 passed |
| `scripts/test_contract_copies_in_sync.py` | 3 passed |
| `scripts/test_adr013_security_spec.py`, `scripts/test_adr013_decision_docs.py` | 6 and 6 passed |
| `scripts/test_phase2_oci_ovh_infrastructure.py` | 17 passed |
| `scripts/check_structure.py` | Structure OK |
| Exact-head CI on the pull request | Reported in the pull request. It is not claimed here |
| CI on the merge commit `eea6bde` (PR #348, merged 30 November) | 16 success, 4 skipped, 0 failed (added 2 December 2026) |

Nothing runtime was run, and every runtime check stays **NOT RUN**: Finance-to-Events delivery races (#305, #320), provider retry and outage (#309), device tests (#158), the adversarial image corpus (#308, Phase 10), failover and TLS (ADR-021), and the Phase 3, 7 and 10 no-ad-Points injection.

## 4. Re-evaluation of each criterion (closure conditions 5 and 6)

The criteria named in DEC-P2-24 stay BLOCKED, because a mandatory owner review of the corrected revision remains. The others are rechecked for any effect of these changes.

| Criterion | Verdict | Reason |
| --- | --- | --- |
| P2-E01 Finance | BLOCKED | Unchanged; independent accounting review (#141) |
| **P2-E02 Events** | **BLOCKED** | Corrections applied; your formal review of the corrected revision is required |
| P2-E03 Advertising | BLOCKED | Unchanged; its own owner review and the live-ads gates remain |
| **P2-E04 Notifications** | **BLOCKED** | Corrections applied; your formal review of the corrected revision is required |
| P2-E05 OpenAPI | PASS (architecture design, DEC-P2-22) | Not reopened. The 1.4.0-review changes are your authorized corrections, additive or narrowing, and they are reviewed under E02, E04 and E17. Validation passes |
| P2-E06 Event catalogue | PASS (architecture design, DEC-P2-22) | Not reopened. The two routes follow the approved domain-v1, inbox and retry rules. They are reviewed under E02 |
| P2-E07 to P2-E11 | PASS | Unchanged; no approved requirement set changed |
| P2-E12 Figma | PASS | Unchanged |
| P2-E13 Stage 1 baseline | BLOCKED | Unchanged |
| **P2-E14 Traceability** | **BLOCKED** | The 65 criteria are drafted; your review and the Stage 1 signatures are required, and none is recorded |
| P2-E15 Security assurance | BLOCKED | Unchanged; independent assurance |
| P2-E16 Stage 2 sign-off | BLOCKED | Unchanged |
| **P2-E17 Images** | **BLOCKED** | Corrections applied; your formal review is required. The unmeasured limits stay fail-closed until Phase 3 (#308) |
| **P2-E18 Scope and risk** | **BLOCKED** | It depends on your review of the E14 criteria (F-E18-1) |
| P2-E19 Privacy | BLOCKED | Unchanged; legal review (#136). The consent record change is design only |
| P2-E20 Points rules | BLOCKED | Unchanged |
| **P2-E21 ADRs** | **BLOCKED** | Corrections applied; your formal review is required |
| P2-E22 Infrastructure | BLOCKED | Unchanged; supplier, budget and legal gates |
| P2-E23 Validation | PASS | Rechecked on this revision (section 3); merge-commit CI on `eea6bde` passed (16 success, 4 skipped, 0 failed) |

**Count: 9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN (unchanged).**

> **Updated 2 December 2026 by [DEC-P2-26](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-26--owner-confirmation-of-p2-e02-p2-e04-p2-e17-and-p2-e21):** the owner confirmed E02, E04, E17 and E21 PASS at the architecture-design level on `eea6bde`. Current count: **BLOCKED: 13 PASS / 10 BLOCKED / 0 FAIL / 0 NOT RUN**. The table above is the 30 November record.

### 4a. Consolidation on `eea6bde` (2 December 2026, DEC-P2-25)

The owner asked which of the six criteria can genuinely pass on actual evidence and the required owner confirmation. The corrections were merged at `eea6bde` with green merge-commit CI and the closure suite (71 tests) passing on main. Nothing engineering-controlled remains for these six. None of them was PASS until the owner recorded a confirmation. On 2 December 2026 at 05:48 UTC the owner confirmed E02, E04, E17 and E21 ([DEC-P2-26](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-26--owner-confirmation-of-p2-e02-p2-e04-p2-e17-and-p2-e21)); E14 and E18 stay BLOCKED.

| Criterion | Engineering evidence on `eea6bde` | What closes it | Carried-forward conditions (not closure blockers) |
| --- | --- | --- | --- |
| P2-E02 Events | All DEC-P2-24 Events corrections applied; refund-failed and dispute-resolved routes, admin-only grant revocation | Owner's formal confirmation at the architecture-design level | Runtime races (#305, #320) NOT RUN (runtime); ticket sales disabled until EA-01 and EA-06 in the [external assurance tracker](PHASE-02_External_Assurance_Tracker.md) |
| P2-E04 Notifications | Consent model, provider retry policy, dispatcher isolation, template and channel rules applied | Owner's formal confirmation at the architecture-design level | Provider retry and outage tests (#309) NOT RUN (runtime) |
| P2-E17 Images | 16 canonical keys, purposes with `capability_enabled: false`, purpose authority and capability flags | Owner's formal confirmation at the architecture-design level | Unmeasured limits fail closed (#308). The avatar purpose has no authorization owner: that is an owner scope value under profile-photo decision D-3, and avatar intents fail closed until it is set |
| P2-E21 ADRs | ADR-EVT-001, ADR-NT-001, DOC-207 (ADR-021) and DOC-209 (ADR-012) notes applied; three DOC-209 rows repaired | Owner's formal confirmation | Failover and TLS evidence (ADR-021) NOT RUN (runtime) |
| P2-E14 Traceability | 65 feature-specific criteria with "Pass when" text in the matrix | Owner's review of the 65 criteria, then the Stage 1 product, technical and internal-security signatures, none of which is recorded | Not signed by the agent |
| P2-E18 Scope and risk | No separate correction outstanding | Follows the owner's E14 review (F-E18-1) | None beyond E14 |

The external parts of the other BLOCKED criteria (E01, E03, E13, E15, E16, E19, E20, E22) are tracked only in the [external assurance tracker](PHASE-02_External_Assurance_Tracker.md).

## 5. Gates preserved (closure condition 8)

Independent accounting (E01, E16, #141), independent security assurance (E15), privacy and legal review (E19, #136), supplier, budget and region (E22, DR-INF-01 to 05) and every runtime gate named by DEC-P2-15-A remain open. Nothing here substitutes for them.

## 6. What your formal review covers

For each of E02, E04, E14, E17, E18 and E21, open its review pack (section 1 to 3 statuses now show how each finding and choice was applied, and section 6 pins the corrected files) and record your verdict against the merge commit:

- [E02](PHASE-02_Owner_Review_Session_E02.md)
- [E04](PHASE-02_Owner_Review_Session_E04.md)
- [E21](PHASE-02_Owner_Review_Session_E21.md)
- [E17](PHASE-02_Owner_Review_Session_E17.md)
- [E18](PHASE-02_Owner_Review_Session_E18.md)
- [E14](PHASE-02_Owner_Review_Session_E14.md), with the 65 criteria in the [matrix](../phase1/PHASE-01_Feature_Traceability_Matrix.csv)

For E14, the Stage 1 product, technical and internal-security signatures are recorded only after you have reviewed the 65 criteria.
