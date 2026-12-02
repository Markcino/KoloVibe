# Phase 2 closure and Phase 3 entry decision package

**30 November 2026. Prepared for Mark Allen Gbalazeh** in response to his request of 11:50 UTC. The review baseline is `main` at `7373039`, which includes PR #342 and DEC-P2-20. This package is not a review signature, a waiver or a phase acceptance. Passing CI is not treated as formal acceptance. No approved decision is asked for again. DEC-P2-01 to DEC-P2-20, DEC-P2-15-A, decisions A to J, GD-01 to GD-08 and the approved FP sets remain in force.

> **DEC-P2-24 (30 November 2026, 13:30 UTC).** The owner's directions for E02, E04, E21, E17, E18 and E14 are applied and verified. The [corrected acceptance package](PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md) lists each change and re-evaluates every criterion. The verdict below is unchanged, and each of the six criteria now waits on the owner's formal review of the corrected revision.

## Decision summary

| Question | Answer |
| --- | --- |
| Phase 2 verdict | **BLOCKED. 9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN** (gate verdicts; E05 and E06 PASS at the architecture-design level under DEC-P2-22, see section 1a. Before DEC-P2-22: 7 PASS / 16 BLOCKED) |
| Can Phase 3 start now? | **Conditionally, since 2 December 2026 under [DEC-P2-25](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-25--conditional-phase-3-entry-and-dependency-based-development).** Dependency-based development of approved capabilities may proceed while Phase 2 stays BLOCKED. *Superseded answer (30 November): "No", under the original mandate section 10 rule.* All 14 BLOCKED criteria remain mandatory |
| What is left that engineering controls? | **Nothing that can change a verdict.** This pass found and fixed one design defect and two documentation errors (section 2). Every remaining blocker needs a person: the owner's own design reviews, an independent accountant, independent security assurance, real stakeholder sessions, legal advice or supplier quotes |
| Fastest route to Phase 2 closure (originally "to Phase 3 entry") | Owner reviews first (6 criteria remain that close on the owner's own recorded review alone; E05 and E06 are done), with independent accounting, security assurance, legal review, research sessions and supplier quotes running in parallel (section 4) |
| Infrastructure | Untouched. No staging, production, DNS, purchase or Phase 3 work was done |

## 1. Re-evaluation of all 23 criteria

The seven PASS criteria keep their existing evidence: E07, E08, E09, E10 and E11 (approved requirement sets), E12 (DEC-P2-16 design baseline) and E23 (validation and CI). This pass changes none of them. E23 is re-checked on this PR's head before merge, as for every PR.

For each of the 14 BLOCKED criteria, the table shows who can close it. E05 and E06 left this table under DEC-P2-22 (section 1a). "Owner" means Mark acting as architecture reviewer and internal technical-security coordinator under DEC-P2-01; that review is real and recordable, but it is not independent assurance. "External" means a person other than the owner is required by the criterion text.

| ID | What already exists (design evidence) | Exact gap that keeps it BLOCKED | Who can close it | Completion plan |
| --- | --- | --- | --- | --- |
| E01 Finance ADR | ADR-FIN-001, AC-01..11 accounting workpapers, strict contracts, DEC-P2-17 finance principles | Independent qualified accounting design review of the posting design | **External: independent accountant**, plus the owner's architecture review | Engage the accountant (#141). Give them [FIN-Accounting_Design_PROPOSED.md](../../architecture/finance/FIN-Accounting_Design_PROPOSED.md) and AC-01..11 at the review commit. Record their findings and the owner's decision in the review record format (section 5) |
| E02 Events ADR | ADR-EVT-001, reservation/order/ticket/check-in/refund saga, sandbox inputs 600 s / 5% / 7 days | Actual Events saga and ownership design review | **Owner** | Owner reviews the [E02 review pack](PHASE-02_Owner_Review_Session_E02.md) (ADR-EVT-001, 85 Events operations, 15 catalogue routes, 18-row scenario table, findings F-E02-1 to F-E02-4, all applied under DEC-P2-24), then records PASS or findings against the corrected revision (#304, #141) |
| E03 Advertising ADR | ADR-AD-001, direct-only billing facts, test-only Google SDK, [staff invoicing candidate](../../architecture/advertising/AD-Staff_Mediated_Invoicing_Candidate.md) | (a) Actual design review; (b) written store and legal response on the purchase boundary | (a) **Owner**; (b) **External: store and legal** | Owner records the design review. Owner requests written guidance from Apple and Google on the staff-invoice channel, and legal review (#322, #165). Purchases stay unavailable in Flutter until the answers exist |
| E04 Notifications ADR | ADR-NT-001, 19 resolution rules, preference and consent matrix, token lifecycle | Actual Identity recipient, consent and dispatcher design review | **Owner** | Owner reviews the [E04 review pack](PHASE-02_Owner_Review_Session_E04.md) (ADR-NT-001, 15 Notifications operations, 9 context reads, 19 recipient rules, findings F-E04-1 and F-E04-2 and choices O-E04-1 to O-E04-3, applied under DEC-P2-24), then records the decision against the corrected revision (#309) |
| E13 Stage 1 research | DOC-003 with 12 role walkthrough cards; 27 section workpapers; DEC-P2-17 direction on all 27 sections | Actual stakeholder sessions and findings (NOT RUN). The approved criterion text allows "a separately justified explicit waiver"; none has been proposed | **External: real participants**, coordinated by the owner | Run the 12 [DOC-003](../../requirements/DOC-003_Stakeholder_Research_Proposed.md) walkthroughs with real people in the named roles, record sanitized findings, and decide each finding (#133). A waiver is the owner's choice alone, needs a written justification, and is not recommended here |
| E14 Stage 1 traceability | 71-feature matrix, 102 approved rows, journey, risk, test and owner links | Actual product, technical and security review and signatures | **Owner** | Owner reviews the [E14 review pack](PHASE-02_Owner_Review_Session_E14.md), reviews the 65 feature-specific criteria drafted under DEC-P2-24 (O-E14-1 b), and only then signs the Stage 1 traceability record (#134). Signatures are by role; DEC-P2-01 assigns these roles to Mark |
| E15 STRIDE | 49 threat workpapers, 49 control rows, DEC-P2-17 design review (3 defects corrected, 11 open items) | Actual security design review **and** qualified independent assurance. No critical or high risk may be accepted to pass | **Owner, plus External: qualified security assessor** | Owner records the internal review. Engage a qualified independent assessor (#140) to review the [49 rows](../../architecture/DOC-203_STRIDE_Risk_Register.csv) and the STRIDE design review at the review commit |
| E16 Data/API walkthrough and Stage 2 | DOC-204 ownership, data ownership review, AC-01..11 | Actual accounting and data/API walkthrough findings and dated Stage 2 signatures | **External: independent accountant**, plus **Owner** signatures | Same accountant engagement as E01. Owner runs the data/API walkthrough and signs Stage 2 after the accounting findings (#141) |
| E17 Images and consent | Content pipeline design, DEC-P2-17 limits, 13/13 malformed-image benchmark | Image and security design review; unmeasured values, now null fail-closed keys in `shared_images` (memory limit, concurrency, scratch, expiry, quarantine retention, variants, scanner) | **Owner** | Owner reviews the [E17 review pack](PHASE-02_Owner_Review_Session_E17.md) (pipeline, limits, F-E17-1 purposes and F-E17-2 policy names, applied under DEC-P2-24; unmeasured values stay fail-closed and are measured in Phase 3, and the benchmark's 512 MiB and concurrency 1 are candidates only) against the corrected revision (#308, #149) |
| E18 Scope reconciliation | GD-07, FP-CM, FP-GA and DEC-P2-10 supersede the R1 exclusions | Actual scope, risk and test trace review | **Owner** | Owner reviews the [E18 review pack](PHASE-02_Owner_Review_Session_E18.md) and records the decision against the corrected revision, after the E14 criteria review (#135). The no-ad-driven-Points runtime test belongs to Phases 3, 7 and 10 under DEC-P2-15-A |
| E19 Privacy, retention, residency | DEC-P2-04 schedule, DEC-P2-18 deletion schedule, restore-safe design, privacy fan-out (completed in this pass) | Actual privacy design review and applicable legal review | **Owner, plus External: legal** | Owner records the privacy design review. Qualified legal review (#136) covers the status of Liberia's Data Protection Act, transfer rules and retention terms |
| E20 Points and general release | Non-cash Points, 40/60, explicit net-pool, rounding, tax, FX and reserve questions; unresolved fields disabled | Net-pool, rounding, tax, FX and correction policy design review | **External: independent accountant** (and legal for commercial terms), with the owner's decision | Covered by the same accountant engagement as E01, with legal review for commercial terms (#137). The owner then approves sandbox values with the wording in the review packet (P2-R03) |
| E21 Stage 2 ADRs | DOC-207/209 directions, DEC-P2-20 provider preference, mTLS plan | Actual architecture decision review | **Owner** | Owner reviews the [E21 review pack](PHASE-02_Owner_Review_Session_E21.md) (ADR-011 to ADR-023 against the recorded directions, register reconciliation, F-E21-1 and O-E21-1 and O-E21-2, applied under DEC-P2-24), then records the decision against the corrected revision (#138) |
| E22 Infrastructure | DEC-P2-20 OVH Option B / OCI fallback, cost model 447.19 / 639.58 / 789.93 | Exact renewable quotes and stock, private transport, Liberian payment eligibility, legal (#136), sizing (#274), Liberia latency, actual infrastructure review | **External: supplier quotes, legal and measurement**, then **Owner** | Request written OVH quotes for three VPS-3 machines. Run the latency probe from Monrovia on Orange and Lonestar. Complete #274 sizing. Then the owner records the infrastructure review (#139, DR-INF-01..05) |

Summary of who closes what:

| Closer | Criteria |
| --- | --- |
| Owner alone | E02, E04, E14, E17, E18, E21 (6). E05 and E06 closed under DEC-P2-22 |
| Owner plus an external party | E03 (store/legal), E15 (security assessor), E19 (legal), E22 (suppliers, measurement, legal) (4) |
| External party first, then owner | E01, E16, E20 (independent accountant), E13 (stakeholder participants) (4) |

### 1a. Closed by owner review since this package was written

| ID | Verdict | Evidence | Conditions carried forward |
| --- | --- | --- | --- |
| E05 OpenAPI | **PASS, architecture design** (DEC-P2-22, effective on merge approval of its review record) | Owner review of DOC-205 1.3.0-review at `9d67813`; hashes, source review and merge-commit CI checked | E05-3, E05-6, E05-7, E05-8, E05-11 and all DEC-P2-15-A runtime gates |
| E06 Event catalogue | **PASS, architecture design** (DEC-P2-22, effective on merge approval of its review record) | Owner review of catalogue 1.3.0-review at `9d67813`; hashes, source review and merge-commit CI checked | E06-3 (E19), E06-4, E06-5 (Phase 3 signing), E06-6 (#311 failure injection), E06-10 and all DEC-P2-15-A runtime gates |

## 2. Engineering work completed in this pass

| Item | Type | Change | Evidence |
| --- | --- | --- | --- |
| Privacy fan-out missing for Finance, Events and Advertising | **Design defect (corrected)** | The ADRs require erasure and export, but the canonical catalogue routed them only to the five built services. Under DEC-P2-18, Identity could then report an erasure complete before those services acted. 12 planned domain-v1 routes and 8 strict schemas were added; a `legacy_gaps` entry binds Identity's participant list to each service's first deployment | `packages/contracts/events/catalogue.yaml`; `PrivacyFanOutTests` |
| Points listed as an erasure participant | Documentation error (corrected) | The deletion schedule listed Points, but the erasure plan records Points as "retain" | [Deadline schedule](../../architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md) |
| "56 catalogued events" | Documentation error (corrected) | These are 56 routes over 33 event types | [Contract design review](../../architecture/PHASE-02_Contract_Design_Review_2026-11-30.md) |
| Notification test | Test precision | The test assumed every planned event sent to Identity is a notification. It now separates the privacy queue from the notification queue, and asserts that privacy events never enter notification resolution | `scripts/test_phase2_closure_contracts.py` |
| Contract sweep | Check | All 293 planned operations carry all 13 policy keys; every catalogue route names one of the 12 services and an existing schema; no duplicate route | Run in this pass |

No other design defect was found. The 11 STRIDE open items remain decisions, external reviews or operations evidence, as recorded on 30 November.

## 3. Owner approvals and external actions, consolidated

None of these asks for a decision already granted.

**Owner reviews (can start now, in this order):**

1. E05 and E06 contracts, which every later review depends on. Prepared in the [E05/E06 review session pack](PHASE-02_Owner_Review_Session_E05_E06.md).
2. E02, E04 and E21 architecture.
3. E17 and E18.
4. E14 traceability sign-off.
5. The internal parts of E15 and E19.

**External engagements (start in parallel):** superseded on 2 December 2026 by the [external assurance tracker](PHASE-02_External_Assurance_Tracker.md), which is the single authority for these items. The table below is the 30 November record.

| Action | Criteria unblocked | What to send | What must come back |
| --- | --- | --- | --- |
| Independent accountant | E01, E16, E20 | FIN accounting design, AC-01..11, policy file finance block | Named, qualified, independent reviewer; findings with severity; dated sign-off |
| Qualified security assessor | E15 | DOC-203, DOC-206, STRIDE design review, DOC-205 | Findings; confirmation that no critical or high design risk is unresolved |
| Legal review | E19, E03, E22 | Privacy policy values, DEC-P2-18, provider and region options, staff invoicing | Written advice on Liberian law status, transfers, retention, purchase channel |
| Store guidance | E03 | Staff-invoice channel description | Written Apple and Google responses |
| Stakeholder sessions | E13 | DOC-003 cards | Sanitized findings per role |
| Supplier quotes and measurements | E22 | DR-INF-01..05 scope | Written quotes, latency probe output, #274 measurements |

## 4. Phase 3 entry conditions

> **Superseded on 2 December 2026 by [DEC-P2-25](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-25--conditional-phase-3-entry-and-dependency-based-development).** The owner authorized conditional Phase 3 entry with dependency-based development. The conditions below now define **Phase 2 closure**, not Phase 3 entry, and they are unchanged as closure conditions.

Phase 3 may be authorized only when (30 November text):

1. All 23 criteria are PASS on a recorded revision, each with the review record in section 5.
2. The Phase 2 completion report is updated with that evidence (mandate section 11).
3. The owner records explicit Phase 3 authorization.

No waiver is proposed. The only waiver the approved criteria mention is the E13 research waiver, and only with a separate written justification by the owner.

## 5. Review record format

Each reviewer supplies:

- name, role, and qualification and independence where required;
- the exact commit and document hashes;
- the review date and verdict (PASS, FAIL or BLOCKED);
- findings with severity, plus any conditions;
- linked evidence;
- the remaining owner and due gate;
- the actual signature or decision reference.

Empty fields stay empty until supplied. The agent does not fill them.

## 6. Mandate section 11 report fields for this pass

| Field | Value |
| --- | --- |
| Phase | 2 — Architecture, Contracts and Decisions |
| Starting commit | `7373039` (main after PR #342) |
| Final commit | Head of this pass's PR (recorded on the PR; no self-referential hash) |
| Requirements completed | Privacy fan-out contract for planned services; documentation corrections; this package |
| Files changed | Event catalogue, contract design review, deadline schedule, closure tests, this package, completion report banner, tracker |
| GitHub issues | Referenced: #133, #134, #135, #136, #137, #138, #139, #140, #141, #149, #165, #274, #304, #305, #308, #309, #311, #322 |
| Database migrations | None |
| Infrastructure changes | None |
| Tests | Contract and closure suites; see the PR |
| Counts | 7 PASS / 16 BLOCKED / 0 FAIL / 0 NOT RUN at this package's merge; 9 PASS / 14 BLOCKED after DEC-P2-22 |
| Security findings | One privacy design defect, corrected in design. No runtime finding |
| Remaining defects | None known in the design. External reviews outstanding |
| Rollback | Revert this PR; it changes contracts and documents only |
| Final verdict | **BLOCKED** |
| Next phase authorized | **No** at this pass (30 November). Since 2 December 2026: **conditional Phase 3 entry under DEC-P2-25**, with Phase 2 still BLOCKED |
