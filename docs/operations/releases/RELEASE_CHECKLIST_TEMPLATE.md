# Release checklist — vX.Y.Z+N (template)

Copy to `vX.Y.Z+N.md` for each candidate. Status uses the tracker vocabulary: PASS, FAIL, BLOCKED, NOT RUN, PARTIAL. Only PASS with an evidence link counts. **Any row that is not PASS blocks submission** (DST-R-035). Submission itself needs separate written owner authorization.

| Field | Value |
| --- | --- |
| Version (pubspec) | |
| Git commit | |
| Android AAB SHA-256 | |
| iOS archive build | |
| Prepared by / date | |
| Owner submission authorization | (link; none means NOT AUTHORIZED) |

## Google Play

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| DST-R-001 | AAB targets API 36 or the configured higher minimum | NOT RUN | |
| DST-R-002 | 16 KB page-size alignment checked; boots on a 16 KB emulator image | NOT RUN | |
| DST-R-003 | Signed with the upload key from secrets; Play App Signing enrolled; secret scan clean | NOT RUN | |
| DST-R-004 | Closed test (personal account only: 12 testers, 14 days) or organization account recorded | NOT RUN | |
| DST-R-005 | Data safety form matches [disclosure worksheet](store_disclosure_worksheet.md) and network capture | NOT RUN | |
| DST-R-006 | In-app deletion within three taps of Settings; web deletion page reachable signed out | NOT RUN | |
| DST-R-007 | Payments policy reviewed (no live payments without owner approval) | NOT RUN | |
| DST-R-008 | UGC: reporting, blocking, moderation, terms before posting (screen ids listed) | NOT RUN | |
| DST-R-009 | Content rating answers and ads declaration recorded by the owner | NOT RUN | |
| DST-R-010 | Listing: developer website, privacy policy URL, support contact | NOT RUN | |

## Apple App Store

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| DST-R-011 | Xcode privacy report of the archive attached; every listed SDK ships a manifest | NOT RUN | |
| DST-R-012 | App Privacy answers match the worksheet and the app manifest | NOT RUN | |
| DST-R-013 | Privacy policy link in App Store Connect, on sign-up and in Settings | NOT RUN | |
| DST-R-014 | In-app account deletion shows the expected duration and sends completion notice | NOT RUN | |
| DST-R-015 | UGC filtering, reporting, blocking, published contact | NOT RUN | |
| DST-R-016 | Age-restricted content gated by verified or declared age | NOT RUN | |
| DST-R-017 | App works without push; no sensitive data in pushes; marketing push opt-in | NOT RUN | |
| DST-R-018 | Ads only in main binary, age-suitable, reportable | NOT RUN | |
| DST-R-019 | Written App Review payment confirmations attached | NOT RUN | |
| DST-R-020 | Email sign-in only; no third-party sign-in added | NOT RUN | |
| DST-R-021 | TestFlight internal, then external, then phased release; APNs and API keys in CI secrets | NOT RUN | |

## Release control

| ID | Requirement | Status | Evidence |
| --- | --- | --- | --- |
| DST-R-030 | pubspec version drives both stores; build number increased | NOT RUN | |
| DST-R-031 | Staged rollout steps recorded by the owner | NOT RUN | |
| DST-R-032 | Minimum supported version enforced by the server config route | NOT RUN | |
| DST-R-033 | Remote kill switches tested for ads, payments, uploads, comments | NOT RUN | |
| DST-R-034 | Crash reporting choice (DST-D4) recorded and declared | NOT RUN | |
| DST-R-036 | Store build points only at production; staging flavour never on public tracks | NOT RUN | |
