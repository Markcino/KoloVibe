DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# Apple App Store compliance checklist: legal and policy items (draft)

## Open questions for counsel

1. The owner set an 18+ audience with an accurate rating for user-generated content (DEC-P2-27 O12). Under Apple's updated age-rating system ([S-APL-4](sources.md)), do the questionnaire answers for unrestricted user-generated content and social features produce 18+, and is the in-app 18+ gate consistent with them? Must the Declared Age Range API be used for Liberia?
2. Do the public privacy-policy page and the in-app links together meet 5.1.1(i), including the statement that third parties give the same protection?
3. Is written App Review confirmation needed, and obtained, for ticket payments (3.1.3(e)) and for the advertising purchase channel (3.1.3(g))? Apple text requires in-app purchase for promotions shown in the same app (EA-05).
4. Is the app eligible for the Kids Category? This checklist assumes it is not, and that 1.3 does not apply.

## Status and scope

| Item | Value |
| --- | --- |
| Status | Draft checklist. **Every row is NOT RUN.** Submission and publication need separate written owner authorization (FP-DST; AGENTS.md) |
| Qualified reviewer required | Counsel for the legal-text rows; release engineer for evidence; Apple App Review (EA-10) |
| Relation to FP-DST | The engineering rows are canonical in [FP-DST section 3](../requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md) (DST-R-011 to DST-R-021). This checklist does not repeat their acceptance criteria. It adds the legal and policy evidence each one needs from this folder |
| Guideline source | [S-APL-1](sources.md), read 3 December 2026. Counsel and the release engineer must re-check the live guidelines before submission |

## Owner decisions required

- [OWNER DECISION REQUIRED: developer account type and legal entity (DST-D1)]
- Minimum age: **decided, 18+** (O12). [OWNER DECISION REQUIRED: enter and record the age-rating questionnaire answers (DST-D3)]
- [OWNER DECISION REQUIRED: hosting of the public policy pages (DST-D2)]
- [OWNER DECISION REQUIRED: published support contact; report response-time target (DST-R-015)]

## Checklist

| # | Guideline | Requirement (paraphrased) | Legal or policy evidence needed | Current state found (3 Dec 2026) | Status |
| --- | --- | --- | --- | --- | --- |
| A1 | 5.1.1(i) | Privacy policy linked in App Store Connect and in the app. It states what is collected and how, all uses, third-party protection, retention and deletion, and how to revoke consent or request deletion | Counsel-approved [privacy notice](privacy-policy.md), published and versioned | Served notice is pending legal review; the public page is not hosted | NOT RUN |
| A2 | 5.1.1(v); DST-R-014 | Account deletion inside the app, including shared content; timing and confirmation told to the person | [Data retention and deletion](data-retention-and-deletion.md) section 2 wording, matched to the build | In-app request and administrator review exist; the DEC-P2-18 schedule is not enforced or measured; the served page wording differs | NOT RUN |
| A3 | 1.2; DST-R-015 | Filtering before posting; reporting with timely response; blocking abusive users; published contact | [Community guidelines](community-guidelines.md) approved; contact published | Pre-publication review and reports built; comment blocking built; contact address and response-time target not set | NOT RUN |
| A4 | 1.2.1(a); DST-R-016 | Identify content above the age rating; restrict minors using verified or declared age | [Youth protections](child-safety-and-youth-protections.md) | 18+ decided (O12); declared-date-of-birth gate at sign-up built in PR #425, date not stored. Not verified on a release build | NOT RUN |
| A5 | 2.3.6; S-APL-4 | Honest age-rating answers; Declared Age Range API where law requires | Owner answers with date (DST-R-009 pattern) consistent with 18+ and user-generated content; counsel on Liberia | Not answered | NOT RUN |
| A6 | 2.5.18; DST-R-018 | Ads only in the main binary, suitable for the rating, no targeting on sensitive data, targeting information visible in the app, a way to report ads | [Advertising terms](advertising-terms.md) | Google test ads only (O6); contextual only, no advertising ID (O4); opt-in per purpose (O5); "Why this ad" and "Report this ad" designed (AD policies) | NOT RUN |
| A7 | 3.1.1 | Digital unlocks use in-app purchase | Monetization terms state that points are never bought | No digital purchases in scope | NOT RUN |
| A8 | 3.1.3(e); DST-R-019 | Event tickets consumed outside the app use non-IAP payment | Written App Review confirmation (PAY-D2 to PAY-D4); [event terms](event-and-ticketing-terms.md) | Sandbox only | NOT RUN |
| A9 | 3.1.3(g); EA-05 | Buying promotion shown in the same app uses IAP | Written Apple response and counsel's view on staff-mediated invoicing | In-app advertiser purchase disabled | NOT RUN |
| A10 | 4.5.4; DST-R-017 | Works without push; no sensitive data in pushes; marketing only after explicit opt-in with in-app opt-out | Marketing consent text approved (served `marketing-2026-11-25.md`, pending) | Separate marketing consent built (Decision B; DEC-P2-09); FCM/APNs registration from M-423 built behind a closed flag (PR #429, O10); no SMS | NOT RUN |
| A11 | 5.1.4 | Children's data handled under applicable law | Youth-protection decisions | 18+ audience, no child-directed features (O12) | NOT RUN |
| A12 | App privacy details; DST-R-011, DST-R-012 | Privacy labels and manifests match actual collection, including SDKs | Privacy notice section 3 matched to network capture | Not prepared | NOT RUN |
| A13 | Terms | Terms accepted before posting (also Play UGC) | Counsel-approved [terms](terms-of-service.md) | Acceptance at registration built (Decision B); text pending | NOT RUN |
| A14 | Copyright | Infringement handling and contact | [Copyright procedure](copyright-and-repeat-infringer-procedure.md) approved; contact set | Built per the copyright policy draft; no contact; no sanctions | NOT RUN |
