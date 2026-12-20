# Archive register

**Established in Phase 1, 27 November 2026.** Documents listed here are **archived in place**: they are kept at their current paths so links and evidence stay intact, but they no longer govern active work. Where one conflicts with an active document in the [documentation index](../README.md), the active document wins. Nothing is deleted.

| Document | Kept as | Superseded by |
| --- | --- | --- |
| [DEC-001 and document register](../requirements/platform_documentation_register_and_DEC001.md) — the Release 1 boundary | Historical scope decision | Mandate; [FP-000](../requirements/FP-000_Full_Product_Requirements_Baseline.md) |
| [PRD v0.1](../requirements/platform_PRD_v0_1.md), [SRS v0.1](../requirements/platform_SRS_v0_1.md) | Earlier drafts | PRD and SRS v0.2 (detail), FP-000 (scope) |
| R1 deferral statements in [PRD v0.2](../requirements/platform_PRD_v0_2_scope_approved.md) and [SRS v0.2](../requirements/platform_SRS_v0_2_scope_approved.md) (R2, R3, R4 labels) | Historical. The rest of v0.2 stays active as detailed requirements | FP-000 |
| [Go-live readiness by stage](../planning/go_live_readiness.md) and issue #169's Stage 1 to 6 framing | Historical pilot plan | [Phase execution tracker](../governance/PHASE_EXECUTION_TRACKER.md); Phase 2 to 11 milestones |
| [Seven-stage development plan](../planning/liberian_platform_seven_stage_development_plan.md), [16-week tracker](../planning/security_first_development_16_week_tracker.md), [tracker v1.1](../planning/security_first_development_tracker_v1_1.md) | Historical plans | Phase execution tracker |
| [EXECUTION_PROGRESS.md](../engineering/reverification/EXECUTION_PROGRESS.md) | Record of the 25 to 27 November mandates | Phase execution tracker, section 3 |
| [Stage 3 status](../engineering/Stage3_Current_Status.md), [Stage 3 tracker CSV](../engineering/Stage3_Implementation_Tracker.csv), [Stage 3 open decisions](../engineering/Stage3_Open_Decisions.csv) | Historical | Governance gate register; GitHub issues |
| [R1 application tracker](../engineering/R1_Application_Tracker.md), [API test deployment roadmap](../engineering/API_Test_Deployment_Roadmap.md) | Feature and release history | [Feature traceability matrix](../governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv) |
| [Mobile live integration gaps](../mobile-live-integration-gaps.md) | Historical; some rows are stale (cover choice and playback are now built) | Feature traceability matrix |
| Phase reports in `docs/engineering/phase2` to `phase12`, `reverification/`, `docs/security/phase*` | Dated evidence | Remain evidence; current status is in the matrix and the tracker |
| [Phase 12 readiness report](../engineering/phase12/Phase12_Release_Readiness_Report.md) and [test matrix](../engineering/phase12/Phase12_Test_Matrix.md) (regenerated 19 December 2026 from its recorded results: 245 rows, 168 PASS, 1 FAIL, 37 BLOCKED, 39 NOT RUN; the earlier 244/162/39/43 and 165/4/37/39 figures are superseded) | Historical acceptance evidence, not current acceptance | Phase 10 comprehensive testing |
| Oracle deployment records (`Deployment_Verification_2026-11-03.md`, `Oracle_*`, DOC-208 Oracle files, `infra/swarm/staging.yml`) | Superseded environment | AWS as-built record and `staging-aws.yml` |
| Staging reconciliations of 17 and 23 November | Dated evidence | 26 November staging verification (itself historical until re-verified) |
| [`docs/history/`](../history/) | Stage 2 change records | ADR register |
| [Web console Codex prompt](../engineering/R1_Web_Admin_Console_Codex_Prompt.md) | Historical prompt | Mandate and agent instructions |
| [`infra/README.md`](../../infra/README.md) Oracle VM1 description (paragraphs 2 and 3) | Superseded in part on 19 December 2026; a banner points to the current sources | AWS staging (`infra/swarm/staging-aws.yml`, [AWS as-built record](../architecture/R1_AWS_Staging_As_Built_2026-11-23.md)); production candidate OVHcloud Option B (DEC-P2-20; open PR #477) |
| "Current implementation status" snapshots at `f6a43c2` and `888f9b6` in the [phase execution tracker](../governance/PHASE_EXECUTION_TRACKER.md) | Renamed "Prior" on 19 December 2026; text unchanged | Tracker section "Current implementation status (as of `cea6766`)" |
| Issues #152 and #169 | Closed as duplicates on 19 December 2026 | #310, #273 and #136 (privacy lifecycle, erasure, retention); #301 (phase tracking) |
| `docs/governance/Phase_Execution_Tracker.md` (#302) | Removed in Phase 1; available in Git history at `79d69eb`. Its content was merged into `PHASE_EXECUTION_TRACKER.md` | Phase execution tracker |

## Phase 2 contract consolidation (27 November 2026)

`packages/contracts/openapi/health.yaml` is retired; its history remains at `41d662c`. DOC-205 includes health operations and is the sole canonical OpenAPI. The Events, Advertising and Finance API Markdown proposals remain in place as historical rationale with canonical pointers. Current ADR reconciliation headers supersede conflicting historical ledger, provider and Points-basis text. No historical approval/signature is deleted.


## Production hosting direction — 30 November 2026 (DEC-P2-19)

[PR #340](https://github.com/Markcino/KoloVibe/pull/340), the [AWS production proposal](../architecture/PHASE-02_Production_AWS_Architecture_PROPOSED.md), [AWS price evidence](../evidence/phase2-2026-11-30-production-infra/README.md) and `scripts/phase2_production_cost_model.py` are retained **historical architecture/cost research and potential future HA reference**, superseded for production selection. Current canonical design is [OCI versus OVHcloud](../architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md). AWS production is not approved; AWS staging history and live configuration are unaffected. Earlier Oracle staging deployment records remain historical and do not establish the proposed OCI production environment.


## Budget scope clarification — DEC-P2-20,30 November 2026

The DEC-P2-19 total-project-ceiling interpretation and USD1,767.19/1,959.58/2,109.93 budget conflicts are historical findings, preserved at merged PR #341 / `7b4b556` and in dated owner/report records. DEC-P2-20 supersedes that interpretation: production hosting/support ceilingUSD1,000/year; AWS staging separately fundedUSD1,200/year. The existing canonical OCI/OVH calculator/input/output now separates these and mandatory release/assurance exposure. Do not rewrite original owner direction or treat the old conflict as current; no second cost calculator or approval of missing expenses is created.
