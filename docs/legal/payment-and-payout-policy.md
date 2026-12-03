DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Payment and Payout Policy (draft for counsel)

## Open questions for counsel

1. Does collecting ticket money, holding it until organizer settlement, and paying creators from a revenue pool require KoloVibe to hold a Central Bank of Liberia licence, or to act only through a licensed provider? Reported frameworks include the Mobile Money Regulations 2014, e-payment regulations of 2020 under the Payment Systems Act 2014, and a NEPS/IIPS routing directive ([S-LR-4](sources.md), UNVERIFIED).
2. What KYC and AML duties fall on KoloVibe as opposed to the payment provider for payees, organizers and advertisers?
3. What tax, withholding and invoicing rules apply in USD and LRD? What exchange-rate source is lawful for any LRD equivalent?
4. Do Apple and Google accept the planned rails: non-store payment for event tickets (FP-PAY section 1, S-GP-5, S-APL-1 3.1.3(e)); the advertising channel (EA-05); and creator payouts (PAY-D4)?
5. What disclosures, receipts and dispute rights must payers and payees receive?
6. What provider terms must users accept, and must KoloVibe's terms incorporate them?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **No real payment, payout or provider exists.** Only the Finance `SandboxProvider` simulator is loadable. No live mode can start without the owner's approval record (PAY-R-002). Payout code is not built. No provider is selected (DEC-P2-12) |
| Qualified reviewer required | Payments and financial-regulation counsel in Liberia; independent accountant (EA-01); provider eligibility and agreement (EA-06) |
| Repository sources | [Decision J](../planning/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-05, DEC-P2-11, DEC-P2-12, DEC-P2-25](../governance/Owner_Decisions_Phase2_2026-11-30.md); [FP-PAY](../requirements/FP-PAY_Payments_and_Payouts_Requirements_PROPOSED.md); [FIN requirements](../requirements/FIN-Requirements_PRD_SRS_PROPOSED.md); [Liberia provider assessment](../architecture/finance/FIN-Liberia_Provider_Assessment.md); `services/finance/service/payments.py`; [external assurance tracker](../governance/phases/PHASE-02_External_Assurance_Tracker.md) EA-01, EA-05, EA-06 |

## Owner decisions required

- [OWNER DECISION REQUIRED: payment and payout provider(s), after eligibility and agreement (EA-06)]
- [OWNER DECISION REQUIRED: payout schedule, minimum payout in LRD, fees borne by payees, FX source]
- [OWNER DECISION REQUIRED: KYC and verification method for payees and organizers]
- [OWNER DECISION REQUIRED: separate written live-activation authorization (mandate section 8)]

---

## Draft text

### 1. No real money yet

At the effective date of this version, KoloVibe takes no real payments and makes no payouts. Anything shown in the app as a payment, earning or balance is a test or preview, unless and until this policy is updated.

### 2. How payments will work

- KoloVibe's Finance service keeps the single record of all money. Events and Advertising keep no separate money ledger.
- Card and wallet details are entered only on the payment provider's own page or SDK sheet. They never reach KoloVibe's servers or the app's own fields.
- Money is recorded in whole minor units of USD or LRD. Currencies are kept in separate pools.
- Each payment is created once. A retry never charges twice.
- Payments for real-world event tickets use [OWNER DECISION REQUIRED: provider] and not Apple or Google in-app purchase, subject to store confirmation.

### 3. Payouts

When payouts are available:

- Payees must be verified and at least 18 years old.
- A payee registers a payout destination through the provider's hosted flow. KoloVibe does not handle bank or wallet credentials.
- Payouts are prepared, approved and released by three different authorized staff members, and every action is audited.
- A payout is made only when the amount due reaches [OWNER DECISION REQUIRED: minimum payout; sandbox default USD 20.00, LRD unset], on [OWNER DECISION REQUIRED: schedule].
- Disputed amounts are held until the dispute is resolved.
- [COUNSEL: tax withholding and reporting wording.]

### 4. Refunds

See the [refund policy](refund-policy.md).

### 5. Points

Points are never bought, sold, paid out or converted (see the [monetization terms](monetization-terms.md)).
