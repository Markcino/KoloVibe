# Phase 2 owner decisions — 30 November 2026

**Authority:** Mark Allen Gbalazeh, product owner, supplied DEC-P2-01..15 in the active Codex task on 30 November 2026. This is a faithful structured record, not a reviewer signature. These decisions approve requirements development, architecture, design and sandbox implementation subject to the conditions below. Decisions A–J and GD approvals remain in force where consistent. Phase 1 PASS is unchanged. Phase 2 is BLOCKED pending its actual exit evidence; **Phase 3 is not authorized**.

| Decision | Approved direction and conditions |
| --- | --- |
| DEC-P2-01 | Mark Allen Gbalazeh is product owner, sponsor, architecture reviewer, internal technical/security review coordinator and stakeholder research coordinator. Prepare actual review packages. Required independent accounting/security assurance needs appropriately qualified reviewers. No invented signature, qualification, independence or completed review. |
| DEC-P2-02 | Twelve services: Gateway, Identity, Creators, Content, Engagement, Points, Moderation, Audit, Business, Finance, Events, Advertising. Django/Python, Flutter/Dart, PostgreSQL, RabbitMQ, R2, FFmpeg, Swarm, host Nginx. Finance is the only monetary ledger; Points non-cash; Identity owns notification preferences, consent and dispatcher; Content owns shared image processing. Console only for administrators/moderators, other roles use Flutter. No consumer/advertiser website; necessary legal, deletion and app-link resources permitted. |
| DEC-P2-03 | One canonical OpenAPI and one RabbitMQ catalogue; complete fields/auth/state/errors/events/compatibility. Preserve feasible backward compatibility; planned is not implemented; provider-specific protocols require verified provider documentation. |
| DEC-P2-04 | Configurable provisional privacy defaults in the derived policy file below. Export/deletion/anonymization/session revocation/legal holds/retention/restore-safe deletion required. Applicable legal review before production enforcement. No destructive staging/production retention or deletion authorized. |
| DEC-P2-05 | Points are non-cash finalized eligible monthly allocation weights only. Configurable sandbox defaults: creator 40%, platform 60%; monthly; minimum USD 20 or approved LRD equivalent; USD/LRD; earnings dispute 30 days; historical engagement Points do not automatically expire; verified financial users age 18+. Define eligible net revenue/rounding/taxes/adjustments/FX/pool boundaries; exclude fraud, artificial self-views and ad interactions. Accounting/legal review before commercial terms/live payouts. |
| DEC-P2-06 | Distinct per-peer HMAC, replay protection, TLS/private networks, centralized Identity step-up, least privilege, privileged MFA, object authorization, financial separation of duties, secure mobile storage and fail-closed checks. Evaluate production mTLS. Review all 49 STRIDE threats; do not accept unresolved critical/high risk to pass. |
| DEC-P2-07 | Keep two staging VMs; design separate production. Proposed targets: CPU/memory headroom >=25% under expected peak; availability 99.9% monthly; RPO 15 minutes/RTO 4 hours; daily encrypted DB backups plus continuous WAL; monthly restore verification; backup 30 days; secrets rotate 90 days where supported and immediately on suspected compromise. Assess monitoring, production HA/capacity/cost. No resizing/spend/production changes authorized. |
| DEC-P2-08 | RabbitMQ design: maximum 10 retry attempts (clarified by DEC-P2-21: 10 total delivery attempts including the initial delivery), exponential backoff+jitter, DLQ, proposed 14-day dead-letter retention, admin-only step-up replay and mandatory audit, idempotency, durable critical queues, confirms, ACK after durable processing, critical audit/financial failure alerts. Authoritative recovery records survive DLQ expiry for unresolved financial/audit/privacy obligations. No immediate staging broker change. |
| DEC-P2-09 | In-app inbox, FCM Android/iOS, transactional email; Identity preferences/consent authority; optional preferences, marketing opt-in, secure device-token lifecycle, retry/history. Paid SMS not required without separate justified approval. |
| DEC-P2-10 | AdMob official test ads in development/staging, native/banner, rewarded/forced interstitial initially disabled, no minors; personalized ads require eligibility/consent; sponsored labels; configurable proposed one sponsored placement per ten organic items. Staff-mediated invoicing design, no advertiser site or Flutter external-payment steering; store/legal confirmation before purchase channel; live ads/payments gated. |
| DEC-P2-11 | Verified organizers; free/paid events; digital tickets; secure QR, transactional inventory and duplicate-entry prevention. Configurable sandbox reservation 10 minutes; commission 5% of ticket value; organizer settlement 7 days after completion subject to disputes/reconciliation; cancelled event full ticket refund under approved terms. Finance owns money; Events owns inventory/reservations/tickets/check-in. Legal/accounting review before live commercial terms. |
| DEC-P2-12 | USD/LRD; evaluate eligible licensed Liberia banks/mobile money for documented eligibility/API/security/settlement/refunds/costs. Provider-independent interfaces, no invented protocol/credentials/agreement. Sandbox or approved simulation only. |
| DEC-P2-13 | Approved DOC-003 lean method, role walkthrough preparation and 27-section technically justified trace review. Distinguish already approved sections/decisions from genuine gaps; one consolidated packet; no fabricated research/findings/waiver. |
| DEC-P2-14 | Complete actual Figma existing 160 draft frame requirements and missing approved journeys, states/navigation/reuse/accessibility/responsiveness/role controls, approved branding, remove duplication, node read-back + visual inspection, present for owner approval. This instruction is not approval of resulting design. |
| DEC-P2-15 | Re-evaluate every blocked criterion: unfinished Phase 2 design, actual Phase 2 decisions/reviews, later runtime evidence, external approvals. Proposed gate amendments must state exact criterion/reason/design evidence/later gate/responsible owner/controls/acceptance/release block and receive explicit approval **before** changing gates. No silent deferral or weakened standard. |

The [derived provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml) is the single machine-readable design configuration for these values. It is not loaded by deployed services and grants no production enforcement. The [review packet](phases/PHASE-02_Review_and_Decision_Packet.md) contains remaining actual reviews and the [gate amendments](phases/PHASE-02_Gate_Amendments_PROPOSED.md) are **approved as written** under DEC-P2-15-A below.

Execution restrictions: complete Phase 2 engineering/review preparation; reconcile #133..141, #304/#305/#306/#308 and authoritative documents; run validation/CI and report all 23 criteria. No staging change, Plan D, resize, live money/ads or app publication. Separate staging session retains only prior conditional authorizations. Stop before Phase 3; no merge/deployment approval inferred.


## DEC-P2-15-A — Explicit approval of all 16 gate amendments

On 30 November 2026 the owner answered the explicit gate question: **“Approve all 16 amendments as written”**. The question linked the exact proposal at commit `339e8c8e8f0c62cdf4952b5a54a9ec8ab4daeb45`. This records an actual owner governance approval, not a professional review, design acceptance or research waiver.

Approved exact criteria: P2-E01, E02, E03, E04, E05, E06, E12, E14, E15, E16, E17, E18, E19, E20, E21 and E22. The full table in PHASE-02_Gate_Amendments_PROPOSED.md is unchanged apart from its status/history; the stable filename preserves the original approval link. Every required current design artifact, actual dated review, research/signature requirement, later mandatory verification owner/gate, compensating control and release block is retained. P2-E07..11, E13 and E23 are unchanged. No unresolved critical/high design risk, current Figma failure, qualification/independence, production/live activation, merge or Phase 3 authorization is approved by this response.


## DEC-P2-16 — Owner visual approval of the corrected Phase 2 Figma design baseline (P2-E12, #306)

On 30 November 2026 at 08:37 UTC the owner, Mark Allen Gbalazeh, wrote in the project thread (verbatim):

> I approve the corrected KoloVibe Phase 2 Figma design baseline for P2-E12 and issue #306, based on the verified repair evidence in PR #335 and my visual review of the corrected screens.
>
> This approval is limited to the Phase 2 design baseline. The 320 px / 200% text-scaling case, broader resource-state visual coverage and real-device Flutter accessibility tests remain mandatory at their appropriate later acceptance gates.
>
> Record the approval against the exact verified Figma revision and merge commit `19e4309`. Verify the completed CI results, update #306 and the Phase 2 report, and re-evaluate all 23 criteria.
>
> This does not approve Phase 3, staging deployment, production release or any unresolved Stage 1/2, security, accounting, research or legal gates.

Recorded against:

| Item | Value |
| --- | --- |
| Figma file | `ANaV0jnwjZ0LEcByTc98HP` (KoloVibe) |
| Verified revision | Live state read back at 2026-11-30T08:23:56Z ([final QA](../evidence/phase2-2026-11-30-p2e12-repair/figma-layout-qa-final.json)) and re-confirmed unchanged at 2026-11-30T08:38:51Z after the approval (612 roots, 35,333 visible descendants, 0 overflow/clipping/overlap/truncation). The Figma tool cannot create a named version (`saveVersionHistoryAsync` is unsupported), so the revision is identified by these read-back times. |
| Repository evidence | Merge commit `19e43099c2e62e3a768bcb379990de2e31f81119` (PR #335) |
| CI | PR head `7e9772d`: run 46382278985, 16 success, 5 skipped, 0 failed. Merge commit `19e4309`: run 46382422739, 15 success, 4 skipped, 0 failed; the post-merge "Publish verified shared and media worker images" job was still in progress when recorded |

Scope: P2-E12 Phase 2 design baseline only. Carried to later acceptance gates as mandatory: 320 px at 200% text scaling, broader resource-state visual coverage, and real-device Flutter accessibility tests. Not approved: Phase 3, staging deployment, production release, and any unresolved Stage 1/2, security, accounting, research or legal gate.


## DEC-P2-17 — Owner direction on the Phase 2 review (30 November 2026)

On 30 November 2026 at 08:53 UTC, the owner, Mark Allen Gbalazeh, sent "KOLOVIBE — PHASE 2 OWNER REVIEW AND REMAINING DECISIONS" to the project. The message as received ended mid-sentence in section 7; the owner resent the full section 7 at 09:18 UTC. The owner asked that this be recorded **as owner direction, not as fabricated technical, security, legal or independent review signatures**. DEC-P2-01..16 and DEC-P2-15-A remain in force.

| Section | Owner direction (summary of the verbatim message) | Where applied |
| --- | --- | --- |
| 1 Requirements | Accept the recommended direction of the 27-section workpaper, subject to exact section-level reconciliation; incorporate into the canonical PRD and SRS; preserve approved full-product requirements, measurable acceptance, role boundaries and traceability; historical MVP exclusions are not current scope; present sections with an unresolved material contradiction or external dependency separately | A section amendment opens each of the 27 sections of `platform_PRD_v0_2_scope_approved.md` and `platform_SRS_v0_2_scope_approved.md`; `detail_baseline_review.csv` records "Direction accepted" with no signature |
| 2 Architecture and contracts | Approve the twelve-service architecture, service ownership, canonical OpenAPI approach, RabbitMQ event catalogue, PostgreSQL isolation and stack. Preserve Finance-only monetary authority, non-cash Points, Identity-owned Notifications and Content-owned shared images. Complete the exact contract validation, authorization, lifecycle, idempotency, compatibility and recovery design reviews. No public consumer or advertiser website | [Contract design review](../architecture/PHASE-02_Contract_Design_Review_2026-11-30.md) |
| 3 Financial policy | Keep the approved 40/60 allocation in its documented direction (creator 40%, platform 60%); do not reopen 55/45. Approve the listed technical design principles. Independent qualified accounting review before Finance implementation (DR-FIN-04); unresolved accounting fields stay disabled | FIN accounting design (DEC-P2-17 section); provisional policy `finance` |
| 4 Privacy | Approve immediate disabling, session revocation, removal of public visibility, recoverable deletion states, legal holds, anonymization and restore-safe deletion. Resolve the 30-day recovery versus 30-day processing conflict with an exact deadline schedule; no silent extension, shortened recovery or destructive operation | [Deadline schedule recommendation](../architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md), awaiting the owner's choice |
| 5 Shared images | Approve the Content-owned pipeline with provisional limits for benchmarking: avatar 5 MB; business/event 10 MB; ad creative 10 MB; 25 MP; 8192 px; JPEG/PNG/WebP; SVG and animation off; 15 s decoder timeout; strip EXIF and GPS; private quarantine and sanitized derivatives. Validate them and present adjustments with measured evidence | Provisional policy `shared_images`; [benchmark](../evidence/phase2-2026-11-30-image-limits/README.md) |
| 6 Security | Approve the security architecture direction; retain per-peer HMAC, TLS verification, private networks, Gateway-only ingress, Identity step-up, privileged MFA, object authorization and financial SoD; prepare production mTLS; review all 49 STRIDE threats and correct genuine design defects; no runtime claims, no acceptance of unresolved critical/high risk, no fabricated assurance | [STRIDE design review](../architecture/PHASE-02_STRIDE_Design_Review_2026-11-30.md); mTLS section in the production assessment |
| 7 Infrastructure | Full text received 09:18 UTC. Retain the two-VM staging, Swarm, host Nginx, RabbitMQ, PostgreSQL, R2 and service boundaries; design a separate HA production AWS infrastructure; compare regions with dated evidence; evaluate RDS Multi-AZ against self-managed PostgreSQL; keep the DEC-P2-07 targets; distinguish routine HA from DR; present a costed recommendation for approval. Research, design and non-destructive validation only: no purchase, resize, region change, staging change, deployment, migration, DNS change or Phase 3 | [Production AWS architecture proposal](../architecture/PHASE-02_Production_AWS_Architecture_PROPOSED.md): provisional eu-west-1, Option A (RDS); $1,655.07 a month on demand for the stated assumptions. Region, option, cost ceiling, domain custody and responders await the owner; latency, legal and capacity inputs BLOCKED |

What this does **not** do: sign any Stage 1 or 2 review, supply independent accounting or security assurance, run research sessions, approve legal positions, authorize Phase 3, staging writes, Plan D, resizing, deployment or production. Production remains NO-GO.


## DEC-P2-18 — Account deletion deadline schedule (30 November 2026)

At 09:05 UTC the owner chose **"A plus immediate-delete option"** on the decision card "Which account deletion deadline schedule should KoloVibe use?" ([schedule](../architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md)). The 30-day recovery window is kept. Disabling, session revocation, token removal and hiding happen immediately. Irreversible erasure starts by day 30, live-system completion is verified by day 33 (72-hour confirmation budget) and backups age out by day 63. A person may choose immediate deletion, which completes within 72 hours. The values are recorded in the provisional policy with `production_enforcement: false`. The 72-hour budget must be measured on staging, and applicable legal review must confirm the schedule before production enforcement (#136). No destructive operation is authorized.


## DEC-P2-19 — Production provider and annual project budget direction

> **Historical budget interpretation superseded by DEC-P2-20 below.** The original instruction and cost-conflict findings remain dated evidence; production has its own ceiling and staging is separately funded. Provider/security/no-execution restrictions remain.

On 30 November 2026 the owner supplied “KOLOVIBE — PRODUCTION INFRASTRUCTURE REDESIGN: ORACLE CLOUD VS OVHCLOUD” in the active task. This is actual owner direction, not acceptance of the resulting design or fabricated reviewer assurance.

- **AWS is not approved for production.** Production hosting candidates are exclusively Oracle Cloud Infrastructure and OVHcloud. Existing AWS staging is retained without modification.
- Total annual **project** spending envelope is USD $500–$1,000; absolute planning ceiling $1,000/year, monthly equivalent $83.33. Include staging, hosting, storage/media, backups, domain, distribution, mandatory independent reviews, taxes/payment charges and contingency. Unknowns remain unpriced, never zero. This is a ceiling, not an authorization to spend or a guarantee that required work fits.
- PR #340's AWS production proposal is superseded as the selected-production candidate; preserve all historical evidence as research and a potential future HA reference.
- Complete provider/region/payment/ARM research, two/three-server and OCI free/paid alternatives, exact candidate plans, annual budget scenarios, security/recovery, capacity/scaling limitations and decision proposals. Preserve all twelve services and approved stack/auth/data boundaries; no feature cuts or unapproved dependencies.
- Final region remains conditional on actual Liberia latency and #136 legal review; sizing requires #274 measurements. No assumed free stock, payment eligibility, throughput or SLO achievement. Retain 99.9%, RPO15m, RTO4h and 25% headroom as existing targets; present any proposed acceptance change explicitly.
- No purchase/financial commitment, staging modification, production creation/deployment, DNS change, database migration or Phase 3. No merge authorization inferred. Keep P2-E22 BLOCKED until architecture, full budget, risks and evidence are reviewed and accepted; preserve all other Phase 2 gates.

Applied in the [canonical OCI/OVH production candidate](../architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md), with [research and reproducible costs](../evidence/phase2-2026-11-30-oci-ovh/README.md). Provider/topology/private transport, actual invoice/quote completeness, legal/account/payment confirmation and detailed architecture/security acceptance remain open; the already-decided provider restriction/ceiling/staging boundary are not asked again.


### DEC-P2-19 cost inputs supplied during research

The owner replied: **“Google Developer account $25, Apple Developer Account: $90, Domain: $10.00 Yearly, AWS staging: $100”**, then explicitly confirmed **“$100 per month”** for AWS staging. Record $1,200/year staging and $10/year domain, $90 Apple account on annual planning basis and $25 Google once; invoice/renewal/previous-payment coverage remains to verify. The Apple public $99/year price remains supplier research rather than overwriting the owner's reported amount. These inputs authorize no purchase or staging change and do not revise the $1,000 total-project ceiling. **Staging alone exceeds that ceiling; all three candidate budgets are OVER_BUDGET before mandatory unpriced reviews/operations.** DR-INF-04 requires an explicit reconciliation; do not exclude staging or silently raise the ceiling.


## DEC-P2-20 — Production budget clarification and conditional architecture direction

On 30 November 2026 the owner supplied “KOLOVIBE — DEC-P2-20 PRODUCTION BUDGET CLARIFICATION AND CONDITIONAL ARCHITECTURE DIRECTION”, referencing merged PR #341 / `7b4b556`. The identifier was absent from the canonical decision/governance registers and no open competing PR was returned at inspection; DEC-P2-20 is recorded here. This is actual owner direction, not a purchase or reviewer signature.

1. **Production hosting and supporting services:** USD500–1,000/year target, hard production planning ceiling USD1,000/year (approximately USD83.33/month). AWS staging is **separately funded, unchanged, USD100/month or USD1,200/year**, visible in overall project exposure. Staging is excluded from production subtotal and production contingency. This supersedes only DEC-P2-19's total-project-ceiling interpretation; AWS production remains unapproved and production providers remain OVHcloud/OCI only.
2. Reuse the canonical calculator and input/output evidence. Separate production recurring/one-time, staging, mandatory release/assurance and overall exposure. Retain all unpriced mandatory costs; reproduce existing-assumption first-year production sensitivities **USD447.19 Economy /639.58 Balanced /789.93 Recommended**, including10% contingency. These are known subtotals, not fully funded forecasts. Known Apple90 annual/Google25 once remain conservatively inside that requested sensitivity while shown as release expenses separately; no double counting or payment authorization. Scope/funding approval for unpriced release/assurance and infrastructure-specific portions remains required.
3. **Conditionally accepted preference:** OVHcloud Option B, three VPS-3,6 vCPU/12GB RAM/about100GB NVMe each; three Swarm managers with bounded workload scheduling, PostgreSQL primary/standby, three RabbitMQ quorum members, Cloudflare Tunnel/host Nginx, R2 and independent encrypted off-site backups. Indicative server hosting USD443.52/year. OCI **paid** compute is fallback; Economy/Balanced remain alternatives. USD210.07 remaining at the Recommended ceiling is **not spending authorization** and must cover unresolved production expenses plus their contingency.
4. Verify actual renewal/commitment/stock/Liberian Mastercard eligibility/private transport/failure domains/firewall/DDoS, #274 workload and Liberia latency, #136 legal/residency, DB/broker recovery, OCI ARM compatibility, complete backup/production costs. Do not infer unavailable evidence, expose private ports or introduce an unapproved transport dependency.
5. Retain99.9%, RPO15m, RTO4h,25% headroom, continuous WAL/daily independent encryption/monthly restore, privileged MFA, per-peer authentication, verified TLS/least privilege/financial SoD as **unproven targets/mandatory controls**. Any target change requires a measured explicit reviewed decision; no waiver.
6. Re-evaluate all23 Phase2 criteria. The staging-only budget conflict is **RESOLVED BY CLARIFICATION**, not P2-E22 acceptance. Provider/legal/workload/security/private-network/full-cost/actual architecture review and independent accounting/security/research/legal gates remain BLOCKED where evidence is missing.
7. No purchase/financial commitment, staging/DNS change, production provision/deploy, migration, live money/ads, merge or Phase3 authorization. Complete the research/design/reconciliation task and stop at remaining genuine evidence/review boundary.

Applied in [canonical architecture and DR-INF-01..05](../architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md), [existing financial model/evidence](../evidence/phase2-2026-11-30-oci-ovh/README.md) and [Phase2 report](phases/PHASE-02_Completion_Report.md). Conditional provider/topology preference, production budget scope and separately funded staging are settled and are not asked again.

## DEC-P2-21 — Owner decision on the E05/E06 open design choices O-1 to O-5

On 30 November 2026 at 12:13 UTC the owner supplied "KoloVibe — E05/E06 proposed owner decision", referencing PR #344 and review baseline `896a56114b541fd00795510e3d5e5b4bf2f06b99`. The identifier DEC-P2-21 was unused in the repository and in open pull requests at inspection, and is assigned here. This records owner direction on design choices. **It is not the owner's E05 or E06 review verdict, and it does not mark either criterion PASS.** The verdict is recorded separately, against the exact final contract revision and its hashes.

The owner accepted the recommended technical direction for O-1 to O-5 of the [review pack](phases/PHASE-02_Owner_Review_Session_E05_E06.md), subject to these conditions (owner's words):

1. **Idempotency:** Minimum 24 hours for nonfinancial writes. Financial idempotency and deduplication records must persist through the longest applicable unresolved workflow, dispute, refund, payout, reconciliation and legally required recordkeeping period. Exact per-capability expiry must be documented before activation.
2. **RabbitMQ retry:** Use an initial 2-second exponential backoff, full jitter and a 15-minute per-delay cap, with no more than 10 total delivery attempts. Define exactly whether the initial delivery counts, correct the retry-duration calculation, and verify behavior under failure injection.
3. **Privacy export DLQ:** Store only opaque identifiers and integrity metadata in dead-letter records. Do not store personal export payloads. Recover by securely re-requesting from the owning service under current authorization, privacy and retention requirements.
4. **Message signing:** Migrate the 21 existing unsigned routes to authenticated, signed domain-v1 messages during Phase 3 using a documented compatibility strategy, migration tests and explicit removal of unsigned acceptance.
5. **DLQ retention:** Retain the approved 14-day policy, with sensitive-data exclusions and authoritative obligations surviving broker expiry.

The E05 design must preserve deny-by-default authorization, object ownership, privileged MFA, public-projection restrictions, financial integrity, idempotency, compatibility and planned-operation isolation. The E06 design must preserve authenticated producers, restricted consumers, durable privacy fan-out, deduplication, recovery records and audited privileged replay.

These decisions authorize design corrections and later implementation planning only. They do not authorize production activation, infrastructure changes or Phase 3 entry.

### DEC-P2-21 engineering definitions and corrections

- **Attempt counting (condition 2).** "Total delivery attempts" includes the initial delivery. The initial delivery is attempt 1, at most 9 redeliveries follow, and a message whose attempt 10 fails transiently is dead-lettered. This narrows DEC-P2-08's "maximum 10 retry attempts", which could be read as 11 deliveries; the stricter owner wording governs.
- **Corrected retry-duration calculation (condition 2).** The review pack said the longest schedule was 2, 4 … 512 seconds then 900, about 32 minutes. That counted 10 redeliveries. With 10 total deliveries there are 9 delays, with upper bounds 2 × 2^(n−1) for n = 1 to 9: 2, 4, 8, 16, 32, 64, 128, 256 and 512 seconds. The worst-case cumulative backoff is **1,022 seconds (about 17 minutes)**. With full jitter each delay is uniform between 0 and its bound, so the expected total is about 511 seconds. The 900-second per-delay cap is enforced but not reached at this attempt limit. Handler run time and timeouts are excluded.
- **Failure injection (condition 2)** is a runtime obligation for Phase 3 #311. It is **NOT RUN**.
- **Per-capability idempotency expiry (condition 1)** is unset. A capability with no documented expiry keeps its writes unavailable (fail closed).

Applied in DOC-205 1.3.0-review (`x-governance.idempotency-retention`), catalogue 1.3.0-review (`transport.retry_policy`, `transport.privacy_export_recovery`, `transport.legacy_signing_migration`) and the [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml) (`rabbitmq`, `idempotency`). O-1 to O-5 are settled and are not asked again. P2-E05 and P2-E06 remain **BLOCKED** pending the owner's verdict on the final revision.

## DEC-P2-22 — Owner architecture decision on P2-E05 and P2-E06

On 30 November 2026 at 12:40 UTC the owner, Mark Allen Gbalazeh, acting as architecture reviewer under DEC-P2-01, supplied "KOLOVIBE — E05 AND E06 OWNER ARCHITECTURE DECISION". The baseline he reviewed is merged PR #345, commit `9d678135e91249faef01e60ca367a6e18d54fd92`, contract version 1.3.0-review. DEC-P2-22 was the next unused identifier at inspection. This is the owner's review decision in his own words. It is not a handwritten or digital signature, and it is not independent assurance.

**P2-E05, canonical OpenAPI (owner's words).** "I accept the proposed OpenAPI design baseline, subject to verification of the exact canonical revision and the following dispositions:"

| Item | Disposition |
| --- | --- |
| E05-1 | ACCEPT |
| E05-2 | ACCEPT |
| E05-3 | ACCEPT WITH CONDITION: public event projections only, with rate limiting and no sensitive inventory or purchaser information |
| E05-4 | ACCEPT |
| E05-5 | ACCEPT |
| E05-6 | ACCEPT WITH CONDITION: Finance remains the sole monetary authority, and order and payout lifecycle safeguards must be verified |
| E05-7 | ACCEPT under DEC-P2-21 |
| E05-8 | ACCEPT the technical design; independent accounting approval remains mandatory |
| E05-9 | ACCEPT |
| E05-10 | ACCEPT |
| E05-11 | ACCEPT the documented provider-wire exception |

**P2-E06, canonical RabbitMQ event catalogue (owner's words).** "I accept the proposed event catalogue design baseline with the following dispositions:"

| Item | Disposition |
| --- | --- |
| E06-1 | ACCEPT |
| E06-2 | ACCEPT |
| E06-3 | ACCEPT, preserving the unresolved Points privacy decision under E19 |
| E06-4 | ACCEPT WITH CONDITION under DEC-P2-21 |
| E06-5 | ACCEPT WITH CONDITION: complete the signed-envelope migration in Phase 3 |
| E06-6 | ACCEPT under DEC-P2-21 |
| E06-7 | ACCEPT |
| E06-8 | ACCEPT |
| E06-9 | ACCEPT |
| E06-10 | ACCEPT as tracked technical debt, with mandatory remediation at the assigned gate |

**Closure conditions (owner's words).** "Verify the exact contract hashes, complete canonical source review, and confirm successful CI on the merge commit. Subject to those checks and my confirmation of the review record, authorize P2-E05 and P2-E06 to PASS at the architecture-design level. Retain every later implementation, runtime, accounting, security, privacy, legal and provider verification requirement."

The owner also said: "Do not reopen approved decisions without evidence of a material defect. Do not fabricate review evidence or independent assurance. Do not start Phase 3 until its entry criteria are satisfied and explicit authorization is recorded."

### DEC-P2-22 closure checks (performed 30 November 2026)

| Check | Result |
| --- | --- |
| Exact contract hashes | At `9d67813`, SHA-256 of DOC-205 is `161a9a4c754e2f6abb06481d672b33078af688755ca98ba2292a70a5ba89c357`, the catalogue `aae04553c05a555aaf77d768988dcf44110516ba919206278e36cacd94339ef1`, the provisional policy `827eaac34b8c0b4ace0e93a50a527b2720591057262b22fd7ed65f945672f47b`, the contracts README `3e6495df725493dae59dabbf9e3475540ff738f21de885f33f9de6a43746267a` and the contract design review `5535d4043156479796678c5fdc9df26df8142f7114de2dcc7754aa7c593b7208`. All match section 6 of the [review pack](phases/PHASE-02_Owner_Review_Session_E05_E06.md). **PASS** |
| Canonical source review | At `9d67813`: DOC-205 validates as OpenAPI 3.1; `test_phase2_closure_contracts` 47 passed (pack counts, DEC-P2-21 rules, privacy fan-out); `test_full_application_contracts` 12 passed; `test_contract_copies_in_sync` 3 passed; `test_adr013_security_spec` 6 passed. No material defect found, so no approved decision is reopened. **PASS** |
| CI on the merge commit | GitHub Actions run 46420540563 on `9d67813`: 20 check runs, 16 succeeded, 4 conditional or manual skips, 0 failed. **PASS** |
| Owner confirmation of the review record | The review record is section 5 of the review pack. The owner confirms it by approving the merge of the pull request that adds it. **Until that merge, P2-E05 and P2-E06 stay BLOCKED on `main`** |

### Effect once confirmed

P2-E05 and P2-E06 **PASS at the architecture-design level only**. The Phase 2 count becomes **9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN**, and Phase 2 stays **BLOCKED**. Phase 3 is not authorized. These conditions are carried forward and are not satisfied by this decision:

- E05-3: public event projections only, rate limited, no sensitive inventory or purchaser data (verified at the Events implementation gate).
- E05-6: Finance stays the sole monetary authority; order and payout lifecycle safeguards are verified at runtime.
- E05-8: independent accounting approval stays mandatory (P2-E01, P2-E16, #141).
- E05-11: provider wire formats stay BLOCKED until a provider is named with verified documentation.
- E06-3: the Points privacy decision stays open under P2-E19.
- E06-4, E06-6 and E05-7: DEC-P2-21 rules, including failure injection (#311, NOT RUN) and per-capability idempotency expiry before activation.
- E06-5: the 21 unsigned legacy routes migrate to signed domain-v1 in Phase 3 (#305).
- E06-10: the legacy gaps are tracked technical debt with mandatory remediation at their assigned gate.
- All implementation, runtime, accounting, security, privacy, legal and provider verification named by DEC-P2-15-A.

## DEC-P2-23 — Organizer and advertiser membership roles follow their requirements (F-E02-1)

**Status: EFFECTIVE. The owner approved it by merging PR #347 (merge commit `3ed6c2d74b977578cc7bea82c99f2a4dbb239e42`) at 13:25 UTC, and confirmed it as O-E02-2 under DEC-P2-24.** On 30 November 2026 at 12:48 UTC the owner chose "Merge #346, fix in a follow-up" on the question of whether to hold PR #346 for this defect. The option read: "A separate PR adds organizer- and advertiser-specific role lists under a new DEC for your approval, without reopening E05." DEC-P2-23 was the next unused identifier at inspection. **The owner approves this decision by approving the merge of the pull request that records it.** Until then, it has no effect.

**Defect (F-E02-1).** DOC-205 1.3.0-review used one shared set of invitation and member schemas (`P2Invite`, `P2Member`, `P2MemberView`, `P2InvitationReceipt`, `P2MemberViewList`) for both organizers and advertisers. This let an organizer hold `analyst`, which EV-R-005 does not approve; five organizer reads granted it, and `P2OrganizerView` could not represent it. It also let an advertiser hold `checkin`, which AD-R-005 does not approve; no operation granted that role.

**Correction (DOC-205 1.3.1-review).**
- The shared schemas are replaced by organizer variants (roles `owner`, `manager`, `checkin`; invitations `manager`, `checkin`) and advertiser variants (roles `owner`, `manager`, `analyst`; invitations `manager`, `analyst`).
- `analyst` is removed from `membership_any` and the `x-authorization` text of the five organizer reads.
- No other authorization, state, privacy, financial or compatibility rule changes. Access only narrows.

E05 is not reopened. The DEC-P2-22 verdict was given against `9d67813`, and this decision is a narrowing correction recorded separately. Tests in `MembershipRoleContextTests` enforce the split.

## DEC-P2-24 — Owner review directions for E02, E04, E21, E17, E18 and E14

On 30 November 2026 at 13:30 UTC the owner, Mark Allen Gbalazeh, acting under DEC-P2-01, supplied "KOLOVIBE — PHASE 2 OWNER REVIEW DIRECTIONS FOR E02, E04, E21, E17, E18 AND E14". Review baseline: merged PR #347, commit `3ed6c2d74b977578cc7bea82c99f2a4dbb239e42`. DEC-P2-24 was the next unused identifier at inspection.

**What this decision is.** The owner accepts the recommended architecture directions "with the explicit requirement to apply and verify the listed corrections before changing acceptance verdicts". It authorizes design and documentation corrections and the preparation of a corrected acceptance package for a later formal owner review. **It is not a review verdict, signature or sign-off, and it changes no acceptance verdict.** P2-E02, P2-E04, P2-E14, P2-E17, P2-E18 and P2-E21 stay **BLOCKED** until the owner formally reviews the corrected revision. The Phase 2 count stays **9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN**.

| Criterion | Owner direction (owner's words, condensed only where marked) |
| --- | --- |
| P2-E02 Events | "Accept E02-1 through E02-12 as the proposed architecture direction, subject to the findings below." **O-E02-1 (a):** "Add signed, versioned Finance-to-Events facts for dispute resolution and refund failure, with strict schemas, durable recovery and idempotency. Finance remains the sole monetary authority. Ensure duplicate, delayed, reordered and contradictory outcomes are handled." **O-E02-2:** "CONFIRM DEC-P2-23. Organizer membership uses owner, manager and checkin; advertiser membership uses owner, manager and analyst." **O-E02-3 (a):** "Only administrators may revoke event reviewer grants. Preserve MFA, step-up, auditing and the ability to disable compromised administrator access." Also: "Ensure a ticket is issued only after verified Finance confirmation, late payments never reacquire inventory, refunds have recoverable terminal outcomes, and admission remains online-only. Apply the approved corrections to the canonical OpenAPI and RabbitMQ contracts, related ADRs and tests." |
| P2-E04 Notifications | "Accept the proposed Identity-owned Notifications architecture, subject to:" **O-E04-1 (a):** "Use an enumerated consent purpose and one authoritative server-owned consent record. The path and body must not conflict. Consent evidence and wording digest are generated and protected by the server; the existing marketing-consent API remains compatible through that same authority." **O-E04-2 (a):** "Use a proper configuration object rule and version preconditions. Require step-up for template publication and channel enablement. Keep emergency channel disabling immediate, authenticated, authorized and audited, without step-up delay." **O-E04-3 (a):** "as the initial provider retry policy, subject to provider rate limits, Retry-After handling, permanent-failure classification and Phase 3 verification. Preserve the inbox item and record failed delivery attempts without duplicate user-visible notifications." Also: "Keep the notification dispatcher isolated from authentication secrets and the Identity privacy queue." |
| P2-E21 ADRs | "Accept the recorded ADR-011 through ADR-023 directions subject to outstanding implementation and infrastructure gates." **O-E21-1 (a):** "Clarify ADR-021 to describe Cloudflare Tunnel connectors on at least two managers terminating at host-installed Nginx, with authenticated origin and no public 80/443 listener. Do not introduce an unapproved load-balancer service." **O-E21-2 (a):** "Keep production mTLS as a proposed defense-in-depth control until certificate issuance, renewal, rotation, revocation and failure tests are documented and reviewed." Also: "Retain all approved security and recovery targets without claiming they have been achieved." |
| P2-E17 Images | "Accept the shared Content-owned image pipeline design, subject to:" **O-E17-1 (a):** "Add avatar_profile and business_image as planned purposes with the approved limits and closed capability flags." **O-E17-2 (a):** "Consolidate the 16 pipeline policy keys into one authoritative schema, mapping previously approved values without inventing missing limits." **O-E17-3 (a):** "Keep all unmeasured worker, resource, storage and scanner settings fail-closed until properly measured. The 512 MiB/concurrency-one benchmark proposals are candidates, not verified staging capacity." Also: "Require sanitized derivatives, private quarantine, current ownership checks and no public delivery of unapproved objects." |
| P2-E18 Scope and risk | "Accept E18-1 through E18-7 subject to F-E18-1 being corrected through E14. Preserve comments, approved test-mode advertising, the no-ad-driven-Points rule, and the explicit exclusion of live streaming and a public consumer or advertiser website. Do not claim the Phase 3, Phase 7 or Phase 10 runtime tests have passed." |
| P2-E14 Traceability | "APPROVE O-E14-1 option (b). Replace the generic journey acceptance sentence for the 65 affected rows with feature-specific, measurable acceptance criteria derived strictly from the existing approved PRD, SRS and requirements references. Do not invent requirements or expand scope. Preserve the original 71 feature rows, 28-column structure, status classifications, requirement links, ownership and risk traceability. Add validation tests and submit the corrected matrix for my review. DO NOT record my Stage 1 product, technical or internal-security signatures until I have reviewed the completed feature-specific criteria." |

**Mandatory closure conditions (owner's words).**

1. Implement every authorized design and documentation correction.
2. Recheck the exact contract schemas, compatibility and security boundaries.
3. Refresh affected review-pack hashes and record the final revision.
4. Run the focused regression suites and exact-head CI.
5. Reevaluate each acceptance criterion individually.
6. Do not mark a criterion PASS while an unresolved design defect or mandatory owner-review requirement remains.
7. Update the canonical decision register, GitHub issues, traceability matrix, phase tracker and acceptance report.
8. Preserve all independent accounting, security, privacy, legal, supplier and runtime gates.

"Prepare the corrected acceptance package for a subsequent formal owner review. Do not start Phase 3, deploy infrastructure or activate payments or advertisements."

The corrections applied under this decision, and the per-criterion re-evaluation, are recorded in the [DEC-P2-24 corrected acceptance package](phases/PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md).

## DEC-P2-25 — Conditional Phase 3 entry and dependency-based development

On 2 December 2026 at 05:42 UTC the owner, Mark Allen Gbalazeh, supplied "KOLOVIBE — ACCELERATED FULL-PRODUCT DEVELOPMENT AUTHORIZATION". Section 2 asks for it to be recorded as DEC-P2-25, which was the next unused identifier at inspection. This is an owner governance amendment. It is not a review verdict, it declares no criterion PASS and it records no signature.

**Amendment (owner's words).** "I authorize conditional entry into Phase 3 while the remaining Phase 2 reviews and external assurance activities continue in parallel. … Amend the strict sequential phase-entry rule to permit dependency-based development." The authorization:

- "Permits implementation of approved and sufficiently specified features."
- "Permits local development, migrations against disposable test databases, automated testing and pull requests."
- "Permits parallel development across Phases 3–8 where dependencies are satisfied."
- "Does not falsely declare Phase 2 PASS."
- "Does not waive mandatory independent accounting, security, legal or regulatory assurance."
- "Does not authorize production deployment, live financial transactions, paid advertising, infrastructure purchases or destructive staging changes."

"Keep unresolved capabilities disabled until their specific requirements and release gates are satisfied."

**Technical decision delegation (owner's section 3, condensed).** Routine engineering and architecture decisions within the approved stack are delegated: defect and contract corrections, schema and migration improvements, security improvements that do not weaken approved protections, refactoring, performance, documentation, Figma consolidation with approved requirements, tests and dependency resolution. Material decisions are documented with their justification. The owner's approval is still required for any decision that materially changes product scope, financial policy, legal obligations, security risk acceptance, production spending, infrastructure commitments or destructive operations. Previously approved decisions are not asked again.

**Effect on the phase rule.** Mandate section 10 step 11 ("Stop and request authorization to begin the next phase") and the rule "Do not proceed to the next phase while the current phase has unresolved mandatory requirements" are amended as follows. Work in Phases 3 to 8 may start on a capability whose own requirements are approved and sufficiently specified, and whose upstream dependencies are satisfied. Each phase still closes only on its own exit criteria with evidence, and each still ends with a section 11 completion report. A capability whose requirement, policy value or external assurance is unresolved stays disabled behind its closed capability flag.

**What does not change.**
- Phase 2 stays **BLOCKED: 9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN**. Its open criteria continue in parallel, and the external items are tracked in the [external assurance tracker](phases/PHASE-02_External_Assurance_Tracker.md).
- Independent accounting, independent security assurance, legal, regulatory, store and supplier gates all remain mandatory at their release gates.
- Production stays NO-GO. No production deployment, live payment or payout, paid or live advertising, infrastructure purchase, production provisioning or destructive staging change is authorized. Staging changes still need the owner's consolidated deployment approval.
- The approved stack (Flutter, Django, PostgreSQL, RabbitMQ, Docker Swarm, Nginx, Cloudflare Tunnel, Cloudflare R2, FFmpeg, GitHub Actions; no Redis) and DEC-P2-19 and DEC-P2-20 are unchanged.

## DEC-P2-26 — Owner confirmation of P2-E02, P2-E04, P2-E17 and P2-E21

On 2 December 2026 at 05:48 UTC the owner, Mark Allen Gbalazeh, answered the decision card "Confirm E02, E04, E17 and E21 PASS at architecture-design level on eea6bde?" by choosing "Confirm all four". This records his confirmation as architecture reviewer under DEC-P2-01. It is his recorded choice, not a signature, and it adds no review finding of his.

**Revision confirmed.** Merge commit `eea6bde5cf898b97206c09167c5903c9db4e72f7` (PR #348): DOC-205 and the event catalogue at 1.4.0-review, with the DEC-P2-24 corrections applied. Merge-commit CI: 16 success, 4 skipped, 0 failed. The closure suite passed on that commit.

**Verdicts.** P2-E02 Events, P2-E04 Notifications, P2-E17 Images and consent and P2-E21 Stage 2 ADRs are **PASS at the architecture-design level only**, as for E05 and E06 under DEC-P2-22. No runtime, accounting, security-assurance or legal evidence is implied.

**Count.** Phase 2 becomes **BLOCKED: 13 PASS / 10 BLOCKED / 0 FAIL / 0 NOT RUN**. Still BLOCKED: E01, E03, E13, E14, E15, E16, E18, E19, E20 and E22.

**Not covered.** P2-E14 still needs the owner's review of the 65 feature-specific criteria and the Stage 1 product, technical and internal-security signatures; none is recorded. P2-E18 follows E14 (F-E18-1).

**Conditions carried forward.** These do not reopen the verdicts, and the capabilities stay disabled until they are met:
- E02: the Finance-to-Events delivery races (#305, #320) stay NOT RUN until runtime tests. Ticket sales stay disabled until EA-01 and EA-06 in the [external assurance tracker](phases/PHASE-02_External_Assurance_Tracker.md).
- E04: the provider retry and outage tests (#309) stay NOT RUN until runtime tests.
- E17: unmeasured image limits fail closed (#308). The avatar purpose's authorization owner is an owner scope value under profile-photo decision D-3, and avatar intents fail closed until it is set.
- E21: failover and TLS evidence for ADR-021 stays NOT RUN until runtime tests.


## DEC-P2-27 — Owner approval of the go-live approval pack, O1 to O13

On 12 December 2026 at 07:55 UTC the owner, Mark Allen Gbalazeh, answered the decision card "Approve the 13 owner decisions (O1 to O13) in the approval pack?" by choosing "Approve all as written". The pack is the "KoloVibe owner approval pack and go-live completion plan" of 12 December 2026, prepared from the open decision registers on `main` at `902b882`. This records his choices as product owner under DEC-P2-01. It is his recorded choice, not a signature, and it is not legal, accounting, security or store assurance.

**Approved values.** Every value is configurable, versioned and changeable by a later owner decision. Values marked *starting* are confirmed or corrected against staging measurements before production. The machine-readable copy is the `dec_p2_27` block of the [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml). Each implementation PR moves the values it uses into the live keys, with tests, so no key changes meaning without its code.

| Row | Decision IDs | Approved decision |
| --- | --- | --- |
| O1 | Release scope | Build the full approved product. The first public release ships the core: accounts, creators, video, feeds, comments, Points, moderation, notifications, Business, free events, and organizer and advertiser setup. Ticket sales, payouts, ad billing and live ads are built and tested in sandbox and stay behind closed flags until their external gates pass. |
| O2 | DR-EV-25 to DR-EV-28 | Register recommendations as written. The organizer chooses `no_refund` or `refund_until`, at least 24 hours before start. The platform fee is not refunded on buyer requests. Organizer cancellation gives an automatic, idempotent full refund including the fee. Separate `refund_review` and `dispute_review` grants with MFA and step-up. The requester is never the approver. A second approver is required above USD 100 or LRD 20,000 (*starting*). Dispute outcomes are dismiss, refund or reinstate, with a 14-day target. |
| O3 | DR-EV-44, DR-EV-45 | Ticket HMAC keys are generated offline by the owner, held as Docker Swarm secrets and rotated every 90 days. A retired key keeps verifying until 7 days after the last event it signed. Check-in opens 180 minutes before start and closes 120 minutes after end. |
| O4 | DR-AD-30 to DR-AD-35 | Register recommendations as written: feed and Explore native cards only; first ad after the 4th organic item, at most 1 in 6; per campaign per account 3 a day and 10 a week; contextual targeting only, no advertising ID; impression at 50% visible for 1 continuous second; click after 500 ms dwell; 24-hour hold; invalid traffic gives holds and alerts, with no automatic account penalty; an empty slot collapses. |
| O5 | DR-AD-40 | Option A: opt-in per purpose, off by default; users without consent see no sponsored items. The legal basis is confirmed by qualified counsel before release. |
| O6 | FP-GA-01 | Google Mobile Ads is built with Google's public test app ID and test ad units only. No AdMob account and no live units. Rewarded, interstitial and minors stay off. |
| O7 | #384 image pipeline | Idempotency expiry 24 hours. `avatar_profile` authority is Identity. Scanner: ClamAV in the sandboxed worker in addition to the structural check and re-encoding. Upload expiry 15 minutes. Quarantine 24 hours. Output at most 2 MB. Memory 512 MB, concurrency 1, CPU 10 seconds and scratch 256 MB (*starting*). Three JPEG derivatives at 160, 640 and 1280 px. |
| O8 | #383, #146 broker plan | Per-service RabbitMQ accounts with least-privilege grants. A dead-letter exchange that producers cannot write to (review finding L1 on #395). Timeouts: connect 10 seconds, publish 5 seconds, confirm 10 seconds. Per-peer Ed25519 keys as Swarm secrets, rotated every 90 days with a 30-day verification overlap. The legacy broker account is retired. |
| O9 | DR-BZ-08, DR-BZ-25, DR-BZ-28 | Ownership transfer only to an existing verified manager, with step-up by both parties and a 7-day cancellation window. Closure by the owner with step-up, reversible for 14 days. After closure the listing is hidden at once, inquiries stay read-only for 90 days and are then deleted, and reviews remain with the reviewer anonymized. No outward links in the first release. |
| O10 | #309 providers | Push through Firebase Cloud Messaging, with iOS delivery through APNs. Transactional email through Amazon SES. No SMS. Marketing messages are opt-in only. |
| O11 | Finance sandbox values | Rounding mode half-even, applied with the approved largest-remainder allocation. Allocation basis: finalized qualified views per creator, never Points. Shareable sources: network ads, direct ads and sponsorship; ticket face value is never shareable. A 30-day hold on new allocations. Statements are in-app only. These are sandbox values; production values need the independent accountant's review (EA-01). |
| O12 | DST-D3, #388 | The pilot audience is 18 and over, with an age gate at sign-up and an accurate store rating for user-generated content. No child-directed features. A lower age needs qualified child-safety and privacy advice. |
| O13 | Staging plans and Phase 2 records | Staging plans A, D, G, H, I and F are approved to run in that order from the owner's computer, with a read-back after each and a stop on any failed read-back. The owner directs that E14 and E18 be presented for his signature, and records the E13 waiver: stakeholder research is replaced by the pilot's structured feedback programme (#163, #167). |

**What this record does not do.**
- It changes no Phase 2 verdict. Phase 2 stays **BLOCKED: 13 PASS / 10 BLOCKED / 0 FAIL / 0 NOT RUN** until the E13 waiver and the E14 and E18 signatures are re-evaluated in their own reconciliation. The E14 and E18 signatures are not given by this record.
- It does not replace qualified legal advice (EA-03 to EA-05), independent accounting review (EA-01), independent security assessment and penetration testing (EA-02, #161), payment-provider evidence (EA-06), store and AdMob responses (EA-05, EA-09) or infrastructure quotes (EA-08).
- It authorizes no production deployment, store publication, live payment, payout, live advertising, purchase or destructive data change. Each needs its own explicit owner approval. Staging plans under O13 still run one at a time with read-back.
- `production_enforcement` stays `false`.

## DEC-P2-28 — Owner approval of the Figma parity recommendations, D-1 to D-10

On 12 December 2026 at 13:34 UTC the owner, Mark Allen Gbalazeh, answered the decision card "Approve the Figma parity recommendations D-1 to D-10?" by choosing "Approve all as written". The recommendations are those of the Claude Doc "Figma parity decisions D-1 to D-10" of 12 December 2026, for the open decisions in the [mobile design parity review](../design/mobile/parity.md) (#100). This records his choices as product owner under DEC-P2-01. It is not legal, privacy, security or store assurance.

| ID | Screens | Approved decision | Disposition |
| --- | --- | --- | --- |
| D-1 | M-006, M-010 | Identity issues a six-digit numeric email code with a short expiry, a per-code attempt limit and per-account rate limits. This is already implemented as [ADR-013 amendment A-1](../adr/ADR-013_Client_Authentication_and_Session_Security_v1.0_APPROVED.md#19a-amendment-a-1--six-digit-email-codes-2026-11-20) (six digits, 30-minute verification and 15-minute reset lifetimes, 5 attempts per code, send and origin limits); the parity review predates it. What remains is the six-box entry from the design. | Server done; build the six-box entry |
| D-2 | M-045 | The cover-moment slider in Edit details is the approved design for go-live. A frame-sprite endpoint is a later media-pipeline enhancement. | Accepted as built |
| D-3 | M-034 | The slow-connection state replaces the Data Saver sheet for go-live. Adaptive renditions are a later cost decision. | Accepted as built |
| D-4 | M-019 | The "Latest original" adaptation stays for go-live. Editorial curation needs a moderator console tool and is a later feature. | Accepted as built |
| D-5 | M-021 | Recent searches are stored on the device only, never on the server, with a Clear control, and cleared on sign-out. This is already implemented to the [recent-searches specification](../privacy/recent-searches.md), which keeps at most 8 entries for 14 days; the parity review predates it. The approved recommendation said "capped at 10"; the stricter specified values of 8 entries and 14 days are kept unless the owner asks for 10. The published privacy notice must carry the specified wording before a public build. | Built; privacy-notice wording outstanding |
| D-6 | M-027 | The second tab is "Trending" (global trending filtered to the creator). A per-creator popular sort is a later enhancement. | Accepted as built |
| D-7 | M-078 | The appeal form as built (statement and Send review request) is approved. Server-side eligibility stays the authority. | Accepted as built |
| D-8 | Brand | One mark is used for both the in-app emblem and the launcher and store assets. The owner chooses which mark. | Build after the owner's choice |
| D-9 | Plays | No public play counts at go-live. Counts stay creator-only analytics until fraud controls on views exist. | Accepted as built |
| D-10 | Photos | Profile photos use the O7 image pipeline with Identity as the `avatar_profile` authority (DEC-P2-27 O7), with ClamAV scanning and moderator review before a photo is public. | Build, subject to the moderation-policy confirmation |

**What this record does not do.** It changes no Phase 2 verdict. It does not replace the privacy review of the recent-searches notice, the moderation-policy confirmation for profile photos, or physical-device parity acceptance. The iPhone parity gate stays NO-GO until the build items land and the gate is re-run. It authorizes no deployment or store publication.

## DEC-P2-29 — Logging and alerting destinations for staging and production (OD-08)

On 13 December 2026 the owner, Mark Allen Gbalazeh, answered two decision cards on OD-08 (#145). At 04:42 UTC, in the C1 core-features thread, he chose AWS CloudWatch for staging logs and alerts, with alerts sent by SNS email. At 04:43 UTC he noted that production will not run on AWS. At 04:56 UTC, in the go-live plan thread, he answered "Where should production logs, metrics and alerts go?" by choosing "Grafana Cloud Free". This records his choices as product owner under DEC-P2-01. It is not privacy, legal or security assurance.

| Environment | Approved destination | Notes |
| --- | --- | --- |
| AWS staging | AWS CloudWatch Logs and alarms, with alert delivery by Amazon SNS email | Staging only. Connecting staging to CloudWatch changes AWS and runs only under an approved operations plan. Alert thresholds stay open |
| Production (OVHcloud, DEC-P2-20) | Grafana Cloud Free: logs, metrics, alert rules, synthetic uptime checks and on-call for up to three people, with alert email to the named on-call contact | Chosen because it runs off the production hosts, so it can report a whole-cluster outage, and it costs USD 0 within the DEC-P2-20 ceiling. Free-tier limits read on 13 December 2026 from [Grafana pricing](https://grafana.com/pricing/): 10k active metric series, 50 GB logs a month, 14-day retention, 3 users. Exceeding them needs a new owner decision, because the Pro tier (USD 19 a month plus usage) would exceed the remaining production budget |

**Conditions.**
- Only the redacted JSON logs and request ids from #145 (PR 433) are shipped. Logs never carry tokens, passwords, codes, payment data, private message bodies or raw media.
- Shipping logs to Grafana Labs is a cross-border transfer of operational data. Qualified privacy counsel confirms it under #136 (EA-03) before production logs are sent. Until then production log shipping stays off.
- The 14-day window is for operations only. Audit records stay in the Audit service under the approved retention schedule and are not replaced by Grafana Cloud.
- Grafana Cloud account creation, the ingestion token and the on-call contact are the owner's setup tasks. The token is a production secret held as a Docker Swarm secret and never committed.
- The collector (for example Grafana Alloy) is a new production component. It is resource-bounded within the DEC-P2-20 node envelopes and reviewed in the production readiness review (#164).

**What this record does not do.** It changes no Phase 2 verdict. It connects nothing, creates no account, changes no staging or AWS resource and authorizes no production deployment or spend. Alert thresholds, escalation policy and the on-call contact remain open.

## DEC-P2-30 — Owner approval of the C2 sandbox values, P1 to P7

On 13 December 2026 at 11:10 UTC the owner, Mark Allen Gbalazeh, answered the decision card "Approve the seven new C2 owner decisions (P1 to P7) in the plan?" by choosing "Approve all as written". The rows are those of the "New owner decisions from C2" section of the Claude Doc "KoloVibe production go-live plan" of 13 December 2026, raised by the C2 pull requests #445, #449, #450, #444 and #448. This records his choices as product owner under DEC-P2-01. It is not legal, accounting, security or store assurance.

Every value is a sandbox value, configurable and changeable by a later owner decision. The machine-readable copy is the `dec_p2_30` block of the [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml). Each implementation PR moves the values it uses into the live keys, with tests.

| Row | Decision IDs | Approved decision |
| --- | --- | --- |
| P1 | Ad decision lifetime | A served ad decision expires after 5 minutes (AD-Policies 3.1). |
| P2 | DR-AD-34 | More than 30 impressions or 5 clicks per account per hour are marked invalid and raise an alert, with no automatic account penalty (DEC-P2-27 O4). |
| P3 | Ad pricing basis | Direct campaigns are priced per 1,000 valid impressions (CPM). Staff set the rate per campaign. It is held in micro-minor units and rounded half-up once per invoice line. Sandbox invoices only. |
| P4 | DR-EV-25 to DR-EV-28 vocabularies | Buyer refund reasons `cannot_attend`, `event_changed`, `duplicate_purchase`, `other`. Review outcomes `within_terms`, `organizer_exception`, `outside_terms`, `fraud_suspected`. Dispute reasons `not_admitted`, `not_as_described`, `charged_incorrectly`, `other`. Policy version `events_refunds_2026_12`. |
| P5 | Ticket revocation | Organizers cannot revoke single tickets in the first release. Only staff with a `fraud_review` grant revoke a ticket. Organizers refund buyers by cancelling the event. |
| P6 | DR-FIN-05, DR-FIN-06, DR-FIN-07, DR-FIN-41 | The Finance control matrix, the eight Finance grants (`fin_preparer`, `fin_approver`, `fin_releaser`, `fin_reconciler`, `fin_policy_author`, `fin_policy_approver`, `fin_auditor`, `fin_fraud`) held by named administrators under MFA and step-up, two administrators for any grant change, and separate sandbox and live books, all as written in the Finance register. |
| P7 | DR-FIN-10, DR-FIN-13, DR-FIN-16 | Calendar-month periods in UTC, closed once, 5 days after month end, by two different Finance staff (preparer, then approver). Eligible creators are active, not restricted or suspended, 18 or over, with a verified email and the creator agreement accepted, in Liberia during the pilot. No currency conversion: pay in the currency earned. |

**What this record does not do.**
- It changes no Phase 2 verdict.
- Payout minimums and schedule (DR-FIN-18) and payee identity checks (DR-FIN-19) stay open for the Liberian lawyer and a payment provider. Production pool share, reserve, tax and FX stay open for the independent accountant (EA-01).
- It authorizes no production deployment, live payment, payout, live advertising, ad charging or purchase. `production_enforcement` stays `false`.

## DEC-P2-31 — Time-limited acceptance of High FFmpeg scan findings (18 December 2026)

On 18 December 2026 the CI image scan of the media worker started failing on `main` and on every pull request. Grype reported 10 High findings in Alpine's `ffmpeg 9.1-r0` (CVE-2026-151019, -151021, -151025, -151029, -151034, -151035, -151036, -151040, -151041 and -151042) and listed no fixed version. At 22:23 UTC, in the C1 core-features thread, the owner, Mark Allen Gbalazeh, answered "yes, i accept" to accepting that risk until a fix ships. This records his choice as product owner under DEC-P2-01. It is not independent security assurance.

| Item | Value |
| --- | --- |
| Scope | Exactly the 10 CVE ids above, on exactly `ffmpeg` version `9.1-r0`, type `apk`. Any other finding, FFmpeg version or new CVE still fails the scan |
| Rules | `.grype.yaml`, one exact rule per CVE. The scan gate itself (`fail-build: true`, `severity-cutoff: high`) is unchanged |
| Evidence | [`infra/docker/ffmpeg/risk-acceptance-2026-12-18.json`](../../infra/docker/ffmpeg/risk-acceptance-2026-12-18.json), taken from CI run 50366576089 |
| Expiry | 1 January 2027. `scripts/test_ffmpeg_risk_acceptance.py` fails CI on and after that date until the rules are removed or the owner renews the acceptance |
| Compensating controls | The minimal FFmpeg build (no network, short decoder and encoder allowlist) stays enforced against the built binary in CI. FFmpeg processes only creator uploads inside the worker. Media processing is not deployed to production |

**Follow-up.** Remove the rules as soon as Alpine ships a fixed `ffmpeg`, or as soon as research shows that the affected components are absent from the minimal build (the method of the retired 19 November exceptions). The 1 January 2027 date was set by Claude as a short review date and is the owner's to change. The components behind these CVEs were not researched for this record.

**What this record does not do.** It changes no Phase 2 verdict, deploys nothing and accepts no other finding.

## DEC-P2-32 — Brand mark: the K logo (Figma D-8)

On 19 December 2026 at 11:43 UTC the owner, Mark Allen Gbalazeh, answered "Which logo should KoloVibe use for its app icon and splash?" by choosing "K logo". At 11:55 UTC he asked for the change to be built. This settles the open choice in [DEC-P2-28](#dec-p2-28--owner-approval-of-the-figma-parity-recommendations-d-1-to-d-10) D-8 ("one mark for emblem, launcher and store assets; the owner chooses which mark"). It records his choice as product owner under DEC-P2-01. It is not trademark, legal or store assurance.

| Item | Decision |
| --- | --- |
| Brand mark | The owner-supplied K logo (`apps/mobile/assets/images/logo.png`, the same artwork as `apps/web_django/static/images/logo.svg`) is the one mark for the in-app emblem, the launcher icons, the native launch screens and the store assets |
| Not chosen | The Figma red play mark (`#E02736` rounded square with a white play triangle). The recommendation given with the choice noted that it closely resembles YouTube's app icon |
| Launch screens | Deep navy `#001539` with the K logo, matching the in-app splash (M-001) background |

**Known limits.**
- The largest copy of the artwork in the repository and its history is 558 × 569 px. Every copy, including the SVGs, wraps that same picture. The 1024 px store icon is enlarged from it. A vector or 1024 px or larger original from the logo's designer should replace it before store submission (launch checklist O-9).
- The Figma file still draws the red play mark in its emblem slots. The app now differs from those frames on purpose; updating the Figma frames is a separate design task.

**What this record does not do.** It changes no Phase 2 verdict. It submits nothing to a store and does not accept the iPhone parity gate, which needs a physical-device check of the icon and launch screens.

## DEC-P2-33 — Erasure-only workers for Business, Finance, Events and Advertising (E-09)

On 21 December 2026 the owner, Mark Allen Gbalazeh, answered the decision card "How should account deletion reach Business, Finance, Events and Advertising?" in the project thread by choosing **"Add erasure-only workers"**: four workers join the production stack, and while a feature stays closed they accept only Identity's delete and export requests. This records his choice as product owner under DEC-P2-01. It settles defect E-09 of the [local end-to-end test of 20 and 21 December 2026](../engineering/local_staging/Local_End_to_End_Test_2026-12-20.md): approved deletions never finished, because Identity's erasure fan-out reaches nine services and these four had no worker, so their exchanges never existed. It also resolves production blocker B-3 for erasure ([infra/production/README.md](../../infra/production/README.md)).

| Item | Decision as built |
| --- | --- |
| Processes | `business-consumer`, `finance-consumer`, `events-consumer` and `advertising-consumer` (queue workers), each with the matching `-dispatch` job that returns the erasure confirmations and export deliveries to Identity. Without the dispatchers Identity would still wait for the four replies |
| Switch | The worker-only capability `privacy_erasure` (`staging_runtime.capabilities.WORKER_CAPABILITIES`). It opens no route, the Gateway never carries it, and in production only these eight processes carry it, as a fixed value. The four API processes keep every feature closed |
| What a worker accepts | Outside local development: only `kolovibe.identity.privacy.erasure_requested.v1` and `export_requested.v1`, signed by Identity for that service. Any other event (Finance revenue and allocation facts, Events payment and refund facts, Advertising invoices) fails verification and is dead-lettered as terminal, never applied and never acknowledged as handled. Local development keeps the full workers |
| Unchanged | Signature, audience and producer verification, inbox idempotency, the bounded retry policy and dead-lettering. No money, payout, ticket or ad-charging path becomes reachable: Finance's payment-fact publisher stays local-only, and Finance's broker account in production cannot write to the Events exchange |
| Broker | One account per service: configure and read its own queue only; write its own exchange and Identity's |

**Owner inputs this adds.** `PROD_BROKER_CONNECT_TIMEOUT_SECONDS`, `PROD_BROKER_PUBLISH_TIMEOUT_SECONDS` and `PROD_BROKER_CONFIRM_TIMEOUT_SECONDS` for the Finance, Events and Advertising workers (no default is supplied). The resource tier is the existing `WORKER_*` set.

**What this record does not do.** It deploys nothing and opens no feature of the four services. It changes no Phase 2 verdict. Runtime acceptance needs a repeat of the end-to-end deletion journey on the local stack built from the merged code.
