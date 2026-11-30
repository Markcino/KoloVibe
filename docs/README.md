# Documentation index

**This is the authoritative documentation index (Phase 1, 27 November 2026).** Each subject has exactly one canonical source. Other documents on the same subject are supporting detail or archived evidence; when they conflict, the canonical source wins. Superseded documents are listed in the [archive register](archive/ARCHIVE_REGISTER.md) and kept in place. Link to sources instead of copying requirements, decisions or status into new summaries.

## Governance (read first)

| Subject | Canonical source |
| --- | --- |
| Mandate and phase rules | [Full application mandate, 27 November](governance/Full_Application_Mandate_2026-11-27.md) |
| Where execution stands, phase plan, carry-over | [Phase execution tracker](governance/PHASE_EXECUTION_TRACKER.md) and GitHub issue [#301](https://github.com/Markcino/KoloVibe/issues/301) |
| Agent instructions | [`AGENTS.md`](../AGENTS.md) (`CLAUDE.md` and `.github/CLAUDE.md` point to it) |
| Work and defect tracking | GitHub Issues, Phase 2 to 11 milestones |
| Approval gates and open decisions | [Governance gate register](governance/phase1/PHASE-01_Governance_Gate_Register.md), pointing to the source decision registers below |

## Canonical source per subject

| Subject | Canonical source | Status | Supporting detail |
| --- | --- | --- | --- |
| Full-product scope and requirement sets (PRD and SRS index) | [FP-000](requirements/FP-000_Full_Product_Requirements_Baseline.md) | Active index | [Scope baseline](governance/phase1/PHASE-01_Full_Product_Scope_Baseline.md) |
| Detailed requirements, core platform | [PRD v0.2](requirements/platform_PRD_v0_2_scope_approved.md), [SRS v0.2](requirements/platform_SRS_v0_2_scope_approved.md) | Scope approved, detail draft (#133); R1 deferral statements archived | [DOC-006 points rules](requirements/DOC-006_Engagement_Points_Rules_DRAFT.md) |
| Detailed requirements, Business | [BIZ reconciliation](requirements/BIZ-Requirements_Reconciliation_PHASE6A.md) | Design approved (#218) | [DOC-020](requirements/DOC-020_Business_Requirements_and_Scope_PROPOSED.md), [Business package](architecture/business/README.md) |
| Detailed requirements, Events | [EVT requirements](requirements/EVT-Requirements_PRD_SRS_PROPOSED.md) | Scope approved (H); detail PROPOSED | [Events package](architecture/events/README.md) |
| Detailed requirements, Advertising | [AD requirements](requirements/AD-Requirements_PRD_SRS_PROPOSED.md) | Scope approved (I); detail PROPOSED | [Advertising package](architecture/advertising/README.md) |
| Detailed requirements, Finance | [FIN requirements](requirements/FIN-Requirements_PRD_SRS_PROPOSED.md) | Scope approved (J, sandbox); detail PROPOSED | [Finance package](architecture/finance/README.md) |
| Detailed requirements, notifications | [FP-NT](requirements/FP-NT_Notifications_Requirements_PROPOSED.md) | APPROVED (27 Nov, 12:26 UTC); placement approved (GD-03) | Identity notification module, #309 |
| Detailed requirements, payments and payouts | [FP-PAY](requirements/FP-PAY_Payments_and_Payouts_Requirements_PROPOSED.md) | APPROVED (27 Nov, 12:26 UTC); sandbox only | FIN F5, EVT E5, AD A7 |
| Detailed requirements, Google mobile ads | [FP-GA](requirements/FP-GA_Google_Mobile_Ads_Requirements_PROPOSED.md) | APPROVED (27 Nov, 12:26 UTC); test units only | AD requirements |
| Detailed requirements, store distribution | [FP-DST](requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md) | APPROVED (27 Nov, 12:26 UTC) | [Policies page](../apps/policies/README.md) |
| Detailed requirements, comments | [FP-CM](requirements/FP-CM_Comments_Requirements_PROPOSED.md) | APPROVED (27 Nov, 12:26 UTC); scope approved (GD-07) | Moderation reports |
| Feature traceability | [Feature traceability matrix](governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv) | Active | [DOC-007](requirements/DOC-007_Traceability_and_Signoff_DRAFT.md) (sign-off record, #134) |
| Owner decisions | [Owner decisions A to J](planning/Owner_Decisions_A-J_2026-11-25.md) | Approved | [Gate register](governance/phase1/PHASE-01_Governance_Gate_Register.md) |
| Open decisions | [DOC-209 consolidated open decisions](architecture/DOC-209_Consolidated_Open_Decisions.csv), scoped by recorded owner decisions | Active; scoped approvals and remaining reviews distinguished | Per-area numbered-phase decision proposals are historical rationale where superseded |
| Software architecture and ADRs | [DOC-207 ADR register](architecture/DOC-207_ADR_Register.csv) | Mixed (per ADR) | [ADR files](architecture/), [`adr/`](adr/), [architecture decision summary](architecture-decisions.md), [DOC-208 diagram](architecture/DOC-208_Architecture.mmd) |
| Service boundaries and ownership | [Scope baseline, section 4](governance/phase1/PHASE-01_Full_Product_Scope_Baseline.md#4-service-boundaries) | Structural boundaries approved GD-01 to GD-06; [current ownership review](architecture/PHASE-02_Data_Ownership_Review.md) | [Repository layout](engineering/repository-layout.md) |
| Production infrastructure, production budget and project exposure | [OCI/OVH production design candidate](architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md) | DEC-P2-20: production-only ceilingUSD1,000/year; separately funded unchanged stagingUSD1,200/year; conditional OVH OptionB/OCI paid fallback preference; complete acceptance BLOCKED | [Official research and cost inputs/output](evidence/phase2-2026-11-30-oci-ovh/README.md); ADR-023; INF-01..14; AWS PR340 historical |
| As-built infrastructure blueprint | [AWS staging as-built](architecture/R1_AWS_Staging_As_Built_2026-11-23.md) | Historical snapshot until re-verified | [`infra/`](../infra/README.md), [network ports](architecture/DOC-208_Network_Ports.csv) |
| ERD and database schema | Django migrations in each `services/*/service/migrations/` (authoritative for built services); [DOC-204 ERD](architecture/DOC-204_ERD.mmd) | ERD is illustrative; [ownership review](architecture/PHASE-02_Data_Ownership_Review.md) reconciles target vs built; signatures open (#141) | Per-area ERDs in `architecture/business`, `events`, `advertising`, `finance` |
| API contracts | [DOC-205 OpenAPI](architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml) | 1.2.0-review; field-level/schema/role/lifecycle/privacy/compatibility candidate; implemented path/method parity retained; actual review/provider gates open #305/#141 | Per-area API proposals |
| Event contracts | [RabbitMQ event catalogue](../packages/contracts/events/catalogue.yaml) | REVIEW REQUIRED (#305); built and planned wire formats distinguished | Each service's `events.py`; Audit uses signed HTTP, not broker |
| RBAC and authorization | [DOC-004 RBAC matrix](requirements/DOC-004_RBAC_Matrix_DRAFT.md) | Draft | Console route-security matrix test; Business authorization matrix |
| User journeys | [DOC-005](requirements/DOC-005_User_Journeys_DRAFT.md) | Draft | Per-area journey documents |
| Figma screen inventory | [Mobile design coverage register](mobile-design-coverage.md); Figma file [`ANaV0jnwjZ0LEcByTc98HP`](https://www.figma.com/design/ANaV0jnwjZ0LEcByTc98HP/KoloVibe?node-id=0-1) | 108 approved frames; [Phase 2 frame register](design/PHASE-02_Figma_Frame_Register.csv) maps160 requirements to153 canonical screen concepts+3 architecture frames; actual 612-root layout/large-text acceptance FAIL, owner approval pending (#306) | [Parity](mobile-design-parity.md), [R1 adaptations](mobile-design-r1-adaptations.md), [Business screen inventory](architecture/business/BIZ-Flutter_Screen_Inventory_PROPOSED.md), [asset hashes](mobile-asset-manifest.json) |
| Security requirements and threat model | [DOC-203 STRIDE register](architecture/DOC-203_STRIDE_Risk_Register.csv) and [DOC-206 control verification matrix](architecture/DOC-206_Control_Verification_Matrix.csv) | Review open (#140) | [Security review](security/SECURITY-REVIEW.md), `security/phase*` |
| Privacy requirements | [Account erasure plan](privacy/account-erasure-plan-PROPOSED.md) under Decision C | Mechanism approved; values open (#136) | Other files in [`privacy/`](privacy/) |
| Deployment and operations | [Deployment and rollback runbook](operations/R1_Deployment_and_Rollback_Runbook_2026-11-14.md) | Active for staging | [`operations/`](operations/) dated records |
| Current staging evidence | [27 November read-only check](operations/R1_AWS_Staging_Readonly_Check_2026-11-27.md) | Current for v0.542.1 (69 commits behind `main`) | [26 November staging verification](operations/R1_AWS_Staging_Verification_2026-11-26.md), release reconciliation records |
| Testing strategy and acceptance criteria | [Phase execution tracker](governance/PHASE_EXECUTION_TRACKER.md) phase exit criteria; mandate section 10 | Active; the full test strategy is a Phase 10 deliverable | Phase 12 matrix (historical) |
| Engineering standards | [Engineering standards](engineering-standards.md) | Active | [Dependency and security checks](engineering/dependency-and-security.md), [FND-01](engineering/FND-01_repository_governance.md) |

## Document control

Draft, proposed, approved and archived states stay distinct; "scope approved" does not approve every detail. Git holds readable text editions of some Word and Excel sources without their original formatting. When a scope, architecture or security decision changes, update its canonical source and this index in the same pull request. Do not copy credentials, threat details or personal data into documentation.

## Current Phase 2 review records — 30 November 2026

[Owner decisions DEC-P2-01..15](governance/Owner_Decisions_Phase2_2026-11-30.md) governs scoped approvals. [Derived provisional policy](architecture/PHASE-02_Provisional_Policy.yaml) is canonical for numeric sandbox/default inputs, not deployed or production policy. [Consolidated packet](governance/phases/PHASE-02_Review_and_Decision_Packet.md), [formal gate report](governance/phases/PHASE-02_Completion_Report.md), and [approved amendments](governance/phases/PHASE-02_Gate_Amendments_PROPOSED.md) separate design, actual reviews, later runtime and external gates. DEC-P2-15-A approves all 16 amendments as written; current design/research/reviews and later mandatory verification remain. Phase 3 is unauthorized.

Technical review inputs: [image pipeline](architecture/PHASE-02_Shared_Image_Pipeline.md), [production/security/recovery assessment](architecture/PHASE-02_Production_and_Security_Assessment.md), [Liberia provider assessment](architecture/finance/FIN-Liberia_Provider_Assessment.md), [staff invoicing](architecture/advertising/AD-Staff_Mediated_Invoicing_Candidate.md), [design interaction references](design/PHASE-02_Interaction_Contract_Manifest.json), [actual Figma validation](evidence/phase2-2026-11-30/figma-readback.json). DEC-P2-17 review outputs (30 November): [contract design review](architecture/PHASE-02_Contract_Design_Review_2026-11-30.md), [STRIDE design review](architecture/PHASE-02_STRIDE_Design_Review_2026-11-30.md), [privacy deadline schedule](architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md), [image-limit benchmark](evidence/phase2-2026-11-30-image-limits/README.md), [historical AWS research](architecture/PHASE-02_Production_AWS_Architecture_PROPOSED.md), superseded for production selection by DEC-P2-19 and the [OCI/OVH candidate](architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md). These supplement their canonical authorities, not duplicate endpoints/policies. Historical27 November evidence remains dated and is not current acceptance.
