DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# Legal research sources register (issue #165)

## Open questions for counsel

1. Which of the sources below actually govern KoloVibe? That depends on the operator's legal entity, where it is established, where the service is offered and where data is hosted. None of these is decided ([OWNER DECISION REQUIRED: operator legal entity, country of establishment, governing law and the countries where the apps will be offered]).
2. What is the authenticated status and commencement date of Liberia's Data Protection Act (S-LR-1)? Is there a regulator, a registration duty or a cross-border transfer rule?
3. Does the Liberian Intellectual Property Act of 2016 (S-LR-2), or any regulation under it, impose a notice-and-takedown or intermediary-liability procedure on a platform hosting user uploads?
4. Do the Cybercrime Act reported in 2025 and 2026 news coverage, consumer-protection law or electronic-transactions law apply to the terms, notices or record keeping? This research did not open any of those texts.
5. Is any source marked UNVERIFIED below wrong, superseded or incomplete?

## How to read this register

Every draft in this folder cites sources by ID. **Access date** is the date the agent read the page or the search result. **Verification** says how much of the source was actually read:

- **Read**: the official page was fetched on the access date and summarized. Summaries are paraphrases, not quotations, and were made by an automated reader. Counsel must check the original.
- **Repo-cited**: an existing repository document cites the page with its own check date. The page was not fetched again for this draft.
- **UNVERIFIED**: only search-result snippets or secondary sources were seen, the official text was not opened, or the fetch failed. Treat it as a lead for counsel, not as a finding.

Nothing in this register is legal advice. The agent that prepared it is not a lawyer.

## Platform policies

| ID | Source | Access date | Verification | What it was used for |
| --- | --- | --- | --- | --- |
| S-APL-1 | [Apple App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) | 3 Dec 2026 | Read, first 100,000 of about 114,000 characters. The page's "last updated" date was not seen | 1.2 UGC precautions; 1.2.1(a) age restriction for creator content; 1.3 and 5.1.4 Kids; 2.3.6 age-rating answers; 2.5.18 ads; 3.1.1 IAP; 3.1.3(e) goods and services outside the app; 3.1.3(g) in-app promotion purchases; 4.5.4 push; 5.1.1(i) privacy policy content; 5.1.1(v) account deletion |
| S-APL-2 | [Apple account deletion guideline reference](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-account-deletion/) | 27 Nov 2026 | Repo-cited ([FP-DST](../requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md) DST-R-014) | Deletion of shared content; stating completion time |
| S-APL-3 | [Apple App privacy details](https://developer.apple.com/app-store/app-privacy-details/) and [third-party SDK requirements](https://developer.apple.com/support/third-party-SDK-requirements/) | 27 Nov 2026 | Repo-cited (FP-DST DST-R-011, DST-R-012) | Privacy labels; privacy manifests |
| S-APL-4 | [Apple age rating update requirement](https://developer.apple.com/support/upcoming-requirements/requirement-20260131a) and [age assurance Q&A](https://developer.apple.com/support/age-assurance) | 3 Dec 2026 | UNVERIFIED (search snippets only) | New 13+, 16+ and 18+ ratings in effect from 31 January 2026; Declared Age Range API, required where the law demands it |
| S-GP-1 | [Google Play Child Safety Standards policy](https://support.google.com/googleplay/android-developer/answer/14747720) | 3 Dec 2026 | Read. The page states no enforcement date | Published CSAE standards page; in-app feedback; CSAM action; compliance with child-safety law; named point of contact. Applies to apps declared "Social" or "Dating" and to anonymous or random chat apps |
| S-GP-2 | [Google Play User Generated Content policy](https://support.google.com/googleplay/android-developer/answer/9876937) | 3 Dec 2026 | Read | Terms acceptance before posting; definition of objectionable content; reporting and blocking; ongoing moderation; monetization safeguards; protection of minors |
| S-GP-3 | [Google Play account deletion requirements](https://support.google.com/googleplay/android-developer/answer/13327111) | 3 Dec 2026 | Read | In-app path; web resource naming the app or developer; disclosure of retained data |
| S-GP-4 | [Google Play Families policies](https://support.google.com/googleplay/android-developer/answer/9893335) | 3 Dec 2026 | Read | Target audience declaration; rules when children are in the audience; neutral age screen; ads to children or unknown-age users |
| S-GP-5 | [Google Play Payments policy](https://support.google.com/googleplay/android-developer/answer/9858738) and [Billing FAQ](https://support.google.com/googleplay/android-developer/answer/10281818) | 27 Nov 2026 | Repo-cited ([FP-PAY](../requirements/FP-PAY_Payments_and_Payouts_Requirements_PROPOSED.md) section 1) | Tickets for live events fall outside Play Billing |
| S-GP-6 | [Target API](https://support.google.com/googleplay/android-developer/answer/11926878), [testing requirements](https://support.google.com/googleplay/android-developer/answer/14151465) | 27 Nov 2026 | Repo-cited (FP-DST) | Store checklist rows |

## Liberia

| ID | Source | Access date | Verification | What it was used for |
| --- | --- | --- | --- | --- |
| S-LR-1 | Data Protection Act status. News report: [AllAfrica, September 2026](https://allafrica.com/stories/202609230671.html), reporting signature. Tracker: [DataGuidance Liberia](https://www.dataguidance.com/jurisdiction/liberia), listing no general data protection law. Repository note: [production architecture proposal, legal row](../architecture/PHASE-02_Production_AWS_Architecture_PROPOSED.md) | 3 Dec 2026 | **UNVERIFIED and conflicting.** No official gazette or Executive Mansion text was found | Status of Liberian data protection law. **No conclusion is drawn** |
| S-LR-2 | Intellectual Property Act of 2016, [WIPO Lex record 16994](https://www.wipo.int/wipolex/en/legislation/details/16994) | 3 Dec 2026 | UNVERIFIED (search results and secondary summaries; the text was not opened) | Reported to repeal the 1997 Copyright Act and to establish the Liberia Intellectual Property Office (LIPO) with a Copyright Department. Penalties and term of protection were not checked |
| S-LR-3 | Children's Law of 2011, [FAOLEX copy](https://faolex.fao.org/docs/pdf/lbr199328.pdf) | 3 Dec 2026 | UNVERIFIED (secondary sources consistently report that a child is a person under 18; the text was not opened) | Youth-protection draft |
| S-LR-4 | Central Bank of Liberia [regulations index](https://www.cbl.org.lr/publications/document-type/regulations) and [Mobile Money Regulations 2014](https://cbl.org.lr/sites/default/files/documents/MobileMoneyRegulations.pdf) | 3 Dec 2026 | UNVERIFIED (search snippets only). Reported: licensing of mobile money providers; e-payment regulations of 2020 under the Payment Systems Act 2014; a CBL directive routing mobile money transfers through NEPS/IIPS | Payment and payout policy questions for counsel |
| S-LR-5 | Central Bank of Liberia records cited in the [Liberia provider assessment](../architecture/finance/FIN-Liberia_Provider_Assessment.md) | 30 Nov 2026 | Repo-cited | Provider landscape. It is not a legal opinion |

## Other jurisdictions (relevance depends on counsel's answer to question 1)

| ID | Source | Access date | Verification | What it was used for |
| --- | --- | --- | --- | --- |
| S-EU-1 | [GDPR, Regulation (EU) 2016/679](https://eur-lex.europa.eu/eli/reg/2016/679/oj) | 3 Dec 2026 | **UNVERIFIED.** The EUR-Lex fetch returned no text on three attempts. Article references (3(2) territorial scope, 8 child consent, 13 information, 17 erasure, 27 EU representative) are from general knowledge and must be checked | Only relevant if the service is offered to people in the EU or monitors them there |
| S-US-1 | [FTC COPPA Rule page](https://www.ftc.gov/legal-library/browse/rules/childrens-online-privacy-protection-rule-coppa) | 3 Dec 2026 | Read. The page applies the rule to services directed to children under 13, or with actual knowledge of collecting from them. It links the amended rule text published 22 April 2025 and a 25 February 2026 age-verification policy statement. **The effective and compliance dates were not shown and are unverified** | Youth-protection draft, as a benchmark only |
| S-US-2 | [US Copyright Office, Section 512 resources](https://www.copyright.gov/512/) | 3 Dec 2026 | Read | Designated agent, publication and registration (renewed every three years); the condition of a reasonably implemented repeat-infringer termination policy. Only relevant if counsel finds US law applicable |
| S-INT-1 | [WIPO copyright guidance](https://www.wipo.int/en/web/business/copyright) | 21 Nov 2026 | Repo-cited ([copyright policy draft](../privacy/copyright-policy-draft.md)) | General copyright framing |
