# Growth and retention metric definitions

**Status: DRAFT for owner review (#385), written from the `digital-marketing-specialist` perspective.** This file defines the metrics and how each would be measured. It sets no targets. Targets are **[OWNER INPUT REQUIRED]** after a baseline is measured (PRD v0.2 section 3: "Baseline to be measured in pilot").

The measurement status is checked against `main` at `f6a43c2`:

| Status | Meaning |
| --- | --- |
| **Source exists** | The data is recorded by a service on `main`. Only a privacy-reviewed aggregate query or report is missing |
| **Needs instrumentation** | Engineering work is needed. It goes to the orchestrator as a candidate issue. This file does not build it |
| **External console** | Measured in Google Play Console or App Store Connect after release |

## 1. Measurement rules

1. **First-party, aggregate only.** No third-party analytics SDK, advertising identifier or tracking pixel is added for marketing. The app keeps its existing no-IDFA configuration, and any new SDK changes the Data safety and privacy manifest answers (DST-R-005, DST-R-011).
2. **Owning service computes.** Each metric is computed from the data of the service that owns it. Engagement owns watch sessions, Content owns videos, Identity owns accounts, and so on. No service joins another service's tables (mandate section 3).
3. **Report counts, not people.** Reports show cohorts of at least {k — OWNER/PRIVACY INPUT} accounts, so that no individual can be singled out.
4. **Exclude internal accounts.** Staff, test and moderator accounts are left out of every metric.
5. **Respect deletion.** Deleted accounts leave the metrics according to the Decision C erasure rules.
6. **Use only qualified views.** "Views" always means the server-side qualified view (FP-EN-03). Self-views never count (PR #208).

## 2. Definitions

### Audience

| ID | Metric | Definition and formula | Data source | Status |
| --- | --- | --- | --- | --- |
| M-01 | Installs | First-time installs per day | Play Console, App Store Connect | External console, after C-40 |
| M-02 | Sign-up conversion | Verified accounts ÷ installs, per week | Identity (verified accounts) and store installs | Source exists for accounts; installs are external |
| M-03 | Weekly active viewers (WAV) | Distinct accounts with at least one watch session in an ISO week | Engagement watch sessions (FP-EN-03) | Needs instrumentation (aggregate job) |
| M-04 | Qualified views per WAV | Qualified views ÷ WAV, per week | Engagement qualified views | Source exists; aggregate needs instrumentation |

### Creators

| ID | Metric | Definition and formula | Data source | Status |
| --- | --- | --- | --- | --- |
| M-05 | Creator activation rate | Approved creators who publish at least one video within 14 days of approval ÷ approved creators in the cohort | Creators (approval), Content (publication) | Source exists; cross-service aggregate needs instrumentation through events or reports, not table joins |
| M-06 | Time to first publish | Median time from creator approval to first publication | Same as M-05 | Same |
| M-07 | Active creators | Creators who publish at least one video in a 30-day window | Content | Source exists |
| M-08 | Creator 30-day retention | Creators active in month N who are also active in month N+1 | Content | Source exists |
| M-09 | Upload success rate | Uploads that reach "published" or "in review" ÷ upload intents | Content media pipeline | Source exists |
| M-10 | Review rejection rate | Uploads rejected at pre-screen or review ÷ uploads reviewed | Content and Moderation | Source exists |

### Retention

| ID | Metric | Definition and formula | Data source | Status |
| --- | --- | --- | --- | --- |
| R-01 | D1, D7 and D30 viewer retention | Of the accounts verified on day 0, the share with a watch session on day 1, day 7 and day 30 | Identity (verification date), Engagement | Needs instrumentation |
| R-02 | Weekly viewer retention | WAV in week N who are also active in week N+1 | Engagement | Needs instrumentation |
| R-03 | Follow depth | Median number of creators followed by accounts active in the period | Engagement follows | Source exists |
| R-04 | Share rate | Shares ÷ qualified views | Engagement shares | Source exists |
| R-05 | Account deletion requests | Deletion requests per 1,000 verified accounts per month. This is a churn signal, never a target to push down | Identity privacy requests | Source exists |

### Quality and trust

| ID | Metric | Definition and formula | Data source | Status |
| --- | --- | --- | --- | --- |
| Q-01 | Playback success rate | Successful playback starts ÷ playback attempts (PRD "Viewer experience") | Client playback events | Needs instrumentation and a privacy review. The service-level target needs approval |
| Q-02 | Report-to-decision time | Median time from report to moderation disposition (PRD "Moderation") | Moderation | Source exists. The target is pending (#167) |
| Q-03 | Appeal overturn rate | Appeals upheld ÷ appeals decided | Moderation | Source exists |
| Q-04 | Support contact rate | Support cases per 1,000 WAV, by taxonomy code | Support tool (not chosen) | Needs a support tool (#163) |

### Later stages

| ID | Metric | Definition and formula | Data source | Status |
| --- | --- | --- | --- | --- |
| M-11 | Business verification completion | Verified businesses ÷ businesses that started registration | Business | Source exists (S3) |
| M-12 | Time to verified profile | Median time from registration to approval | Business | Source exists (S3) |
| M-13 | Inquiry response rate | Inquiries with a business reply within {window — OWNER INPUT} ÷ inquiries | Business | Source exists (S3) |
| M-14 | Published events | Events published per month | Events | Source exists (S4) |
| M-15 | Reservation-to-order rate | Orders ÷ reservations. Paid conversion is measurable only after C-26 | Events, Finance | Partial (S4) |
| M-16 | Organizer repeat rate | Organizers who publish a second event within 90 days | Events | Source exists (S4) |
| M-17 | Advertiser approval rate | Approved campaigns ÷ submitted campaigns | Advertising | Source exists (S5) |
| M-18 | Repeat advertiser rate | Advertisers with a second campaign within 90 days | Advertising, Finance | S5 |

### Unit economics

These metrics are inputs to the [financial framework](09_Financial_Sustainability_Framework.md).

| ID | Metric | Definition and formula | Data source | Status |
| --- | --- | --- | --- | --- |
| U-01 | Cost per WAV | Production infrastructure cost for the month ÷ average WAV | Finance or the owner's cost records, and M-03 | Needs actual cost data |
| U-02 | Cost per delivered minute | Media storage, processing and delivery cost ÷ minutes watched (PRD "Cost discipline") | R2 and infrastructure bills, Engagement watch time | Needs instrumentation and cost data |
| U-03 | Customer acquisition cost (CAC) | Approved marketing spend in the period ÷ new verified accounts (or new active creators) attributed to the period | Owner spend records, Identity | Needs spend data. Attribution is by period only, with no user-level tracking |

## 3. North-star candidate

**Weekly qualified views from active creators' original videos (M-04 × WAV).** This measures whether original content is actually being watched, and it cannot be inflated by self-views. **[OWNER INPUT REQUIRED]:** choose the north star.

## 4. Reporting

- **Weekly report:** M-01 to M-10, R-02, R-04, Q-02 and Q-04, as aggregates only, during pilot and launch.
- **Monthly report:** R-01, R-03, R-05, Q-01, Q-03 and U-01 to U-03.
- **Owner and access:** the reports go to the owner and the product manager **[OWNER INPUT REQUIRED]**. Distribution is internal only, and no KoloVibe metric is published externally without owner approval (claims register section 3).

## 5. Candidate engineering follow-ups (for the orchestrator; not created here)

1. An aggregate weekly-activity job in Engagement (M-03, R-01, R-02), with a privacy review.
2. Privacy-reviewed client playback success events (Q-01).
3. A cross-service creator activation report built from published events, not database joins (M-05, M-06).
4. Console pages for the reports, administrator-only.
