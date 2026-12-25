# Local retest after the fixes, 21 to 25 December 2026

**Status: IN PROGRESS. The server-side and console parts are complete; the phone part is open.** Engineering
evidence from one laptop, not staging, capacity or production acceptance. Nothing was fixed or worked around in the
repository: every result below is from the committed files on `main` at `e925ef5e` (PR 498, which includes PRs 488 to
497). It follows the [end-to-end test of 20 December](Local_End_to_End_Test_2026-12-20.md).

## How it was run

- A fresh Docker Desktop single-node Swarm: the old local stack, its data, secrets and images were removed first.
- Images were built from `main`. 153 throwaway Swarm secrets were generated with the committed `production_secrets.py`.
- The committed renderer, validator and migration tool were used unchanged.
- Laptop-only differences:
  - one node with no placement;
  - no media worker or R2 proxy;
  - one Gunicorn worker per API;
  - local mail capture;
  - a TLS listener in place of Cloudflare.
  - Unlike 20 December, all three committed broker members ran, with the broker configuration unchanged.
- The stack inputs added by PRs 488 to 498 were given clearly labelled local test values:
  - broker timeouts of 10 s;
  - app versions `0.1.0`;
  - the iOS app id of the local signing team;
  - an export window of one day;
  - comment and photo policy versions `local_test_comment_v0` and `local_test_photo_v0`.

  None of these is an owner decision.
- The run paused from 21 December 21:39 UTC to 25 December, when Docker Desktop had stopped. The stack came back
  after Docker restarted, and the smoke checks passed again before the phone part.

## 1. Counts

| Area | Result |
| --- | --- |
| Offline validation of the committed stack | PASS: 44 services, 1 data relay, 12 ordered migration jobs |
| Migrations, console included | 12 of 12 PASS |
| First deployment | All 40 laptop processes started unaided within 47 s; with the three broker members added, 42 |
| Broker cluster (E-01) | PASS: the three committed members formed one cluster within 33 s |
| Smoke checks | 45 of 45 PASS (21 Dec). On 25 Dec, 43 of 45 on the first run (watch session refused, as on 20 Dec), then 45 of 45 |
| PostgreSQL and RabbitMQ suites | 14 of 14 PASS. Two (`verify_staging_runtime`, `verify_erasure_pipeline_broker`) failed in the full run while the laptop was swapping, then passed alone with more memory |
| Restore drill, committed script (E-02) | PASS: restored to the target time in 9 s; INFO rows recorded as evidence |
| Database outage of 4 minutes | PASS: Gateway ready and every process back 36 s after the database returned |
| Console crawl, administrator and moderator | No server error on any page |
| Account deletion approved in the console (E-09) | **FAIL**: 3 of 9 services confirm; the deletion never completes |
| Data export approved in the console (E-10) | **FAIL**: approval works; the export never becomes ready |

## 2. Defects from 20 December

| ID | State now | Evidence |
| --- | --- | --- |
| E-01 | FIXED | Three members clustered in 33 s; Points arrive through the broker |
| E-02 | FIXED | Drill evidence PASS; the restored copy holds only the row written before the target time |
| E-03 | FIXED | With the console scaled to zero, the edge health check took 0 to 1 s (10 s before), and 30 of 30 API readiness probes succeeded |
| E-04 | PARTLY FIXED | Engagement now holds its outbound key and peers file, and the validator states which peers each file must list. Delivering a notification was NOT RUN: switching notifications on also needs Identity's peers file to list Engagement. The local files I generated did not, so Identity refused to start, as designed, and the switch was turned off again |
| E-05 | FIXED, with a new defect | With a well-formed version, the comment queue no longer says the policy version is missing. Opening a report fails (E-17) |
| E-06 | FIXED | An unassigned moderator gets "Access denied" (403) on comment appeals, not a 503 |
| E-07 | FIXED | Closed Finance and photo pages say "This feature isn't available yet" |
| E-08 | FIXED | The set-up page links to "Open your setup key", which shows the key as text |
| E-09 | **STILL FAILING** | See section 3 |
| E-10 | PARTLY FIXED | The privacy page lists all nine services and stays usable after approvals. The export never becomes ready, for the same causes as E-09 |
| E-11 | FIXED (server) | A share link is issued and the iOS association file is served. Phone check in section 5 |
| E-12 | FIXED | Scopes read "Profile review" and "Review queue" |
| E-13 | See section 5 | |
| E-14 | See section 5 | |
| E-15 | See section 5 | |

## 3. Open defects

| ID | Severity | Defect | Evidence |
| --- | --- | --- | --- |
| E-09 | Critical | An approved deletion never completes. Finance, Events and Advertising confirm within seconds. The other six never confirm, and the export (E-10) waits on the same six | Erasure jobs: still 3 of 9 confirmed four days later (25 Dec); no export ready |
| E-09a | Critical | Identity refuses Engagement's confirmation and export part. Both are dead-lettered as `UnverifiedEvent` | Identity consumer dead-letter lines; the event ids match Engagement's outbox |
| E-09b | Critical | Business and Creators publish their confirmation and export part. The outbox marks them sent, the broker logs no refusal and the Identity queue is empty, but they never reach Identity's inbox and are not dead-lettered | Outbox rows with publish times; Identity inbox has only Finance, Events and Advertising |
| E-09c | Critical | Points writes its replies but never sends them: the production stack has no Points dispatcher | Points outbox rows unpublished; no `points-dispatch` service |
| E-09d | Follows | Moderation and Content are asked only after Creators confirms, so they are never asked | Identity outbox has no request for them |
| E-16 | Low | The stack validator accepts a comment or photo policy version the console cannot use (capitals or hyphens). The console then says the version is "not configured" rather than malformed | First deployment with `LOCAL-TEST-comment-v0` |
| E-17 | High | Every comment report page shows "Something went wrong" (503). The Gateway now adds an `own` field to the comment, and the console's strict check of the comment context does not allow it | Gateway 200 on `comment-context`, console 503 on the same request |

Things that were my harness mistakes, not defects:
- The first migration attempt ran before I had prepared the database.
- One rollout used capability lists that weren't sorted. The validator had refused them, and Swarm rolled back.
- The first policy versions were malformed.

## 4. Console

| Journey | Result |
| --- | --- |
| Administrator and moderator sign-in with MFA | PASS |
| Every console page, both roles | PASS: no server error. Closed features worded plainly |
| Comment configuration, comment posted and reported | PASS |
| Open a comment report | **FAIL** (E-17) |
| Moderator invitation: email, acceptance, setup key as text | PASS |
| Privacy requests: review, approve deletion, approve export | PASS |
| Deleted account can no longer sign in | PASS |
| Deletion completes; export becomes ready | **FAIL** (E-09, E-10) |
| Share link from the API; iOS association file | PASS |

## 5. Phone

To be completed.

## 6. Still to do

1. The phone journeys (section 5).
2. Fix E-09 (a to d), E-17 and E-16, then repeat the deletion and export approvals.
3. Deliver a notification end to end once Identity's peers file for notifications is prepared (E-04).
