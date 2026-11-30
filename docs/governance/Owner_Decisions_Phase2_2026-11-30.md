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
| DEC-P2-08 | RabbitMQ design: maximum 10 retry attempts, exponential backoff+jitter, DLQ, proposed 14-day dead-letter retention, admin-only step-up replay and mandatory audit, idempotency, durable critical queues, confirms, ACK after durable processing, critical audit/financial failure alerts. Authoritative recovery records survive DLQ expiry for unresolved financial/audit/privacy obligations. No immediate staging broker change. |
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

On 30 November 2026 at 08:53 UTC, the owner, Mark Allen Gbalazeh, sent "KOLOVIBE — PHASE 2 OWNER REVIEW AND REMAINING DECISIONS" to the project. The message as received ends mid-sentence in section 7 ("Compare AWS Cape Town and appropriate European regions using documented"), and the rest has been requested. The owner asked that this be recorded **as owner direction, not as fabricated technical, security, legal or independent review signatures**. DEC-P2-01..16 and DEC-P2-15-A remain in force.

| Section | Owner direction (summary of the verbatim message) | Where applied |
| --- | --- | --- |
| 1 Requirements | Accept the recommended direction of the 27-section workpaper, subject to exact section-level reconciliation; incorporate into the canonical PRD and SRS; preserve approved full-product requirements, measurable acceptance, role boundaries and traceability; historical MVP exclusions are not current scope; present sections with an unresolved material contradiction or external dependency separately | A section amendment opens each of the 27 sections of `platform_PRD_v0_2_scope_approved.md` and `platform_SRS_v0_2_scope_approved.md`; `detail_baseline_review.csv` records "Direction accepted" with no signature |
| 2 Architecture and contracts | Approve the twelve-service architecture, service ownership, canonical OpenAPI approach, RabbitMQ event catalogue, PostgreSQL isolation and stack. Preserve Finance-only monetary authority, non-cash Points, Identity-owned Notifications and Content-owned shared images. Complete the exact contract validation, authorization, lifecycle, idempotency, compatibility and recovery design reviews. No public consumer or advertiser website | [Contract design review](../architecture/PHASE-02_Contract_Design_Review_2026-11-30.md) |
| 3 Financial policy | Keep the approved 40/60 allocation in its documented direction (creator 40%, platform 60%); do not reopen 55/45. Approve the listed technical design principles. Independent qualified accounting review before Finance implementation (DR-FIN-04); unresolved accounting fields stay disabled | FIN accounting design (DEC-P2-17 section); provisional policy `finance` |
| 4 Privacy | Approve immediate disabling, session revocation, removal of public visibility, recoverable deletion states, legal holds, anonymization and restore-safe deletion. Resolve the 30-day recovery versus 30-day processing conflict with an exact deadline schedule; no silent extension, shortened recovery or destructive operation | [Deadline schedule recommendation](../architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md), awaiting the owner's choice |
| 5 Shared images | Approve the Content-owned pipeline with provisional limits for benchmarking: avatar 5 MB; business/event 10 MB; ad creative 10 MB; 25 MP; 8192 px; JPEG/PNG/WebP; SVG and animation off; 15 s decoder timeout; strip EXIF and GPS; private quarantine and sanitized derivatives. Validate them and present adjustments with measured evidence | Provisional policy `shared_images`; [benchmark](../evidence/phase2-2026-11-30-image-limits/README.md) |
| 6 Security | Approve the security architecture direction; retain per-peer HMAC, TLS verification, private networks, Gateway-only ingress, Identity step-up, privileged MFA, object authorization and financial SoD; prepare production mTLS; review all 49 STRIDE threats and correct genuine design defects; no runtime claims, no acceptance of unresolved critical/high risk, no fabricated assurance | [STRIDE design review](../architecture/PHASE-02_STRIDE_Design_Review_2026-11-30.md); mTLS section in the production assessment |
| 7 Infrastructure (partial) | Retain the staging architecture and Docker Swarm; design separate production AWS infrastructure; compare AWS Cape Town and European regions (text incomplete) | Waiting for the rest of section 7 |

What this does **not** do: sign any Stage 1 or 2 review, supply independent accounting or security assurance, run research sessions, approve legal positions, authorize Phase 3, staging writes, Plan D, resizing, deployment or production. Production remains NO-GO.


## DEC-P2-18 — Account deletion deadline schedule (30 November 2026)

At 09:05 UTC the owner chose **"A plus immediate-delete option"** on the decision card "Which account deletion deadline schedule should KoloVibe use?" ([schedule](../architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md)). The 30-day recovery window is kept. Disabling, session revocation, token removal and hiding happen immediately. Irreversible erasure starts by day 30, live-system completion is verified by day 33 (72-hour confirmation budget) and backups age out by day 63. A person may choose immediate deletion, which completes within 72 hours. The values are recorded in the provisional policy with `production_enforcement: false`. The 72-hour budget must be measured on staging, and applicable legal review must confirm the schedule before production enforcement (#136). No destructive operation is authorized.
