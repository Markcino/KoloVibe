# Claims-to-evidence register

**Status: DRAFT for owner review (issue #385). Checked against `origin/main` at `f6a43c2` on 3 December 2026; re-checked against `f2983a8` on 13 December 2026 for DEC-P2-27 and DEC-P2-28 (new rows C-42 to C-47, updated C-15, C-18, C-24, C-30 to C-32).** Every product statement in the `docs/commercial/` drafts carries a claim ID from this register. Copy can use a claim only when the claim's **Copy rule** allows it. This register does not record acceptance testing. A claim is not evidence that the feature works in production.

## 1. How to read this register

**Release gate (applies to every row).** KoloVibe has not been released. Production is NO-GO ([tracker](../governance/PHASE_EXECUTION_TRACKER.md)), and the app is not on Google Play or the App Store (FP-MB-02). Store submission waits for the Phase 11 go/no-go (#168), legal sign-off (#165) and distribution controls (#166). So **no external copy may be published until the owner approves its release.** Before publication, every claim used in the copy must also be enabled and accepted in the build being released. "Built on `main`" means the code is merged. It does not mean the feature is deployed, accepted or available.

| Status | Meaning | Copy rule |
| --- | --- | --- |
| **BUILT — staging** | Merged on `main` and listed in the [feature traceability matrix](../governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv) as deployed to AWS staging in v0.542.1 | May appear in launch drafts. Confirm it at release |
| **BUILT — not deployed** | Merged on `main`, but not deployed, or behind a closed capability flag (`BUSINESS_ENABLED`, `EVENTS_ENABLED`, `KOLOVIBE_EVENTS_ENABLED` and similar) | Drafts must say "PUBLISH ONLY WHEN ENABLED". Do not claim it until the flag is open in a released build |
| **NOT YET AVAILABLE — do not claim** | Not built, built only in sandbox or backend with no user path, or blocked by an owner, legal or provider gate | Must not appear as available. Copy may say only that it is "not available" |
| **EXCLUDED** | Out of scope by owner decision | Never claim |

The evidence column gives the merged PR and its merge commit on `main`. Where a feature predates the PR series, it gives the first commit on `main` that added the user path. Short commit IDs are used on purpose, because the secret scan flags long hexadecimal strings.

## 2. Register

### Watching and engagement

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-01 | Watch original short videos in a Home feed, a Following feed, Explore and trending | FP-EN-01; `apps/mobile/lib/features/home` (`4a96d1d`), Explore "Latest original" (`5eb5163`) | BUILT — staging | Do not say "personalized" or "algorithm learns you". No ranking claim was verified |
| C-02 | Search for creators | FP-EN-01, FP-CR-02; creator search screen (`df574a4`) | BUILT — staging | Searching their own library is a creator-only feature (C-08) |
| C-03 | Like videos and follow creators | FP-EN-02; `apps/mobile/lib/features/engagement` (`7ed8815`) | BUILT — staging | — |
| C-04 | Share a video link. It opens in the app, or sends people to the store if they do not have it | FP-EN-02; PR #257 (`b1ac5bd`) | BUILT — staging | The store fallback works only after store listings exist (C-40) |
| C-05 | The app tells you when your connection is slow, and you can retry or keep waiting | FP-CT-02; PR #115 (`2184cc0`); `slow_connection_sheet.dart` (`5eb5163`) | BUILT — staging | **Do not** claim data saving, low-data mode or adaptive quality. The app itself says "This release plays one video quality" (C-33) |

### Creating

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-06 | Upload a video from your phone's gallery. KoloVibe processes it for playback | FP-CT-01; `services/content/service/media_encoding.py`; PR #122 (`78b28cf`); PR #206 (`278df8c`) | BUILT — staging | **No in-app camera** (C-34). The limits are code constants: up to 300 seconds (`MAX_DURATION`) and 50 MB (`MAX_BYTES`), output at most 720p. Mark "[verify at release]" wherever a limit is quoted |
| C-07 | Choose a cover image for your video | FP-CT-03; PR #234 (`c926125`), PR #264 (`aa5a3f4`) | BUILT — staging | — |
| C-08 | Creator Studio: manage and search your own video library, and see your video analytics | FP-CT-06, FP-CT-07; PR #211 (`199a98b`); `live_analytics_screen.dart` (`7ed8815`) | BUILT — staging | Name only the metrics shown in the build. Do not promise audience demographics |
| C-09 | Apply or be invited to become a creator | FP-CR-01; PR #185 (`517f9c6`), PR #220 (`8053fc4`) | BUILT — staging | Eligibility rules belong to the owner. Do not promise approval or a deadline |
| C-10 | Confirm that you own the rights before you upload | FP-CT-05; PR #132 (`4c860d4`) | BUILT — staging | The copyright policy text is pending legal review (#165). Do not describe legal protection |
| C-11 | Changes to a published video's title, description or tags are reviewed before they show. The approved version stays live | FP-CT-04, Decision A; PR #246 (`4a6008c`), PR #247 (`66f1b79`) | BUILT — staging | — |

### Safety, moderation and copyright

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-12 | Uploads pass automated safety and copyright checks, and some go to human review before anyone else can see them | PR #130 (`20950e6`), PR #122 (`78b28cf`) | BUILT — staging | Do not say "every video is reviewed by a person" or "100% safe" |
| C-13 | Report a video for spam, harassment, copyright, harmful content or another reason | FP-MD-01; reasons in `services/moderation/service/workflow.py`; reporting journey (`014756d`) | BUILT — staging | Moderation response times are not approved (#167). Do not promise a time |
| C-14 | See your account standing, and appeal a moderation decision | FP-MD-01, FP-MD-02; PR #250 (`f8d8136`), PR #252 (`74d33a2`) | BUILT — staging | — |
| C-15 | Rights holders can make copyright claims, and creators can dispute them | FP-CT-05, Decision E; PR #254 (`23fdcbc`), PR #255; in-app workflow and operator runbook finished in PR #430 (`cceeb54`) | BUILT — staging (Partial: the policy text is open, and the PR #430 additions are not verified on staging) | Use "you can report a copyright concern". The policy itself is pending legal review |

### Account, privacy and legal

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-16 | Sign up with email, verify the address, reset your password | FP-ID-01, FP-ID-02 | BUILT — staging | Avoid "bank-level security" and similar superlatives |
| C-17 | See where you are signed in, and sign out other sessions | FP-ID-04; `account_sessions_screen.dart` (`df574a4`) | BUILT — staging | — |
| C-18 | Read the terms and privacy notice before you sign up. Marketing messages are a separate, optional choice | FP-ID-06, Decision B; PR #243 (`fc63591`) | BUILT — staging (Partial) | The legal texts are marked "pending legal review" (#165). Do not call them final. Marketing is opt-in only, and KoloVibe sends no SMS (DEC-P2-27 O10); copy may say "no marketing unless you opt in" but must not mention SMS offers |
| C-19 | Ask for your account to be deleted from inside the app | FP-PV-01, FP-PV-02; PR #259 (`3cec7a3`), PR #260 (`ea03c1e`), PR #267 (`bf2efe2`) | BUILT — not deployed (erasure consumers run at zero replicas on staging) | **Do not quote deletion timings.** DEC-P2-18 values are `production_enforcement: false` and wait for legal review (#136). The deletion web page's email address is a placeholder |
| C-20 | Download a copy of your data | FP-PV-03; PR #297 (`8f5da7f`), PR #298 (`e83c9a6`), PR #299 (`37c5a44`) | BUILT — not deployed | The export window and retention values are open (#136, #152) |
| C-21 | Choose your notification and marketing preferences in Settings | FP-ID-09 | BUILT — staging | This is preferences only. Push delivery is not available until C-30 is enabled |

### Points

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-22 | Lone Stars: non-cash recognition points for creators | FP-PT-01; `live_points_screen.dart` (`def8ccd`) | **NOT YET AVAILABLE — do not claim** | The general-release points rules are open (#137), and staging is Defective (D13-001). When it is enabled, Lone Stars may **never** be described as money, earnings, cash, redeemable or "paid to watch" |

### Business, Events, Advertising and Finance

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-23 | Find local businesses, see their hours and details, send an inquiry and leave a review | FP-BZ-03 to FP-BZ-05; PR #219 (`5e7eda7`), PR #225 (`fa6fd3f`), PR #226 (`e9bb068`) | BUILT — not deployed (`BUSINESS_ENABLED` closed; not in the release manifest) | PUBLISH ONLY WHEN ENABLED |
| C-24 | Business owners can register, get verified, manage their profile and staff, and answer inquiries in the app | FP-BZ-01, FP-BZ-02, FP-BZ-04; PR #219, PR #224 (`c614976`), PR #225, PR #226 | BUILT — not deployed | PUBLISH ONLY WHEN ENABLED. The evidence checklist and categories are owner values. Ownership transfer and closure under DEC-P2-27 O9 are built in PR #431 (`d3a797d`); contact change (FP-BZ-06) is partly built (PR #240 `00f94b3`, PR #245). No outward links in the first release |
| C-25 | Discover events, see ticket types and reserve tickets | FP-EV-02, FP-EV-03; PR #367 (`3da8a12`), PR #368 (`46d8630`), PR #370 (`60fd9f5`), mobile PR #380 (`f6a43c2`) | BUILT — not deployed (`KOLOVIBE_EVENTS_ENABLED` and the server capabilities are closed) | PUBLISH ONLY WHEN ENABLED. **Reserving is not buying.** The app says payment is not available yet |
| C-26 | Buy event tickets in the app, or pay with mobile money | PR #371 (`62b0ed1`) is a sandbox simulator only. No provider is selected ([assessment](../architecture/finance/FIN-Liberia_Provider_Assessment.md)) | **NOT YET AVAILABLE — do not claim** | Do not name MTN MoMo, Orange Money or a bank as a payment option |
| C-27 | QR tickets and check-in at the door | PR #379 (`2fb4c82`), backend only. There are no attendee ticket screens or organizer scanner in Flutter | **NOT YET AVAILABLE — do not claim** | — |
| C-28 | Organizers create, publish and manage events in the app | Backend PR #351 (`8fd3d0a`), PR #360 (`87b399a`), PR #364 (`9a6b4d4`), PR #365 (`2e5f6fa`), PR #366 (`7769703`). No organizer Flutter screens (#324) | **NOT YET AVAILABLE — do not claim** | — |
| C-29 | Advertise on KoloVibe, or sponsor creators or content | Backend PR #357 (`e949396`, which brought #353 to `main`), PR #362 (`2c71811`), PR #378 (`e9ed029`). Live advertising is not authorized | **NOT YET AVAILABLE — do not claim** | No prices, rate cards, reach or audience estimates. There is no self-serve purchase, by design (staff-mediated invoicing, store and legal confirmation pending) |
| C-30 | Push notifications | PR #352 (`ea2eeee`) dispatcher; PR #429 (`50f4c68`) app registration from M-423 and M-424 behind the closed Notifications flag (FCM, iOS through APNs, DEC-P2-27 O10). FCM and APNs credentials are not configured | **NOT YET AVAILABLE — do not claim** | When enabled: "turn on notifications if you want them". Never imply notifications are on by default |
| C-31 | An in-app notification inbox | PR #352 and PR #361 (`95aac3e`) backend; Flutter inbox behind a closed flag (`05a6727`) | BUILT — not deployed | PUBLISH ONLY WHEN ENABLED |
| C-32 | Comment on videos, reply, report comments, and (creators) turn comments off, hold words and block accounts | PR #358 (`39ca386`) backend; PR #426 (`9ec79c5`) screens M-400 to M-408 behind the closed `KOLOVIBE_COMMENTS_ENABLED` flag; moderation console PR #424 (`390b092`) | BUILT — not deployed | PUBLISH ONLY WHEN ENABLED. Comments are part of the core release (O1) but stay off until the flag opens |
| C-35 | Earn money, revenue share or creator payouts | Finance sandbox ledger PR #363 (`bb410b1`). Revenue records and pool engine PR #377 (`ebdab67`) are slice 1 only. Payouts are not built. Live money is not authorized | **NOT YET AVAILABLE — do not claim** | Never say "get paid", "monetize", "earn", "cash out" or a percentage. The 40% creator share in the provisional policy is a sandbox default, not a commercial term |
| C-36 | Google ads in the app | FP-GA-01 is not built. Test mode only once it is built | **NOT YET AVAILABLE — do not claim** | The store "contains ads" declaration changes only when ads ship (DST-R-009) |

### Not built, excluded and distribution

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-33 | Data-saver mode, choice of video quality, offline downloads | Not built. One rendition only (`media_encoding.py`) | **NOT YET AVAILABLE — do not claim** | — |
| C-34 | Record videos with an in-app camera, filters or effects | Not built. The iOS usage strings are photo library only (FP-DST) | **NOT YET AVAILABLE — do not claim** | — |
| C-37 | Live streaming | FP-X-01 | **EXCLUDED** | Never claim. Do not tease it as "coming soon" |
| C-38 | A KoloVibe website or web app for users | FP-X-02. Only the static policy and deletion pages are allowed, and they are not yet hosted | **EXCLUDED** | Copy points people to the app stores only. The terms, privacy and deletion pages are the only public web links |
| C-39 | Free to download and use | PRD v0.2 section 1 vision ("free-to-use platform"). There are no consumer purchases on `main` | Positioning; owner confirmation required | **[OWNER INPUT REQUIRED]** before use. Google Play forbids price or promotion words in the title, icon and developer name |
| C-40 | Available on Google Play and the App Store | PR #350 (`138f4fb`) is release configuration only. Release signing is unconfigured. No submission has been made | **NOT YET AVAILABLE — do not claim** | Use "coming to Android and iPhone" only after the owner approves a launch date |
| C-41 | Built for Liberian creators and audiences | PRD v0.2 product vision ("helps Liberian creators distribute original entertainment"). Liberian content language in the app (Lone Stars, MTN and Orange guidance in `slow_connection_sheet.dart`) | Positioning | Positioning only. Do not claim "only Liberian content", "made in Liberia" (unconfirmed) or "Liberia's first, biggest or #1" |

### Added 13 December 2026 (DEC-P2-27, DEC-P2-28)

| ID | Claim, as copy may phrase it | Evidence on `main` | Status | Limits and wording rules |
| --- | --- | --- | --- | --- |
| C-42 | KoloVibe is for people aged 18 and over. You confirm your date of birth when you sign up, and KoloVibe does not keep it | DEC-P2-27 O12; PR #425 (`bb93378`): Identity refuses under-18 registrations and stores only the check time and minimum age | BUILT — not deployed (staging deployment not verified in this review) | The **audience rule** "for people aged 18 and over" may be used in every listing and post, because it is an owner decision, not a feature claim. "We don't keep your date of birth" only after the release build is checked. Never say "age verified" or "ID checked" |
| C-43 | Profile photos are checked and reviewed by a moderator before anyone else sees them | DEC-P2-28 D-10; PRs #437 (`c639c35`), #439 (`15c2385`), #440 (`e073f07`), #441 (`d89a4ff`), #442 (`f2983a8`); ClamAV in PR #432 (`1c994ea`) | **NOT YET AVAILABLE — do not claim** | The app screens and the staging capability are not verified. Until then the app shows initial-letter avatars |
| C-44 | Recent searches stay on your phone for 14 days, are never sent to KoloVibe, and you can clear them | DEC-P2-28 D-5; `apps/mobile/lib/features/discovery/search_history.dart` and `apps/mobile/test/search_history_test.dart` (on `main` since `e9ed029`); [specification](../privacy/recent-searches.md) | BUILT — not deployed (staging deployment not verified in this review) | Use the specification's wording only: "Recent searches stay on your phone, are kept for 14 days, and can be cleared." |
| C-45 | Play counts are visible only to the creator, in Creator Studio | DEC-P2-28 D-9 ("accepted as built") | BUILT — not deployed (re-check at release) | Do not quote play counts or "most viewed" lists publicly. Do not imply rankings |
| C-46 | Points are never money | DEC-P2-27 O11 (allocation basis is finalized qualified views, never Points); [monetization terms](../legal/monetization-terms.md) | Policy statement | May be used to answer "does KoloVibe pay?" questions. Never pair it with any earning claim (C-35) |
| C-47 | If ads come to KoloVibe, they will be opt-in for each purpose, based on context only, with no advertising ID | DEC-P2-27 O4, O5, O6 | **NOT YET AVAILABLE — do not claim** | Use only in a privacy FAQ answer that says ads are not live. Do not promise a date |

## 3. Banned phrasings

These phrasings are banned in every draft, whatever the status of the claim.

- Any statement that points, views or watching earn money, or that viewers are paid to watch or click ads. PRD section 1 says the platform does not pay viewers to click or watch Google ads.
- Rankings and superlatives, such as "#1", "best", "biggest" or "first". They are unverified, and Google Play metadata policy forbids performance and ranking claims.
- "Safe for kids", "family friendly" or any wording that appeals to children. KoloVibe is for people aged 18 and over (O12, C-42). The only permitted age wording is the audience rule in C-42.
- Response-time or resolution-time promises. Support and moderation service levels are not approved (#163, #167).
- Named partners, testimonials or creator quotes that have not been collected with written consent. Google Play forbids anonymous testimonials.
- Any user statistic about KoloVibe itself, such as downloads, creators or views. None exist yet.

## 4. Maintenance

The owner of this register is the `chief-marketing-officer` role. Before any release copy is approved:

- re-run this check against the release commit;
- change a status only with a merged PR and its deployment or acceptance evidence;
- record the date.

A new claim needs a new row before it appears in copy.
