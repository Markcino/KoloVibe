# Customer support operations: taxonomy, macros, escalation and privacy-safe handling

**Status: DRAFT for owner review (#385), written from the `customer-support-specialist` perspective. Updated 13 December 2026 for the Liberian pilot (section 8) and DEC-P2-27. Pending owner approval ([launch approval checklist](LAUNCH_APPROVAL_CHECKLIST.md)).**

**[OWNER INPUT REQUIRED]** before this can operate:

- the support channel, staffing and hours (#163);
- response targets (#167);
- the privacy and copyright contact addresses;
- the support tool;
- the retention period for support records (#136).

Nothing here creates an account, an inbox or a tool.

## 1. Principles

1. **Resolve in the app first.** Most requests have an in-app path:
   - deletion [C-19] and data export [C-20];
   - reports [C-13] and appeals [C-14];
   - copyright [C-15];
   - sessions [C-17].
   Support points people to these paths. It does not do the action for them.
2. **Never ask for secrets.** No passwords, sign-in codes, recovery codes, ID documents, card numbers, or bank or mobile-money numbers, over any channel.
3. **Verify through the app, not through personal data.** Support does not "verify identity" by collecting documents. Sensitive actions use the in-app Identity step-up (Decision G). For off-app deletion requests, the request is confirmed with the account's email address, as the deletion page describes.
4. **Minimum data.** Record only what is needed to solve the case: the account email or a user reference, the category, a short description and the outcome.
5. **No personal data in GitHub.** Defects go to GitHub Issues with redacted, synthetic reproduction steps only (AGENTS.md; docs index "Document control").
6. **No promises about unbuilt features or timelines.** Use the claims register.

## 2. Issue taxonomy

| Code | Category | Examples | Default severity | Route |
| --- | --- | --- | --- | --- |
| ACC-01 | Sign-up and verification | No verification email, link expired | S3 | Support (help article A1) |
| ACC-02 | Sign-in and password | Locked out, reset email missing | S3 | Support (A2) |
| ACC-03 | Suspected account takeover | Unknown session, password changed by someone else | **S1** | Security escalation (section 4) |
| ACC-04 | Account status and restrictions | "Why am I restricted?" | S3 | In-app account status and appeal (D2) |
| PLY-01 | Playback and slow loading | Video won't start | S4 | Support (B2); collect device model, app version, network type only |
| PLY-02 | Playback failure on a good connection | Repeated errors | S3 | Engineering defect (section 5) |
| CRT-01 | Creator application | "How do I become a creator?" | S4 | Support (C1) |
| CRT-02 | Upload or processing | Stuck in processing, rejected file | S3 | Support (C2, C3), then a defect if reproducible |
| CRT-03 | Review and edit status | Edit not showing | S4 | Support (C4) |
| CRT-04 | Analytics questions | Numbers look wrong | S4 | Support, then a defect |
| MOD-01 | Report content | User wants to report a video | S3 | In-app report (D1) |
| MOD-02 | Appeal a decision | User disagrees with a removal | S3 | In-app appeal (D2). Support cannot reverse decisions |
| MOD-03 | Harassment or threats | Targeted abuse | **S2** | Trust and safety escalation |
| MOD-04 | Child safety concern | Any content or contact that may involve a minor's safety | **S1** | Trust and safety plus owner plus legal, immediately (section 4) |
| MOD-05 | Imminent harm | Threat to life or self-harm | **S1** | Emergency guidance first, then trust and safety and owner (section 4) |
| CPY-01 | Copyright claim or dispute | "Someone stole my video" | S3 | In-app copyright report (D3, D4) |
| PRV-01 | Data access or export | "What data do you have?" | S3 | In-app export (E2), once enabled. Otherwise privacy specialist |
| PRV-02 | Account deletion | "Delete my account" | S3 | In-app (E3). Off-app requests go through the privacy contact route |
| PRV-03 | Marketing or notification preferences | "Stop sending me emails" | S4 | Settings (E1). Support may confirm how, but does not change settings for the user |
| PRV-04 | Privacy complaint or legal request | Regulator, lawyer or law-enforcement contact | **S2** | Owner and legal research role. Support does not reply on the substance |
| SEC-01 | Vulnerability report | Researcher reports a bug | **S2** | Security escalation. Do not discuss details on public channels |
| FIN-01 | Payment or payout questions | "When do I get paid?", "How do I buy tickets?" | S4 | Macro M-FIN-01 (not available) |
| BIZ-01 | Business listing and verification | Stage S3 only | S3 | Partnerships and moderation |
| EVT-01 | Events and reservations | Stage S4 only | S3 | Events support |
| ADV-01 | Advertising enquiry | "How do I advertise?" | S4 | Macro M-AD-01, then the partnerships interest record |
| FDB-01 | Feature request or feedback | "Add comments!" | S4 | Product feedback log (section 6) |
| OTH-01 | Other | — | S4 | Triage |

The severity scale is a proposal, and target times are **[OWNER INPUT REQUIRED]** (#167).

| Severity | Meaning |
| --- | --- |
| S1 | Safety or security emergency |
| S2 | Serious harm or a legal matter |
| S3 | Blocks the user |
| S4 | A question or inconvenience |

## 3. Macros (draft replies)

Placeholders are in `{braces}`. Each macro is reviewed against the claims register before use. Every reply ends with the standard footer.

> Standard footer: *KoloVibe will never ask for your password, sign-in codes or payment details.*

**M-ACC-01 Verification email.**

> Hi {first name}, thanks for getting in touch. Please check your spam or junk folder for an email from KoloVibe. If it isn't there, open the app and ask it to send the verification email again. If it still doesn't arrive within {time — OWNER INPUT}, reply here with the email address you signed up with and we'll look into it.

**M-ACC-03 Possible account takeover.**

> Hi {first name}, we're sorry — let's secure your account. If you can still sign in, open Active sessions, end any session you don't recognize, then change your password. If you can't sign in, use "Forgot password" on the sign-in screen. Please don't send us your password or any codes. We've passed your report to our security team, and we'll contact you only through this conversation.

**M-PLY-01 Slow playback.**

> Hi {first name}, sorry the video is slow to load. KoloVibe plays one video quality in this version, so a weak signal can slow it down. Please try a stronger signal or switch between Wi-Fi and mobile data, then tap Try again. If videos never play even on a good connection, tell us your phone model and app version and we'll investigate.

**M-CRT-02 Stuck in processing.**

> Hi {first name}, after upload every video is processed and then checked before it appears. This can take a little while. You can see its status in Creator Studio. If it still shows the same status after {time — OWNER INPUT}, reply with the video's title (not the file) and we'll check.

**M-MOD-02 Appeals.**

> Hi {first name}, support can't change moderation decisions, but you can appeal. Open Account status, choose the decision and tap Appeal. A different reviewer will look at it.

**M-MOD-04 Child safety (internal escalation; send immediately).**

> Thank you for telling us. We take this very seriously and have passed it to our safety team now. If a child is in immediate danger, please contact {emergency contacts — OWNER/LEGAL INPUT} straight away.

*Do not ask the reporter to send copies of the content.*

**M-PRV-02 Delete my account.**

> Hi {first name}, you can ask for deletion in the app: go to Settings, then Delete account, confirm, and enter your password. If you no longer have the app, email {privacy contact — OWNER INPUT} from the email address on your account, and we'll confirm the request with you before anything is deleted.

**M-FIN-01 Payments and payouts.**

> Hi {first name}, KoloVibe doesn't pay creators or viewers, take payments or sell tickets in this version. Points, where shown, are non-cash recognition and are never money. If that changes, we'll explain exactly how it works before it starts.

**M-AD-01 Advertising enquiry.**

> Hi {first name}, thank you for your interest in advertising with KoloVibe. Advertising isn't available yet, and we can't share prices or dates. If you'd like us to contact you when it is, reply "yes" and we'll keep only your name and this contact for that purpose. {Retention statement — OWNER/PRIVACY INPUT}

**M-AGE-01 Someone under 18 (internal: also escalate to trust and safety).**

> Hi {first name}, thanks for letting us know. KoloVibe is only for people aged 18 and over, so we'll review the account. We won't share what you told us with the account holder.

*Do not ask the reporter for the young person's age documents or photos.*

**M-SRCH-01 Recent searches.**

> Hi {first name}, recent searches stay on your phone, are kept for 14 days, and can be cleared. Open Search and tap Clear. They're never sent to KoloVibe, so we can't see or delete them for you. *(Use only once C-44 is enabled.)*

**M-FDB-01 Feature request.**

> Thanks, {first name} — we've passed your suggestion to the product team. We can't promise if or when a feature will arrive, but we read every suggestion.

## 4. Escalation paths

| Trigger | First action (support) | Escalate to | Notes |
| --- | --- | --- | --- |
| MOD-05 imminent harm | Give emergency guidance | Trust and safety (`trust-safety-specialist` role), then the owner | Emergency numbers and any duty to report are **[OWNER/LEGAL INPUT REQUIRED]**. Do not invent them |
| MOD-04 child safety | Macro M-MOD-04. Preserve the in-app report reference | Trust and safety, the owner and legal | Do not download, forward or store the content. Moderators act through the console's evidence tools |
| ACC-03 takeover | Macro M-ACC-03 | Security (`chief-information-security-officer`, `application-security-engineer`) | Privileged actions happen only through the console with MFA and audit |
| SEC-01 vulnerability | Acknowledge receipt only | Security | Disclosure policy and contact are **[OWNER INPUT REQUIRED]** |
| PRV-04 legal or regulator request | Acknowledge receipt. Do not discuss the substance | The owner and legal research role | Research is not legal advice. Qualified counsel decides |
| MOD-03 harassment | Point to the report path, and the block path once built | Trust and safety | — |
| Reproducible defect | Collect app version, device, OS, steps (no personal data) | Engineering, through the orchestrator's GitHub issue process | Search existing issues first (AGENTS.md) |
| FIN-, BIZ-, EVT-, ADV- disputes after their stage opens | Use the in-app path | The relevant service role (Finance, Business, Events, Advertising) | Finance is the only monetary authority. Support never promises refunds |

## 5. Defect handover template (for GitHub, redacted)

```text
Category: {code}   Severity: {S1-S4}
App version / build: {x}   Platform: Android|iOS {version}   Device model: {model}
Network type: Wi-Fi|mobile   Approximate time (UTC): {time}
Steps (synthetic, no personal data): 1. … 2. …
Expected: …   Actual: …
Support case reference: {internal id — not an email or name}
```

## 6. Product feedback loop

Every week, the support lead sends the product manager a count of cases by taxonomy code and the top recurring requests. The counts are aggregate, with no user identifiers. Requests for features marked NOT YET AVAILABLE are tallied, not promised.

## 7. Privacy-safe handling checklist

- [ ] Use only the channel the owner approves. No personal social-media accounts or personal phones.
- [ ] Never request or accept secrets, ID documents or payment details. If someone sends them anyway, delete the message from the support tool according to the approved procedure, and tell them not to send them.
- [ ] Do not copy user messages, screenshots or personal data into GitHub, chat tools or documents. Use the redacted template.
- [ ] Do not reveal to anyone who reported a piece of content (reporter confidentiality, FR-013 and FR-014).
- [ ] Do not confirm whether a particular person has a KoloVibe account to a third party.
- [ ] Keep support records only for the approved period (**[OWNER INPUT REQUIRED]**, #136), with access limited to support staff.
- [ ] A privacy request must go through the in-app Decision C flow, or the documented email route. Never handle it ad hoc.
- [ ] Use separate staff accounts with MFA for any console access. Never share logins.

## 8. Liberia pilot operations (draft)

These points adapt the model above to a Liberian launch. Each **[OWNER INPUT REQUIRED]** item is listed in the [launch approval checklist](LAUNCH_APPROVAL_CHECKLIST.md).

| Topic | Draft |
| --- | --- |
| Channels | In-app Help first. A support email address **[OWNER INPUT REQUIRED]**. A WhatsApp support number only if the owner approves it, because messages then pass through Meta's service; it needs a privacy-notice line and counsel's view on the transfer **[OWNER INPUT REQUIRED]**. No support by personal phone or personal social-media accounts |
| Hours and time zone | Africa/Monrovia (GMT). Hours **[OWNER INPUT REQUIRED]**. Out-of-hours replies say when someone will answer, without promising a time until #167 sets targets |
| Language | English, with plain Liberian English where it helps. Translations or Koloqua phrasing need the owner's reviewer panel |
| Cost of contact | At least one free way to contact support (in-app Help). Avoid asking people to call or send large files over mobile data |
| Case references | Give every case a reference number, and keep a record of complaints and outcomes. This follows the practice in the LTA Telecommunications Consumer Protection Regulations 2024 ([S-LR-8](../legal/sources.md)), which bind telecom licensees; whether any rule binds KoloVibe is a counsel question |
| Age | KoloVibe is 18+. A report that a user is under 18 is handled with macro M-AGE-01 and escalated to trust and safety |
| Emergencies | Point people to the Liberia National Police and local emergency services. Exact numbers and any duty to report child abuse (Children's Law 2011, Article V section 4.4, [S-LR-3](../legal/sources.md)) are **[OWNER/LEGAL INPUT REQUIRED]**. Do not invent numbers |
| Court orders and police requests | Acknowledge receipt only and escalate to the owner and counsel (PRV-04). Orders under the Cybercrime Act ([S-LR-9](../legal/sources.md)) are handled by counsel |
| Mobile-money questions | "KoloVibe doesn't take payments yet." Never ask for or accept mobile-money numbers or PINs. Never name MTN MoMo or Orange Money as a payment option (C-26) |
| Notifications | Push and email are opt-in for marketing; KoloVibe sends no SMS (O10). Any SMS claiming to be KoloVibe is treated as a scam report (SEC-01 or MOD-03) |
