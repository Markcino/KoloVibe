DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# Legal and policy drafts (issue #165)

## Open questions for counsel

1. Which law governs KoloVibe and its users? The pilot is for Liberia and for people aged 18 and over (DEC-P2-27 O12), but the operator's legal entity is not yet decided.
2. What is the authenticated status of Liberia's data protection Act? Its official cover says approved 9 March 2026; press reports say it was signed in August 2026 ([S-LR-1, S-LR-1a](sources.md)).
3. The consolidated questions are in the [counsel brief](COUNSEL_BRIEF_Liberia.md). Each document below also lists its own questions at the top.

## What this folder is

These are drafts prepared on 3 December 2026, and reconciled on 13 December 2026 with DEC-P2-27 (O1 to O13), DEC-P2-28 (D-5, D-9, D-10) and DEC-P2-29 (pending in [PR #443](https://github.com/Markcino/KoloVibe/pull/443)), by the `legal-research-compliance-specialist` agent, under the drafting-only claim on [#165](https://github.com/Markcino/KoloVibe/issues/165). **The agent is not a lawyer. Nothing here is legal advice, legal approval or a published policy.** Sign-off stays open with the owner and qualified counsel ([external assurance tracker](../governance/phases/PHASE-02_External_Assurance_Tracker.md) EA-03, EA-04, EA-05).

Rules followed:

- Content is based on what the repository implements and on recorded owner decisions. Values with no approved figure are marked `[OWNER DECISION REQUIRED: ...]`. Text that counsel must write is marked `[COUNSEL: ...]`.
- Features that are disabled, sandbox-only or not built are described as not available. Live payments, payouts and live advertising are off.
- Legal and store sources, with URLs, access dates and verification level, are in the [sources register](sources.md).
- The texts the app serves today stay in [`services/identity/service/legal_texts/`](../../services/identity/service/legal_texts/), versioned and marked pending. These drafts do not change them. Adopting an approved text needs a new versioned Identity document and the Decision B re-acceptance flow, which are separate engineering work.
- The existing [copyright policy draft](../privacy/copyright-policy-draft.md) remains the description of what is built. The copyright procedure here reconciles it and extends it for counsel.

## Signature and counsel

- [Signature pack](SIGNATURE_PACK.md): every document that needs the owner's signature, Liberian counsel's sign-off or another reviewer, with blank signature blocks and a counsel checklist.
- [Counsel engagement brief for Liberia](COUNSEL_BRIEF_Liberia.md): scope, documents, questions, deliverables and timeline for a licensed Liberian lawyer. It names no lawyer or firm.

## Index

| Document | Status | Qualified reviewer required | Open decisions |
| --- | --- | --- | --- |
| [Terms of service](terms-of-service.md) | Draft; served text `terms-2026-11-25` pending | Qualified Liberian counsel | Operator entity and address; contacts; change notice period. Minimum age decided: 18+ (O12) |
| [Privacy notice](privacy-policy.md) | Draft; served text `privacy-2026-11-25` pending | Liberian privacy counsel (EA-03, #136) | Controller identity and contact; OVHcloud region; SES and Grafana regions; crash reporting; unset retention values. Decided: OVHcloud (DEC-P2-20), SES, FCM/APNs, no SMS (O10), Grafana Cloud (DEC-P2-29) |
| [Community guidelines](community-guidelines.md) | Draft | Counsel; Trust and Safety owner | Adult-content rule; report response target; support contact; whether appeal-reviewer separation applies generally |
| [Creator agreement](creator-agreement.md) | Draft | Counsel; accountant for earnings (EA-01) | Invitation-only after pilot; enforcement values; repeat-infringer sanctions |
| [Monetization terms](monetization-terms.md) | Draft; **feature not available** | Counsel; independent accountant (EA-01) | Creator share as a commercial term (40/60 is a provisional sandbox direction only); net revenue; LRD minimum; tax, FX, reserve; eligibility. Sandbox basis, hold, rounding and statements decided (O11) |
| [Business terms](business-terms.md) | Draft; module not deployed | Counsel; privacy counsel | Evidence checklist; review policy values; remaining Business retention; identity documents. Transfer and closure decided (O9) |
| [Advertising terms](advertising-terms.md) | Draft; test ads only | Counsel; Apple and Google (EA-05); AdMob (EA-09) | Prohibited categories; purchase channel; pricing and invoicing; ad data retention. Delivery, consent and test-ads rules decided (O4 to O6) |
| [Event and ticketing terms](event-and-ticketing-terms.md) | Draft; ticket sales sandbox only | Counsel; accountant (EA-01) | Commission and settlement as commercial terms; organizer evidence. Refund, dispute and check-in rules decided (O2, O3) |
| [Refund policy](refund-policy.md) | Draft; no real refunds exist | Consumer-law counsel; accountant | External provider-fee treatment; completion time. Organizer options, fee, threshold and disputes decided (O2) |
| [Copyright and repeat-infringer procedure](copyright-and-repeat-infringer-procedure.md) | Draft; reconciles the existing draft | Copyright counsel (EA-04) | Copyright contact or designated agent; sanctions and strike expiry; notification channels; evidence retention; sample rate |
| [Child safety and youth protections](child-safety-and-youth-protections.md) | Draft; 18+ gate built (PR #425) | Child-protection and privacy counsel | Police reporting duty; child-safety contact; where CSAE standards are published; CSAM hash matching. Minimum age decided: 18+ (O12) |
| [Data retention and deletion](data-retention-and-deletion.md) | Draft; provisional values, `production_enforcement: false` | Liberian privacy counsel (EA-03); accountant | Legal approval of every period; unset categories; completion email; privacy contact |
| [Payment and payout policy](payment-and-payout-policy.md) | Draft; **no provider, no live money** | Liberian payments counsel; accountant (EA-01); provider (EA-06) | Provider; payout schedule and fees; KYC method; live-activation authorization |
| [Apple App Store checklist](app-store-compliance-checklist.md) | Draft; all rows NOT RUN | Counsel; release engineer; App Review (EA-10) | Developer account and entity; age-rating answers (18+ audience decided); page hosting; support contact |
| [Google Play checklist](google-play-compliance-checklist.md) | Draft; all rows NOT RUN | Counsel; release engineer; Play review (EA-10) | Category; child-safety contact; CSAE page; content rating (18+ audience decided) |
| [Sources register](sources.md) | Research record, Liberia re-checked 13 Dec 2026 | Counsel to verify every row, especially UNVERIFIED ones | Governing law; operator entity |
| [Signature pack](SIGNATURE_PACK.md) | Index with blank signature blocks | Owner; Liberian counsel; EA-01 and EA-02 where marked | Operator entity |
| [Counsel brief](COUNSEL_BRIEF_Liberia.md) | Ready to send after the owner fills dates, fees and contact | Owner sends; counsel answers | Choice of counsel; timeline |

## Cross-cutting findings for the owner

1. **Minimum age is decided (18+, O12)** and the sign-up gate is built (PR #425). What remains is the store rating answers and counsel's view on whether a declared, unstored date of birth is enough.
2. **The public web surface and Google Play's Child Safety Standards.** If the app is declared "Social", Play requires a public CSAE standards page. The owner's ruling allows only the terms, privacy and deletion pages to be public.
3. **Deletion wording.** The served deletion page, the implemented administrator-review flow and the DEC-P2-18 target schedule describe different behaviour. They must be reconciled before publication.
4. **The 40/60 split** is still a configurable sandbox default and a direction (DEC-P2-05, DEC-P2-17), not an approved commercial term. O11 changed the allocation basis to finalized qualified views, never Points; the drafts now say so.
5. **Liberian law.** The data protection Act's status conflicts between its official cover and press reports, and its body could not be read. The Cybercrime Act's text was not found. The Intellectual Property Act, Children's Law, Electronic Transactions Law, CBL payment regulations and LTA consumer rules were read through an automated reader. Every row is for counsel to confirm ([sources](sources.md)).
6. **Hosting outside Liberia.** Production on OVHcloud, media on Cloudflare R2, email on Amazon SES and logs on Grafana Cloud are all transfers. The CBL e-Payment Regulations say payment systems should be hosted locally (section 9.0(c)); this matters before money features are switched on.
7. **Profile photo values.** The older [creator profile photos](../privacy/creator-profile-photos.md) rules (512 and 128 px) differ from O7 (160, 640 and 1280 px). The privacy notice uses O7; the privacy document should be reconciled by its owner.
