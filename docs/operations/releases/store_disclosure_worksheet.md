# Store disclosure worksheet (DST-R-005, DST-R-012)

**Status: development draft, 2 December 2026. Not reviewed against a network capture; not legal advice; not submitted.** FP-DST section 6 requires this worksheet to match the data inventory (ADR-020) and the SDK list, and to be regenerated whenever an SDK is added or upgraded. The owner and the legal review (#165) confirm it before any store form is filled.

## Data the app's own features send to KoloVibe services

All items are linked to the account, used for app functionality, not used for tracking, and not sold or shared with third parties for advertising. They are declared in `apps/mobile/ios/Runner/PrivacyInfo.xcprivacy`.

| Apple data type | Google Play data type | Feature (traceability row) | Source in the app |
| --- | --- | --- | --- |
| Email Address | Personal info: Email address | Registration and sign-in (FP-ID-01) | `features/account/live_account_repository.dart` |
| Name | Personal info: Name | Display name at registration and profile (FP-ID-01, FP-CR-02) | same |
| User ID | Personal info: User IDs | Account and session (FP-ID-01, FP-ID-04) | session manager |
| Photos or Videos | Photos and videos: Videos | Creator uploads (FP-CT-01) | `features/content/live_create_original_screen.dart` (library only, no camera) |
| Other User Content | App activity: Other user-generated content | Profile text, reports, appeals, business reviews and inquiries (FP-CR-02, FP-MD-01, FP-BZ-04, FP-BZ-05) | feature repositories |
| Product Interaction | App activity: App interactions | Likes, follows, watch sessions and qualified views (FP-EN-02, FP-EN-03) | engagement repositories |

## Open items before any store form

| Item | Why it is open | Owner |
| --- | --- | --- |
| Business messaging may be "Emails or Text Messages" (Apple) / "Messages: Other in-app messages" (Play) rather than "Other User Content" | Classification is a disclosure judgement | Owner and legal review |
| Push token and notification content (FP-NT) | FCM not yet integrated | Re-run when FP-NT ships |
| Advertising data (FP-GA, AdMob test mode) | Not integrated; live ads not authorized | Re-run when FP-GA ships |
| Crash diagnostics | DST-D4 undecided | Owner |
| Retention periods shown in the Play deletion section | Retention values are owner/legal policy values (fail-closed) | Owner and legal review |
| Network capture of a release build | Needs a signed build and a device | Phase 10 |
