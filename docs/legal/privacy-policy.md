DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Privacy Notice (draft for counsel)

## Open questions for counsel

1. Is Liberia's Data Protection Act in force, and from what date? Sources conflict ([S-LR-1](sources.md), UNVERIFIED). If it is in force: who is the regulator, is registration required, what are the lawful bases, the data-subject rights and their deadlines, and what are the cross-border transfer rules?
2. Who is the data controller, and does it need a representative or data protection officer anywhere? If the service is offered to people in the EU, GDPR Article 27 may require an EU representative ([S-EU-1](sources.md), UNVERIFIED).
3. What lawful basis applies to each purpose in section 4? The repository records none as approved.
4. Are the provisional retention values in section 7 lawful and proportionate? They are owner-approved engineering defaults with `production_enforcement: false` (DEC-P2-04, DEC-P2-18). They are not legal approval.
5. Hosting will be outside Liberia: AWS for staging, and production candidates on OVHcloud or Oracle Cloud whose region is not fixed. Is a transfer mechanism or notice required?
6. What age threshold triggers parental consent for data processing (see the [youth protections draft](child-safety-and-youth-protections.md))?
7. Does the account-deletion wording on the [served deletion page](../../apps/policies/delete-account.md) need changing? It says a request does not sign the person out at once, while DEC-P2-18 provides for immediate disabling and session revocation once the schedule is enforced. See "Reconciliation" below.
8. Apple 5.1.1(i) requires the policy to confirm that third parties give the same protection ([S-APL-1](sources.md)). What contractual evidence must exist before this can be said?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft for qualified review. Not approved, not published, not legal advice |
| Qualified reviewer required | Qualified Liberian privacy and data-protection counsel (EA-03, #136). Also EU or other counsel if counsel's answer to question 2 requires it |
| Text served today | [`privacy-2026-11-25.md`](../../services/identity/service/legal_texts/privacy-2026-11-25.md), status pending. This draft does not replace it. It adds the planned feature categories and the provisional retention schedule |
| Repository sources | [Decisions B and C](../planning/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-04, DEC-P2-09, DEC-P2-10, DEC-P2-18](../governance/Owner_Decisions_Phase2_2026-11-30.md); [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml); [account erasure plan](../privacy/account-erasure-plan-PROPOSED.md); [Business privacy requirements](../privacy/business-data-privacy-and-retention-PROPOSED.md); [creator profile photos](../privacy/creator-profile-photos.md); [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md) section 5; [FP-DST](../requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md) |

**Reconciling deletion behaviour.** The [account erasure plan](../privacy/account-erasure-plan-PROPOSED.md) records what exists today: an administrator reviews a deletion request, and approval deactivates the account and revokes every session. The served deletion page says a request does not sign the person out at that moment. DEC-P2-18 sets the target schedule: immediate disabling and hiding, irreversible erasure started by day 30, live systems complete by day 33, backups aged out by day 63, and an immediate-deletion option within 72 hours. That schedule is recorded with `production_enforcement: false` and is not yet measured on staging. The notice must describe what the released build actually does. Section 8 below is written for the DEC-P2-18 target and must be checked against the build before publication.

## Owner decisions required

- [OWNER DECISION REQUIRED: data controller legal name, address and privacy contact]
- [OWNER DECISION REQUIRED: production hosting provider and region (DEC-P2-19 and DEC-P2-20 candidates; EA-08)]
- [OWNER DECISION REQUIRED: transactional email provider]
- [OWNER DECISION REQUIRED: crash-reporting tool, if any (FP-DST DST-D4)]
- [OWNER DECISION REQUIRED: retention periods marked null or "per legal advice" in the provisional policy]

---

## Draft text

### 1. Who is responsible

[OWNER DECISION REQUIRED: data controller legal name, address and privacy contact.] [COUNSEL: representative or data protection officer, if required.]

### 2. What this notice covers

The KoloVibe Android and iOS apps, the administrator and moderator console, and the public terms, privacy and deletion pages. The public pages set no cookies and load no scripts or third-party resources ([policies page](../../apps/policies/README.md)).

### 3. What we collect

| Category | Data | When |
| --- | --- | --- |
| Account | Email address, display name, password hash (never the password), role | Registration |
| Security | Sessions, security events (time and type, not what you typed), attempt limits, step-up confirmations | Use of the app |
| Acceptance and consent records | Version and time of terms and privacy acceptance; marketing consent; consent for advertising purposes once those exist | Registration, and when you change a choice |
| Content | Videos and their title, description, category and tags; the originality statement you confirm on each upload; comments, likes, follows, reports and appeals | When you create them |
| Content safety records | A file hash and audio fingerprint of uploads, used only to flag possible duplicates or confirmed takedowns for human review | Upload processing |
| Creator records | Creator handle, application with adult and rights attestations, profile photo, enforcement measures and appeals | Creator onboarding |
| Points | Qualified-view decisions and non-cash point totals | Viewing and engagement |
| Business features | Business profile, opening hours, the contact details you choose to publish, verification evidence, customer messages and reviews | Business features ([not yet available](#5-features-not-yet-available)) |
| Events | Organizer verification, event details, orders, tickets and check-in records | Events ([not yet available](#5-features-not-yet-available)) |
| Advertising | For advertisers: account, campaign, creative and invoice records. For viewers: ad decisions and counters linked to the account id only, with no device ids, precise location or viewing history | Advertising ([not yet available](#5-features-not-yet-available)) |
| Finance | Ledger entries, allocation records and, once payouts exist, payout eligibility and destination records held by the payment provider | Monetization ([not yet available](#5-features-not-yet-available)) |
| Notifications | Notification preferences (off until you turn them on), device push tokens, the inbox and delivery attempts | When you enable notifications |

We do not collect precise location, contacts, or the advertising identifier (IDFA) for tracking. Card details never reach KoloVibe servers or the app's own fields. Payment entry will use the provider's hosted page or SDK ([FP-PAY](../requirements/FP-PAY_Payments_and_Payouts_Requirements_PROPOSED.md) PAY-R-004).

### 4. Why we use it

To run and secure your account; to host, screen, review and show content; to handle reports, copyright claims and appeals; to calculate non-cash points; to verify and list businesses and organizers; to send notifications you have enabled; to keep audit records of administrative actions; and to meet legal obligations. [COUNSEL: lawful basis for each purpose.]

Acknowledging this notice is not consent to marketing, advertising or tracking. Marketing messages need your separate opt-in. Advertising delivery and measurement each need their own consent once advertising exists ([advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md) section 5). People under 18, and accounts whose age is unknown, receive no ads (DEC-P2-10).

### 5. Features not yet available

Business listings, events and ticketing, advertising, and creator monetization and payouts run only in development, sandbox or test mode behind closed switches. No real payments, payouts or live advertisements take place. This notice will be updated before any of them is offered.

### 6. Who we share it with

- **Service providers** that host and run the service for us: [OWNER DECISION REQUIRED: production hosting provider and region]; Cloudflare (network ingress and R2 object storage for media); Google Firebase Cloud Messaging (push delivery); [OWNER DECISION REQUIRED: transactional email provider]; and, once advertising is live, Google AdMob under the consent rules above. [COUNSEL: processor terms and transfer mechanism for each.]
- **Payment providers**, once live payments are authorized. None is selected (DEC-P2-12).
- **Other users**, as you choose: your public profile, published videos, comments, and a business's public fields.
- **Authorities**, where the law requires. [COUNSEL: wording.]

We do not sell personal data.

### 7. How long we keep it

These are **proposed provisional values** approved by the owner for engineering (DEC-P2-04). They are not approved for production and need legal review. See [data retention and deletion](data-retention-and-deletion.md) for the full table.

| Data | Proposed period |
| --- | --- |
| Unverified accounts | 30 days |
| Abandoned uploads | 24 hours |
| Failed uploads | 7 days |
| Deleted media | Purged within 30 days |
| Application logs | 30 days |
| Security logs | 180 days |
| Moderation appeals | 12 months after closure |
| Operational audit | 12 months |
| Backups | 30 days |
| Financial records | Proposed 7 years, legal approval required |
| Legal holds | Until formally released |

### 8. Your choices and rights

In the app you can see your account details; change notification, marketing and (once they exist) advertising choices; delete your own videos; and ask for a copy of your data or for deletion of your account. On deletion, your account is disabled and hidden and your sessions are signed out. You have [OWNER DECISION REQUIRED: confirm 30-day] days to recover it, or you can choose immediate deletion. [COUNSEL and engineering: confirm against the released build.] Some records may be kept where the law requires it, or for security, fraud prevention or legal claims. Section 7 lists them.

[COUNSEL: statutory rights, response deadlines and the right to complain to a regulator.]

### 9. Children

See [child safety and youth protections](child-safety-and-youth-protections.md). [COUNSEL: final wording once the minimum age is decided.]

### 10. Security

Data is encrypted in transit. Privileged staff use multi-factor authentication. Access is limited by role, and administrative actions are audited. [COUNSEL: do not overstate. Engineering must confirm each claim against the release.]

### 11. Changes

When this notice changes, we publish a new version with its effective date and ask you to acknowledge it.
