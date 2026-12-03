# Acquisition plans: creators, businesses, advertisers and event organizers (draft)

**Status: DRAFT for owner review (#385). No outreach, account creation or spending is authorized by this file.** Each plan opens only at the stage named in the [launch strategy](01_Business_and_Launch_Strategy.md#6-launch-phasing). Claim IDs refer to the [claims-to-evidence register](Claims_to_Evidence.md). Every budget, target and quota is **[OWNER INPUT REQUIRED]**. No targets are invented here.

## 1. Shared rules

- **Consent and privacy.** Contact only people who have made their business contact details public, or who were introduced through a person who agreed to make the introduction. Keep contact lists outside Git. Collect the minimum needed (name, channel, role). Delete lists on the retention schedule the owner approves (#136). Never collect ID documents, passwords or payment details through outreach.
- **No public forms.** There is no website for sign-ups (FP-X-02). Interest is recorded only through the support or partnerships channel the owner approves, and only after the privacy specialist reviews it.
- **No commitments.** No exclusivity, earnings, prices, placement guarantees or approval promises (AGENTS.md; mandate section 8). Partnership terms are owner decisions.
- **Approval to send.** Every message in [07](07_Partnership_Outreach_Templates.md) is a draft. The owner, or a delegate the owner names, approves each batch before anything is sent.

## 2. Creators (stage S1 pilot, then S2)

**Who:** people in Liberia who already make original short video, comedy, music, dance, commentary, education or local news. They own their content.

**Value proposition, using only verified claims:**

- upload from your phone and get processed playback [C-06];
- choose your cover [C-07];
- Creator Studio library and analytics [C-08];
- confirm your rights and dispute copyright claims [C-10, C-15];
- clear standing and appeals [C-14];
- your edits are reviewed before they replace the live version [C-11].

**Do not offer** money, revenue share, Lone Stars, payouts or comments [C-22, C-32, C-35].

**Funnel and in-product path.**

1. The owner or a delegate makes a personal introduction.
2. The creator installs a pilot build (#166).
3. Sign-up and verification [C-16].
4. Creator invitation or application [C-09].
5. The first upload is processed [C-06].
6. The creator publishes 3 or more videos within 14 days. The threshold is a proposal. **[OWNER INPUT REQUIRED]** to confirm it.

**Channels, in order of preference:**

1. warm introductions through creators who have already joined;
2. creator meet-ups or workshops (venue and cost are owner inputs);
3. owned KoloVibe social accounts after S2;
4. paid promotion, only with an approved budget.

**Support for creators:** the help-centre articles on uploads, review states and appeals ([05](05_Help_Centre_Articles.md)), and a named creator contact during the pilot.

**Measures:** creator activation rate, time to first publish and creator 30-day retention ([08](08_Growth_and_Retention_Metrics.md) M-05 to M-08).

**Risks:**

- **Rights-violating uploads.** Mitigated by the attestation and pre-screen [C-10, C-12].
- **Creators expecting payment.** The FAQ answer says plainly that there is no payment.
- **Processing load on staging capacity (#274).** Cap the size of the pilot cohort.

**Owner inputs:** the pilot cohort size, the creator selection criteria, the invitation authority, and whether showcase content may be used in marketing (this needs a written creator release, template T-02 in [07](07_Partnership_Outreach_Templates.md)).

## 3. Businesses (stage S3, when `BUSINESS_ENABLED` is released)

**Who:** locally operating businesses that serve customers in person (food, beauty, retail, services), plus their staff.

**Value proposition, PUBLISH ONLY WHEN ENABLED:**

- a verified business profile, hours and details that customers can find [C-23, C-24];
- customer inquiries answered in the app by the owner or staff [C-24];
- genuine reviews and responses [C-23].

There is no advertising for businesses at S3 [C-29].

**Funnel:**

1. Owner-approved list of target areas (for example a Monrovia district pilot). **[OWNER INPUT REQUIRED]**.
2. In-person or phone introduction.
3. The business registers in the app.
4. Verification evidence is submitted. The checklist is an owner value from the [Business approval record](../architecture/business/BIZ-Owner_Approval_Record_2026-11-24.md).
5. The profile is approved and published.
6. The business receives and answers its first inquiry.

**Channels:**

1. field visits by approved partnership staff;
2. business associations or market groups, through introduction (template T-03);
3. creator-business collaborations, where both consent.

**Measures:** verification completion rate, time to verified profile, and inquiry response rate (M-11 to M-13).

**Risks:**

- **Fake or impersonated businesses.** The evidence-based verification [C-24] controls this.
- **Review manipulation.** Rely on the moderation and report path, and never offer incentives for reviews.

**Owner inputs:** the geography, the evidence checklist, the categories, field staff and their cost.

## 4. Advertisers and sponsors (stage S5 only)

**Who:** brands and local businesses that want to reach KoloVibe viewers, and sponsors of creators or content.

**Current state.** The backend for advertiser accounts, verification and campaign drafts is built. Live advertising is **not authorized**, and nothing can run [C-29, C-36]. Before S5, the only permitted activity is to **record unsolicited interest** through the owner-approved channel. The reply says that advertising is not yet available, and it makes no price, reach or date commitment (macro M-AD-01 in [06](06_Support_Operations.md)).

**At S5 (draft outline, all values pending):**

- **Path:** advertiser verification, then a campaign draft, then creative review, then staff-mediated invoicing, then delivery.
- **Purchase channel:** this is a design candidate. The provisional policy says "staff-mediated invoicing", with store and legal confirmation required. There is no in-app purchasing.
- **Commercial terms:** rate card, minimum spend, formats, sponsored disclosure wording, and the measurement and reporting offered. All **[OWNER INPUT REQUIRED]**, with legal and accounting review.
- **Audience claims:** only aggregated, measured audience figures from KoloVibe's own systems (M-01 to M-04), and only after enough data exists. No estimated reach.

**Measures:** advertiser verification rate, time from campaign to approval, and repeat advertiser rate (M-17, M-18). Defined now, measured only at S5.

## 5. Event organizers (stage S4, staged by capability)

**Who:** organizers of concerts, sports, church and community, campus and cultural events.

**Release staging:**

| Step | What can be offered | Claim |
| --- | --- | --- |
| S4a | Attendees discover events and reserve tickets. **Reserving is not paying.** The app says payment is not available | C-25 (PUBLISH ONLY WHEN ENABLED) |
| S4b | Organizer self-service in the app | C-28, not yet built |
| S4c | Paid tickets, QR tickets and check-in | C-26, C-27, blocked by the payment provider, legal, accounting and Flutter work |

**Before S4b,** organizer onboarding would need staff help through the privileged console. Whether to do that is **[OWNER INPUT REQUIRED]**, because it is an operational commitment.

**Value proposition (S4a):** reach people who already watch local creators. Show the event, its date and venue, and the ticket types [C-25].

**Funnel:**

1. Introduction (template T-05).
2. Organizer verification (backend built; the user path depends on the decision above).
3. The event is reviewed and published.
4. The first reservations arrive.

**Measures:** published events, reservation-to-order rate once payments exist, and organizer repeat rate (M-14 to M-16).

**Risks:**

- **Implying that tickets are paid or guaranteed** while payment is unavailable. Use the wording rules for C-25 and C-26.
- **Event cancellation.** Refund terms are a provisional policy value (full ticket value under approved terms), and legal review is pending. Make no refund promise in copy.

## 6. Prioritization

| Priority | Segment | Reason |
| --- | --- | --- |
| 1 | Creators | The only segment whose core value is built and on staging. Supply of content drives viewers |
| 2 | Viewers, through creators | Creators bring their audiences. No separate viewer acquisition before S2 |
| 3 | Businesses | Built, behind a flag. Needs owner verification values |
| 4 | Organizers | Discovery and reservations are built. Payment and organizer tooling are not |
| 5 | Advertisers | Depends on an audience, live-ad authorization and Finance |

## 7. Owner inputs needed

- The budget per segment.
- The partnership staff, or delegates authorized to make contact.
- The geography for the pilots.
- The pilot cohort sizes.
- The creator showcase release terms.
- The business evidence checklist.
- Whether to offer staff-assisted organizer onboarding.
- All advertiser commercial terms.
