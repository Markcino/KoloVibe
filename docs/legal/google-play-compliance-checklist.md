DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# Google Play compliance checklist: legal and policy items (draft)

## Open questions for counsel

1. Which Play category will KoloVibe declare? If "Social", the Child Safety Standards policy applies ([S-GP-1](sources.md)). It requires a globally accessible CSAE standards web page, which conflicts with the owner's rule that only the terms, privacy and deletion pages are public.
2. The target audience is 18 and over (DEC-P2-27 O12), so only the 18+ age group should be declared and the Families policies should not apply ([S-GP-4](sources.md)). Is that right, given that the store listing must not appeal to children?
3. Is the Data safety declaration complete and accurate for every SDK, including FCM and Google Mobile Ads?
4. Does the staff-mediated advertiser invoicing channel comply with the Payments policy (EA-05)? The fetched Play text did not address it (FP-PAY section 1).

## Status and scope

| Item | Value |
| --- | --- |
| Status | Draft checklist. **Every row is NOT RUN.** Submission and publication need separate written owner authorization |
| Qualified reviewer required | Counsel for the legal-text rows; release engineer; Google Play review (EA-10) |
| Relation to FP-DST | The engineering rows are canonical in [FP-DST section 2](../requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md) (DST-R-001 to DST-R-010). This checklist adds the legal and policy evidence |
| Policy sources | [S-GP-1 to S-GP-4](sources.md), read 3 December 2026; S-GP-5 and S-GP-6 repo-cited 27 November 2026 |

## Owner decisions required

- Target audience: **decided, 18 and over** (O12). [OWNER DECISION REQUIRED: Play app category]
- [OWNER DECISION REQUIRED: child-safety point of contact (S-GP-1)]
- [OWNER DECISION REQUIRED: where the CSAE standards are published; this may need a ruling widening the public web surface]
- [OWNER DECISION REQUIRED: content-rating questionnaire answers (DST-R-009)]
- [OWNER DECISION REQUIRED: privacy contact for the off-app deletion route]

## Checklist

| # | Policy | Requirement (paraphrased) | Legal or policy evidence needed | Current state found (3 Dec 2026) | Status |
| --- | --- | --- | --- | --- | --- |
| G1 | UGC (S-GP-2); DST-R-008 | Users accept terms before creating or uploading content; terms define and prohibit objectionable content; ongoing moderation; in-app reporting and blocking; monetization does not reward objectionable behaviour | Approved [terms](terms-of-service.md) and [community guidelines](community-guidelines.md) | Acceptance at registration, review before publication, reports and comment blocking built; texts pending | NOT RUN |
| G2 | Child Safety Standards (S-GP-1) | Published CSAE standards page naming the app or developer; in-app feedback; action on CSAM; compliance with child-safety law; named point of contact | [Youth protections](child-safety-and-youth-protections.md) approved and published | Not published; **public-surface conflict**; no contact named | NOT RUN (applies if category is Social) |
| G3 | Account deletion (S-GP-3); DST-R-006 | In-app deletion path; working web resource naming the app or developer and explaining the request route without reinstalling; retained data disclosed | Approved [retention and deletion](data-retention-and-deletion.md) wording; deletion page hosted | Page rendered but not hosted; email placeholder; retention list pending | NOT RUN |
| G4 | Data safety; DST-R-005 | Declaration matches the app and all SDKs, including deletion answers | Privacy notice section 3 reconciled with network capture | Not prepared | NOT RUN |
| G5 | Families (S-GP-4) | Accurate target audience; if children are included: age-appropriate content, certified ad SDKs, no interest-based ads, a neutral age screen for mixed audiences | Owner target-audience decision (O12: 18+); youth protections | 18+ declared-date-of-birth gate built (PR #425); declaration not made | NOT RUN |
| G6 | Payments (S-GP-5); DST-R-007 | Live-event tickets need no Play Billing; no steering for digital items | [Payment policy](payment-and-payout-policy.md); [event terms](event-and-ticketing-terms.md) | Sandbox only | NOT RUN |
| G7 | Ads and AdMob; DST-R-009, DST-R-010 | Ads declaration accurate; app-ads.txt on the developer site before live ads | [Advertising terms](advertising-terms.md); EA-09 | Google test IDs only, no AdMob account (O6); no app-ads.txt (no public site beyond policy pages) | NOT RUN |
| G8 | Privacy policy link | Listing and app link a privacy policy | Approved [privacy notice](privacy-policy.md) hosted | Not hosted | NOT RUN |
| G9 | Copyright and intellectual property | Infringement handling | [Copyright procedure](copyright-and-repeat-infringer-procedure.md) approved | Built per the copyright policy draft | NOT RUN |
| G10 | Developer account (DST-R-004) | Closed-test rule for new personal accounts | DST-D1 entity decision | Not decided | NOT RUN |
