DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Advertising and Sponsorship Terms (draft for counsel)

## Open questions for counsel

1. Which advertising content rules apply under the governing law, for example to health, financial, alcohol, gambling, political and religious advertising? DR-AD-24 asks the owner and counsel for the prohibited and restricted category list.
2. The owner chose opt-in consent per purpose, off by default, with no sponsored items for anyone who has not consented (DEC-P2-27 O5). O5 requires qualified counsel to confirm the legal basis before release. Is opt-in consent the right basis under Liberian law ([S-LR-1](sources.md)), and what must the consent screen say?
3. Is the staff-mediated invoicing channel, outside in-app purchase, permitted by Apple 3.1.3(g) and the Google Play payments policy for ads shown in the same app? Apple text reportedly requires in-app purchase for "boosts" shown in the same app ([S-APL-1](sources.md)). EA-05 requires written store responses and counsel's view.
4. What disclosure wording ("Sponsored", "Why this ad") meets advertising-disclosure law?
5. What invoicing, tax and consumer rules apply to business advertisers in Liberia? Does selling advertising create VAT or withholding duties with the Liberia Revenue Authority ([S-LR-12](sources.md))?
6. Do the Cybercrime Act's provisions on false data messages, reportedly section 19 ([S-LR-9](sources.md), UNVERIFIED), affect creative review or KoloVibe's liability for a misleading advertisement?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **Advertising is not live.** Development and staging use AdMob official test ads only. Direct campaigns run in sandbox with no charge, payment or collection operation. The capability flags are closed |
| Qualified reviewer required | Counsel; Apple and Google written responses (EA-05); AdMob account review (EA-09) |
| Repository sources | [Decision I](../governance/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-10](../governance/Owner_Decisions_Phase2_2026-11-30.md); [FP-GA](../requirements/FP-GA_Google_Mobile_Ads_Requirements_PROPOSED.md) (GA-D3 no ads to minors or unknown-age accounts); [AD requirements](../requirements/AD-Requirements_PRD_SRS_PROPOSED.md); [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md); [staff-mediated invoicing candidate](../architecture/advertising/AD-Staff_Mediated_Invoicing_Candidate.md); provisional policy `advertising` |

Approved delivery rules (DEC-P2-27 O4 to O6, provisional policy `dec_p2_27.advertising_delivery`; sandbox and test mode only):

- feed and Explore native cards only; rewarded and interstitial formats off;
- the first sponsored item after the 4th organic item, at most 1 in 6;
- at most 3 a day and 10 a week per campaign per account;
- contextual targeting only, with **no advertising identifier**;
- an impression counts at 50% visible for 1 continuous second; a click counts after 500 ms dwell; a 24-hour hold before anything becomes billable;
- invalid traffic leads to holds and alerts, with no automatic account penalty; an empty slot collapses;
- opt-in consent per purpose, off by default, and no sponsored items without consent (O5);
- Google Mobile Ads with Google's public test app ID and test units only; no AdMob account and no live units (O6);
- no ads to minors or unknown-age accounts (DEC-P2-10); with the 18+ age gate (O12) every account has confirmed its age;
- no ad-driven points.

This supersedes the earlier proposed "one per ten organic items".

## Owner decisions required

- [OWNER DECISION REQUIRED: prohibited and restricted creative categories (DR-AD-24)]
- [OWNER DECISION REQUIRED: purchase channel after store and legal confirmation (EA-05)]
- [OWNER DECISION REQUIRED: pricing, budgets, invoicing terms and invalid-traffic credit window]
- Delivery, frequency, targeting, consent and test-ads rules: **decided** (DEC-P2-27 O4 to O6)
- [OWNER DECISION REQUIRED: retention of aggregates and invoices (DR-AD-41)]

---

## Draft text

### 1. Who may advertise

A verified business with an advertiser account may run direct campaigns once advertising is available. Advertiser team members have the roles owner, manager or analyst (DEC-P2-23).

### 2. Creative review

Every creative version is reviewed by a KoloVibe reviewer who is not a member of the advertiser before it can run. An edit creates a new version, and the approved version keeps running until the new one is approved. A creative may be rejected or suspended for a prohibited category, a misleading claim, impersonation, an unsafe destination, unclear rights or inappropriate content. You may appeal a rejection once, and the reviewer who rejected it does not decide the appeal.

### 3. Placement and labelling

Sponsored items are labelled as sponsored, appear as native cards in the feed and Explore no earlier than after the fourth organic item and at most one in six, and offer "Why this ad" and "Report this ad" actions. Targeting is contextual only: it uses the placement's context, never a profile of the viewer or an advertising identifier. Advertisers receive aggregated reports only. Small groups are suppressed, and no account-level or device-level data is shared.

### 4. Who sees ads

KoloVibe is for adults. Ads are delivered and measured only with the viewer's opt-in consent for each of those purposes. Viewers who have not consented see no sponsored items. A viewer sees a campaign at most 3 times a day and 10 times a week.

### 5. Prohibited advertising

[OWNER DECISION REQUIRED and COUNSEL: category list (DR-AD-24).]

### 6. Billing

No advertising is sold at the effective date of this version. [OWNER DECISION REQUIRED: purchase channel, invoicing and payment terms, after EA-05.] Advertising and its money records are posted to KoloVibe's single Finance ledger. Advertising keeps no separate ledger.

### 7. Google advertising

Where KoloVibe shows Google ads, Google's own policies apply in addition. At this version only Google's test ads are used. No AdMob account or live ad unit exists, and none is used until a separate owner decision and the AdMob policy review (EA-09).
