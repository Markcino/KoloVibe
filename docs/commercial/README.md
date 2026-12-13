# Commercial launch materials (drafts for owner review)

**Status: DRAFT — issue #385. Prepared 3 December 2026 against `origin/main` at `f6a43c2`; updated 13 December 2026 against `f2983a8` for the Liberian pilot (18+ audience, DEC-P2-27 O12) and Liberian channels. Owner review: NOT YET RECORDED.** Everything here is pending owner approval; see the [launch approval checklist](LAUNCH_APPROVAL_CHECKLIST.md).

These documents are drafts written by the `chief-marketing-officer` role. They draw on the CEO, CFO, digital marketing, partnerships and customer support perspectives in [AGENTS.md](../../AGENTS.md).

They authorize nothing:

- no publication, posting or store submission;
- no outreach or contact with any person or company;
- no account creation;
- no spending.

Production remains NO-GO ([tracker](../governance/PHASE_EXECUTION_TRACKER.md)). Live payments, live advertising, payouts and push notifications are **not available** and are not claimed. KoloVibe is for people aged 18 and over; no copy may appeal to children.

## Documents

| # | Document | Purpose |
| --- | --- | --- |
| 1 | [Business and launch strategy](01_Business_and_Launch_Strategy.md) | Liberia market context (cited), positioning, brand voice, business model, staged launch gates |
| 2 | [Acquisition plans](02_Acquisition_Plans.md) | Creators, businesses, advertisers and event organizers |
| 3 | [Launch campaign and social drafts](03_Launch_Campaign_and_Social_Drafts.md) | Campaign themes, waves, post drafts tagged with claim IDs |
| 4 | [App Store and Google Play listings](04_App_Store_and_Google_Play_Listings.md) | Listing copy within verified platform limits; screenshot plan |
| 5 | [Help-centre articles](05_Help_Centre_Articles.md) | User help text for built features, and a "not available yet" article |
| 6 | [Support operations](06_Support_Operations.md) | Issue taxonomy, macros, escalation paths, privacy-safe handling |
| 7 | [Partnership outreach templates](07_Partnership_Outreach_Templates.md) | Templates only; nothing sent |
| 8 | [Growth and retention metrics](08_Growth_and_Retention_Metrics.md) | Metric definitions, data sources and measurement status |
| 9 | [Financial sustainability framework](09_Financial_Sustainability_Framework.md) | Figures only from approved repository sources; the rest marked owner input |
| — | **[Launch approval checklist](LAUNCH_APPROVAL_CHECKLIST.md)** | Everything the owner must approve before any publication, and what must not be published at launch |
| — | **[Claims-to-evidence register](Claims_to_Evidence.md)** | Every product claim mapped to its merged evidence on `main`, or marked "NOT YET AVAILABLE — do not claim" |

## Rules for every document

1. **Claims.** Every product statement carries a claim ID (C-nn) from the register. A claim marked NOT YET AVAILABLE or EXCLUDED never appears as available.
2. **Release gate.** No copy is published before the owner approves it, and its claims are enabled in the build being released (#165, #166, #168).
3. **Money.** Never say or imply that points, views or watching pay. Never quote revenue shares, commissions, payout thresholds or prices.
4. **Figures.** Market figures come only from the cited public sources. Financial figures come only from approved repository documents. Everything else is **[OWNER INPUT REQUIRED]**.
5. **Privacy.** No public forms, no third-party tracking, no personal data in Git. Contact lists and consent records are kept outside the repository.

## External sources (accessed 3 December 2026)

| Source | Used for |
| --- | --- |
| UN Liberia, LISGIS 2022 census provisional results — https://liberia.un.org/en/node/220493 | Census population |
| World Bank WDI API (`SP.POP.TOTL`, `SP.POP.0014.TO.ZS`, `SP.URB.TOTL.IN.ZS`, `IT.NET.USER.ZS`, `IT.CEL.SETS.P2`, `FX.OWN.TOTL.ZS`) — https://api.worldbank.org/v2/country/LBR/indicator/ | Population, age, urban share, Internet use, mobile subscriptions, account ownership |
| Liberia Telecommunications Authority, industry statistics — https://lta.gov.lr/industry-statistics-2/ | Subscribers, penetration, coverage (with recorded inconsistencies) |
| Central Bank of Liberia, currency — https://www.cbl.org.lr/general/currency | Dual-currency status |
| Google Play Console Help 9859152 and 9898842 — https://support.google.com/googleplay/android-developer/answer/9859152, https://support.google.com/googleplay/android-developer/answer/9898842 | Listing limits and metadata policy |
| App Store Connect Help — https://developer.apple.com/help/app-store-connect/reference/app-information/app-information, https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information | Listing limits |

**Not used, recorded so nobody repeats the search:**

- The CIA World Factbook (discontinued in February 2026, per its own page).
- An ITU affordability report whose Liberia row could not be confirmed.
- Any secondary statistics aggregator.

## Owner inputs required (consolidated)

| # | Input | Where used |
| --- | --- | --- |
| 1 | Launch date, pilot cohort, pilot support channel and success metrics (#163) | 01, 02, 06, 08 |
| 2 | Marketing and partnership budget per stage (none exists) | 01, 02, 09 |
| 3 | Channels (WhatsApp Channel, Facebook Page, radio, local creators, community events), handles, operators and approval workflow | 03 |
| 4 | Campaign theme; meaning of the name "KoloVibe"; Liberian language reviewer panel | 01, 03, 04 |
| 5 | Confirm "free to download" (C-39) | 03, 04 |
| 6 | Store category and content-rating answers (DST-R-009). Minimum age decided: 18+ (O12) | 04, 06 |
| 7 | Hosting of the policy and deletion pages, and support and privacy URLs (DST-D2) | 04, 05 |
| 8 | Support email, privacy contact address (placeholder in `apps/policies/delete-account.md`), copyright contact, security disclosure contact | 05, 06 |
| 9 | Support and moderation response targets (#167); support tool; support-record retention (#136) | 06 |
| 10 | Emergency and child-safety contacts, and any reporting duties (legal) | 05, 06 |
| 11 | Creator selection criteria, showcase release terms (legal review of T-02) | 02, 07 |
| 12 | Business evidence checklist, categories, target geography | 02 |
| 13 | Whether to offer staff-assisted organizer onboarding before organizer Flutter screens exist | 02 |
| 14 | All advertiser commercial terms (stage S5) | 02, 09 |
| 15 | Market research: run the DOC-003 walkthroughs, or commission a study | 01 |
| 16 | Metric targets after baseline; north-star choice; minimum cohort size for reports | 08 |
| 17 | All revenue inputs, provider fees, assurance quotes, support, moderation and marketing costs, tax and FX policy | 09 |

## Owner review record

| Document | Owner decision | Date | Notes |
| --- | --- | --- | --- |
| All | Pending | — | Owner review is required by #385 acceptance. It is not recorded by this PR |
