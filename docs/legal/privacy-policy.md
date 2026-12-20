DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Privacy Notice (draft for counsel)

## Open questions for counsel

1. **Liberian data protection law.** The official cover of "An Act for the Collection, Processing, Transmission, Storage, Protection, and Use of Personal Information in Liberia" says it was approved on 9 March 2026, while press reports say the President signed a Data Protection Act in August 2026 ([S-LR-1, S-LR-1a](sources.md)). Is it in force, from what date, with which regulator? Is registration or notification required? What are the lawful bases, the data-subject rights and their deadlines, breach-notification duties, the transition period and the cross-border transfer rule? The body of the Act could not be read by the agent, so nothing in this draft relies on it.
2. Who is the data controller? Does it need a local representative or a data protection officer? If the service is ever offered outside Liberia, which other law applies (for example GDPR Article 27, [S-EU-1](sources.md))?
3. What lawful basis applies to each purpose in section 4? The repository records none as approved. DEC-P2-27 O5 requires counsel to confirm the basis for advertising consent before release.
4. Are the provisional retention values in section 7 lawful and proportionate? They are owner-approved engineering values with `production_enforcement: false` (DEC-P2-04, DEC-P2-18, DEC-P2-27). They are not legal approval.
5. **Transfers.** Production will run on OVHcloud in a region that is not yet chosen (DEC-P2-20), media on Cloudflare R2, email on Amazon SES, push through Google Firebase Cloud Messaging and Apple Push Notification service, and production operational logs on Grafana Cloud (DEC-P2-29, [S-OPS-1](sources.md)). None of these is in Liberia. What transfer mechanism, notice or authorization is required? DEC-P2-29 keeps production log shipping off until you confirm it.
6. Section 9.0(c) of the Central Bank of Liberia e-Payment Regulations says payment systems should be hosted locally ([S-LR-4](sources.md)). Does that affect where KoloVibe may keep Finance records once live payments are authorized?
7. The audience is 18 and over (DEC-P2-27 O12). The app asks for a date of birth at sign-up only to check the minimum age and does not store it. Is that sufficient, and is the wording in section 9 correct?
8. Does the account-deletion wording on the [served deletion page](../../apps/policies/delete-account.md) need changing? See "Reconciliation" below.
9. Apple 5.1.1(i) requires the policy to confirm that third parties give the same protection ([S-APL-1](sources.md)). What contractual evidence (processor terms) must exist before this can be said?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft for qualified review. Not approved, not published, not legal advice |
| Updated | 13 December 2026, `legal-research-compliance-specialist` agent (issue #165), reconciled with DEC-P2-27, DEC-P2-28 and DEC-P2-29 |
| Qualified reviewer required | A qualified Liberian lawyer with data-protection experience (EA-03, #136) |
| Text served today | [`privacy-2026-11-25.md`](../../services/identity/service/legal_texts/privacy-2026-11-25.md), status pending. This draft does not replace it. Adopting it needs a new versioned Identity document and re-acceptance (Decision B) |
| Repository sources | [Decisions B and C](../governance/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-04, DEC-P2-10, DEC-P2-18, DEC-P2-20, DEC-P2-27, DEC-P2-28](../governance/Owner_Decisions_Phase2_2026-11-30.md); DEC-P2-29 ([PR #443](https://github.com/Markcino/KoloVibe/pull/443), pending merge); [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml); [recent searches](../privacy/recent-searches.md); [creator profile photos](../privacy/creator-profile-photos.md); [privacy lifecycle runtime policy](../privacy/privacy-lifecycle-runtime-policy.md); [account erasure plan](../privacy/account-erasure-plan-PROPOSED.md); [Business privacy requirements](../privacy/business-data-privacy-and-retention-PROPOSED.md); [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md) section 5 |

**Decided since 3 December and now reflected in the text:** 18+ audience with an age gate at sign-up (O12, built in PR #425); push through FCM with iOS delivery through APNs, transactional email through Amazon SES, no SMS, marketing opt-in only (O10); advertising consent opt-in per purpose, contextual targeting only, no advertising ID, Google test ads only (O4 to O6); Business transfer and closure, 90-day inquiry retention and anonymized reviews (O9); profile photos through the O7 image pipeline with ClamAV and moderator review (O7, D-10); recent searches stored on the device only (D-5); no public play counts (D-9); allocation and statements rules for the sandbox (O11); production on OVHcloud, not AWS (DEC-P2-20); production logs to Grafana Cloud, with shipping off until counsel confirms (DEC-P2-29).

**Reconciling deletion behaviour.** The [account erasure plan](../privacy/account-erasure-plan-PROPOSED.md) records an administrator review of each request; approval deactivates the account and revokes every session. The served deletion page says a request does not sign the person out at that moment. DEC-P2-18 sets the target schedule: immediate disabling and hiding, irreversible erasure started by day 30, live systems complete by day 33, backups aged out by day 63, and an immediate-deletion option within 72 hours. That schedule has `production_enforcement: false` and is not yet measured on staging. Section 8 is written for the DEC-P2-18 target and must be checked against the released build.

**Profile photo values.** The [creator profile photos](../privacy/creator-profile-photos.md) rules (written before O7) list 512 px and 128 px outputs and 30-day retention of rejected photos. O7 approved three derivatives at 160, 640 and 1280 px and 24-hour quarantine. Section 3 uses the O7 values. Engineering must confirm the rejected-photo retention against the build.

## Owner decisions required

- [OWNER DECISION REQUIRED: data controller legal name, registered address and privacy contact]
- [OWNER DECISION REQUIRED: OVHcloud production region (DEC-P2-20; final region depends on Liberia latency and counsel's view under #136)]
- [OWNER DECISION REQUIRED: Amazon SES region and Grafana Cloud stack region]
- [OWNER DECISION REQUIRED: crash-reporting tool, if any (FP-DST DST-D4)]
- [OWNER DECISION REQUIRED: retention periods still marked null or "per legal advice" in the provisional policy]

---

## Draft text

### 1. Who is responsible

[OWNER DECISION REQUIRED: data controller legal name, registered address and privacy contact.] [COUNSEL: representative, data protection officer or registration number, if Liberian law requires one.]

### 2. What this notice covers

The KoloVibe Android and iOS apps, the administrator and moderator console, and the public terms, privacy and deletion pages. The public pages set no cookies and load no scripts or third-party resources ([policies page](../../apps/policies/README.md)). KoloVibe is for people aged 18 and over.

### 3. What we collect

| Category | Data | When |
| --- | --- | --- |
| Account | Email address, display name, password hash (never the password), role | Registration |
| Age check | Your date of birth, used once to check that you are 18 or over. **We do not store your date of birth.** We keep only the time you passed the check and the minimum age that applied | Registration |
| Security | Sessions, security events (time and type, not what you typed), attempt limits, step-up confirmations | Use of the app |
| Acceptance and consent records | Version and time of terms and privacy acceptance; marketing consent; your choice for each advertising purpose | Registration, and when you change a choice |
| Content | Videos and their title, description, category and tags; the originality statement you confirm on each upload; comments, likes, follows, reports and appeals | When you create them |
| Content safety records | A file hash and audio fingerprint of uploads, used only to flag possible duplicates or confirmed takedowns for human review | Upload processing |
| Profile photo | The photo you choose. It is checked for malware (ClamAV) and structure, re-encoded so that location and camera data (EXIF) are removed, and stored as JPEG copies of up to 160, 640 and 1280 pixels. A moderator reviews it before anyone else can see it | When you add a photo |
| Creator records | Creator handle, application with adult and rights attestations, enforcement measures and appeals | Creator onboarding |
| Views and Points | Qualified-view decisions and non-cash point totals. Play counts are shown only to the creator, not publicly | Viewing and engagement |
| Business features | Business profile, opening hours, the contact details you choose to publish, verification evidence, customer inquiries and reviews, ownership transfers and closures | Business features |
| Events | Organizer verification, event details, reservations, tickets and check-in records | Events ([money features not available](#5-features-not-yet-available)) |
| Advertising | For advertisers: account, campaign, creative and invoice records. For viewers who consent: ad decisions and counters linked to the account id, with the context of the placement. No advertising identifier, device id, precise location or viewing history is used | Advertising ([not yet available](#5-features-not-yet-available)) |
| Finance | Ledger entries, allocation records and in-app statements; once payouts exist, payout eligibility and destination records held by the payment provider | Monetization ([not yet available](#5-features-not-yet-available)) |
| Notifications | Notification preferences, the push token of a phone you allowed, the in-app inbox and delivery attempts | When you turn notifications on |

**Recent searches stay on your phone, are kept for 14 days, and can be cleared.** At most 8 are kept for each account. They are never sent to KoloVibe, and signing out deletes them. On an iPhone they can survive deleting the app, so if you reinstall within 14 days and sign in to the same account you may see them again ([recent searches](../privacy/recent-searches.md), D-5).

We do not collect precise location or contacts, and we do not use the advertising identifier (IDFA or Android advertising ID). Card and wallet details never reach KoloVibe servers or the app's own fields. Payment entry will use the provider's hosted page or SDK ([FP-PAY](../requirements/FP-PAY_Payments_and_Payouts_Requirements_PROPOSED.md) PAY-R-004).

### 4. Why we use it

To run and secure your account; to confirm you meet the minimum age; to host, screen, review and show content; to review profile photos before they are public; to handle reports, copyright claims and appeals; to calculate non-cash points and qualified views; to verify and list businesses and organizers; to send the notifications you have turned on; to keep audit records of administrative actions; and to meet legal obligations. [COUNSEL: lawful basis for each purpose under Liberian law.]

Acknowledging this notice is not consent to marketing, advertising or tracking.

- **Marketing** messages are sent only if you opt in, and you can opt out in Settings. We do not send SMS messages.
- **Advertising** has a separate choice for each purpose, such as showing sponsored items and measuring them. Every choice is off until you turn it on. If you do not consent, you see no sponsored items. Ads are chosen by the context of the placement only, not by a profile of you (DEC-P2-27 O4, O5). [COUNSEL: confirm the legal basis before release, as O5 requires.]

### 5. Features not yet available

At the effective date of this version, these run only in development, sandbox or test mode behind closed switches: ticket sales, payments of any kind, creator earnings and payouts, ad billing and live advertising. Where Google ads code is included, it uses Google's public test identifiers only (DEC-P2-27 O1, O6). No real payment, payout or live advertisement takes place. Live streaming is not part of KoloVibe. This notice will be updated before any money feature is offered.

### 6. Who we share it with

**Service providers** that run the service for us, under contract [COUNSEL: processor terms and transfer mechanism for each]:

| Provider | What it does | Where |
| --- | --- | --- |
| OVHcloud | Production servers and databases (DEC-P2-20) | [OWNER DECISION REQUIRED: region] |
| Cloudflare | Network ingress, and R2 storage for videos and images | Cloudflare's global network [COUNSEL: R2 location hint or jurisdiction] |
| Amazon Web Services (Amazon SES) | Sending account emails such as sign-in codes and deletion notices | [OWNER DECISION REQUIRED: SES region] |
| Google (Firebase Cloud Messaging) and Apple (Apple Push Notification service) | Delivering push notifications to phones that allowed them | Provider infrastructure, outside Liberia |
| Grafana Labs (Grafana Cloud) | Production operational logs and alerts. Logs are redacted (no passwords, tokens, codes, payment data, private message bodies or media) and kept 14 days. **Not switched on until counsel confirms the transfer** (DEC-P2-29) | [OWNER DECISION REQUIRED: stack region] |
| Google (Google Mobile Ads) | Test ads only at this version; live ads need a later decision and your consent | Provider infrastructure |

Our test environment (staging) runs on Amazon Web Services with test accounts and logs in AWS CloudWatch. [ENGINEERING: confirm that staging holds no real users' data before publication.]

**Payment providers**, once live payments are authorized. None is selected (DEC-P2-12). Licensed Liberian mobile-money providers are candidates, not partners.

**Other users**, as you choose: your public profile and approved profile photo, published videos and comments, and a business's public fields. After a business closes, its reviews stay with the reviewer's name removed.

**Authorities**, where Liberian law requires it, for example under a court order ([S-LR-9](sources.md)). [COUNSEL: wording.]

We do not sell personal data.

### 7. How long we keep it

These are **provisional values** approved by the owner for engineering. They are not enforced in production and need legal review. See [data retention and deletion](data-retention-and-deletion.md) for the full table.

| Data | Provisional period |
| --- | --- |
| Date of birth | Not stored |
| Recent searches | 14 days, on your phone only |
| Unverified accounts | 30 days |
| Abandoned uploads | 24 hours |
| Failed uploads | 7 days |
| Images held in quarantine during checks | 24 hours |
| Deleted media | Purged within 30 days |
| Application logs on our servers | 30 days |
| Production operational logs in Grafana Cloud | 14 days (once switched on) |
| Security logs | 180 days |
| Business inquiries after the business closes | Read-only for 90 days, then deleted |
| Moderation appeals | 12 months after closure |
| Operational audit | 12 months |
| Backups | 30 days |
| Financial records | Proposed 7 years, legal approval required |
| Legal holds | Until formally released |

### 8. Your choices and rights

In the app you can see your account details; change notification, marketing and advertising choices; clear recent searches; remove your profile photo; delete your own videos; and ask for a copy of your data or for deletion of your account. On deletion, your account is disabled and hidden and your sessions are signed out. You have [30] days to recover it, or you can choose immediate deletion. [COUNSEL and engineering: confirm against the released build and DEC-P2-18.] Some records may be kept where the law requires it, or for security, fraud prevention or legal claims. Section 7 lists them.

[COUNSEL: statutory rights under Liberian law, response deadlines and the right to complain to a regulator, once S-LR-1 is confirmed.]

### 9. Age

KoloVibe is for adults aged 18 and over. At sign-up we ask for your date of birth to check this, and we do not keep it. If we learn that an account belongs to someone under 18, we close it. See [child safety and youth protections](child-safety-and-youth-protections.md). [COUNSEL: final wording.]

### 10. Security

Data is encrypted in transit. Privileged staff use multi-factor authentication. Access is limited by role, and administrative actions are audited. [COUNSEL: do not overstate. Engineering must confirm each claim against the release.]

### 11. Changes

When this notice changes, we publish a new version with its effective date and ask you to acknowledge it.

### 12. Contact

[OWNER DECISION REQUIRED: privacy contact address.]
