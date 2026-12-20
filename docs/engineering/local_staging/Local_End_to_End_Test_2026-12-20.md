# Local end-to-end test after the first fixes, 20 December 2026

**Status: INCOMPLETE.** The stack, suites and console parts ran. The remaining phone journeys were NOT RUN because the
run was cut short. Engineering evidence from one laptop, not staging, capacity or production acceptance. Nothing was
fixed or worked around in the repository. Follows the [first control test](Local_Control_Test_2026-12-20.md).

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
| Events and Advertising review decisions, privacy request review | NOT RUN |

## 5. iPhone 11 Pro Max, iOS 26.5

| Journey | Result |
| --- | --- |
| Sign-up, emailed code, sign-in, sign-out | PASS |
| Wrong password | PASS, "Email or password not recognised" |
| Feed, follow, like, video details | PASS |
| Comments open | PASS; posting refused as described in section 3 |
| Events and Advertising | Closed, "This feature isn't available yet." Organizer, check-in and advertiser screens BLOCKED |
| Profile edit, settings, share, report, Business, become a creator, Points screen, notifications | NOT RUN in this round: the run was cut short |
| Creator upload and video playback | NOT RUN: no bucket or media worker |

## 6. Still to do

Run the NOT RUN phone journeys above. The creator invitation, food category and business registration grant for the phone
test account are already in place on the local stack.
