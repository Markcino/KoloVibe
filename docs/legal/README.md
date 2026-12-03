DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# Legal and policy drafts (issue #165)

## Open questions for counsel

1. Which law governs KoloVibe and its users, and in which countries will the apps be offered? Almost every other question depends on this, and the operator's legal entity is not yet decided.
2. What is the authenticated status of Liberia's Data Protection Act ([S-LR-1](sources.md))?
3. Each document below lists its own questions for counsel at the top.

## What this folder is

These are drafts prepared on 3 December 2026 by the `legal-research-compliance-specialist` agent, under the drafting-only claim on [#165](https://github.com/Markcino/KoloVibe/issues/165). **The agent is not a lawyer. Nothing here is legal advice, legal approval or a published policy.** Sign-off stays open with the owner and qualified counsel ([external assurance tracker](../governance/phases/PHASE-02_External_Assurance_Tracker.md) EA-03, EA-04, EA-05).

Rules followed:

- Content is based on what the repository implements and on recorded owner decisions. Values with no approved figure are marked `[OWNER DECISION REQUIRED: ...]`. Text that counsel must write is marked `[COUNSEL: ...]`.
- Features that are disabled, sandbox-only or not built are described as not available. Live payments, payouts and live advertising are off.
- Legal and store sources, with URLs, access dates and verification level, are in the [sources register](sources.md).
- The texts the app serves today stay in [`services/identity/service/legal_texts/`](../../services/identity/service/legal_texts/), versioned and marked pending. These drafts do not change them. Adopting an approved text needs a new versioned Identity document and the Decision B re-acceptance flow, which are separate engineering work.
- The existing [copyright policy draft](../privacy/copyright-policy-draft.md) remains the description of what is built. The copyright procedure here reconciles it and extends it for counsel.

## Index

| Document | Status | Qualified reviewer required | Open decisions |
| --- | --- | --- | --- |
| [Terms of service](terms-of-service.md) | Draft; served text `terms-2026-11-25` pending | Counsel for the governing law; consumer-law review per country | Operator entity and address; contacts; minimum age; countries offered; change notice period |
| [Privacy notice](privacy-policy.md) | Draft; served text `privacy-2026-11-25` pending | Liberian privacy counsel (EA-03, #136); EU or other counsel if applicable | Controller identity and contact; production host and region; email provider; crash reporting; unset retention values |
| [Community guidelines](community-guidelines.md) | Draft | Counsel; Trust and Safety owner | Adult-content rule; report response target; support contact; whether appeal-reviewer separation applies generally |
| [Creator agreement](creator-agreement.md) | Draft | Counsel; accountant for earnings (EA-01) | Invitation-only after pilot; enforcement values; repeat-infringer sanctions |
| [Monetization terms](monetization-terms.md) | Draft; **feature not available** | Counsel; independent accountant (EA-01) | Creator share as a commercial term (40/60 is a provisional sandbox direction only); net revenue; LRD minimum; tax, FX, rounding, reserve; eligibility |
| [Business terms](business-terms.md) | Draft; module not deployed | Counsel; privacy counsel | Evidence checklist; review policy values; Business retention; identity documents |
| [Advertising terms](advertising-terms.md) | Draft; test ads only | Counsel; Apple and Google (EA-05); AdMob (EA-09) | Prohibited categories; purchase channel; pricing and invoicing; ad data retention |
| [Event and ticketing terms](event-and-ticketing-terms.md) | Draft; sandbox only | Counsel; accountant (EA-01) | Commission and settlement as commercial terms; refund second-approver threshold; organizer evidence |
| [Refund policy](refund-policy.md) | Draft; no real refunds exist | Consumer-law counsel; accountant | Organizer refund options; approval threshold; provider-fee treatment |
| [Copyright and repeat-infringer procedure](copyright-and-repeat-infringer-procedure.md) | Draft; reconciles the existing draft | Copyright counsel (EA-04) | Copyright contact or designated agent; sanctions and strike expiry; notification channels; evidence retention; sample rate |
| [Child safety and youth protections](child-safety-and-youth-protections.md) | Draft; **age gate not built** | Child-protection and privacy counsel | Minimum age; age rating; child-safety contact; where CSAE standards are published; CSAM hash matching |
| [Data retention and deletion](data-retention-and-deletion.md) | Draft; provisional values, `production_enforcement: false` | Liberian privacy counsel (EA-03); accountant | Legal approval of every period; unset categories; completion email; privacy contact |
| [Payment and payout policy](payment-and-payout-policy.md) | Draft; **no provider, no live money** | Liberian payments counsel; accountant (EA-01); provider (EA-06) | Provider; payout schedule and fees; KYC method; live-activation authorization |
| [Apple App Store checklist](app-store-compliance-checklist.md) | Draft; all rows NOT RUN | Counsel; release engineer; App Review (EA-10) | Developer account and entity; age rating; page hosting; support contact |
| [Google Play checklist](google-play-compliance-checklist.md) | Draft; all rows NOT RUN | Counsel; release engineer; Play review (EA-10) | Category and target audience; child-safety contact; CSAE page; content rating |
| [Sources register](sources.md) | Research record | Counsel to verify every UNVERIFIED row | Governing law and countries offered |

## Cross-cutting findings for the owner

1. **Minimum age and age data.** No minimum account age is approved, and no age is collected from ordinary users. Apple 1.2.1(a) and FP-DST DST-R-016 require an age-based restriction for creator content. Google Play Families rules depend on the declared audience.
2. **The public web surface and Google Play's Child Safety Standards.** If the app is declared "Social", Play requires a public CSAE standards page. The owner's ruling allows only the terms, privacy and deletion pages to be public.
3. **Deletion wording.** The served deletion page, the implemented administrator-review flow and the DEC-P2-18 target schedule describe different behaviour. They must be reconciled before publication.
4. **The 40/60 split** is recorded as a configurable sandbox default and a direction (DEC-P2-05, DEC-P2-17), not as an approved commercial term. The drafts do not present it as one.
5. **Liberian law status is unverified** for data protection, intellectual property, children and payments. Every Liberian row in the sources register is a lead for counsel.
