DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Data Retention and Deletion Policy (draft for counsel)

## Open questions for counsel

1. Are the provisional periods below lawful and proportionate under Liberian law, whose data-protection status is unverified ([S-LR-1](sources.md)), and under any other applicable law?
2. What statutory record-keeping periods apply to financial records? The proposed figure is 7 years (`financial_records_proposed_years: 7`) and needs legal approval. Which periods apply to tax, payment-provider and anti-money-laundering records?
3. Is a 30-day recovery window before irreversible erasure, with an optional immediate deletion, acceptable (DEC-P2-18)? What must the person be told about timing (Apple 5.1.1(v), [S-APL-2](sources.md))?
4. Is keeping backups for up to 63 days after a deletion request acceptable, given that a restore re-applies recorded erasures?
5. What legal-hold triggers and release rules are required, and who may authorize a hold?
6. Which categories may be kept after deletion "for security, fraud or legal claims"? Must each be named in the privacy notice (Google Play, [S-GP-3](sources.md))?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. Values are owner-approved provisional engineering defaults with `production_enforcement: false`. **No destructive staging or production retention or deletion is authorized** (DEC-P2-04, DEC-P2-18) |
| Qualified reviewer required | Qualified Liberian privacy and data-protection counsel (EA-03, #136); accountant for financial records (EA-01) |
| Repository sources | [Decision C](../planning/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-04, DEC-P2-07, DEC-P2-08, DEC-P2-18, DEC-P2-21](../governance/Owner_Decisions_Phase2_2026-11-30.md); [provisional policy](../architecture/PHASE-02_Provisional_Policy.yaml) `retention`, `operations`, `rabbitmq`, `idempotency`; [privacy deadline schedule](../architecture/PHASE-02_Privacy_Deadline_Schedule_PROPOSED.md); [account erasure plan](../privacy/account-erasure-plan-PROPOSED.md); [Business privacy requirements](../privacy/business-data-privacy-and-retention-PROPOSED.md); [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md) section 5; [deletion page](../../apps/policies/delete-account.md) |

## Owner decisions required

- [OWNER DECISION REQUIRED: legal approval of every provisional period below]
- [OWNER DECISION REQUIRED: Business data retention (DR-BZ-18), Advertising aggregates and invoices (DR-AD-41), claim evidence, verification evidence and image quarantine (`quarantine_retention_hours: null`)]
- [OWNER DECISION REQUIRED: whether the completion notice email is sent (account erasure plan, step 4)]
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
| Legal holds | Until formally released | DEC-P2-04 |
| Exceptions | Each needs a recorded basis, scope, owner and review date. No undocumented indefinite exception | DEC-P2-04 |
| Business data, claim evidence, verification evidence, image quarantine | **Not set; no automatic purge until approved** | DR-BZ-18; provisional policy nulls |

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
