DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Child Safety and Youth Protections (draft for counsel)

## Open questions for counsel

1. What is the minimum lawful age for a KoloVibe account in each country where the apps will be offered? Is parental consent required below some age? Secondary sources say Liberia's Children's Law of 2011 defines a child as a person under 18 ([S-LR-3](sources.md), UNVERIFIED).
2. Does Liberian law, or any other applicable law, require reporting child sexual abuse material (CSAM) or child exploitation to a named authority? What evidence must be preserved, and for how long, and what must not be kept?
3. If the apps are available to people in the US or the EU: does COPPA's under-13 rule ([S-US-1](sources.md)) or GDPR Article 8 ([S-EU-1](sources.md), UNVERIFIED) apply, and does an age screen satisfy "actual knowledge" duties?
4. Is a self-declared age acceptable, or is verified age needed for any feature? Apple 1.2.1(a) accepts "verified or declared" age for restricting creator content ([S-APL-1](sources.md)). Apple's Declared Age Range API is reportedly required where law demands it ([S-APL-4](sources.md), UNVERIFIED).
5. Google Play's Child Safety Standards policy requires a globally accessible web page on CSAE standards for apps declared "Social" ([S-GP-1](sources.md)). The owner allows only the terms, privacy and deletion pages to be public. Can the standards live inside the public terms page, or does this need a new owner ruling?
6. What duty of care applies to direct contact between adults and minors through comments or business inquiries?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice |
| Qualified reviewer required | Child-protection and privacy counsel (EA-03, EA-04); Trust and Safety owner |
| Repository sources | Creator application requires `adult_attested` (`services/creators/service/onboarding.py`); [DEC-P2-05](../governance/Owner_Decisions_Phase2_2026-11-30.md) (verified financial users 18+); [DEC-P2-10](../governance/Owner_Decisions_Phase2_2026-11-30.md) and FP-GA GA-D3 (no ads to minors or unknown-age accounts; provisional policy `minors_enabled: false`, `unknown_age_enabled: false`); [creator profile photos](../privacy/creator-profile-photos.md) (rejection for minors in an unsafe context); [FP-DST](../requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md) DST-R-016 and DST-D3 ("development assumes the most restrictive answers"); [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md) DR-AD-43 |

**Requirements and facts reconciled on 6 December 2026:**

- The user-supplied KVB-LCF-001 framework clauses set a **platform-account requirement floor of 13** and financial eligibility at **18+**. The complete framework file was not present, and this requirements input is not owner approval, legal approval, production enforcement or store-rating approval.
- **No minimum account age is enforced.** The served terms still leave it to counsel, and Identity/Flutter do not collect or check age.
- **Identity collects no date of birth or age** from ordinary users. No age gate was found in the Identity service or the Flutter app. Every ordinary account is therefore "unknown age". Under the approved rule, it would receive no ads.
- Creators make a declared, unverified adult attestation. Financial participation requires a verified user aged 18 or over, but no age or identity verification mechanism was found in the Finance service. Payouts are not built.
- Moderation reviews uploads before publication. The report reason `harmful` exists. No known-CSAM hash-matching service was found. The optional safety-screening providers can only add manual holds. **Do not claim automated CSAM detection.**
- Apple 1.2.1(a) and FP-DST DST-R-016 require identifying content above the app's age rating and restricting minors' access by verified or declared age. **This is not implemented** and depends on the minimum-age and rating decisions.

## Owner decisions required

- [OWNER/COUNSEL CONFIRMATION REQUIRED: apply the KVB requirement floor of 13, higher territorial requirements, 13–17 permission/guardian rules, and the approved age-assurance method (FP-DST DST-D3)]
- [OWNER DECISION REQUIRED: store age-rating answers (DST-D3; Apple 13+, 16+ or 18+ under the updated system, S-APL-4 UNVERIFIED)]
- [OWNER DECISION REQUIRED: named child-safety point of contact for Google Play (S-GP-1)]
- [OWNER DECISION REQUIRED: where the CSAE standards are published (see question 5)]
- [OWNER DECISION REQUIRED: whether a known-CSAM hash-matching service is adopted, with its own privacy and supplier review]

---

## Draft text (child safety standards)

### 1. Zero tolerance

KoloVibe prohibits child sexual abuse material and any content or behaviour that sexualizes, grooms, exploits or endangers a child. When we become aware of such content, we remove it, preserve what the law requires, restrict the account, and report to [COUNSEL: the competent authority] as the law requires.

### 2. Who may use KoloVibe

The KVB-LCF-001 requirements input proposes that the platform minimum be 13 and that accounts below 13 be refused.
Creators must be adults; financial participation is a separate verified 18+ control. Live advertising must remain
disabled for under-18 and unknown-age accounts. These are **target requirements, not implemented account facts** in
this revision: regional applicability, age assurance and publication require the approvals named above.

### 3. Protecting young people

- Uploads are reviewed by people before publication.
- Content showing a minor in an unsafe context is removed.
- Anyone can report content, comments and accounts in the app, and block accounts from interacting with their comments.
- Push notifications do not contain sensitive personal information.
- [OWNER DECISION REQUIRED and COUNSEL: default settings for younger users, such as comment restrictions, discoverability and contact from businesses.]

### 4. Reporting a concern

Use "Report" in the app. You do not need to leave the app. [OWNER DECISION REQUIRED: child-safety contact address.] If a child is in immediate danger, contact local emergency services first.

### 5. Point of contact

[OWNER DECISION REQUIRED: name and contact of the person responsible for CSAM prevention practices and compliance (Google Play requirement, S-GP-1).]
