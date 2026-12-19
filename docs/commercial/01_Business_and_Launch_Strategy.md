# KoloVibe business and launch strategy (draft)

**Status: DRAFT for owner review (#385). Nothing in this file is approved, published or funded.** It is written by the `chief-marketing-officer` role, drawing on the CEO, CFO, digital marketing, partnerships and customer support perspectives. The owner decides every value marked **[OWNER INPUT REQUIRED]**. Bracketed claim IDs (C-nn) point to the [claims-to-evidence register](Claims_to_Evidence.md).

## 1. What KoloVibe is today

KoloVibe is a Flutter app for Android and iPhone. People watch and share original short videos, and approved creators upload and manage them [C-01 to C-11]. Uploads go through safety and copyright checks, with reporting and appeals [C-12 to C-15]. The account and privacy controls are built [C-16 to C-21]. The approved full product also covers business discovery, events and ticketing, advertising and sponsorship, and creator monetization through the Finance ledger ([mandate section 2](../governance/Full_Application_Mandate_2026-11-27.md)). Those areas are behind closed flags, sandbox-only or not yet built [C-23 to C-36].

The launch position follows from this. **KoloVibe launches as a short-video app for Liberian creators and their audiences. Business discovery, events and advertising are added as each one is enabled and accepted.** The launch never promises money, tickets or ads before they work.

## 2. Market context: Liberia

All figures come from authoritative public sources and were read on **3 December 2026**. They describe the market, not KoloVibe. Do not use them in external copy without re-checking the source.

| Topic | Finding | Source |
| --- | --- | --- |
| Population | 5,248,621 people (de facto) on census night, 10–11 November 2022, up 50 percent on 2008 | UN Liberia, reporting the LISGIS 2022 census provisional results: https://liberia.un.org/en/node/220493 |
| Population (estimate) | 5,612,817 (2024); 5,731,206 (2025) | World Bank WDI `SP.POP.TOTL`: https://api.worldbank.org/v2/country/LBR/indicator/SP.POP.TOTL?format=json |
| Young population | 39.1% of the population is aged 0–14 (2025) | World Bank WDI `SP.POP.0014.TO.ZS`: https://api.worldbank.org/v2/country/LBR/indicator/SP.POP.0014.TO.ZS?format=json |
| Urban share | 56.1% urban (2025) | World Bank WDI `SP.URB.TOTL.IN.ZS`: https://api.worldbank.org/v2/country/LBR/indicator/SP.URB.TOTL.IN.ZS?format=json |
| Internet use | 32.2% of individuals used the Internet in 2024 (31.2% in 2023, 30.4% in 2022) | World Bank WDI `IT.NET.USER.ZS`: https://api.worldbank.org/v2/country/LBR/indicator/IT.NET.USER.ZS?format=json |
| Mobile market (regulator) | 4.4 million mobile subscribers and 84% penetration in 2022. Over 90% of the population covered by cellular networks; at least 76% by mobile broadband (undated). The page gives two conflicting internet-use figures, 46% and 51% | Liberia Telecommunications Authority (LTA): https://lta.gov.lr/industry-statistics-2/ |
| Mobile market (World Bank) | 32.1 mobile cellular subscriptions per 100 people (2022) | World Bank WDI `IT.CEL.SETS.P2`: https://api.worldbank.org/v2/country/LBR/indicator/IT.CEL.SETS.P2?format=json |
| Financial access | 52.2% of people aged 15+ have an account at a financial institution or a mobile-money provider (2024; 51.6% in 2021) | World Bank WDI `FX.OWN.TOTL.ZS` (Global Findex): https://api.worldbank.org/v2/country/LBR/indicator/FX.OWN.TOTL.ZS?format=json |
| Currency | The Liberian dollar is the official currency. The US dollar is also legal tender and is used alongside it | Central Bank of Liberia: https://www.cbl.org.lr/general/currency |
| Payment rails | Mobile-money operators and Ecobank documentation, with no provider selected | [FIN Liberia provider assessment](../architecture/finance/FIN-Liberia_Provider_Assessment.md) (repo, 30 November 2026) |

**Conflicts and gaps, recorded rather than resolved.**

- **Mobile subscriptions.** The World Bank gives 32.1 per 100 and the LTA gives 84% penetration for the same year. The definitions or the reporting probably differ. Neither figure is used in planning until the conflict is explained.
- **Internet use.** The LTA page itself gives both 46% and 51%, so neither is used.
- **Mobile data prices.** No verified Liberia-specific price was found. An ITU affordability source was located, but its Liberia row could not be confirmed.
- **Missing evidence.** No verified data was found on social-video use, creator earnings, advertising spend or event ticketing in Liberia.

**[OWNER INPUT REQUIRED]:** commission or approve primary research. The [DOC-003 walkthrough cards](../requirements/DOC-003_Stakeholder_Research_Proposed.md) are the approved method, and they have not been run.

**What this means for planning.** These are inferences, not facts.

- About a third of people use the Internet (World Bank), and network coverage is far wider than use. Growth therefore depends on people who are already online, mostly in towns. KoloVibe is not a channel for reaching first-time Internet users.
- With a young population, the age decision matters a lot. The owner set the pilot audience at 18 and over, with an age gate at sign-up and no child-directed features (DEC-P2-27 O12). Marketing must never target or appeal to people under 18, including in school settings.
- Data cost and network quality are likely barriers. The app already says honestly when a connection is slow [C-05]. It must not promise to save data [C-33].
- Two currencies circulate. Any future price, ticket or payout copy must show the currency explicitly. There is no such copy at launch [C-26, C-35].

## 3. Positioning

**Positioning statement (draft).** For people in Liberia who want to watch and share original short videos, KoloVibe is a short-video app built for Liberian creators [C-41]. Creators upload their own work, confirm they hold the rights to it [C-10], and can see how their videos perform [C-08]. Viewers get original videos, with clear reporting and an appeal route when something goes wrong [C-13, C-14].

**Proof points that launch copy may use.**

1. **Original work.** Creators confirm their rights at upload, and copyright concerns can be reported and disputed [C-10, C-15].
2. **Fair rules you can see.** Creators can see their account standing and appeal decisions. Edits to live videos are reviewed before they show [C-11, C-14].
3. **Honest about the network.** The app tells you when a slow connection is the problem and lets you retry [C-05].
4. **Your account, your choice.** Marketing messages are opt-in. You can see your sessions and ask for deletion from the app [C-17 to C-19, C-21].

**Positioning to avoid.** Do not compare KoloVibe with named global platforms. Do not suggest that watching earns anything [C-22, C-35]. Do not promise "everything in one app" while Business, Events and Ads are not available [C-23 to C-29].

**Name and story.** [OWNER INPUT REQUIRED]: the meaning or origin of "KoloVibe", and whether copy may tell that story. No meaning has been assumed here. The in-app points name "Lone Stars" already exists on `main` and echoes the Liberian flag. Use it only once points are enabled [C-22].

## 4. Brand voice

The voice of the app on `main` is the baseline. Its sentences are plain, short and truthful. Two examples: "Your connection is slow." and "Lone Stars are non-cash points. Activity does not guarantee an award." Marketing keeps that voice.

| Principle | Do | Don't |
| --- | --- | --- |
| Honest first | "Watch original videos from creators in Liberia." | "Liberia's #1 video app." |
| Plain words | "Ask to delete your account in Settings." | "Leverage robust privacy controls." |
| Warm and local, without caricature | Reference places, events and everyday moments that a Liberian reviewer has approved | Invented slang, phonetic spellings of Liberian English or stereotypes |
| Respectful of money | Say plainly what is not available yet | Imply earnings, prizes or "get paid" |
| Inclusive | Write so people with different levels of English can follow, and add local-language versions where the owner approves them | Jargon, idioms that need explaining |

**Local language review.** Any use of Liberian English or local-language phrases must be written or approved by Liberian reviewers that the owner names. [OWNER INPUT REQUIRED]: the reviewer panel, and whether copy goes beyond English.

**Visual identity.** Use the approved Figma baseline (file `ANaV0jnwjZ0LEcByTc98HP`; DEC-P2-16) and the generated brand assets on `main`. This strategy adds no new visual rules. Campaign creative goes to the UI/UX designer and the Figma reviewer.

## 5. Business model (approved scope only)

The approved revenue sources, all in development scope and none live, are:

- Google mobile advertising (Decision I, FP-GA; test units only);
- direct advertising and sponsorship (Decision I);
- an event ticketing commission (Decision H).

Finance is the only monetary ledger. A creator pool is allocated from collected, reconciled revenue, weighted by a non-cash Points snapshot (Decision J; DEC-P2-17 section 1). Points are never redeemed or converted.

Until the owner authorizes live payments and advertising, KoloVibe has **no revenue**. The [financial sustainability framework](09_Financial_Sustainability_Framework.md) sets out what must be known before that changes.

## 6. Launch phasing

Each stage opens only through the gates named. Marketing never moves a gate.

| Stage | Product scope | Entry gate | Marketing activity allowed |
| --- | --- | --- | --- |
| **S0 Pre-launch (now)** | Nothing public | — | Internal drafts only (these documents). No public posts, accounts, outreach or spend |
| **S1 Closed pilot** | Video core [C-01 to C-21], for an invited cohort | #163 pilot plan (cohort, consent, support channel, metrics, stop conditions); #166 test distribution; owner approval | Personal invitations to pilot creators, sent by the owner or an approved delegate (templates in [07](07_Partnership_Outreach_Templates.md)). No public campaign |
| **S2 Public launch: video** | Video core in public store builds | #168 go/no-go; #165 legal sign-off; DST-R requirements; the store listings in [04](04_App_Store_and_Google_Play_Listings.md) approved; support channel live | Launch campaign wave 1 ([03](03_Launch_Campaign_and_Social_Drafts.md)) on owned social accounts. Paid media only with a separate budget approval |
| **S3 Business discovery** | C-23, C-24 | `BUSINESS_ENABLED` released; business evidence checklist and categories (owner values) | Business acquisition plan ([02](02_Acquisition_Plans.md) section 3); campaign wave 2 |
| **S4 Events** | C-25, then C-26 to C-28 as each is released | Events flags released; payment provider, legal and accounting gates for paid tickets | Organizer plan (02 section 5); campaign wave 3 |
| **S5 Advertising and creator monetization** | C-29, C-35, C-36 | Live payments and advertising authorized by the owner; independent accounting, legal and store review | Advertiser plan (02 section 4); creator monetization messaging, drafted only then |

## 7. Risks and controls

| Risk | Control |
| --- | --- |
| Over-claiming before features work | Claims register, release gate, and a marketing self-check before each publication |
| Implying that points or views pay | Banned phrasings (claims register section 3); review by a Finance or Legal role |
| Collecting personal data outside the app (interest lists, pilot sign-ups) | No public forms (FP-X-02). Any off-app list needs the privacy specialist's review and an approved retention period (#136) |
| Targeting minors | Never. The audience is 18+ (O12); no campaign, channel or venue aimed at people under 18 |
| Spending without authorization | All budget lines are **[OWNER INPUT REQUIRED]**. These documents authorize no spend |
| Local credibility | Liberian reviewer panel, creator consent for every showcase, no invented testimonials |

## 8. Owner inputs needed

1. The launch date and the pilot cohort (#163).
2. The marketing budget, if any, per stage.
3. The social handles to reserve or use, and who operates them.
4. The meaning of the name, the tagline choice and the local-language reviewer panel.
5. Confirmation of "free to download" [C-39].
6. Approval of the market research method (DOC-003) or an external study.
7. The support contact channel and the privacy contact address (the latter is still a placeholder in `apps/policies/delete-account.md`).
