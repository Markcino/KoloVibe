# Local retest of main after PRs 500 to 502, 25 December 2026

**Status: COMPLETE, with one item waiting on the owner (email receipt).** Engineering evidence from one laptop, not
staging, capacity or production acceptance. Nothing in the repository was fixed or worked around. Every result is from
the committed files on `main` at `c00f7738` (PRs 500, 501 and 502 merged). It follows the
[retest of 21 to 25 December](Local_Retest_2026-12-21.md).

## How it was run

- A fresh single-node Swarm: the previous local stack, its data and its secrets were removed first.
- Images were built from `main`: services, console and the media worker (with the minimal FFmpeg).
- Inputs:
  - The same laptop inputs as the earlier retests.
  - R2 was the owner's named **staging** bucket, with credentials read from the owner's `.env`. No value is in this
    report.
  - Mail went through the owner's own SMTP server, as described under "Mail".
- Laptop-only differences:
  - one node with no placement, and one Gunicorn worker per API;
  - a TLS listener in place of Cloudflare.
  - The R2 egress proxy runs a stand-in Squid image (`ubuntu/squid`), because the reviewed image is not available
    here. That image cannot write its pid file as user 13 on the stack's tmpfs, so a laptop copy of the rendered Squid
    configuration sets `pid_filename none`. `docker stack deploy` ignored a tmpfs mode set in the stack file.
- Mail: in two phases, so no real email went to a made-up address.
  - For the bulk tests, the Identity processes were pointed at the local mail capture.
  - For the email checks they were pointed back at the owner's SMTP server. Real email went only to the sender address
    those settings name, the owner's own.
- Object storage: Content's object keys are fixed in code (`originals/`, `playback/`, `posters/` followed by a new id),
  so no test-only prefix was possible. The test created three objects, all deleted afterwards and checked gone.
- An earlier attempt, before the redeploy, failed while the media image was compiling: the broker members and the
  database relay were starved of CPU. That is laptop load, not a defect.

## 1. Counts

| Area | Result |
| --- | --- |
| Offline validation | PASS: 45 services; all 9 services in the erasure and export round trip |
| Migrations, console included | 12 of 12 PASS (101 s) |
| First deployment | 44 of 45 processes unaided; the R2 proxy needed the laptop stand-in change above, then 45 of 45 |
| Smoke checks | 45 of 45 PASS |
| Account deletion approved in the console (E-09) | **PASS**: all 9 services confirmed, Content included; completed in 96 s |
| Data export approved in the console (E-10) | **PASS**: ready in 96 s, shown as "Export ready" with its expiry |
| Video upload and playback through the staging bucket | **PASS**, see section 2 |
| Comment report page and decision (E-17) | **PASS** |
| Malformed policy version refused by the validator (E-16) | **PASS** |
| Real email | Verification and reset emails sent; receipt NOT YET CONFIRMED by the owner. Registration showed a 503 (E-18) |

## 2. Video, end to end

| Step | Result |
| --- | --- |
| Creator upload eligibility, draft, signed upload address | PASS |
| Upload of a 6,477-byte test MP4 straight to the staging bucket | PASS |
| Completion: Content checks the stored object in R2 | PASS |
| Media worker processing with FFmpeg | PASS: "processing", then "review" |
| Moderator decision "Publish" in the console | PASS, recorded and audited |
| Creator publish; viewer receives a signed playback address | PASS |
| Processed file downloads from the bucket | PASS: 6,182 bytes, `video/mp4` |
| Test objects removed | PASS: 3 deleted, none left |

## 3. Defects

| ID | State | Evidence |
| --- | --- | --- |
| E-09 | FIXED | 9 of 9 erasure jobs confirmed; the request shows "Completed"; the deleted account cannot sign in |
| E-10 | FIXED | The export became ready |
| E-16 | FIXED | The validator refuses `LOCAL-TEST-comment-v0` and says why |
| E-17 | FIXED | The comment report page opens; a "Hide" decision is recorded and audited |
| E-18 | **NEW, High** | Registering with a real SMTP server: Identity sends the verification email during the request, which took 5.3 s and then returned 201. The Gateway stops waiting after 5 s and answers 503 "Identity unavailable", so the person is told it failed while their account exists and the email is on its way. Same family as E-14 |

Observation, for product review: after "Hide pending further review", other people no longer see the comment, but its
author still sees it marked "published", and its stored state stays "published".

## 4. Still to do

1. The owner confirms both test emails arrived. Finish the email verification check with the code.
2. Fix E-18. Then repeat registration against the real SMTP server.
3. Repeat the R2 proxy with the reviewed Squid image, which also settles whether its tmpfs mounts need a mode.
