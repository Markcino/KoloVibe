# Local end-to-end test after the first fixes, 20 December 2026

**Status: COMPLETE, with blocked items.** Every planned item was run or is recorded as BLOCKED or NOT RUN with the
reason. Engineering evidence from one laptop, not staging, capacity or production acceptance. Nothing was fixed or
worked around in the repository. Follows the [first control test](Local_Control_Test_2026-12-20.md).

Stack deployment, outage, restore, rollback and the 14 suites ran on `598c8a0d`. The phone, console and k6 parts ran on
`dc1686b4` (PR 487), reached by a rolling update of the same stack.

Laptop-only differences: one broker member, no media worker or R2 proxy, no node placement, one Gunicorn worker per API,
local mail capture, a TLS listener in place of Cloudflare, and seeded creator and video rows, roles and audit grants.
Some workers were scaled to zero during the suites and the phone retest.

## 1. Counts

| Area | Result |
| --- | --- |
| Migrations, console included | 12 of 12 PASS |
| First deployment | 31 of 32 processes started unaided; the broker did not (E-01) |
| Smoke checks | 45 of 45 PASS on the second run. The first run was 43 of 45: the watch session was refused, most likely by request delay on the busy laptop, so no Points followed |
| PostgreSQL and RabbitMQ suites | 14 of 14 PASS |
| Database outage of 4 minutes | PASS: Gateway ready after 17 s, all processes after 34 s |
| Automatic rollback of a crashing image | PASS (78 s) |
| Docker Desktop stopped overnight, then restarted | PASS: all 32 processes and the database relay came back without help within 70 s |
| Restore drill, committed script | **FAIL** (E-02) |
| k6 read script, 1/s | PASS, p95 580 ms; not a capacity result |

## 2. First-round defects

| ID | State now | Evidence |
| --- | --- | --- |
| D-01 | FIXED | Migrations refuse to start without the relay, then complete |
| D-02 | FIXED | `migrate-web` completed; console sign-in works |
| D-03 | FIXED | APIs, workers and console start from the committed mounts |
| D-04 | FIXED for the APIs | All 12 became healthy. The broker has the same kind of fault (E-01) |
| D-05 | FIXED | Finance ready; its runtime can read but not insert migration history |
| D-06 | FIXED | Outage test above |
| D-07 | FIXED | Comments load on the phone; administrator creator restrictions return 200 |
| D-08 | FIXED | Points arrived with follow events still waiting. Signed delivery itself NOT EXERCISED (notifications are off) |
| D-09 | STILL FAILING | `max_connections = 100 is a lower setting than on the primary server, where its value was 150` |
| D-10 | STILL FAILING | The new evidence script records the drill's own `INFO` rows as `unparsed_output`, FAIL |
| D-11 | PARTLY FIXED | Identity accepts the combined peers; Engagement stops with `Missing staging configuration: KOLOVIBE_OUTBOUND_KEY_FILE` |
| D-12 | PARTLY FIXED | The bridge starts without its upstreams but is then stopped as unhealthy (E-03) |
| D-13 | FIXED | Comment reads pass in k6 |
| D-14, D-15 | FIXED | New wording seen on the phone |

## 3. Open defects

| ID | Severity | Defect | Evidence |
| --- | --- | --- | --- |
| E-01 | Blocks deploy | The three broker members never form a cluster. Swarm hides a member's name until it is healthy, and `check_running` passes only after the members find each other | All three stayed 0/1 for 5 minutes; `rabbitmq-2 does not resolve`. In a separate trial with `rabbitmq-diagnostics ping` as the check, all three clustered within 30 s |
| E-02 | High | The restore drill cannot pass: the drill configuration omits `max_connections` (D-09), `INFO` rows count as failures (D-10), and the script waits forever if recovery stops early | Section 2; with `max_connections` set in a copy, the data was restored to the right point |
| E-03 | High | If only the console is down, the mobile API drops too. The bridge's health check resolves names and took 20 s against a 5 s limit | 50 of 60 API probes succeeded with the console at zero, in gaps of about 20 s |
| E-04 | High | Notifications cannot be switched on: the stack gives Engagement no outbound key (D-11) | Section 2 |
| E-05 | Medium | Comment decisions are switched off in the console, and the production stack has no input for the comment or photo policy version | "the comment policy version is not configured"; no such name in the stack or owner inputs |
| E-06 | Medium | A moderator with no assignment gets "Something went wrong" (503) on comment appeals, where Moderation answered 403 | Gateway 503, Moderation 403 on the same page |
| E-07 | Low | Closed features (Finance grants, periods and photos) tell an administrator "Access denied ... ask an administrator" | Console, HTTP 403 |
| E-08 | Low | Moderator authenticator set-up shows a QR code only, with no key to type | Console set-up page |
| E-09 | Critical | Approved account deletions never finish. Identity sends erasure requests to nine services, but Business, Finance, Events and Advertising have no worker in the production stack (the known item B-3), so their exchanges do not exist. The failed message also holds back the requests behind it | `no exchange 'kolovibe.business'`; 2 of 7 unsent messages published, then no progress. The account itself is signed out and cannot sign in |
| E-10 | High | Once a deletion is approved, the console's privacy page breaks. It knows five services and refuses rows that name nine | The approval succeeded (Gateway 200) but the console answered 503, and the other waiting request could no longer be decided |
| E-11 | High | Sharing a video cannot be switched on: the production stack has no input for the app-link settings. Several other settings the code reads have no input either, among them minimum app versions, the privacy lifecycle and erasure retention policies, and the comment and photo policy versions (E-05) | 503 `share_unavailable`; names compared between the code and the stack |
| E-12 | Low | Business reviewer scopes are shown as "Profilereview" and "Reviewqueue" | Console, Business access |
| E-13 | Resolved by reinstalling | On 21 December the copy of the app installed the day before could not reach the local stack: no request arrived, while Safari on the same phone could. A fresh build from current main, installed over it, connected at once. The cause is not identified | Edge log; reinstall at 07:15 UTC |
| E-14 | Medium | When a reply is lost after the server has acted, the app says the action failed. A business question was stored (2xx at the server) but the phone showed "Not sent", so a person would likely send it again. Whether a retry would create a duplicate was not checked | Edge log and phone screen |
| E-15 | Low | Requesting a data export asks for the password on a screen that talks about "the deletion confirmation" | Phone, privacy settings |

Owner inputs still needed, not defects: posting a comment is refused until the comment policy values are set ("Comments
are not available yet"). With throwaway values a comment was posted and listed.

## 4. Privileged console

| Item | Result |
| --- | --- |
| Administrator and moderator sign-in with MFA; ordinary viewer refused | PASS |
| Every listed page opened in both roles | PASS except E-06; administrator-only pages refused the moderator |
| Invite a moderator, accept by emailed code, enrol, recovery codes, sign in | PASS |
| Creator invitation, business category, business registration grant | PASS |
| Assign a report, remove the video, creator appeal, restore by an administrator | PASS (appeal filed through the API) |
| Unassigned moderator refused on the report and on the appeal | PASS |
| Comment report listed | PASS; decision BLOCKED by E-05 |
| Audit list, Points review, fraud page, sign-out | PASS |
| Finance pages | Overview opens; journals, allocation runs and reconciliation say "Not available yet"; grants and periods closed |
| Creator application: approve with confirmation | PASS |
| Business: reviewer grants, profile review, verification claim and decision | PASS |
| Privacy requests: open both, approve a deletion | **FAIL** (E-09, E-10) |
| Privacy requests: approve a data export | BLOCKED by E-10 |
| Events and Advertising review decisions | BLOCKED: both areas are closed by the server |

## 5. iPhone 11 Pro Max, iOS 26.5

| Journey | Result |
| --- | --- |
| Sign-up, emailed code, sign-in, sign-out (20 Dec) | PASS |
| Wrong password (20 Dec) | PASS, "Email or password not recognised" |
| Feed, follow, like, video details (20 Dec) | PASS |
| Comments open (20 Dec) | PASS; posting refused as described in section 3 |
| Events, Advertising, notifications inbox | Closed, "This feature isn't available yet." Organizer, check-in and advertiser screens BLOCKED |
| App reaches the stack on 21 Dec, old install | **FAIL** (E-13); fixed by reinstalling |
| Sign in after reinstalling | PASS |
| Edit profile name | PASS |
| Privacy settings | PASS after one retry (the first load timed out) |
| Request a data export, with password check | PASS; wording is E-15 |
| Notification preferences | Shown as "The service timed out", while the server had answered 403 at once. Likely the same dropped link; not counted as a defect |
| Share | **FAIL** (E-11), clear "Sharing isn't available" message |
| Automatic sign-in refresh when the access token expired | PASS |
| Report a video | BLOCKED: the form timed out twice with no request arriving (dropped link) |
| Business directory, business page | PASS |
| Ask a business a question | **FAIL** as seen by the person: stored by the server, shown as "Not sent" (E-14) |
| Become a creator: invitation shown, apply, approval in the console | PASS |
| Session ends when the role changes; sign in again as a creator | PASS (by design) |
| Creator Studio, analytics | PASS |
| Lone Stars (non-cash Points) | PASS, "Lone Stars are non-cash points" |
| Creator upload and video playback | NOT RUN: no bucket or media worker |

The phone's Wi-Fi link to the Mac dropped requests several times on 21 December: the server answered in about 40 ms,
but some replies never reached the phone. Results affected only by that are BLOCKED, not FAIL.

## 6. Server-side journeys

Sent straight to the Gateway, not from the phone, so they do not replace the phone results.

| Journey | Result |
| --- | --- |
| Rename profile, save preferences, account standing | PASS |
| Change password; reset password with the emailed code | PASS |
| Report a video and see it in "my reports" | PASS |
| Share a video | **FAIL** (E-11) |
| Notifications | Closed (E-04) |
| Become a creator: apply, approval, role change, edit profile | PASS |
| Creator draft, library, delete draft, analytics, Points, restrictions, copyright | PASS |
| Upload | A signed upload address is issued; the upload itself NOT RUN (no bucket) |
| Business: register, edit, submit, verify, publish, public page | PASS |
| Business: customer question, owner reply, customer reads it | PASS |
| Business reviews, staff invitations, ownership transfer, closure | NOT RUN |
| Account deletion | **FAIL** (E-09) |
| Data export | BLOCKED by E-10 |
| Block a person | NOT RUN: no valid account to block was used |

## 7. Counts

| Area | PASS | FAIL | BLOCKED | NOT RUN |
| --- | --- | --- | --- | --- |
| Stack and recovery (section 1) | 9 | 1 | 0 | 0 |
| First-round defects D-01 to D-15 (section 2) | 11 fixed | 2 still failing | 0 | 2 partly fixed |
| Console (section 4) | 9 | 1 | 2 | 0 |
| Phone (section 5) | 14 | 3 | 2 | 1 |
| Server-side journeys (section 6) | 9 | 2 | 1 | 2 |
| Open defects (section 3) | 14 open, numbered E-01 to E-15 (E-13 resolved) | | | |

Counts are table rows, not individual checks. Rows that pass with a caveat count as PASS. Section 6 counts the
upload row as NOT RUN. The 45 smoke checks and 14 suites are counted in their own rows.

## 8. Still to do

1. Fix E-01 to E-12, E-14 and E-15, then repeat this whole test from the committed files.
2. Repeat the report and notification-preference screens on a steady Wi-Fi link.
3. Run upload, playback, Events organizer, check-in and Advertising screens once those parts are available.
