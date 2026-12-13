DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Refund Policy (draft for counsel)

## Open questions for counsel

1. What statutory refund or cancellation rights do buyers have under the governing consumer law, for example for an event that is postponed, changed or cancelled? Do they override an organizer's own refund policy?
2. If a payment provider charges fees that cannot be recovered, can KoloVibe still promise a full refund including the platform fee on organizer cancellation (EV-R-061, DEC-P2-27 O2)? The provisional policy says "no unsupported claim about external provider fees".
2a. Is it lawful to keep the platform fee when a buyer asks for a refund under the event's `refund_until` policy (O2)?
3. What is the legally required time to complete a refund, and what must the buyer be told if the provider is slow?
4. Who is liable for the refund when an organizer has already been paid?
5. Do Apple and Google need to handle refunds for any flow, or does every flow in scope use non-store rails? Today only ticket purchases (non-store, per FP-PAY section 1) and future advertising are in scope.

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **No real payments exist, so no real refunds exist.** Refund states are designed and built for sandbox only |
| Qualified reviewer required | Consumer-law counsel; independent accountant (EA-01) |
| Owner decision | DEC-P2-27 O2 (12 December 2026): organizer chooses `no_refund` or `refund_until` at least 24 hours before the start; platform fee not refunded on buyer requests; organizer cancellation gives an automatic, idempotent full refund including the fee; separate `refund_review` and `dispute_review` grants with MFA and step-up; the requester is never the approver; second approver above USD 100 or LRD 20,000 (starting); dispute outcomes dismiss, refund or reinstate, 14-day target |
| Repository sources | [EVT requirements](../requirements/EVT-Requirements_PRD_SRS_PROPOSED.md) EV-R-016, EV-R-047, EV-R-060 to EV-R-064; [DEC-P2-11 and DEC-P2-24 O-E02-1](../governance/Owner_Decisions_Phase2_2026-11-30.md) (signed Finance-to-Events refund-failure facts); provisional policy `events.cancelled_event_refund`; [FP-PAY](../requirements/FP-PAY_Payments_and_Payouts_Requirements_PROPOSED.md) section 3 (buyer may request a refund where the event's policy allows) |
| Scope | Event tickets. Advertising refunds and credits are covered by the [advertising terms](advertising-terms.md) once billing exists. Points are never bought, so they are never refunded |

## Owner decisions required

- Organizer refund options: **decided** (O2)
- Second-approver threshold: **decided, starting value** (O2)
- Platform fee on buyer requests: **decided, not refunded** (O2)
- [OWNER DECISION REQUIRED: treatment of the external payment provider's own fees, once a provider is selected]

---

## Draft text

### 1. Event cancelled

If the organizer cancels an event, every paid ticket is revoked and you receive a full refund of what you paid, including the platform fee, automatically. You do not need to ask. A refund is made once, even if a step is retried. [COUNSEL: confirm the fee wording against provider terms, and what applies if KoloVibe itself removes an event.]

### 2. Asking for a refund

Each event shows its refund policy before you buy. The organizer chooses one of two policies:

- **No refunds**; or
- **Refunds until** a stated time, which is at least 24 hours before the event starts.

You can ask for a refund in the app while the event's policy allows it. The ticket price is refunded; the platform fee is not refunded when you ask for a refund yourself. Requests that meet the policy's rules are approved automatically. Other requests are reviewed by a person with the refund-review permission. The person who approves a refund is never the person who asked for it, and refunds above USD 100 or LRD 20,000 need a second approver.

### 3. How refunds are paid

Refunds go back to the original payment method through the payment provider. A refund can be `requested`, `under_review`, `approved`, `processing`, `refunded`, `rejected` or `failed`. If a refund fails, we tell you and resolve it. A failure never leaves the refund silently unpaid. The refunded amount can never exceed what you paid less any amount already refunded. [COUNSEL: completion time.]

### 4. After a refund

A refunded ticket can no longer be used for admission.

### 5. Disputes

You can dispute a ticket decision in the app. A reviewer with the dispute-review permission, who did not make the original decision, decides it. The outcome is one of: dismiss the dispute, refund, or reinstate the ticket. We aim to decide within 14 days. [COUNSEL: chargeback wording once a provider is selected, and whether a 14-day target is lawful as a target rather than a promise.]
