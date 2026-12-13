DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# Engagement brief for Liberian counsel: KoloVibe pilot launch

**Status: DRAFT brief, prepared 13 December 2026 by the `legal-research-compliance-specialist` agent (issue [#165](https://github.com/Markcino/KoloVibe/issues/165); external assurance EA-03, EA-04, EA-05).** It is ready for the owner to send once he fills in the bracketed items. It names no lawyer or firm. The research it refers to was done by an AI agent, not a lawyer, and is offered only as a starting point.

---

## To: [qualified Liberian counsel, chosen by the owner]

## From: Mark Allen Gbalazeh, owner of KoloVibe, for [OWNER DECISION REQUIRED: operator legal entity]

## Date: [date sent]

### 1. About KoloVibe

KoloVibe is a mobile app for Android and iPhone for original short videos from Liberian creators. The pilot is for Liberia and for people aged 18 and over. It is built and tested but not yet released.

The first public release is planned to include:

- accounts, with an 18+ date-of-birth check at sign-up (the date is not stored);
- creators, video uploads with a per-upload originality statement, feeds, comments and likes;
- non-cash "Points", which are never money;
- moderation, reports and appeals, and a copyright claim and counter-notice workflow;
- push notifications (Google Firebase and Apple) and account emails (Amazon SES), with marketing only by opt-in and no SMS;
- a directory of verified local businesses with inquiries and reviews;
- free events;
- setup screens for event organizers and advertisers.

The following are built for testing only and stay switched off at the first release: ticket sales, creator payouts, advertising billing and live advertising (Google test ads only). Live streaming is not part of the product. There is no public website for users. Only the terms, privacy and account-deletion pages are public.

Hosting: production is planned on OVHcloud servers outside Liberia, in a region not yet chosen. Videos and images are stored in Cloudflare R2. Production operational logs are planned to go to Grafana Cloud, kept 14 days and redacted, but shipping stays off until you confirm the transfer. The test environment runs on Amazon Web Services.

### 2. What we ask you to do

1. Review the draft documents listed in section 3 under Liberian law, mark them up, and confirm when each is fit to publish.
2. Answer the questions in section 4 in a written memorandum.
3. Sign the [signature pack](SIGNATURE_PACK.md) blocks for the documents you approve, with any reservations.

Out of scope unless agreed separately: tax filing, corporate formation work, litigation, representation before a regulator, and advice on any country other than Liberia. If you consider that another country's law clearly applies, please say so.

### 3. Documents for review

All are in the `docs/legal/` folder of the KoloVibe repository. [OWNER: attach PDFs or give read access; record the commit you sent.]

| Priority | Documents |
| --- | --- |
| 1 (before first release) | [Terms of service](terms-of-service.md); [privacy notice](privacy-policy.md); [community guidelines](community-guidelines.md); [child safety and youth protections](child-safety-and-youth-protections.md); [copyright and repeat-infringer procedure](copyright-and-repeat-infringer-procedure.md); [data retention and deletion](data-retention-and-deletion.md); [creator agreement](creator-agreement.md); [business terms](business-terms.md); the served [marketing consent text](../../services/identity/service/legal_texts/marketing-2026-11-25.md) and [deletion page](../../apps/policies/delete-account.md) |
| 2 (before free events and advertiser setup) | [Event and ticketing terms](event-and-ticketing-terms.md); [advertising terms](advertising-terms.md) |
| 3 (before any money feature) | [Refund policy](refund-policy.md); [monetization terms](monetization-terms.md); [payment and payout policy](payment-and-payout-policy.md) |
| Reference | [Sources register](sources.md), with the Liberian sources found and how far each was verified; [Apple](app-store-compliance-checklist.md) and [Google Play](google-play-compliance-checklist.md) checklists |

Each draft lists its own "Open questions for counsel" at the top. Text you must write is marked `[COUNSEL: ...]`; business values still to be decided by the owner are marked `[OWNER DECISION REQUIRED: ...]`.

### 4. Specific questions

**A. Data protection (highest priority)**

1. The Executive Mansion publishes "An Act for the Collection, Processing, Transmission, Storage, Protection, and Use of Personal Information in Liberia", with a cover marked approved 9 March 2026 and printed 23 March 2026. Press reports in August 2026 say the President signed a Data Protection Act. Are these the same law? Please provide an authenticated copy and confirm whether it is in force and from when.
2. Who is the regulator? Must KoloVibe register or notify, appoint a data protection officer or a local representative?
3. What lawful basis applies to each purpose in privacy notice section 4, including the opt-in advertising consent?
4. Data-subject rights and response deadlines; breach notification; transition period for existing processing.
5. Cross-border transfers to OVHcloud, Cloudflare, Amazon SES, Google, Apple and Grafana Labs: what mechanism, notice or authorization is needed?
6. Are the retention periods in the retention draft lawful?

**B. Age and children**

7. Is a declared date of birth, checked and not stored, adequate for an 18+ service? What must happen when a minor is found?
8. Does the Children's Law of 2011, Article V section 4.4 (as read), require KoloVibe to report child sexual abuse material or abuse to the Police? Procedure, timing and evidence preservation?

**C. Content, speech and copyright**

9. Cybercrime Act of 2025: please confirm the text and what sections 15 to 21 and 29 (as reported in the press) require of a platform, including court orders to remove content and interception orders. What is the status of any constitutional challenge?
10. Civil defamation exposure for hosting user reviews and comments after the Kamara Abdullah Kamara Act of Press Freedom. Is the proposed 2026 amendment law?
11. Intellectual Property Act of 2016: is there a notice-and-takedown or safe-harbour rule? What must a notice and counter-notice contain? What do sections 15, 16 and 19 mean for a host? Should KoloVibe deal with LIPO or a licensed collective management organization for music?

**D. Consumer, electronic transactions and communications**

12. Is click-through acceptance with a stored version and time valid under the Electronic Transactions Law of 2002 (sections 13.3, 13.5, 13.21)? Are in-app-only notices and statements enough?
13. Is there an enacted general consumer-protection law? Do the LTA Consumers Code of Protection and the Telecommunications Consumer Protection Regulations 2024 apply to an app provider, or only to licensees?
14. Is opt-in-only marketing by email and push, with no SMS, compliant? Any rule on the timing or content of marketing?
15. Do the refund and dispute rules (organizer chooses "no refunds" or "refunds until" at least 24 hours before the start; platform fee kept on buyer requests; full refund including the fee on organizer cancellation) comply with Liberian law?

**E. Corporate, tax and registration**

16. Which registrations does the operator need before launch: Liberia Business Registry, LRA TIN, any LTA licence or other permit for an online platform?
17. Does selling advertising or charging ticket fees later create VAT or withholding obligations?

**F. Payments (needed before money features only)**

18. Under the CBL e-Payment Regulations of 2020 and the Mobile Money Regulations of 2014, may KoloVibe collect ticket money and pay creators and organizers through a licensed provider (for example Lonestar Cell MTN Mobile Money or Orange Money) without its own licence? What does section 20.2 (no holding of customer funds) mean for a 7-day organizer settlement hold and a 30-day creator allocation hold?
19. Does section 9.0(c) ("hosted locally") apply to KoloVibe's own systems?
20. KYC and AML duties of KoloVibe as opposed to the provider.

### 5. Deliverables

1. A marked-up copy of each document in section 3, or written replacement text for each `[COUNSEL: ...]` marker.
2. A memorandum answering section 4, citing the statute, regulation or case relied on, with copies or official links.
3. Corrections to the [sources register](sources.md) where a source is wrong, superseded or incomplete.
4. Signed blocks in the [signature pack](SIGNATURE_PACK.md) for each document you approve, with reservations.
5. A short list of anything that must be done before launch that this brief has missed.

### 6. Requested timeline

[OWNER DECISION REQUIRED: dates.] Suggested order:

| Step | Request |
| --- | --- |
| 1 | Acknowledge the engagement and confirm scope, fees and any conflict check |
| 2 | Section 4 part A (data protection) and part B (age), because they block the privacy notice and the store submissions |
| 3 | Priority 1 documents marked up |
| 4 | Priority 2 documents |
| 5 | Priority 3 documents and part F, only when the owner plans to switch on money features |

### 7. Practical points

- Fees and budget: [OWNER DECISION REQUIRED: fee arrangement]. No fee is authorized by this brief.
- Confidentiality: please treat the repository and this brief as confidential.
- Contact: [OWNER DECISION REQUIRED: owner's contact for counsel].
- No personal data of users is shared with you; the app has no real users yet.
