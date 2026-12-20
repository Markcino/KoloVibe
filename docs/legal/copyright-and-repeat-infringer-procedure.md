DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Copyright and Repeat-Infringer Procedure (draft for counsel)

## Open questions for counsel

1. The Intellectual Property Act of 2016 establishes the Liberia Intellectual Property Office (LIPO) with a Copyright Department (section 4.1) and protects works for the author's life plus 50 years (section 9.20(a)) ([S-LR-2](sources.md); text read from an ARIPO-hosted copy). **No hosting safe harbour or notice-and-takedown provision was found** in the parts read. Is there one elsewhere, in regulations or in the Cybercrime Act's court-order procedure (reportedly section 21, [S-LR-9](sources.md))? What do sections 15, 16 and 19 (infringement, civil remedies, criminal sanctions) mean for a platform that hosts infringing uploads?
1a. Should KoloVibe register with LIPO, or with a licensed collective management organization (section 9.29(a)), to license music in user videos?
2. If US law applies, for example because the operator or its users are in the US, a hosting provider's safe harbour depends on a designated agent that is published and registered with the US Copyright Office, and on a reasonably implemented policy to terminate repeat infringers ([S-US-2](sources.md)). Does KoloVibe need this? Do other jurisdictions' regimes apply, such as the EU's?
3. What repeat-infringer sanction is reasonable and lawful: how many strikes, over what period, with what expiry, leading to which restriction or termination? The repository deliberately chooses none.
4. What identity verification of an external rights holder is adequate? Decision E requires "verified external rights holders". Today an administrator records verification evidence (`services/gateway/service/rights_holders.py`).
5. How long may claim evidence, claimant identity and counter-notice evidence be kept? Must the claimant's identity be disclosed to the creator in a counter-notice process?
6. Can the published contact channel be an email address only? The owner ruled out a public claim form (Owner decisions A to J, section 3).
7. Do licensed-music disputes, exceptions and limitations (fair dealing and similar) need specific handling?

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. It reconciles and extends the existing [copyright policy draft](../privacy/copyright-policy-draft.md) (21 November 2026, "needs legal review"), which remains the operating description of what is built. It does not supersede that draft until counsel approves this one |
| Qualified reviewer required | Copyright counsel for the governing law (EA-04, #165) |
| Repository sources | [Decision E](../governance/Owner_Decisions_A-J_2026-11-25.md); owner ruling on the public web surface (same record, section 3): no public claim form, claims in Flutter, contact address published in the policy; [copyright policy draft](../privacy/copyright-policy-draft.md); `services/gateway/service/rights_holders.py`; Moderation report reason `copyright` |

**What is built, per the copyright policy draft** (the in-app workflow and an operator runbook were completed in PR #430, `cceeb54`):

- Upload attestation `R1-originality-v1`, kept as append-only evidence.
- Rights states `attested`, `flagged`, `claimed`, `removed` and `restored`.
- Authenticated claims through `/copyright/reports`.
- Removal only by an assigned moderator or supervising administrator with live MFA, with a recorded reason.
- One strike for each successfully applied takedown, with no double counting.
- Counter-notice through `/videos/{video_id}/counter-notices`, attached to the appeal and decided by an independent MFA-verified reviewer. Restoration reverses only the matching strike.
- SHA-256 and Chromaprint fingerprint matches are triage signals only.
- **No automatic suspension, expiry or escalation threshold.**
- No automated notice emails.

## Owner decisions required

- [OWNER DECISION REQUIRED: copyright contact address (and, if counsel requires, a designated agent name, address, phone and email)]
- [OWNER DECISION REQUIRED: repeat-infringer sanctions, strike expiry and escalation, after counsel]
- [OWNER DECISION REQUIRED: claimant and creator notification channels]
- [OWNER DECISION REQUIRED: retention of claim and counter-notice evidence]
- [OWNER DECISION REQUIRED: the approved copyright review sample rate (default 100% until approved)]

---

## Draft text

### 1. Our approach

KoloVibe hosts videos uploaded by creators. Creators confirm for every upload that they created it or have permission to share all of it, including its audio. That statement is evidence. It does not mean KoloVibe has checked ownership. KoloVibe does not decide who owns a copyright. It handles claims, removes content where a claim is accepted, and lets creators respond.

### 2. Reporting infringement

- **In the app:** signed-in users and verified rights holders can report a video. The report identifies the video, the work you say is infringed, your authority to report, and your reason.
- **Without the app:** write to [OWNER DECISION REQUIRED: copyright contact]. [COUNSEL: the required contents of a notice, such as identification, a good-faith statement, an accuracy statement and a signature.]

Do not include identity documents or unnecessary personal or financial information in free text. A report does not remove anything by itself. It marks the video as claimed and sends it to a reviewer.

### 3. Review and removal

A trained reviewer, using multi-factor authentication, decides each claim and records a reason. If the claim is accepted, the video is made private and marked as removed. Automated matching only flags content for review. It never removes content or counts as a strike on its own.

### 4. Counter-notice

If your video is removed, you can respond in the app with a counter-notice, stating your reasons and evidence and confirming that they are accurate. It attaches to your appeal. An independent reviewer, who did not make the removal decision, decides whether to restore the video. [COUNSEL: statutory counter-notice contents, any waiting period, and whether the claimant must be told.]

### 5. Repeat infringers

Each successfully applied copyright takedown counts as one strike against the creator. Duplicate reports, failed decisions and unrelated safety decisions do not count. A restored video removes its strike. KoloVibe will [OWNER DECISION REQUIRED and COUNSEL: sanctions after a stated number of strikes within a stated period, up to and including termination of the account in appropriate circumstances]. A person reviews every sanction, and the creator can appeal it (Decision F).

### 6. Misuse

Knowingly false claims or counter-notices may lead to restrictions on the account that made them. [COUNSEL: legal consequences wording.]

### 7. Records

KoloVibe keeps claim, decision and appeal records as audit evidence. Claimant identity, raw fingerprints and private evidence are not shown in the general audit view. [OWNER DECISION REQUIRED: retention.]
