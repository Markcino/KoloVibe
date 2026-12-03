DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Refund Policy (draft for counsel)

## Open questions for counsel

1. What statutory refund or cancellation rights do buyers have under the governing consumer law, for example for an event that is postponed, changed or cancelled? Do they override an organizer's own refund policy?
2. If a payment provider charges fees that cannot be recovered, can KoloVibe still promise a full refund including fees on cancellation (EV-R-061)? The provisional policy says "no unsupported claim about external provider fees".
3. What is the legally required time to complete a refund, and what must the buyer be told if the provider is slow?
4. Who is liable for the refund when an organizer has already been paid?
5. Do Apple and Google need to handle refunds for any flow, or does every flow in scope use non-store rails? Today only ticket purchases (non-store, per FP-PAY section 1) and future advertising are in scope.

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **No real payments exist, so no real refunds exist.** Refund states are designed and built for sandbox only |
| Qualified reviewer required | Consumer-law counsel; independent accountant (EA-01) |
| Repository sources | [EVT requirements](../requirements/EVT-Requirements_PRD_SRS_PROPOSED.md) EV-R-016, EV-R-047, EV-R-060 to EV-R-064; [DEC-P2-11 and DEC-P2-24 O-E02-1](../governance/Owner_Decisions_Phase2_2026-11-30.md) (signed Finance-to-Events refund-failure facts); provisional policy `events.cancelled_event_refund`; [FP-PAY](../requirements/FP-PAY_Payments_and_Payouts_Requirements_PROPOSED.md) section 3 (buyer may request a refund where the event's policy allows) |
| Scope | Event tickets. Advertising refunds and credits are covered by the [advertising terms](advertising-terms.md) once billing exists. Points are never bought, so they are never refunded |

## Owner decisions required

- [OWNER DECISION REQUIRED: the refund policy options organizers may choose from (DR-EV-25)]
- [OWNER DECISION REQUIRED: refund amount threshold that needs a second approver (DR-EV-27)]
- [OWNER DECISION REQUIRED: treatment of payment-provider fees on buyer-requested refunds]

---

## Draft text

### 1. Event cancelled

If an organizer or KoloVibe cancels an event, every paid ticket is revoked and you receive a full refund of the ticket value, including any fee, automatically. You do not need to ask. [COUNSEL: confirm the fee wording against provider terms.]

### 2. Asking for a refund

You can ask for a refund in the app when the event's refund policy allows it. Each event shows its refund policy before you buy. Requests that meet the policy's rules are approved automatically. Other requests are reviewed by a person. The person who approves a refund is never the person who asked for it, and [OWNER DECISION REQUIRED: amounts above a threshold] need a second approver.

### 3. How refunds are paid

Refunds go back to the original payment method through the payment provider. A refund can be `requested`, `under_review`, `approved`, `processing`, `refunded`, `rejected` or `failed`. If a refund fails, we tell you and resolve it. A failure never leaves the refund silently unpaid. The refunded amount can never exceed what you paid less any amount already refunded. [COUNSEL: completion time.]

### 4. After a refund

A refunded ticket can no longer be used for admission.

### 5. Disputes

[COUNSEL: chargeback and dispute wording, once a provider is selected.]
