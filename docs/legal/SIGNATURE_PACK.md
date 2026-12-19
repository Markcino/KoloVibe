DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe legal and launch signature pack (Liberia pilot)

**Status: DRAFT index, prepared 13 December 2026 by the `legal-research-compliance-specialist` agent for issues [#165](https://github.com/Markcino/KoloVibe/issues/165) and [#385](https://github.com/Markcino/KoloVibe/issues/385).** The agent is not a lawyer. This pack is not legal advice, approval or sign-off. **Every signature and date block below is blank.** No signature, name of counsel, bar number or approval has been written on anyone's behalf.

## 1. What this pack is for

The owner asked for the documents to be drafted so that only two things remain before publication: his signature as owner and operator, and the review and sign-off of a qualified Liberian lawyer. This pack lists each document that needs one or both, says what each signature means, and gives a checklist for counsel.

Signing a document here does **not**:

- publish it, change the texts the app serves today, or start re-acceptance (that needs a new versioned Identity document under Decision B, which is separate engineering work);
- authorize store submission, production deployment, live payments, payouts, live advertising, spending or any destructive data change (AGENTS.md; DEC-P2-27 "What this record does not do");
- replace the independent accountant (EA-01), the independent security assessor (EA-02), payment-provider evidence (EA-06), or Apple, Google and AdMob reviews (EA-05, EA-09, EA-10).

## 2. Who signs

| Signatory | Capacity | What the signature means |
| --- | --- | --- |
| Mark Allen Gbalazeh | Owner and operator of KoloVibe, signing for [OWNER DECISION REQUIRED: operator legal entity name and Liberia Business Registry number] | "I approve this version as the product owner, I confirm the facts about KoloVibe in it are accurate to my knowledge, and I authorize its use once counsel has signed." It is not a legal opinion |
| Qualified Liberian counsel | Lawyer admitted to practise in Liberia, engaged by the owner under the [counsel brief](COUNSEL_BRIEF_Liberia.md) | "I have reviewed this version under Liberian law and it is fit for publication, subject to the changes and reservations I have recorded." Counsel writes their own name, admission details and firm. This agent does not fill them |
| Independent qualified accountant (EA-01; "X2" in the go-live plan) | Independent of KoloVibe | Only for the money documents marked below: "I have reviewed the financial terms, allocation rules and record-keeping and they are suitable to move from sandbox to production values." Not required before the first release, because money features stay off (O1) |
| Independent security assessor (EA-02; "X3" in the go-live plan) | Independent of KoloVibe | Only for the security statements marked below: "The security claims in this text match what I tested." Not a legal signature |

## 3. How a version is identified

Each signature applies to one exact version. Before signing, the owner records:

- the **Git commit** on `main` that contains the version (short commit ID, as used in the [claims register](../commercial/Claims_to_Evidence.md));
- the **file path** and the "Updated" date in the document's status table.

A signature on one commit does not carry to a later commit. Counsel's changes are made in a new commit, and both people sign that commit.

## 4. Documents that need signature or approval

"Before first release" means needed before the core release that O1 defines. "Before money features" means needed only before ticket sales, payouts, ad billing or live ads are switched on.

| # | Document | When needed | Owner | Liberian counsel | Others | Main open items |
| --- | --- | --- | --- | --- | --- | --- |
| L-01 | [Terms of service](terms-of-service.md) | Before first release | Sign | Sign | — | Operator entity; governing law; liability clauses; change notice period |
| L-02 | [Privacy notice](privacy-policy.md) | Before first release | Sign | Sign (data protection, EA-03) | EA-02 for section 10 | Data Protection Act status; controller; OVHcloud region; transfers; lawful bases |
| L-03 | [Community guidelines](community-guidelines.md) | Before first release | Sign | Sign | Trust and Safety owner reviews | Cybercrime Act categories; report response target; support contact |
| L-04 | [Child safety and youth protections](child-safety-and-youth-protections.md) | Before first release | Sign | Sign | — | Police reporting duty; child-safety contact; where CSAE standards are published |
| L-05 | [Copyright and repeat-infringer procedure](copyright-and-repeat-infringer-procedure.md) | Before first release | Sign | Sign (EA-04) | — | Copyright contact; sanctions; LIPO and collective-management questions |
| L-06 | [Data retention and deletion](data-retention-and-deletion.md) | Before first release | Sign | Sign (EA-03) | EA-01 for financial records | Legal approval of every period; deletion page wording |
| L-07 | [Creator agreement](creator-agreement.md) | Before first release | Sign | Sign | — | Enforcement values; invitation rule |
| L-08 | [Business terms](business-terms.md) | Before first release (Business is in the core release, O1) | Sign | Sign | — | Evidence checklist; review values; defamation exposure |
| L-09 | [Event and ticketing terms](event-and-ticketing-terms.md) | Free events: before first release. Ticket sales: before money features | Sign | Sign | EA-01 before ticket sales | Seller characterization; commission as a commercial term |
| L-10 | [Advertising terms](advertising-terms.md) | Advertiser setup: before first release. Live ads and billing: before money features | Sign | Sign | EA-05, EA-09 before live ads | Prohibited categories; purchase channel |
| L-11 | [Refund policy](refund-policy.md) | Before money features | Sign | Sign (consumer law) | EA-01 | Provider fees; completion time |
| L-12 | [Monetization terms](monetization-terms.md) | Before money features | Sign | Sign | **EA-01 required** | Creator share as a commercial term; net revenue; tax |
| L-13 | [Payment and payout policy](payment-and-payout-policy.md) | Before money features | Sign | Sign (CBL and payments) | **EA-01 and EA-06 required** | CBL licensing; provider; KYC; local-hosting rule |
| L-14 | [Apple App Store checklist](app-store-compliance-checklist.md) | Before store submission | Approve | Review legal rows | Release engineer; EA-10 | Age-rating answers; support contact |
| L-15 | [Google Play checklist](google-play-compliance-checklist.md) | Before store submission | Approve | Review legal rows | Release engineer; EA-10 | Category; child-safety contact; CSAE page |
| L-16 | Served marketing consent text [`marketing-2026-11-25.md`](../../services/identity/service/legal_texts/marketing-2026-11-25.md) | Before first release | Sign | Sign | — | Must match O10: opt-in only, no SMS |
| L-17 | Deletion-completion email copy (GD-12, PR #427) | Before deletion notices are sent | Approve | Review | — | Copy not yet written |
| C-01 | [Launch approval checklist](../commercial/LAUNCH_APPROVAL_CHECKLIST.md), store listings, campaign posts and help articles | Before any publication | Approve each item | Review claims about legal rights, money and age | — | See that checklist |

## 5. Signature blocks

Copy one block for each document. Leave the blocks blank until the person signs.

```text
Document ID and title: ______________________________________________
File path: __________________________________________________________
Git commit on main (short ID): ____________   Document "Updated" date: ____________

OWNER AND OPERATOR
Name: Mark Allen Gbalazeh
Capacity: Owner and operator, for ____________________________________ (legal entity)
Signature: __________________________________   Date: ____________________

QUALIFIED LIBERIAN COUNSEL
Name: ______________________________________________________________
Admission / bar details: _____________________________________________
Firm or chambers: ___________________________________________________
Reservations or required changes (or "none"): ________________________
Signature: __________________________________   Date: ____________________

OTHER REVIEWER (only where section 4 requires one)
Role (EA-01 accountant / EA-02 security assessor / other): ______________
Name and organization: _______________________________________________
Scope of review: _____________________________________________________
Signature: __________________________________   Date: ____________________
```

Signed copies are kept outside the Git repository (personal data and signatures stay out of Git; [support operations](../commercial/06_Support_Operations.md) section 1). The repository records only that a version was signed, by which role and on which date, in a reviewed pull request.

## 6. Counsel review checklist

For each document, counsel is asked to confirm or correct:

- [ ] **Governing law and forum.** Liberian law and courts, or another choice, and whether a consumer may still rely on Liberian protections.
- [ ] **Operator identity.** The legal entity, its Liberia Business Registry registration and LRA TIN ([S-LR-12, S-LR-13](sources.md)), and what must be printed in the terms and privacy notice.
- [ ] **Data protection Act status** ([S-LR-1, S-LR-1a](sources.md)): the authentic text, effective date, regulator, registration, lawful bases, rights and deadlines, breach notification, cross-border transfers, and any transition period.
- [ ] **Transfers and hosting.** OVHcloud (region pending), Cloudflare R2, Amazon SES, FCM and APNs, Grafana Cloud (DEC-P2-29: production log shipping stays off until counsel confirms) and AWS staging.
- [ ] **Age.** That an 18+ declared-date-of-birth gate, with the date not stored, is adequate; account closure when a minor is found; Children's Law of 2011 reporting duty ([S-LR-3](sources.md)).
- [ ] **Electronic contracting** under the Electronic Transactions Law of 2002 ([S-LR-6](sources.md)): click-through acceptance, versioned records, electronic notices and statements.
- [ ] **Content liability.** Cybercrime Act offences and court orders ([S-LR-9](sources.md)); civil defamation after the KAK Act ([S-LR-10](sources.md)); user reviews and comments.
- [ ] **Copyright.** The Intellectual Property Act of 2016 and LIPO ([S-LR-2](sources.md)); notice and counter-notice contents; repeat-infringer sanctions; music licensing.
- [ ] **Consumer law.** Whether any enacted general consumer-protection law exists ([S-LR-11](sources.md)); whether LTA consumer rules ([S-LR-7, S-LR-8](sources.md)) apply to an app provider; refund rules.
- [ ] **Marketing.** That opt-in-only marketing by email and push, with no SMS (O10), satisfies Liberian rules on unsolicited messages.
- [ ] **Advertising.** The legal basis for opt-in consent per purpose (O5 requires counsel's confirmation); disclosure wording; prohibited categories.
- [ ] **Payments (before money features).** CBL e-Payment and Mobile Money Regulations ([S-LR-4](sources.md)); licensing; holding of funds; local hosting (section 9.0(c)); KYC and AML; tax and VAT.
- [ ] **Liability and disclaimers.** Enforceable warranty disclaimer, limitation of liability and indemnity.
- [ ] **Every UNVERIFIED source** in the [sources register](sources.md) is corrected or confirmed.
- [ ] **Every `[COUNSEL: ...]` marker** in the document is replaced with approved text or a recorded reason.

## 7. Owner checklist before signing

- [ ] Every `[OWNER DECISION REQUIRED: ...]` marker in the document is decided, or recorded as acceptable to leave open for this version.
- [ ] The facts about the app match the release build (engineering confirms features, flags and retention values).
- [ ] The document's version and commit are recorded in the block above.
- [ ] Counsel has signed the same commit, or the owner signs first and records that counsel's signature is still required before publication.
