# Archive register

**Established in Phase 1, 27 November 2026. Reconciled 20 December 2026 at `main` `b8d2fd9`.** This register lists every document that no longer governs active work. The active document for each subject is named in the [documentation index](../README.md); when an archived or removed document conflicts with it, the active document wins.

Two states are used:

- **Removed** documents were deleted from the working tree on 20 December 2026 to keep one source of truth per subject. Each one is still readable in Git history at commit `b8d2fd9` (for example `git show b8d2fd9:docs/planning/go_live_readiness.md`). No approval, signature or owner decision record was removed.
- **Archived in place** documents stay at their paths because a test, a tool, an owner-decision record or an active document still depends on them. They are historical and do not govern work.

## Removed on 20 December 2026 (in Git history at `b8d2fd9`)

| Removed | What it was | Superseded by |
| --- | --- | --- |
| `docs/requirements/platform_PRD_v0_1.md`, `platform_SRS_v0_1.md` | Earlier requirement drafts | PRD and SRS v0.2 (detail); [FP-000](../requirements/FP-000_Full_Product_Requirements_Baseline.md) (scope) |
| `docs/planning/go_live_readiness.md`, `liberian_platform_seven_stage_development_plan.md`, `security_first_development_16_week_tracker.md`, `security_first_development_tracker_v1_1.md` | Stage 1 to 6 pilot plan and the pre-mandate trackers | [Phase execution tracker](../governance/PHASE_EXECUTION_TRACKER.md); GitHub Issues and the Phase 2 to 11 milestones |
| `docs/engineering/reverification/EXECUTION_PROGRESS.md` | Record of the 25 to 27 November mandates | Phase execution tracker, section 4 |
| `docs/engineering/Stage3_Current_Status.md`, `Stage3_Implementation_Tracker.csv`, `Stage3_Open_Decisions.csv`, `Stage3_Technical_Foundation_Implementation_Plan_DRAFT_v1_0.md` | Stage 3 status, tracker, open decisions and plan | [Governance gate register](../governance/phase1/PHASE-01_Governance_Gate_Register.md); [DOC-209 open decisions](../architecture/DOC-209_Consolidated_Open_Decisions.csv); GitHub Issues |
| `docs/engineering/R1_Application_Tracker.md`, `API_Test_Deployment_Roadmap.md` | R1 feature and release history | [Feature traceability matrix](../governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv); phase execution tracker |
| `docs/mobile-live-integration-gaps.md` | Mobile integration gaps (stale) | Feature traceability matrix |
| `docs/engineering/R1_Web_Admin_Console_Codex_Prompt.md` | Historical prompt | Mandate and [`AGENTS.md`](../../AGENTS.md) |
| `docs/engineering/Oracle_Deployment_Preflight_2026-11-01.md`, `Oracle_VM_Infrastructure_Verification_Runbook.md`, `docs/architecture/DOC-208_Oracle_Network_Ports.csv`, `DOC-208_Oracle_VM_Implementation.mmd`, `docs/operations/Deployment_Verification_2026-11-03.md` | Oracle-era staging records | [AWS staging as-built record](../architecture/R1_AWS_Staging_As_Built_2026-11-23.md); production candidate in [`infra/production/`](../../infra/production/README.md) |
| `docs/history/` (Stage 2 change records v0.2 and v0.3, Stage 2 review handbook) | Stage 2 change records | [DOC-207 ADR register](../architecture/DOC-207_ADR_Register.csv) |
| `docs/ci-security-repair-stage1a.md` | Stage 1A CI repair note | [Dependency and security checks](../engineering/dependency-and-security.md) |
| Dated per-PR result notes: `docs/engineering/Phase1_*`, `Phase2_*`, `Phase3_*`, `Phase5_*` results of 23 November, `R1_Creator_Role_Synchronization.md`, `R1_FFmpeg_Scan_Exceptions_Retired_2026-11-27.md`; `docs/engineering/phase2/P2-01`, `P2-03`; `phase3/P3-02` to `P3-04`; `phase5/P5-01` to `P5-03`; the `phase7/P7-E*`, `phase8/AD-E*` and `phase9/P9-F0-F1`, `P9-F2a`, `P9-F4`, `P9-E5b` result notes; `docs/security/phase1/DRY-01`, `DRY-02`, `P1-01` to `P1-05`; `docs/operations/R1_AWS_Gateway_Prior_Release_v0.290.1_2026-11-21.md`, `R1_Media_Worker_Pidbox_Fix_2026-11-17.md`, `R1_Release_Reconciliation_v0_542_1_2026-11-27.md`, `R1_Staging_Runtime_Dependency_Matrix_2026-11-13.md` | Development evidence for single merged pull requests; nothing linked to them | The merged pull requests themselves; current status in the phase execution tracker and the feature traceability matrix |

## Moved or merged on 20 December 2026

Old paths still resolve in Git history at `b8d2fd9`. Every link in the repository was updated, except dated evidence hash lists and test-result files, which record the paths as they were.

| Old path | New path |
| --- | --- |
| `docs/mobile-design.md` | [`docs/design/mobile/README.md`](../design/mobile/README.md) |
| `docs/mobile-design-coverage.md`, `mobile-design-parity.md`, `mobile-design-r1-adaptations.md`, `mobile-ui-implementation.md` | `docs/design/mobile/coverage.md`, `parity.md`, `r1-adaptations.md`, `ui-implementation.md` |
| `docs/mobile-asset-manifest.json` | `docs/design/mobile/asset-manifest.json` |
| `docs/designed/` (108 Figma exports) | `docs/design/mobile/figma-exports/` |
| `docs/mobile-phase4-journey-matrix.md` | Removed; superseded by the parity review |
| `docs/architecture/ADR-003_007_*` and the four `docs/architecture/ADR-013_*` records | `docs/adr/` |
| `docs/architecture-decisions.md` | Merged into the [ADR index](../adr/README.md) |
| `docs/engineering-standards.md` | [`docs/engineering/standards.md`](../engineering/standards.md) |
| `docs/planning/Owner_Decisions_A-J_2026-11-25.md` | [`docs/governance/Owner_Decisions_A-J_2026-11-25.md`](../governance/Owner_Decisions_A-J_2026-11-25.md), beside the Phase 2 decision register |

## Archived in place

| Document | Kept because | Superseded by |
| --- | --- | --- |
| [DEC-001 and document register](../requirements/platform_documentation_register_and_DEC001.md), the Release 1 boundary | Owner decision record | Mandate; [FP-000](../requirements/FP-000_Full_Product_Requirements_Baseline.md) |
| R1 deferral statements in [PRD v0.2](../requirements/platform_PRD_v0_2_scope_approved.md) and [SRS v0.2](../requirements/platform_SRS_v0_2_scope_approved.md) (R2, R3, R4 labels) | The rest of v0.2 stays active as detailed requirements | FP-000 |
| Phase reports still linked from active records: `docs/engineering/phase6` to `phase12`, `reverification/`, `docs/security/phase*`, the remaining `phase2`, `phase3` and `phase9` notes | Dated evidence cited by the traceability matrix, runbooks or decision registers | Current status in the matrix and the tracker |
| [Phase 12 readiness report](../engineering/phase12/Phase12_Release_Readiness_Report.md) and [test matrix](../engineering/phase12/Phase12_Test_Matrix.md) (245 rows: 168 PASS, 1 FAIL, 37 BLOCKED, 39 NOT RUN; earlier figures superseded) | Historical acceptance evidence, generated by `scripts/phase11/matrix.py` | Phase 10 comprehensive testing |
| `infra/swarm/staging.yml` (Oracle stack) | Read by infrastructure contract tests | `infra/swarm/staging-aws.yml` |
| Staging reconciliations of 17 and 23 November | Dated evidence | 26 November staging verification (itself historical until re-verified) |
| [AWS production proposal](../architecture/PHASE-02_Production_AWS_Architecture_PROPOSED.md), [AWS price evidence](../evidence/phase2-2026-11-30-production-infra/README.md), `scripts/phase2_production_cost_model.py`, PR #340 | Historical cost research (DEC-P2-19) | [OCI versus OVHcloud candidate](../architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md) |
| The DEC-P2-19 total-project-ceiling interpretation (merged PR #341, `7b4b556`) | Owner direction is never rewritten | DEC-P2-20: production ceiling USD 1,000/year; AWS staging separately funded USD 1,200/year |
| Events, Advertising and Finance API Markdown proposals | Historical rationale with canonical pointers | [DOC-205 OpenAPI](../architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml) (sole canonical OpenAPI; `packages/contracts/openapi/health.yaml` retired, history at `41d662c`) |

## Closed duplicate issues

| Issue | Closed | Canonical |
| --- | --- | --- |
| #152 | 19 December 2026 | #310, #273 and #136 |
| #169 | 19 December 2026 | #301 |
| `docs/governance/Phase_Execution_Tracker.md` (#302) | Removed in Phase 1; history at `79d69eb` | Phase execution tracker |
