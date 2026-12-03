# Financial sustainability analysis framework

**Status: FRAMEWORK ONLY. DRAFT for owner review (#385), written with the `cfo` perspective.**

- **It is not a forecast, budget, pricing decision or spending authorization.**
- Only figures found in approved repository documents appear. Each is cited to its source.
- Every other value is **[OWNER INPUT REQUIRED]**.
- Independent accounting review is mandatory before any financial policy is implemented or published (Decision J; DEC-P2-25; provisional policy `independent_accounting_review_required_before_implementation: true`).

## 1. Figures from approved repository sources

### 1.1 Infrastructure and release costs (owner decisions DEC-P2-19 and DEC-P2-20)

Source: [Owner decisions, Phase 2](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-20--production-budget-clarification-and-conditional-architecture-direction) and the [OCI/OVH cost evidence](../evidence/phase2-2026-11-30-oci-ovh/README.md).

| Item | Value | Nature |
| --- | --- | --- |
| Production hosting and supporting services, target | USD 500–1,000 per year | Owner ceiling, not an authorization |
| Production planning ceiling | USD 1,000 per year (about USD 83.33 per month) | Hard planning ceiling |
| AWS staging | USD 100 per month, USD 1,200 per year | Separately funded, excluded from the production subtotal |
| Known first-year production sensitivities, including 10% contingency | Economy USD 447.19 / Balanced USD 639.58 / Recommended USD 789.93 | Known subtotals, not fully funded forecasts. All acceptance verdicts are BLOCKED on unpriced costs |
| Known annual production operating totals, before release fees and contingency | USD 291.54 / 466.44 / 603.12 | From the same model |
| Known release fees in the sensitivities | USD 115 (Apple USD 90 per year as reported by the owner; Google USD 25 once) | Owner-reported. Apple's public price is USD 99 per year, recorded as supplier research |
| Domain | USD 10 per year | Owner-reported |
| Overall known exposure, including staging | USD 1,647.19 / 1,839.58 / 1,989.93 | Release fees counted once |
| Preferred topology: indicative OVH Option B server hosting | USD 443.52 per year | Conditionally preferred, not purchased |
| Remaining headroom at the Recommended sensitivity | USD 210.07 | **Not spending authorization.** It must cover unresolved production expenses and their contingency |

### 1.2 Financial policy defaults (provisional sandbox values only)

Source: [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml).

These values are owner-approved **provisional engineering defaults** for sandbox and design work (`production_enforcement: false`). They are **not commercial terms** and must not appear in external copy, outreach or contracts.

| Key | Value |
| --- | --- |
| Creator pool share | 4,000 basis points (40%) of eligible revenue |
| Platform share | 6,000 basis points (60%) |
| Allocation period | Calendar month. The pool is weighted by a finalized monthly Points snapshot; Points are non-cash weights only |
| Eligible revenue | Recognized, collected and reconciled only |
| Minimum payout | USD 20.00. The LRD value is unset (`null`) |
| Currencies | USD and LRD, in separate pools |
| Event commission | 500 basis points (5%) of ticket face value. Tax and fee treatment are pending legal and accounting review |
| Event settlement | 7 days after completion, subject to conditions |
| Ticket face value shareable with the creator pool | No |
| Minimum financial age | 18. A verified user is required |
| Unset (`null`) | Rounding mode, tax policy, FX source and rate, reserve policy, LRD minimum payout |

## 2. Revenue model structure

All revenue is zero until the owner authorizes live payments and live advertising (mandate section 8; DEC-P2-25). The formulas define what must be known. They do not estimate it.

| Stream | Formula | Inputs |
| --- | --- | --- |
| Google mobile ads (FP-GA) | Monthly ad impressions × fill rate × effective CPM ÷ 1,000, less Google's share | Impressions per active viewer, fill rate, eCPM in USD, and the eligibility exclusions (no ads for minors or unknown age; organic items per sponsored placement = 10, a provisional value): **[OWNER INPUT REQUIRED]**. Google terms must be verified (Decision I) |
| Direct advertising and sponsorship | Σ (booked campaigns × agreed price), recognized as delivered | Rate card, sales volume, staff-mediated invoicing cost: **[OWNER INPUT REQUIRED]**. Legal and store confirmation required |
| Event ticketing commission | Σ ticket face value × commission rate, less refunds and payment-provider fees | Ticket volume, average face value, refund rate, provider fees: **[OWNER INPUT REQUIRED]**. The rate is provisional only (section 1.2) |

**Net shareable revenue** = recognized, collected, reconciled revenue − approved exclusions. The net-revenue policy needs accounting review, per the provisional policy `net_revenue_policy`.

**Creator pool** = net shareable revenue × creator share. It is allocated per currency by the Finance engine (PR #377). Points weights are never money.

## 3. Cost structure

| Cost line | Known value | Still needed |
| --- | --- | --- |
| Production infrastructure | Section 1.1 sensitivities | Complete quotes, renewal terms, backup and off-site storage, private transport, Liberia latency and payment eligibility (DEC-P2-20 item 4) |
| Staging | USD 1,200 per year | Invoice and renewal coverage verification |
| Store and domain fees | USD 90 (Apple, as reported), USD 25 once (Google), USD 10 per year (domain) | Renewal verification |
| Media storage and delivery beyond the modeled scenarios | — | Actual usage (#274 measurements) **[OWNER INPUT REQUIRED]** |
| Payment-provider fees | — | Provider quotes (no provider selected) **[OWNER INPUT REQUIRED]** |
| Independent assurance (accounting, security, penetration test, legal) | — | Quotes **[OWNER INPUT REQUIRED]**. These are mandatory gates and are not optional |
| Support operations (staff, tool) | — | **[OWNER INPUT REQUIRED]** (#163) |
| Moderation operations | — | **[OWNER INPUT REQUIRED]** (#167) |
| Marketing and partnerships | — | **[OWNER INPUT REQUIRED]**. Not part of the production ceiling, and no budget exists |
| Taxes, FX and banking | — | Tax policy and FX source are unset. Accounting and legal review |

## 4. Sustainability tests

Compute each test only when its inputs are supplied and reviewed.

1. **Infrastructure fit.** Actual annual production cost ≤ the USD 1,000 ceiling (DEC-P2-20). Failing this test needs an owner decision. It must never be met by dropping a mandatory control.
2. **Operating break-even.** Platform share of net revenue ≥ total operating cost (infrastructure + staging + fees + support + moderation + assurance amortized + marketing).
   - Break-even weekly active viewers = monthly operating cost ÷ (platform net revenue per WAV per month).
   - Revenue per WAV comes from section 2 and metric M-03 ([metrics](08_Growth_and_Retention_Metrics.md)).
3. **Unit economics.** Cost per WAV (U-01) and cost per delivered minute (U-02), compared with platform net revenue per WAV.
4. **Payback.** CAC (U-03) ÷ monthly platform net revenue per retained account, using R-01 and R-02 retention. Calculate it only once marketing spend exists.
5. **Creator pool sanity.** Pool amounts come only from collected, reconciled revenue. Report the pool per active creator (M-07) internally only. **No earnings figure is ever shown to prospective creators.**
6. **Liquidity and obligations.** Payout obligations, refunds and the dispute window (provisional 30 days) are covered by reconciled cash. Reserve policy is unset, and needs accounting review.

## 5. Scenario template

Every cell is an input. None is filled in, because no approved source supplies them.

| Input | Low | Base | High | Source or owner |
| --- | --- | --- | --- | --- |
| Weekly active viewers (month 12) | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Pilot baseline (#163) |
| Ad impressions per WAV per month | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Test-mode measurement |
| Fill rate and eCPM (USD) | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Google, verified |
| Direct ad bookings per month | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Partnerships |
| Tickets per month and average face value | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Organizers |
| Provider fee per transaction | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Provider quotes |
| Production infrastructure per year | 447.19 | 639.58 | 789.93 | DEC-P2-20 (known subtotals only) |
| Staging per year | 1,200 | 1,200 | 1,200 | DEC-P2-20 |
| Support, moderation and assurance per year | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Owner |
| Marketing per year | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | [OWNER INPUT REQUIRED] | Owner |

**Tooling.** Reuse the existing reproducible calculator approach (`scripts/phase2_oci_ovh_cost_model.py`) for the infrastructure lines. A combined business model is a candidate follow-up for the CFO role. It must fail closed on missing inputs, as the infrastructure model does: never treat unknown as zero.

## 6. Governance

- Only the owner can approve a figure. AI roles cannot (AGENTS.md).
- Independent accounting review is required before any revenue share, payout, commission or reserve is implemented, and before the creator pool becomes live (Decision J).
- External copy never quotes revenue shares, commissions, payout thresholds or earnings ([claims register](Claims_to_Evidence.md) C-35).
- Update this framework when DEC-P2-20 figures are superseded by actual quotes or invoices, and cite the new decision.
