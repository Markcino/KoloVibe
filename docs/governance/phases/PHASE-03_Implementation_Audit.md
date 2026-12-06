# Phase 3 implementation audit (core platform)

**Status: working record, 2 December 2026.** Started at `main` `eea6bde` under the owner's accelerated full-product authorization of 2 December 2026 (conditional Phase 3 entry, recorded by the Phase 2 thread as DEC-P2-25). It does not declare Phase 2 PASS and is not the Phase 3 completion report (mandate section 11). Classifications use the [tracker vocabulary](../PHASE_EXECUTION_TRACKER.md#2-status-vocabulary).

## 1. Method

Each Phase 3 row of the [feature traceability matrix](../phase1/PHASE-01_Feature_Traceability_Matrix.csv) (FP-ID, FP-CR, FP-CT, FP-EN, FP-PT, FP-MD, FP-AU, FP-PV, FP-NT) was checked against:

- the code on `main` (service modules, Gateway routes and migrations);
- [DOC-205](../../architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml) `x-implementation` markers;
- the [event catalogue](../../../packages/contracts/events/catalogue.yaml);
- the open defect issues.

Figma parity is the Phase 8 thread's work and was not re-checked here. A row the matrix calls "Ready for comprehensive testing" keeps that classification. This audit confirms only that its modules and tests exist on `main`. No staging or device evidence was gathered: cloud sessions have no SSH to staging.

## 2. Findings

| Row | Matrix classification | Verified at `eea6bde` | Gap | Phase 3 action |
| --- | --- | --- | --- | --- |
| FP-ID-01 to 05, 07 to 09 | Ready for comprehensive testing | Identity modules and tests present; Identity suite 240 tests pass locally | Step-up purposes were a fixed list with no action binding, so the Events operations failed closed | **Done in this batch:** Events purposes and action-digest binding (section 3) |
| FP-ID-06 | Partial | Legal acceptance built | Legal review of texts (#165) | None for engineering; external |
| FP-CR-01 to 03 | Ready for comprehensive testing | Creators onboarding, profiles and restrictions present | Visual approvals only | None |
| FP-CT-01 to 07 | Ready for comprehensive testing, CT-05 Partial | Content media, edit review, copyright, analytics present | CT-05 policy text (#154, #165) | None for engineering |
| FP-EN-01 to 04 | Ready for comprehensive testing | Engagement likes, follows, shares, watch, fraud holds present | General-release points parameters (#137) stay disabled | None |
| **FP-EN-05 Comments** | **Missing** | No comment model, route or event in Engagement; DOC-205 has 13 planned comment operations | Whole chain | **Batches 2 and 3** (sections 4 and 5); reviewer and appeal routes in batch 3b |
| FP-PT-01 | Defective (staging) | Points ledger code present | D13-001: staging signing-key mismatch, Plan G prepared (#333 merged), rollout not executed | Staging thread owns the rollout; no code change needed |
| FP-PT-02 | Ready for comprehensive testing | Present | None | None |
| FP-MD-01, 02 | Ready for comprehensive testing | Present | Comment reports wait on FP-EN-05 | Comment reports, threshold, decisions and appeals in batch 3 |
| FP-AU-01 | Partial | Content and Creators delivery jobs, roles and Audit callers are on `main` (`staging_runtime/roles.py`, Audit `CALLER_PATHS`) | D13-002: not deployed on staging | Staging thread owns the rollout |
| FP-AU-02 | Partial | Signals built | Alert channel (#145) | Staging thread |
| FP-PV-01, 03 | Partial | Built | Retention values and export window (#136, #152) are owner values and stay fail-closed | None until values are decided |
| FP-PV-02 | Development complete | Erasure dispatchers, consumers and roles on `main` | D13-003: not deployed on staging | Staging thread owns the rollout |
| **FP-PV-04** | **Partial** | Reversible deactivation/revocation and owner recovery are merged; purge, production schedule and completion notice remain closed | Completion email decision (GD-12), legal schedule and runtime evidence (#310/#136) | Do not claim lifecycle closure until notice, measured timing and staging/device acceptance pass |
| FP-PV-05 | Partial | Policies page built | Hosting and legal review | External |
| **FP-NT-01 Notifications** | **Missing** | No inbox, devices or dispatcher; DOC-205 operations all planned | Whole chain | **Done in this batch** (section 3). Cross-service producers: Engagement in batch 5a (section 6), the other owners in batch 5b |

**D13-001 to D13-003.** The application code for all three is on `main`. What is left is the staging rollout, which needs the owner's deployment approval. The "Fix staging and security defects" thread owns stack files, secrets and the rollout. This thread owns application code only.

## 3. Batch 1: notifications and action-bound step-up

**Notifications (FP-NT, NT-R-001 to NT-R-016).** Identity owns them under GD-03 option (a).

- **Data:** new tables for inbox items, devices, deliveries, controls and idempotency records. Migration `0019` adds tables and columns only.
- **Inbox:** the account's own inbox, with keyset cursors bound to the account, read, read-all, delete and an unread count.
- **Preferences:**
  - a per-category channel matrix with mandatory channels enforced (security inbox and email, account-and-safety inbox);
  - marketing cannot be enabled (NT-D2 (a));
  - quiet hours with IANA zone validation;
  - optimistic versioning (409 on a stale version).
- **Devices:** push devices are bound to the live login session. A revoked or expired session gets no push. A token moves atomically when the device changes hands.
- **Dispatcher** (`dispatch_notifications` job):
  - activity push is rate-limited per hour;
  - the initial implementation suppressed activity push in quiet hours; superseded by section 8 scheduling;
  - channel kill switches;
  - retry with backoff, after which the delivery is marked failed;
  - an invalid token is deleted.
- **Providers:** FCM HTTP v1 (service-account JWT) and the existing SMTP sender. Only the providers module talks to them, and an AST test enforces this. `null` providers are the default.
- **Administration:** the metrics, template and channel controls require an administrator with MFA and a verified email. A template change, or enabling a channel, also needs a step-up proof. NT-SEC cannot be disabled.
- **Privacy:** erasure and access export cover the new data. Tokens never enter replay records, exports or logs. Push titles are generic, and the payload carries only the notification id and key.
- **Producers:** Identity's own NT-SEC (password changed or reset, MFA enrolled) and NT-PV-REQUEST (privacy request received, review started, declined, access approved, export ready).
- **Gateway:** 13 operations, marked `local` in DOC-205 (`x-approval-status` unchanged: the contract review is still pending). A new staging capability, `notifications`, requires `account_management` and is **not** in the reviewed R1 rollout row, so staging stays closed.
- **Legacy settings:** `me/preferences` (the legacy pair of switches) is now derived from the category matrix. Under the approved FP-NT defaults it reports both switches on for a new account.

**Step-up (Decision G).**

- The 15 Events purposes are the DOC-205 operationIds, with audience `events`.
- An action-bound proof may be issued with an action digest. That digest is the SHA-256 of canonical `{"operation", "command"}`.
- The Gateway must attest the digest of the forwarded command when it consumes the proof. A mismatch refuses the proof without consuming it.
- Identity's own purposes (`identity.notification_template`, `identity.notification_channel`) can be consumed only inside Identity.

**Not in this batch.**

- **Cross-service producers.** These are the `notification-context` reads and the dispatcher consumer for Moderation, Creators, Content, Engagement and Business events. They follow with comments, because they need signed domain events (DEC-P2-21 item 4).
- **Dedicated database role.** `identity_notify_rt` (FP-NT section 6) is staging infrastructure.
- **Real FCM credentials.** NT-D1 needs a KoloVibe-owned Firebase project from the owner.

## 4. Batch 2: comments (FP-CM)

Engagement owns comments. The Gateway builds the actor from Identity and Creators, never from the request, and checks that the video is public in Content before it forwards one operation.

- **Data:** Engagement migration `0007` adds comment, author, per-video settings, creator defaults, blocks, configuration and idempotency tables. It adds tables only.
- **Posting:**
  - NFC plain text of up to 500 characters, with control, zero-width and bidirectional characters removed;
  - a verified email is required, and a suspended creator cannot post;
  - rate limits of 5 a minute and 200 a day (CM-D1);
  - one level of replies;
  - the creator's word list holds a comment for the creator's review.
- **Fail closed:** the per-video flood limit and the retention policy are owner values with no default. Posting answers 503 `comments_not_configured` until an administrator sets both.
- **Editing and deleting:**
  - the author can edit within 15 minutes, with a version check, and the history is kept;
  - deleting by the author, or removal by the creator, clears the text and history and leaves a placeholder only where visible replies hang from it;
  - creator removal is not appealable (CM-D3).
- **Creator controls:** comments on or off per video, a word list, one pinned comment, held-comment release, and defaults for new videos.
- **Blocks:** a block hides comments in both directions and stops replies. The block list is paged.
- **Reading:** anonymous reads are off (CM-D2). Cursors are signed and bound to the viewer, the video and the order. The pinned comment counts toward the first page.
- **Administration:** the configuration needs an administrator with live MFA, checked by the Gateway before anything is forwarded and again by Engagement. Approved values cannot be changed (409 `approved_value_fixed`). A change needs a reason code and a version.
- **Privacy:** erasure turns the person's comments into placeholders with no author, and deletes their author record, blocks and idempotency rows. The access export includes their comments.
- **Gateway:** 17 operations, marked `local` in DOC-205. A new staging capability, `comments`, requires `account_management` and `engagement`, and is not in the reviewed R1 rollout row. On staging it also needs the creator onboarding flag, which opens the creator standing read, as `me/standing` already does.
- **Moderation read:** Engagement serves comment operations to Moderation only (`/internal/moderation/comments/{id}`), used from batch 3.

**Not in this batch.** These are batch 3, through Moderation:

- comment reports;
- auto-hide at 3 distinct reporters;
- platform decisions and appeals;
- the moderator comment context;
- report counts.

Section 5 covers them. The comment context and report-count operations stay `planned`.

**Contract corrections (delegated routine decisions):**

- `P2CommentDefaults` required `blocked_terms`, a property that does not exist. It now requires `word_list`.
- `POST /me/blocks` answered `P2List`. It now answers `P2BlockView`.
- `P2BlockView` gains `display_name`, so a person can tell who they blocked.
- `P2CommentConfiguration` allows null for the two unset owner values. It accepts `reason_code` on PUT.
- `order` and `sort` on the comment list are aliases. A request that gives both with different values is refused.

## 5. Batch 3: comment reports, decisions and appeals

Moderation owns reports, decisions and appeals. Engagement owns the comment and is the only service that changes its state. Moderation reaches Engagement through one signed endpoint (`/internal/moderation/comments/{id}`), which only the Moderation identity may call.

- **Data:**
  - Moderation migration `0010` adds `target_type` and `comment_id` to `Report` (FP-CM: "no second moderation queue"), plus a `CommentDecision` table and a `CommentAppeal` table.
  - The one-open-report rule is now per target type.
  - Engagement migration `0008` adds the list of decisions already applied to a comment, so a redelivered decision changes nothing twice.
- **Reporting (CM-R-012):**
  - a verified email is required;
  - one open report per reporter per comment;
  - the reporter must be able to see the comment, and its video must be public (the Gateway checks this);
  - nobody can report their own comment;
  - `POST /api/v1/comments/{id}/reports` is `local` in DOC-205.
- **Threshold (CM-R-013):** at 3 distinct open reporters (the CM-D1 approved value, a setting), Moderation records an `auto_hide` decision and Engagement hides the comment pending review. Nothing is deleted or decided automatically.
- **Decisions (CM-R-014):**
  - a reviewer can hide, remove, restore or dismiss, each with a reason code, a policy version and the comment version;
  - every decision is recorded and audited before Engagement applies it, so a lost answer is replayed once;
  - a dismissal shows an auto-hidden comment again but never undoes a removal;
  - one decision closes all open reports on the comment;
  - a moderator needs MFA and an assignment to the report.
- **Platform removal:**
  - the row stays in Engagement, hidden, with its text, so an upheld appeal can restore it;
  - everyone, its author included, sees a removed placeholder;
  - only the author sees that the removal can be appealed.
- **Appeals:**
  - only the author can appeal, once, and only against the current platform removal;
  - a different reviewer decides;
  - creator removals stay unappealable (CM-D3).
- **Legacy isolation:** these legacy video views never show comment reports:
  - the video report queue;
  - "my reports";
  - the report detail;
  - the video report decision.

  Old clients keep their exact responses.
- **Privacy:**
  - erasure keeps a reporter's text only where a decision cites it (as for videos);
  - comment appeals and comment decisions are reported under the existing `appeals` and `staff_decisions` categories;
  - the export adds comment appeals and each report's target.
- **Staging:** `comments` now also requires `moderation`. Moderation carries the `comments` capability, with an explicit rule for its comment operations and Engagement as its peer, and refuses them without it.

**Batch 3b: reviewer and appeal routes.**

- `GET /moderation/reports?target_type=comment` and `GET /moderation/appeals?target_type=comment` are the same queues filtered to comments. Without the parameter, a video client gets exactly the legacy answer.
- `POST /moderation/reports/{id}/decisions` accepts either the existing video body or `P2CommentModerationDecision`. The two bodies are disjoint, and Moderation refuses a body that does not match the report's target.
- `POST /moderation/appeals/{id}/decisions` decides a comment appeal through the existing operation, with the existing receipt.
- `POST /comments/{comment_id}/appeals` is new in DOC-205. The FP-CM appeal had no path, so it mirrors the video appeal and takes `{decision_id, reason}`.

**Batch 3c: the reviewer's comment case context (`GET /moderation/reports/{id}/comment-context`, now `local`).** I raised the author-standing question with the owner and said I would build it unless they objected; no objection came. The design keeps what each service learns to the minimum:

1. The Gateway checks the reviewer's role, live MFA and verified email, then asks Moderation, which checks the report assignment and audits the read (`moderation.reviewer_read`).
2. Moderation reads the comment from Engagement and asks Engagement's new `author` operation for the author's account. It reads the video title and state through Content's existing `detail` operation. A video that is gone gives `state: unavailable` and an empty title, so the case stays reviewable. Moderation stores nothing new.
3. The Gateway turns the author's account into one word. Identity's new `/internal/auth/account-standing` (Gateway only, MFA reviewer only, audited as `account.standing_read` or `account.standing_read_denied`) answers `active`, `suspended` or `erased`. When Identity says `active`, Creators' new `restrictions/standing` operation adds `warned`, `restricted` or `suspended`. The account id is then dropped, so the reviewer never sees it.
4. Any unexpected answer from any service is 503, never a guessed standing. `retained_text` stays null and `retention_authorized` false until the owner's retention policy exists (fail closed).

No new service-to-service edge or secret is needed: the Gateway already reaches Identity and Creators for the `comments` capability, and Moderation already reaches Content. The staging policy adds the three routes as privileged, Moderation's `comments` peers add Content, and Identity and Creators carry `comments`.

**Still open.**

- **Domain events.** DOC-205 lists `kolovibe.moderation.report.created.v1` for comment reports. Like the other Phase 3 producers, it waits on the signed domain-event migration (DEC-P2-21 item 4). Audit evidence is already written.

## 6. Batch 5a: cross-service notifications, Engagement facts

The first cross-service producer. Engagement's comment and follow facts now become notices in Identity, built in code and switched by the `notifications` capability. Nothing runs on any environment: the queue, the broker account and three service keys are proposed for the staging thread, not created.

**The chain.**

1. **Engagement records an ids-only fact** in its outbox, in the same transaction as the change: `comment.created.v1` when a comment becomes visible (posted unheld, or a held comment released), `comment.removed.v1` when its creator or the platform removes it, and `follow.created.v1` for a new follow (a repeated follow is not a new fact). No comment text or name is in a fact.
2. **The dispatcher signs it for Identity** with `domain_wire_args` (always Ed25519-signed, whatever the legacy publish mode) and sends it to `kolovibe.identity.notify` through its named exchange, without declaring anything. Where local points are off, it sends these facts only when the `notifications` capability is on.
3. **Identity's separate notification worker** (`service/notify_worker.py`, its own queue and capability) runs `verify_domain` first: unsigned is refused, the producer must own that event type, and the envelope must agree with the signed arguments and its own body hash.
4. **Identity asks the owner who to tell** with a signed POST to Engagement's `notification-context` read. Engagement answers only for a fact it really committed, at that aggregate version (404 and 409 otherwise), from its current state. A hidden, held, removed or deleted comment, an undone follow, the actor themself and a blocked pair all resolve to nobody.
5. **Engagement asks Creators for a creator's account** through Creators' new `/internal/creators/notification-recipient` (Engagement and Content only, one exact path). A profile erased under DEC-P2-12 and kept only for its measures answers 404, so an erased person is never a recipient.
6. **Identity checks the answer field by field** (`P2NotificationContext`): the same fact, a live expiry, at most 100 recipients a page and 10 pages, templates and target types allowed for that event, category matching the template, and context keys from the approved list holding ids only. Then the inbox entry and every notice commit in one transaction, through the existing `enqueue`, so a redelivery creates nothing twice. An owner that cannot answer is retried under the shared delivery policy; a refusal or a broken answer is terminal and nothing is partly applied.

**Staging policy.** Engagement and Creators may carry `notifications`. Two new non-privileged rules name the two internal reads exactly. Identity's `notifications` peers add Engagement, and Engagement's add Creators. `scripts/ops/generate_r1_secrets.py` records, as proposals only, the notification worker's broker account (its own queue), Engagement's widened write grant, and the three service keys (Identity to Engagement, Engagement to Creators, and Content to Creators for batch 5b).

**Contracts.** DOC-205's Engagement `notification-context` is now `local`. All nine owners' reads are corrected from GET with a query string to POST with a JSON body (P3-TD-17); the other eight stay `planned`. The three Engagement events in the catalogue are `local`.

**Still open.**

- **P3-OPEN-NT-1: implemented locally in the 6 December #309 delivery slice; staging acceptance remains NOT RUN.** Migration 0024 adds ids-only source provenance and typed target context to Notification. Engagement notices repeat the existing signed owner-resolution read before every provider attempt and compare recipient, template and complete typed target. Owner unavailability delays within the existing bounded dispatcher retry; malformed/refused context fails closed, and a removed recipient/changed target is suppressed. Older source-owned rows lacking provenance fail closed rather than guessing an event version. Current account, category preferences, template and channel switches are checked before and after the owner lookup; mandatory security defaults remain enforced. The prior statement that channel choices were already rechecked was inaccurate. This does not complete missing producers, the approved provider retry protocol, dispatcher isolation or device/provider/staging acceptance.
- **Batch 5b:** the Moderation, Content and Creators facts and their reads.

## 7. Material engineering decisions

| ID | Decision | Why |
| --- | --- | --- |
| P3-TD-01 | An inbox item is kept as a hidden row when the person turns a category's inbox off | Deduplication (NT-R-002) and push deep links need the row; the person never sees it |
| P3-TD-02 | NT-SEC cannot be disabled by an administrator | A security notice is the person's signal of account takeover; FP-NT makes it mandatory for the person, and the same reasoning applies to the switch |
| P3-TD-03 | Idempotency stores only successful answers | A refused request (for example, a missing step-up proof) can be retried under the same key; a different request under a used key is still 409 |
| P3-TD-04 | Action digest optional at issuance, mandatory at consumption | The proof is single-use and session-bound either way; binding at issuance is stronger and is used when the client sends it |
| P3-TD-05 | `[OWNER VALUE]` inbox window 90 days and 10 activity pushes per hour are settings with the NT-D3 approved defaults | Never constants; changeable without code |
| P3-TD-06 | Comment posting fails closed until the owner sets the per-video flood limit and the retention policy | FP-CM gives them no default; inventing one is not allowed |
| P3-TD-07 | The comment configuration is gated at the Gateway (administrator, live MFA) as well as in Engagement | Defense in depth; a non-administrator request never reaches Engagement |
| P3-TD-08 | A comment shown to the public carries a public account id, never the internal account id | Blocking needs a handle, and the internal id must not leak; the public id is random and unlinkable |
| P3-TD-09 | Moderation instructs Engagement through a signed synchronous call, not the `decision.applied` event | Same pattern as video decisions with Content; the signed domain event channel (DEC-P2-21 item 4) is not built yet. `comment-report-counts` stays `planned` because the threshold is enforced in Moderation |
| P3-TD-10 | A platform removal keeps the text hidden in Engagement until an appeal is decided | An upheld appeal must restore the comment; retention beyond that waits on the owner's retention policy |
| P3-TD-14 | The Gateway composes a comment author's standing from Identity and Creators; Moderation only passes the author's account through | No new service edge or secret, Moderation stores nothing new, and the reviewer sees one word instead of an account |
| P3-TD-15 | Standing precedence is erased, then suspended, restricted, warned, active. Any creator measure other than a warning counts as restricted | The contract's enum has one restricted value; the strongest measure in force must not be hidden |
| P3-TD-16 | An owner asks Creators for a creator's account; Identity never resolves a creator itself | Owner decision of 2 December 2026 ("Owners ask Creators"). Engagement needs the account to drop self-notices and blocked pairs, so the read belongs where the fact is resolved |
| P3-TD-17 | The `notification-context` reads are signed POSTs with a JSON body, not GETs with a query string | The internal request signature does not cover a query string, so event ids there could be altered in transit. The read changes nothing, so no idempotency key applies |
| P3-TD-18 | Identity consumes the facts in a separate worker, on its own queue and capability, and accepts only signed messages | The erasure worker's queue and broker account stay untouched, and the notification path never accepts the legacy unsigned form |


## 7. Notification delivery verification — 6 December 2026 (#309)

The source-resolution patch is additive: Notification gains `source_context` and `target_context`, with no new public API, callback, provider or permission. The existing target response now preserves its validated context ids, so a comment target keeps its video id. Only the verified domain worker sets the source provenance in the intake transaction; the event payload, signature and recipient list are not retained. Identity-owned security/privacy notices continue through their own local checks.

Regression coverage includes opt-out/template shutdown after enqueue, a switch changed during a batch, opt-out during an owner lookup, mandatory security defaults, unchanged or withdrawn entitlement, changed target context, malformed/missing provenance, unavailable owners and reauthorization on provider retry. The PostgreSQL foundation harness now verifies runtime-role JSON persistence and actual dispatch authorization with a disposable owner response. No external provider is contacted by these tests.

Deployment remains separately gated. Apply migration 0024 through the migration owner before running the new dispatcher image; keep notification workers/capabilities closed until the approved broker/key/capacity/provider plan is executed. Rollback first stops dispatch and restores the prior image with the capability closed. Retain the additive columns and source records; do not drop them or enable the old unchecked delivery behavior. Issue #309 remains open for the catalogue's other producer/provider/isolation requirements and full acceptance.


The same slice fixes verified retry drift from DEC-P2-24 O-E04-3: the former eight-attempt/fixed-delay sequence is replaced by the existing DEC-P2-21 ten-attempt/full-jitter helper. A failing-first outage test verifies the approved bounds, exactly ten failed sends and no eleventh send. This does not implement provider Retry-After, permanent-error classification or stable provider collapse ids; those catalogue items remain open.

Local verification: 49 notification/intake tests passed with a test-only fast password hasher (production settings unchanged); the full Identity run before the final retry-bound correction ran 339 tests: 338 passed and one skipped. The twelve-service disposable TLS PostgreSQL foundation run passed 87 tests, including migration 0024 and the notification runtime-role persistence/authorization regression. Inventory/full-application-contract/shared-delivery-policy checks passed 53 tests. Migration drift check and focused Bandit checks passed. Exact-head CI and any later full-suite results are recorded on the PR/issue rather than inferred here. No staging, live provider, physical device or external assurance result is claimed.


The final local Identity run on the initial delivery/retry patch ran 340 tests: **339 passed, 1 skipped** (test-only fast password hasher). A further failing-first PostgreSQL test reproduced NT-R-011's concurrent count-then-send race: two workers sent two pushes against a configured allowance of one. A recipient-scoped transaction advisory lock now covers owner resolution, the rate decision, provider send and recorded outcome; separate delivery-row locks alone were insufficient. The targeted real-TLS PostgreSQL Identity suite then passed **5/5**, including the concurrent-worker refusal. This is local runtime-role evidence, not deployed dispatcher-isolation or staging capacity evidence.


## 8. Quiet-hours scheduling — NT-R-010 (#309)

Activity pushes remain `queued` with reason `quiet_hours`, no `finished_at`, and the same delivery id until the next real eligible minute outside the account's configured IANA wall-time window. A hold spends no provider attempt, including when time enters quiet hours during an owner lookup. Real UTC minutes handle overnight windows, skipped local end times and either occurrence of a repeated hour. Empty/default policy remains off; malformed enabled policy fails closed. Transactional/security notices bypass quiet hours, and activity rate-limit excess still goes to inbox only.

On a successful, version-checked quiet-hours preference update, only that account's queued quiet-hours push holds become due for reevaluation. Delivered/failed/suppressed records and provider-backoff records are not reopened. Idempotency replay and stale-version refusal do not reschedule again. At release, source entitlement, account/channel/template controls, current preferences and live devices are rechecked; a withdrawn entitlement suppresses delivery.

Push dispatch and preference updates acquire the same recipient transaction advisory lock **before** delivery-row locks. This prevents both a missed wakeup while a hold is being created and an inverted lock order against the bulk wakeup update. Different recipients remain independent. No new schema, public API, provider, policy value or capability activation is introduced. Historical pushes already suppressed by the old behavior are not recreated.

Local evidence: the focused notification/quiet-hours/intake suite passed 60 tests, including overnight/boundary, Kathmandu offset, New York spring gap and both autumn folds, hold/release identity, no attempt consumption, mid-lookup time change, owner reauthorization and preference replay/version/isolation cases. The full local Identity suite ran 351 tests: 350 passed and one skipped, using a test-only fast password hasher. Six real TLS PostgreSQL Identity foundation tests passed, including concurrent cap enforcement and an in-flight quiet hold racing a preference change. Migration drift, inventory drift, Bandit and exact-head CI are checked separately; these local results do not constitute staging/device/provider or qualified assurance acceptance.

Integration: #414 reached its feature branch, not main. Main-target recovery PR #416 carries only the two tested delivery commits. This scheduling change also targets main and depends on that recovery; update/revalidate the base after its approved integration. Keep workers/capabilities closed pending the existing rollout approvals. On rollback, stop notification dispatch before reverting preference/dispatcher code together; retain queued delivery rows and the existing context columns. No staging changes were made.
