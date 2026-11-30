# Owner architecture review session: P2-E18 (scope and risk traceability)

> **Corrected revision for your formal review (DEC-P2-24, 30 November 2026).** On 30 November at 13:30 UTC you accepted the recommended directions for this criterion, with the requirement to apply and verify the corrections before any verdict changes. They are recorded as [DEC-P2-24](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-24--owner-review-directions-for-e02-e04-e21-e17-e18-and-e14) and applied to the sources in section 6, whose hashes now identify the corrected files. Comments, test-mode ads, the no-ad-driven-Points rule and both exclusions are unchanged; no Phase 3, 7 or 10 runtime test is claimed. Section 5 stays empty: DEC-P2-24 is your direction, not your review verdict, and this criterion stays **BLOCKED** until you formally review the corrected revision. The [corrected acceptance package](PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md) lists every change.

**Prepared 30 November 2026 for Mark Allen Gbalazeh**, acting as architecture reviewer under DEC-P2-01. This is a **preparation pack**, not a review. It holds no signature or finding of yours and changes no verdict. P2-E18 stays **BLOCKED**, and the gate count does not change, until you review the exact revision below and record your decision. No ad unit, ad account or live advertising is enabled.

## Revision under review

The revision is the merge commit of the pull request that adds this pack. Its SHA exists only after merge, so name it in your decision. The file hashes in section 6 identify the content whatever the commit.

**What P2-E18 requires** (approved amendment, DEC-P2-15-A): preserve GD-07, FP-CM, FP-GA and DEC-P2-10, with a concrete risk and test trace. Pass condition: ad impressions and clicks are excluded from Points and from financial allocation, and no rewarded or interstitial format is active. The runtime no-ad-Points injection test belongs to Phase 3 (comments), Phase 7 (ads) and Phase 10 (#157, #158).

**How to use this pack.** For each item in section 1, record ACCEPT, ACCEPT WITH CONDITION or REJECT. GD-07 (comments with moderation and creator controls), FP-CM, FP-GA (approved 27 November 2026, 12:26 UTC) and DEC-P2-10 are approved scope and are not asked again. This review checks that the scope is carried into the design, risk and test trace correctly.

## 1. Decisions you assess

| ID | Decision | What the design says | Where | Recommendation | Design or runtime |
| --- | --- | --- | --- | --- | --- |
| E18-1 | Scope supersession | The full-application mandate, GD-07, FP-CM, FP-GA and DEC-P2-10 supersede the R1 exclusions of comments and test ads. The history is kept, not rewritten. Live streaming (FP-X-01) and a public consumer or advertiser website (FP-X-02) stay **explicitly excluded** | [Traceability matrix](../phase1/PHASE-01_Feature_Traceability_Matrix.csv) rows FP-EN-05, FP-GA-01, FP-X-01, FP-X-02; [PRD v0.2 amendment](../../requirements/platform_PRD_v0_2_scope_approved.md) | ACCEPT | Design now |
| E18-2 | Comments design | Engagement owns comments; Moderation owns reports and decisions; Identity delivers notifications. 20 approved CM-R requirements map to row FP-EN-05. DOC-205 has 14 comment paths covering threads, replies, reports, creator settings, held comments, pinning and console configuration | FP-CM; DOC-205 comment paths | ACCEPT | Later runtime: Phase 3 comments |
| E18-3 | Test ads only | Mode `test`; native and banner only; `rewarded_enabled` false; `forced_interstitial_enabled` false; minors and unknown-age users get no ads; one sponsored placement per 10 organic items (configurable, proposed) | Policy `advertising`; FP-GA; DEC-P2-10 | ACCEPT | Later runtime: Phase 7 ads |
| E18-4 | No ad-driven Points | The only catalogue route into Points is `dec003.qualified_view` from Engagement, and its schema carries only a creator id and a timestamp. GA-R-010 adds a static check that ad callbacks call no Points or Engagement code. Advertising publishes nothing to Points; its routes go to Finance (billing facts) and Identity (notifications and privacy). Ad SDK telemetry has no ledger writer | Catalogue routes; STRIDE TM-030 (critical, "Ad event triggers points") | ACCEPT. Runtime injection test stays at Phases 3, 7 and 10 | Later runtime: send an ad callback and assert zero Points and no direct Finance payable |
| E18-5 | No ad-driven money | Advertising billing facts go to Finance as operational facts. Ad impressions and clicks are never revenue allocation inputs; allocation uses the finalized Points snapshot as a weight only (DEC-P2-05) | Catalogue `advertising.invoice.issued`; ADR-AD-001; DEC-P2-05 | ACCEPT. Independent accounting review stays under E01 and E16 | Later runtime: Phase 10 #157 |
| E18-6 | Risk trace | All 71 matrix rows carry a design risk trace to the 49 STRIDE threats; comments and ads rows link TM-023 to TM-030 and TM-043 to TM-045. Residual risk stays UNVERIFIED pending independent assurance (P2-E15) | Matrix `Design risk trace`; [STRIDE register](../../architecture/DOC-203_STRIDE_Risk_Register.csv) | ACCEPT | Independent assurance under E15 |
| E18-7 | Test trace | 65 of 71 rows name an existing automated test. The other 6 are unbuilt and say `None`: FP-EN-05 comments, FP-GA-01 test ads, FP-PV-04, FP-MB-02, FP-OP-02 and FP-OP-06. For comments and ads, the measurable checks are the approved verification criteria of CM-R-001 to CM-R-020 and GA-R-001 to GA-R-018 (for example CM-R-005 "same key twice gives one comment" and GA-R-010 "ad callbacks call no Points or Engagement code"). Every row has a later mandatory verification gate, and none claims runtime acceptance | Matrix columns `Automated test`, `Detailed approved requirements`, `Later mandatory verification`; FP-CM; FP-GA | ACCEPT WITH CONDITION: F-E18-1 | Later runtime: Phase 3 and 7 implementation tests; Phase 10 completeness gate |

## 2. Reconciliation done for this review

In the traceability matrix, two evidence columns still described the state before 30 November. They were corrected in this pull request. These are text corrections only:

| Column | Rows | Before | After |
| --- | --- | --- | --- |
| Phase 2 contract evidence | 19 | "DOC-205 1.2.0-review … review unsigned" | DOC-205 1.3.1-review and catalogue 1.3.0-review; design baseline passed at architecture-design level only under DEC-P2-22 |
| Phase 2 design evidence | 27 | "actual612-root read-back FAIL #306; owner approval pending" | Corrected Figma baseline approved under DEC-P2-16 (design baseline only); runtime screens not accepted |

No implementation status, deployment status or acceptance evidence was changed. Row FP-PT-01 (Points ledger) keeps its `Defective` status, owned by the separate staging session.

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| F-E18-1 | Low | The matrix `Journey acceptance design` column uses the same template sentence on every row ("verify success, unauthorized foreign object, stale/replayed command, dependency unavailable and recovery"). The 5 approved requirement sets (CM, PAY, GA, NT and DST, 102 requirements on 6 rows) carry concrete verification criteria, but the 65 rows without one rely on that template plus the named automated test. This also affects P2-E14, which asks for a measurable test on each Must row | **Corrected through E14 under DEC-P2-24 (O-E14-1 b):** the 65 rows now carry feature-specific measurable criteria. Your acceptance of E18-1 to E18-7 depends on your review of those criteria |

## 3. Open design choices

None for E18. The scope is already approved, and this review confirms only that the trace carries it. F-E18-1 is decided under E14.

## 4. Review checklist

- [ ] E18-1 to E18-7 dispositions recorded
- [ ] Section 2 reconciliation confirmed
- [ ] Later-runtime obligations correctly placed (DEC-P2-15-A)

## 5. Your decision record (empty until you supply it)

| Field | E18 |
| --- | --- |
| Reviewer and role | |
| Exact commit and file hashes reviewed | |
| Review date (UTC) | |
| Verdict (PASS / FAIL / BLOCKED) | |
| Items accepted, conditioned or rejected | |
| Findings and severity | |
| Conditions and due gate | |
| Signature or decision reference | |

Once you send your decision in words, it will be recorded as a DEC-P2 entry.

## 6. Files and hashes for this revision

| Item | Path | SHA-256 |
| --- | --- | --- |
| Feature traceability matrix | `docs/governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv` | `7a1c025848405f0d13bcbc0aed4b14abbe1e99f961ceb236f3e210a775ae0da6` |
| Comments requirements | `docs/requirements/FP-CM_Comments_Requirements_PROPOSED.md` | `9d8052c2c2f296e54958ec7695adc0b536ba3db4f57a764b309d2fbf5e75a38e` |
| Google mobile ads requirements | `docs/requirements/FP-GA_Google_Mobile_Ads_Requirements_PROPOSED.md` | `788e90dcc1d6cb6c11d48649f4f0b1f5cb711d5baa0ec0c72a0bc0ba5ca9cdbb` |
| Canonical event catalogue, version 1.3.0-review | `packages/contracts/events/catalogue.yaml` | `6fcc7c84d66c5f70e19c45582f48465eb52cd5ac4e5c21e7bc171c47ac15e28d` |
| Provisional policy | `docs/architecture/PHASE-02_Provisional_Policy.yaml` | `73a4d85f8aee3e4a0926ccf8d891b3bcdd663d9e44674c381b5bc6816a65bed9` |
| STRIDE risk register | `docs/architecture/DOC-203_STRIDE_Risk_Register.csv` | `2d9d59e5faba99ef5be7ac13799314e4a82409dc9696ace0957470dabc76cf4b` |

If any of these files changes before you record your decision, the hashes no longer match and this pack must be refreshed.
