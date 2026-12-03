DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Advertising and Sponsorship Terms (draft for counsel)

## Open questions for counsel

1. Which advertising content rules apply under the governing law, for example to health, financial, alcohol, gambling, political and religious advertising? DR-AD-24 asks the owner and counsel for the prohibited and restricted category list.
2. What lawful basis and consent model applies to ad delivery and measurement? The default until this is answered is no ad processing (DR-AD-40).
3. Is the staff-mediated invoicing channel, outside in-app purchase, permitted by Apple 3.1.3(g) and the Google Play payments policy for ads shown in the same app? Apple text reportedly requires in-app purchase for "boosts" shown in the same app ([S-APL-1](sources.md)). EA-05 requires written store responses and counsel's view.
4. What disclosure wording ("Sponsored", "Why this ad") meets advertising-disclosure law?
5. What invoicing, tax and consumer rules apply to business advertisers in Liberia?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **Advertising is not live.** Development and staging use AdMob official test ads only. Direct campaigns run in sandbox with no charge, payment or collection operation. The capability flags are closed |
| Qualified reviewer required | Counsel; Apple and Google written responses (EA-05); AdMob account review (EA-09) |
| Repository sources | [Decision I](../planning/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-10](../governance/Owner_Decisions_Phase2_2026-11-30.md); [FP-GA](../requirements/FP-GA_Google_Mobile_Ads_Requirements_PROPOSED.md) (GA-D3 no ads to minors or unknown-age accounts); [AD requirements](../requirements/AD-Requirements_PRD_SRS_PROPOSED.md); [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md); [staff-mediated invoicing candidate](../architecture/advertising/AD-Staff_Mediated_Invoicing_Candidate.md); provisional policy `advertising` |

Approved for development (DEC-P2-10, provisional policy): test mode; native and banner formats only; rewarded and forced interstitial formats disabled; no ads to minors or unknown-age accounts; sponsored labels; a proposed one sponsored placement per ten organic items; no ad-driven points.

## Owner decisions required

- [OWNER DECISION REQUIRED: prohibited and restricted creative categories (DR-AD-24)]
- [OWNER DECISION REQUIRED: purchase channel after store and legal confirmation (EA-05)]
- [OWNER DECISION REQUIRED: pricing, budgets, invoicing terms and invalid-traffic credit window]
- [OWNER DECISION REQUIRED: retention of aggregates and invoices (DR-AD-41)]

---

## Draft text

### 1. Who may advertise

A verified business with an advertiser account may run direct campaigns once advertising is available. Advertiser team members have the roles owner, manager or analyst (DEC-P2-23).

### 2. Creative review

Every creative version is reviewed by a KoloVibe reviewer who is not a member of the advertiser before it can run. An edit creates a new version, and the approved version keeps running until the new one is approved. A creative may be rejected or suspended for a prohibited category, a misleading claim, impersonation, an unsafe destination, unclear rights or inappropriate content. You may appeal a rejection once, and the reviewer who rejected it does not decide the appeal.

### 3. Placement and labelling

Sponsored items are labelled as sponsored, appear in the feed at no more than [OWNER DECISION REQUIRED: confirm one per ten organic items], and offer "Why this ad" and "Report this ad" actions. Targeting is contextual. Advertisers receive aggregated reports only. Small groups are suppressed, and no account-level or device-level data is shared.

### 4. Who sees ads

No ads are shown to people under 18 or to accounts whose age is unknown. Ads are delivered and measured only with the viewer's consent for those purposes.

### 5. Prohibited advertising

[OWNER DECISION REQUIRED and COUNSEL: category list (DR-AD-24).]

### 6. Billing

No advertising is sold at the effective date of this version. [OWNER DECISION REQUIRED: purchase channel, invoicing and payment terms, after EA-05.] Advertising and its money records are posted to KoloVibe's single Finance ledger. Advertising keeps no separate ledger.

### 7. Google advertising

Where KoloVibe shows Google ads, Google's own policies apply in addition. No live Google ad units are used until the AdMob account and policy review are complete (EA-09).
