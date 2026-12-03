DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Creator Monetization Terms (draft for counsel)

## Open questions for counsel

1. Does a revenue pool shared in proportion to non-cash points create any regulated activity, such as e-money, a lottery or a gaming-type scheme, a collective investment, or a consumer "reward" regime, under the governing law? The design is intended to avoid that: points are never converted or redeemed and have no rate per point.
2. What tax, withholding and information-reporting duties apply to creator payments in USD and LRD, in Liberia and elsewhere?
3. Is 18 or over (DEC-P2-05) the correct minimum age for receiving money, and what identity verification (KYC/AML) is required, and by whom: KoloVibe or the payment provider?
4. Can the platform lawfully set "eligible net revenue" unilaterally and change it with notice? What notice period applies?
5. Is a 30-day earnings dispute window (DEC-P2-05 sandbox default) acceptable, and what happens after it?
6. Do Apple or Google store rules treat creator payouts as anything other than outbound payments? FP-PAY PAY-D4 asks the stores in writing.

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **Monetization is not available.** The Finance allocation runs only in sandbox; payouts are not built; no provider is selected |
| Qualified reviewer required | Counsel; independent qualified accountant (EA-01, #141) before any commercial term or live payout |
| Repository sources | [Decision J](../planning/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-05 and DEC-P2-17 section 3](../governance/Owner_Decisions_Phase2_2026-11-30.md); [provisional policy `finance`](../architecture/PHASE-02_Provisional_Policy.yaml); [FIN accounting design](../architecture/finance/FIN-Accounting_Design_PROPOSED.md); `services/finance/service/allocation.py`; [DOC-006 points rules](../requirements/DOC-006_Engagement_Points_Rules_DRAFT.md) |

### The 40/60 split is a provisional direction only

DEC-P2-05 records creator 40% and platform 60% as a **configurable sandbox default**. DEC-P2-17 section 3 keeps "the approved 40/60 allocation in its documented direction" and says independent accounting review must come first. The provisional policy stores `creator_share_basis_points: 4000` with `production_enforcement: false`, and lists "legal production policy" and independent accounting assurance as open gates. **This draft therefore does not state 40/60 as a commercial term.** The draft text leaves the share as an owner decision until accounting and legal review approve it as a commercial term.

Other values in the same state (sandbox defaults, not commercial terms): monthly allocation period; minimum payout USD 20.00, with the LRD equivalent unset; USD and LRD pools kept separate; 30-day earnings disputes; historical engagement points do not expire; verified users aged 18 or over. Still unset: `rounding_mode`, `tax_policy`, `fx_source_and_rate`, `reserve_policy` and the net-revenue definition.

## Owner decisions required

- [OWNER DECISION REQUIRED: creator revenue share as a commercial term, after accounting and legal review (sandbox default 40/60 is provisional only)]
- [OWNER DECISION REQUIRED: eligible net revenue definition and excluded sources]
- [OWNER DECISION REQUIRED: LRD minimum payout equivalent]
- [OWNER DECISION REQUIRED: tax, FX, rounding and reserve policy]
- [OWNER DECISION REQUIRED: eligibility rules beyond age 18 and verification, such as minimum activity or standing]

---

## Draft text

### 1. Points are not money

Points measure eligible engagement. They have no cash value and no fixed monetary value. They cannot be bought, sold, transferred, redeemed or exchanged, and they never become money. Ad impressions, ad clicks and ad watching never earn points. Self-views and coordinated self-interaction do not count.

### 2. How the creator pool works

When monetization is available, KoloVibe may share part of its eligible net revenue with eligible creators:

1. For each [OWNER DECISION REQUIRED: period, sandbox default calendar month] and currency, KoloVibe takes the eligible net revenue that it has actually received and reconciled. Unverified revenue is never shared. Ticket face value is not shareable.
2. The creator pool is [OWNER DECISION REQUIRED: creator share] of that revenue.
3. Each eligible creator's share of the pool is in proportion to their finalized eligible points for that period, compared with all eligible creators' points. Points only decide the proportions. Without revenue there is nothing to share.
4. Amounts are calculated in whole minor units of each currency, and the shares add up exactly to the pool.

KoloVibe does not promise any amount. The pool depends on revenue that may be zero.

### 3. Eligibility

You must be a creator in good standing, a verified account holder, and at least 18 years old. [OWNER DECISION REQUIRED: further eligibility rules.] A monetization restriction or suspension stops future eligibility (see the [creator agreement](creator-agreement.md) section 4). Fraud, artificial engagement and excluded activity make the related points ineligible.

### 4. Statements and disputes

You can see your allocation in the app. You may dispute an allocation within [OWNER DECISION REQUIRED: dispute window, sandbox default 30 days]. Corrections are made by recorded reversal and correction, never by editing history.

### 5. Payment

Payment follows the [payment and payout policy](payment-and-payout-policy.md), including the minimum payout amount and the payment provider's own terms.

### 6. Changes

[COUNSEL: notice period, and whether changes apply only to future periods.]
