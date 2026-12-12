# Copyright claims: moderator and support runbook

**Issue:** #154. **Policy source:** [Copyright and repeat-infringer procedure](../legal/copyright-and-repeat-infringer-procedure.md),
which is a **draft for counsel and not approved**. Where that draft says OWNER DECISION REQUIRED or COUNSEL, this
runbook does not fill the gap. Follow the steps here, and escalate anything the draft leaves open.

**Status:** The workflow is built (Content, Moderation, Gateway, the console and the app). It has not been accepted
end to end on staging. Nothing here authorizes a deployment.

## Who does what

| Role | Where | What they do |
| --- | --- | --- |
| Rights holder | App: report a video, choose "Rights or ownership concern", turn on "I hold the rights to this work" | Files a formal claim with the original work and a confirmation that they hold or act for the rights. |
| Any viewer | App: the same reason without the switch | Raises a rights concern. It is reviewed like a claim, with no verified-claimant signal. |
| Creator | App: Account status, then the content notice, then "Send a counter-notice" | Contests a copyright takedown of their own video, with an accuracy confirmation. Sees their copyright record. |
| Moderator | Console: Moderation queue, then the report detail | Decides each claim with MFA. Sees the claim signals panel. |
| Independent reviewer | Console: the appeal queue | Decides counter-notices. Must not be the person who made the removal. The server enforces this. |
| Administrator | Console: Rights holders | Records verification evidence for external rights holders (Decision E), and revokes it. |
| Support | Support inbox | Answers questions and routes cases. Never decides a claim. |

## 1. A claim arrives

1. It appears in the moderation queue as a report with reason `copyright`. Filing it removes nothing. The video's
   rights state becomes `claimed` in Content.
2. Open the report. The **Claim signals** panel shows:
   - whether the claimant is a **verified rights holder** (recorded by an administrator), and the organisation;
   - the claimant's past claims and how many were dismissed;
   - the creator's **active copyright strikes**.
   These are signals for your judgement. None of them decides the claim.
3. Read the work reference and details. Compare them with the video.

## 2. Decide the claim

- **Remove** when the claim is credible and the video uses the work without apparent permission. Use reason code
  `COPYRIGHT_TAKEDOWN`. The video becomes private and `removed`, and one strike is counted for the creator.
- **Dismiss** when the claim is not credible, the work is not in the video, or the claimant is plainly not the rights
  holder. The claim is cleared, and the same intake cannot reopen it.
- **Escalate** to an administrator, without deciding, when the case needs legal judgement: fair dealing or other
  exceptions, licensed music disputes, conflicting ownership claims, or a claimant who threatens legal action.
- Write a reason a colleague could follow. Do not copy private details into it.

Automated matching (Chromaprint and exact hashes) only flags uploads for review. It never removes content or counts
a strike by itself (docs/engineering/Automated_Copyright_Screening.md).

## 3. A counter-notice arrives

1. It appears in the appeal queue, attached to the takedown, and marked as a copyright appeal.
2. You may decide it only if you did not make the removal. The console and Moderation both refuse otherwise.
3. **Restore** when the creator shows ownership, a licence or permission, or a clear misidentification. Restoring
   reverses only the matching strike.
4. **Uphold** when the counter-notice gives no credible basis. Record why.
5. Counsel has not yet set any statutory waiting period or whether the claimant must be told (procedure section 4).
   Until they do, do not promise either to the creator or the claimant.

## 4. Repeat infringement

The app shows creators their count of active strikes. **No sanction follows from a count.** The number of strikes,
the period and the consequences are an open owner decision for counsel. Do not restrict or terminate an account
because of its strike count. Escalate a creator with several active strikes to an administrator, who records it for
the owner.

## 5. False claims and counter-notices

The app warns both sides that knowingly false claims or counter-notices may lead to restrictions. A restriction is a
separate moderation decision under Decision F, made by a person and appealable. Escalate suspected abuse, such as
one claimant filing many dismissed claims, to an administrator.

## 6. Support macros

Use these as starting points. Do not add legal conclusions.

- **"Why was my video removed?"** "Your video was removed after a copyright claim was reviewed by our team. If you
  believe this was a mistake, open Account status in the app, choose the video's notice and send a counter-notice. A
  reviewer who did not make the first decision will look at it."
- **"Someone is using my work."** "If you hold the rights, report the video in the app, choose 'Rights or ownership
  concern' and turn on 'I hold the rights to this work'. Give the title, registration number or a link for your work.
  A trained reviewer decides every claim."
- **"How many strikes do I have?"** "Your copyright record is on the Account status screen in the app."
- **Anything about lawsuits, damages or legal deadlines:** do not answer. Escalate to an administrator.

## 7. Privacy

- Claim details, work references and counter-notice statements are private to the parties' reviewers. Do not paste
  them into tickets, chat or email.
- Retention of claim and counter-notice evidence is an open owner decision (procedure, section 6). Do not delete
  evidence by hand. The database refuses changes to it.

## Still open

- Counsel review of the procedure and the legal questions listed in it (Stage 6 legal issue).
- Owner decisions on repeat-infringer sanctions and evidence retention.
- End-to-end acceptance on staging: attest, claim, takedown, counter-notice and restore.
