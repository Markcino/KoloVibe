DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Child Safety and Youth Protections (draft for counsel)

## Open questions for counsel

1. The audience is 18 and over (DEC-P2-27 O12). The Children's Law of Liberia, 2011, Article I section 3, defines a child as "any person below the age of 18 years" ([S-LR-3](sources.md)). Is a self-declared date of birth, checked at sign-up and not stored, an adequate age check for an 18+ service in Liberia? Is anything more needed for creators, who also attest that they are adults?
2. Article V section 4.4 of the Children's Law, as read, says "any service provider, parent and community or town member shall report sexual and other forms of abuse to the Police" ([S-LR-3](sources.md)). Does that duty apply to KoloVibe when it finds child sexual abuse material (CSAM) or exploitation? To which police unit, within what time, and what evidence must be preserved, for how long, and what must not be kept?
3. Does the Cybercrime Act ([S-LR-9](sources.md), text not opened) create a separate offence or reporting duty for child sexual abuse material, and does it allow a platform to keep evidence for a report?
4. What should KoloVibe do with an account it later learns belongs to a minor: close it at once, keep evidence, notify a guardian?
5. Google Play's Child Safety Standards policy requires a globally accessible web page on CSAE standards for apps declared "Social" ([S-GP-1](sources.md)). The owner allows only the terms, privacy and deletion pages to be public. Can the standards be a section of the public terms page, or does this need a new owner ruling?
6. If the apps are later offered outside Liberia: do COPPA ([S-US-1](sources.md)) or GDPR Article 8 ([S-EU-1](sources.md)) matter for an 18+ service that may still receive minors who lie about their age?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice |
| Updated | 13 December 2026 for DEC-P2-27 O12 and DEC-P2-28 D-10 |
| Qualified reviewer required | A qualified Liberian lawyer with child-protection and privacy experience (EA-03, EA-04); Trust and Safety owner |
| Repository sources | [DEC-P2-27 O12](../governance/Owner_Decisions_Phase2_2026-11-30.md) (pilot audience 18+, age gate at sign-up, accurate store rating for user-generated content, no child-directed features; a lower age needs qualified child-safety and privacy advice); PR #425 (`bb93378`, the 18+ age gate); creator application `adult_attested` (`services/creators/service/onboarding.py`); [DEC-P2-10](../governance/Owner_Decisions_Phase2_2026-11-30.md) (no ads to minors or unknown-age accounts); [DEC-P2-28 D-10](../governance/Owner_Decisions_Phase2_2026-11-30.md) and [creator profile photos](../privacy/creator-profile-photos.md) (moderator review; rejection of minors in an unsafe context); provisional policy `dec_p2_27.audience` |

**Facts reconciled on 13 December 2026:**

- **Minimum age is decided: 18** (O12). Identity requires a date of birth at registration, refuses anyone under the minimum with `age_requirement_not_met`, and creates and sends nothing in that case. The minimum is configurable but never below 18. The date of birth is **not stored**; the account keeps only the time of the check and the minimum applied (PR #425). The sign-up screen uses a neutral date picker with no default age and no hint of the minimum.
- **The earlier KVB-LCF-001 floor of 13 is superseded for the pilot** by O12. A lower age needs qualified child-safety and privacy advice and a new owner decision.
- Creators also make a declared, unverified adult attestation. Financial participation will require a verified account holder. No identity-verification mechanism exists yet, and payouts are off.
- Moderation reviews uploads before publication, and profile photos are reviewed before they are public (D-10). The report reason `harmful` exists. **No known-CSAM hash-matching service exists. Do not claim automated CSAM detection.** ClamAV scans images for malware only; it is not a CSAM detector.
- Store ratings: O12 requires an accurate rating for user-generated content. The answers themselves are entered by the owner in each store console (see the store checklists).

## Owner decisions required

- Minimum age: **decided, 18+** (O12)
- [OWNER DECISION REQUIRED: named child-safety point of contact for Google Play (S-GP-1)]
- [OWNER DECISION REQUIRED: where the CSAE standards are published (see question 5)]
- [OWNER DECISION REQUIRED: whether a known-CSAM hash-matching service is adopted, with its own privacy and supplier review]
- [OWNER DECISION REQUIRED: who in KoloVibe makes a report to the Police, after counsel answers question 2]

---

## Draft text (child safety standards)

### 1. Zero tolerance

KoloVibe prohibits child sexual abuse material and any content or behaviour that sexualizes, grooms, exploits or endangers a child. When we become aware of such content, we remove it, preserve what the law requires, close or restrict the account, and report to [COUNSEL: the competent authority, for example the Liberia National Police] as Liberian law requires.

### 2. Adults only

KoloVibe is for people aged 18 and over. Everyone confirms their date of birth when they sign up, and we do not keep it. Creators also confirm that they are adults. KoloVibe has no features designed for children. If we learn that an account belongs to someone under 18, we close it.

### 3. Protecting young people who appear in content

- Uploads are reviewed by people before publication, and profile photos are reviewed before anyone else can see them.
- Content showing a minor in a sexual or unsafe context is removed.
- Anyone can report content, comments and accounts in the app, and block accounts from interacting with their comments.
- Push notifications do not contain sensitive personal information.

### 4. Reporting a concern

Use "Report" in the app. You do not need to leave the app. [OWNER DECISION REQUIRED: child-safety contact address.] If a child is in immediate danger, contact the Liberia National Police or local emergency services first. [COUNSEL: confirm the emergency contact wording for Liberia.]

### 5. Point of contact

[OWNER DECISION REQUIRED: name and contact of the person responsible for CSAM prevention practices and compliance (Google Play requirement, S-GP-1).]
