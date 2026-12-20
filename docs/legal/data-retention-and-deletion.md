DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Data Retention and Deletion Policy (draft for counsel)

## Open questions for counsel

1. Are the provisional periods below lawful and proportionate under Liberian law? The data-protection Act's cover (approved 9 March 2026) was read but its body could not be ([S-LR-1](sources.md)). Does it set retention limits, a storage-limitation principle or a transition period?
2. Section 13.8 and 13.9 of the Electronic Transactions Law of 2002 allow records to be kept electronically if they stay accurate and accessible ([S-LR-6](sources.md)). Does any Liberian statute require longer retention for tax (LRA), company (Liberia Business Registry) or payment records (CBL e-Payment Regulations, [S-LR-4](sources.md))?
3. What statutory record-keeping periods apply to financial records? The proposed figure is 7 years (`financial_records_proposed_years: 7`) and needs legal approval. Which periods apply to tax, payment-provider and anti-money-laundering records?
4. Is a 30-day recovery window before irreversible erasure, with an optional immediate deletion, acceptable (DEC-P2-18)? What must the person be told about timing (Apple 5.1.1(v), [S-APL-2](sources.md))?
5. Is keeping backups for up to 63 days after a deletion request acceptable, given that a restore re-applies recorded erasures?
6. What legal-hold triggers and release rules are required, and who may authorize a hold?
7. Which categories may be kept after deletion "for security, fraud or legal claims"? Must each be named in the privacy notice (Google Play, [S-GP-3](sources.md))?
8. Is 90 days of read-only inquiries after a business closes, followed by deletion, and keeping reviews with the reviewer anonymized (DEC-P2-27 O9), acceptable?
9. Production operational logs would be kept 14 days in Grafana Cloud, outside Liberia (DEC-P2-29). Is that transfer lawful, and on what basis? Shipping stays off until you confirm.

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. Values are owner-approved provisional engineering defaults with `production_enforcement: false`. **No destructive staging or production retention or deletion is authorized** (DEC-P2-04, DEC-P2-18) |
| Qualified reviewer required | Qualified Liberian privacy and data-protection counsel (EA-03, #136); accountant for financial records (EA-01) |
| Repository sources | [Decision C](../governance/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-04, DEC-P2-07, DEC-P2-08, DEC-P2-18, DEC-P2-21](../governance/Owner_Decisions_Phase2_2026-11-30.md); [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml) `retention`, `operations`, `rabbitmq`, `idempotency`; [privacy deadline schedule](../architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md); [account erasure plan](../privacy/account-erasure-plan-PROPOSED.md); [Business privacy requirements](../privacy/business-data-privacy-and-retention-PROPOSED.md); [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md) section 5; [deletion page](../../apps/policies/delete-account.md) |

## Owner decisions required

- [OWNER DECISION REQUIRED: legal approval of every provisional period below]
- [OWNER DECISION REQUIRED: remaining Business data retention (DR-BZ-18) beyond the O9 closure rules, Advertising aggregates and invoices (DR-AD-41), claim evidence and verification evidence]
- Image quarantine: **decided, 24 hours** (DEC-P2-27 O7; live key `shared_images.quarantine_retention_hours: 24`)
- Business inquiries after closure and reviews: **decided** (DEC-P2-27 O9)
- Deletion completion email: mechanism built and gated on approved copy (PR #427); [OWNER DECISION REQUIRED: approve the copy (GD-12)]
- [OWNER DECISION REQUIRED: privacy contact address for the off-app deletion route]

---

## 1. Provisional retention schedule

| Category | Provisional value | Source |
| --- | --- | --- |
| Unverified accounts | 30 days | DEC-P2-04 |
| Abandoned uploads | 24 hours | DEC-P2-04 |
| Failed uploads | 7 days | DEC-P2-04 |
| Deleted media | Purged within 30 days | DEC-P2-04 |
| Application logs | 30 days | DEC-P2-04 |
| Security logs | 180 days | DEC-P2-04 |
| Moderation appeals | 12 months after closure | DEC-P2-04 |
| Operational audit | 12 months | DEC-P2-04 |
| Database backups | 30 days | DEC-P2-04, DEC-P2-07 |
| Financial records | Proposed 7 years; legal approval required | DEC-P2-04 |
| Dead-letter messages | 14 days, opaque identifiers only. Recovery obligations survive expiry | DEC-P2-08, DEC-P2-21 |
| Non-financial idempotency records | At least 24 hours | DEC-P2-21 |
| Financial idempotency records | Longest applicable dispute, refund, payout, reconciliation or legal record-keeping period | DEC-P2-21 |
| Advertising decisions and raw events | 90 days (proposed, not approved) | AD policies section 5 |
| Advertising hashed identifiers | 30 days (proposed, not approved) | AD policies section 5 |
| Date of birth given at sign-up | Not stored; only the check time and minimum age are kept | DEC-P2-27 O12; PR #425 |
| Recent searches | On the device only: at most 8 per account, 14 days, deleted on sign-out; never on the server | DEC-P2-28 D-5; [recent searches](../privacy/recent-searches.md) |
| Image uploads awaiting completion | Upload expiry 15 minutes | DEC-P2-27 O7 |
| Images in quarantine during scanning | 24 hours | DEC-P2-27 O7 |
| Rejected profile photos | 30 days for the appeal window, per the pre-O7 rules; [ENGINEERING: confirm in the D-10 build] | [Creator profile photos](../privacy/creator-profile-photos.md) |
| Business inquiries after closure | Read-only for 90 days, then deleted | DEC-P2-27 O9 |
| Business reviews after closure | Kept, with the reviewer anonymized | DEC-P2-27 O9 |
| Business closure reversal window | 14 days | DEC-P2-27 O9 |
| Production operational logs (Grafana Cloud) | 14 days; shipping off until counsel confirms the transfer; audit records are not replaced | DEC-P2-29 ([PR #443](https://github.com/Markcino/KoloVibe/pull/443), pending merge) |
| Finance allocation hold | 30 days on new allocations (sandbox) | DEC-P2-27 O11 |
| Legal holds | Until formally released | DEC-P2-04 |
| Exceptions | Each needs a recorded basis, scope, owner and review date. No undocumented indefinite exception | DEC-P2-04 |
| Other Business data, claim evidence, verification evidence | **Not set; no automatic purge until approved** | DR-BZ-18; provisional policy nulls |

## 2. Account deletion schedule (DEC-P2-18 target)

| Step | Timing |
| --- | --- |
| Account disabled, sessions revoked, tokens removed, content hidden | Immediately on the request taking effect |
| Recovery window | 30 days |
| Irreversible erasure starts | By day 30 |
| Live-system erasure complete and verified | By day 33 (72-hour confirmation budget) |
| Backups age out | By day 63 |
| Immediate-deletion option | Completes within 72 hours |

**Reconciliation required before publication.** The [account erasure plan](../privacy/account-erasure-plan-PROPOSED.md) records that today an administrator reviews each deletion request, and approval deactivates the account and revokes sessions. The served [deletion page](../../apps/policies/delete-account.md) says a request does not sign the person out or delete anything at the moment it is made. The 72-hour budget is not yet measured on staging. The public text must describe the behaviour of the released build, and engineering must confirm it.

## 3. Deletion mechanism (approved mechanism, Decision C)

Every service erases or de-identifies only the data it owns and confirms what it did. A deletion is complete only when every service has confirmed. A category that waits on a decision is reported as "retained, decision pending", and the request stays open. That is reported honestly, not hidden. A restored backup re-applies every recorded erasure, so deleted accounts are not reactivated. Financial and legal exceptions and legal holds are recorded with their basis. Deleting an account keeps only the non-personal totals on advertising invoices.

## 4. Draft public wording

> When you delete your account, it is disabled and hidden straight away and you are signed out. You have [30] days to change your mind, or you can choose immediate deletion. After that, your account, profile, videos and other personal data are erased from our live systems within [3] days and from backups within a further [30] days. We keep some records for longer where the law requires it, or for security, fraud prevention or legal claims: [COUNSEL: list categories and periods].

Bracketed figures come from DEC-P2-18 and must be confirmed against the released build and by counsel.
