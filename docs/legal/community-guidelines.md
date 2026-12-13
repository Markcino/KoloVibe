DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Community Guidelines (draft for counsel and Trust and Safety)

## Open questions for counsel

1. Which categories of content are unlawful under Liberian law? Press summaries of the Cybercrime Act report offences for harassment and cyberstalking (section 15), racist and xenophobic material (17), incitement (18), false data messages intended to cause harm (19) and non-consensual intimate images (20) ([S-LR-9](sources.md), UNVERIFIED: the Act's text was not opened). The KAK Act repealed criminal libel against the President, sedition and criminal malevolence ([S-LR-10](sources.md)). Should the guidelines name these categories, and how should KoloVibe answer a court order under the reported section 21?
2. Is the operator obliged to report certain content to authorities, such as child sexual abuse material or threats to life? Article V section 4.4 of the Children's Law of 2011 requires reporting abuse to the Police ([S-LR-3](sources.md)). To whom, and within what time?
3. Are political content, religious content, and content about public officials subject to special rules in Liberia?
4. Is the "harmful" category wide enough, or too vague, to support enforcement and appeals?
5. Google Play requires the terms or user policy to define objectionable content and behaviour ([S-GP-2](sources.md)). Does this draft meet that requirement once the bracketed items are filled?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not published, not legal advice |
| Qualified reviewer required | Counsel for the governing law, plus the Trust and Safety owner for operational definitions |
| Repository sources | Report reasons implemented in Moderation: `spam`, `harassment`, `copyright`, `harmful`, `other` (`services/moderation/service/workflow.py` `REPORT_REASONS`; `comment_moderation.py` `REASONS`). Profile-photo rejection grounds in [creator profile photos](../privacy/creator-profile-photos.md). Ad creative checks in [advertising policies](../architecture/advertising/AD-Policies_PROPOSED.md) section 1. Comment blocking (`CommentBlock`, CM-R-015) in [FP-CM](../requirements/FP-CM_Comments_Requirements_PROPOSED.md). Decisions A, E and F |
| Store requirements | Apple 1.2 (filtering, reporting, blocking, published contact) ([S-APL-1](sources.md)); Google Play UGC policy ([S-GP-2](sources.md)) |

**Gaps to resolve before publication:**

- The implemented report reasons are five broad codes. The guidelines below are more granular, so the published categories either map onto those codes or need a reviewed change to Moderation's reason codes. That is an engineering decision, not part of this issue.
- Blocking is implemented for comments (`CommentBlock`). Whether account-level blocking covers every one-to-one contact surface (for example business inquiries) must be confirmed. Apple 1.2 and Play UGC require blocking of abusive users.
- [OWNER DECISION REQUIRED: target response time for reports (FP-DST DST-R-015)]

---

## Draft text

These guidelines apply to everything you post or do on KoloVibe: videos, titles, descriptions, tags, comments, profile photos, business listings, reviews, inquiries, events and sponsored content. KoloVibe is for adults aged 18 and over. They form part of the [terms of service](terms-of-service.md).

### Post only what you have the right to share

Upload only content you created, or that you have permission to share in full, including the music and audio. You confirm this on every upload. See the [copyright procedure](copyright-and-repeat-infringer-procedure.md).

### Not allowed

The list below groups the categories under the report reason a viewer selects in the app.

| Report reason in the app | Covers (draft) |
| --- | --- |
| Harmful | Sexual content involving anyone under 18, and anything that sexualizes or endangers a child (zero tolerance; see the [youth protections](child-safety-and-youth-protections.md)); nudity and sexual content [OWNER DECISION REQUIRED: whether any adult content is allowed; development assumes none]; violence, threats and incitement; hate based on protected characteristics [COUNSEL: list]; dangerous acts and self-harm promotion; illegal goods and services; content showing minors in an unsafe context; [COUNSEL: unlawful content categories under the governing law] |
| Harassment | Bullying, threats, stalking, targeted abuse, sharing someone's private information, sharing intimate images without consent, and impersonating a person, business, creator, KoloVibe or an authority |
| Spam | Repetitive, misleading or automated posting; fake engagement; manipulating points, views or reviews; artificial self-views; coordinated self-interaction (DOC-006 BR-004) |
| Copyright | Content that infringes someone's copyright |
| Other | False information intended to cause harm, misleading content, fraud and scams, and anything else that breaks the terms [COUNSEL: align with the Cybercrime Act once its text is verified] |

Reviews and business messages must be honest and based on a real interaction. Sponsored content must not imitate ordinary videos or system messages.

### How we enforce

- Uploads are screened and reviewed by people. Automated signals, such as duplicate files or audio fingerprints, only flag content for a person to review. They never make a final decision alone (Decision E).
- Edits to a published video's title, description, category or tags are reviewed again. The approved version stays live meanwhile (Decision A).
- We may remove or restrict content, and warn, restrict or suspend accounts. Every decision has a reason, and you can appeal in the app. A person reviews the appeal (Decision F). For copyright takedowns, the appeal reviewer must differ from the reviewer who took the video down ([copyright policy draft](../privacy/copyright-policy-draft.md)). [OWNER DECISION REQUIRED: whether that separation applies to every appeal.]
- Profile photos are reviewed by a moderator before anyone else can see them (DEC-P2-28 D-10).
- You can report content and comments in the app, and you can block an account from interacting with your comments.

### Contact

[OWNER DECISION REQUIRED: published support contact (Apple 1.2 requires published contact information).]
