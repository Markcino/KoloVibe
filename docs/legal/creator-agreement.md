DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Creator Agreement (draft for counsel)

## Open questions for counsel

1. Every account now passes an 18+ date-of-birth check at sign-up (DEC-P2-27 O12, PR #425), and creators also attest that they are adults. Is that enough, or must age be verified? The creator application requires `adult_attested` (`services/creators/service/onboarding.py`), but nothing verifies it. Apple 1.2.1(a) requires an age restriction based on verified or declared age for creator content ([S-APL-1](sources.md)).
2. Does the per-upload originality statement (`R1-originality-v1`) create an enforceable warranty and indemnity, and should it?
3. Is a creator an independent contractor, a consumer or something else for tax, labour and consumer-law purposes once money is paid? What withholding or reporting applies?
4. Can KoloVibe lawfully withhold future earnings during a monetization restriction or dispute, and claw back amounts already earned? Decision F distinguishes future, disputed and already-earned amounts.
5. Do creators need to disclose paid partnerships or sponsorships in their own videos, and under what law?
7. What do creators need to know about the Intellectual Property Act of 2016, for example its life-plus-50-years term (section 9.20(a)) and collective management (section 9.29(a)) for music in videos ([S-LR-2](sources.md))?
6. Which terms survive termination, especially the content licence for copies under legal hold?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice |
| Qualified reviewer required | Counsel for the governing law; tax and accounting review for any earnings provisions (EA-01) |
| Repository sources | Creator onboarding: an invitation, an application with adult and rights attestations, and review (`services/creators/service/onboarding.py`, models `Application.Status.INVITED`). Explicit trust grant (`CopyrightReviewPolicy`; invitation never confers trust). [Copyright policy draft](../privacy/copyright-policy-draft.md). [Creator profile photos](../privacy/creator-profile-photos.md). [Decisions A, E, F and J](../governance/Owner_Decisions_A-J_2026-11-25.md). `services/creators/service/restrictions.py` |
| What is live | Creator onboarding and uploads are built behind capability gates. Creator earnings and payouts are **not available**: the Finance allocation exists in sandbox only, and no payout code or provider exists |

## Owner decisions required

- [OWNER DECISION REQUIRED: whether creator onboarding stays invitation-only after the pilot]
- [OWNER DECISION REQUIRED: creator enforcement values, such as warning expiry, suspension durations and escalation (Decision F mechanism approved; values open)]
- [OWNER DECISION REQUIRED: repeat-infringer sanctions (see the copyright procedure)]

---

## Draft text

### 1. Becoming a creator

You need a KoloVibe account, which is only for people aged 18 and over, and an invitation, and you apply in the app. You confirm that you are an adult and that you will upload only content you have the right to share. KoloVibe reviews applications and may refuse or withdraw an invitation. [COUNSEL: definition of "adult" and whether verification is required.]

### 2. Your uploads

For each upload you confirm that you created the content or have permission to share all of it, including its audio. We keep that confirmation as evidence with your account, the time and the statement version. It is your statement. It does not mean KoloVibe has checked ownership.

Uploads are screened and reviewed before they can be published. Being invited does not make you a trusted creator. Any reduced review applies only under an explicit, approved trust policy.

### 2a. Your profile photo

You may add a profile photo. It is scanned and re-encoded, and a moderator reviews it before anyone else can see it. You confirm that you may use the image and that anyone shown in it has agreed. A photo may be rejected for rights, impersonation, minors in an unsafe context, nudity, hate or violence, and you can appeal (DEC-P2-28 D-10).

### 2b. Play counts

Play counts are shown to you in Creator Studio and are not shown publicly (DEC-P2-28 D-9).

### 3. Licence

The content licence in the [terms of service](terms-of-service.md) section 6 applies. [COUNSEL: any creator-specific additions, such as promotional use of creator names or thumbnails, require explicit agreement.]

### 4. Standards and enforcement

You must follow the [community guidelines](community-guidelines.md). KoloVibe may apply measures: a warning; an upload, publishing or monetization restriction; or a temporary or permanent suspension. Each measure has a reason code, a policy version and an expiry where applicable. A person reviews it, and you can appeal in the app. Upload and publishing restrictions and suspension stop new videos from becoming public. Monetization restrictions and suspension stop future earnings eligibility. They do not by themselves take away amounts already earned. [COUNSEL: confirm the treatment of disputed and already-earned amounts.]

### 5. Earnings

Earnings are **not available** at the effective date of this version; payouts stay switched off until their external gates pass (DEC-P2-27 O1). When they are available, the [monetization terms](monetization-terms.md) and the [payment and payout policy](payment-and-payout-policy.md) will apply. Points are never money and never decide earnings.

### 6. Copyright claims against your content

See the [copyright and repeat-infringer procedure](copyright-and-repeat-infringer-procedure.md). You can respond to a takedown with a counter-notice in the app.

### 7. Ending

You may stop being a creator, or delete your account, at any time. [COUNSEL: survival clauses.]
