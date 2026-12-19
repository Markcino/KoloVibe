# Mobile release records (Android and iOS)

Requirement source: [FP-DST store distribution requirements](../../requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md) (approved 27 November 2026). This folder is DST-R-035: one release checklist per version, made by copying [`RELEASE_CHECKLIST_TEMPLATE.md`](RELEASE_CHECKLIST_TEMPLATE.md) to `vX.Y.Z+N.md`. A row without evidence blocks submission.

**Nothing here authorizes a store submission, a public listing or a release.** Submitting to either store is production publication and needs separate written owner authorization (AGENTS.md).

## What the repository enforces (Phase 8, 2 December 2026)

| Control | Where | Check |
| --- | --- | --- |
| Android `targetSdk` pinned to 36, never lower (DST-R-001) | `apps/mobile/android/app/build.gradle.kts` (`-Pkolovibe.targetSdk` may raise it) | `scripts/test_mobile_distribution.py` |
| `compileSdk` at least the target level | same | same |
| Release signed only with the upload key; no debug-key fallback; release packaging fails without a complete key (DST-R-003) | same | same; Gradle run NOT RUN in the cloud session (no Android SDK reachable) |
| Keystores, `key.properties`, `google-services.json` and `GoogleService-Info.plist` are never committed (FP-DST section 5) | `apps/mobile/android/.gitignore`, `apps/mobile/ios/.gitignore` | same, over `git ls-files` |
| iOS app privacy manifest, tracking false, in the Runner resources (DST-R-011, DST-R-012) | `apps/mobile/ios/Runner/PrivacyInfo.xcprivacy` | same |
| One version source (DST-R-030) | `apps/mobile/pubspec.yaml` `version:` drives `versionName`/`versionCode` and `CFBundleShortVersionString`/`CFBundleVersion` | same |

## Android upload key

Play App Signing holds the app signing key. The build signs only with the **upload key**. Supply it in one of two ways:

1. **CI (preferred):** environment secrets `KOLOVIBE_ANDROID_UPLOAD_KEYSTORE` (absolute path of the keystore file the job decodes from a secret into the runner's temporary directory), `KOLOVIBE_ANDROID_UPLOAD_KEYSTORE_PASSWORD`, `KOLOVIBE_ANDROID_UPLOAD_KEY_ALIAS` and `KOLOVIBE_ANDROID_UPLOAD_KEY_PASSWORD`. All four must be set, or the build reads `key.properties` instead.
2. **Owner's machine:** `apps/mobile/android/key.properties` (ignored by Git) with `storeFile` (absolute path), `storePassword`, `keyAlias` and `keyPassword`.

Without a complete configuration, `assembleRelease`, `bundleRelease`, `packageRelease*` and `signRelease*` stop with "Release signing is not configured". Debug builds, `flutter analyze` and `flutter test` need no key.

No upload key, keystore, store account or CI secret has been created. Creating them is an owner action (DST-D1, organization accounts recommended).

Build command, once the key exists: `flutter build appbundle --release --obfuscate --split-debug-info=build/symbols/android --dart-define=KOLOVIBE_API_URL=<approved gateway>/api/v1 -Pkolovibe.appLinkHost=<host>` from `apps/mobile`. R8 minification and resource shrinking are explicit in `android/app/build.gradle.kts` (audit MB-08).

## iOS

The bundle id is `com.kolovibe.kolovibe`, deployment target 15.0. Signing uses automatic signing with the owner's Apple Developer team, which is not configured in the repository. The App Store Connect API key and APNs key are CI secrets (DST-R-021); none exists yet. Archive on macOS with `flutter build ipa --release --obfuscate --split-debug-info=build/symbols/ios`, then generate the Xcode privacy report from the archive and attach it to the release checklist (DST-R-011).

## Obfuscation symbols (audit MB-08)

Release Dart code is obfuscated, so crash stack traces can be read only with the symbol files that the same build wrote to `build/symbols/<platform>`. Keep that directory with each release's immutable artifacts (release engineer), together with the Android `mapping.txt` from `build/app/outputs/mapping/release/`. Symbols are not secrets but must not ship inside the app. The CI verification builds check that symbols were written and then discard them with the throwaway build.

## Still open (tracked in the template)

Flavours separating staging and production bundle ids (DST-R-036) and the server minimum supported version screen (DST-R-032) are the next Phase 8 distribution tasks. Store accounts, age rating, crash reporting choice and payment confirmations are owner decisions DST-D1 to DST-D5.

## CI release builds (C1, 12 December 2026)

`ci_cd.yml` has two verification jobs. The Android job runs on every pull request and every push to `main`. The iOS job runs on pushes to `main` and on a manual `ci` run only, because macOS runner minutes cost several times Linux minutes:

- **Android release build (verification only).** The job makes a throwaway PKCS12 upload key inside the run, valid for one day, with a random masked password. It builds `flutter build appbundle --release --obfuscate --split-debug-info=...`, checks that symbol files were written, and checks with `jarsigner` that the bundle carries that throwaway certificate. It then deletes the key and the bundle. Nothing is uploaded. The real upload key is still an owner secret that has not been created yet, and the fail-closed Gradle check is unchanged.
- **iOS release build (no signing, verification only).** The job runs `flutter build ios --release --no-codesign --obfuscate --split-debug-info=...` on `macos-15` and checks that `Runner.app` exists. It selects the newest installed Xcode 26, which the locked video player plugin needs. There is no archive, no signing and no upload.

Both jobs use the placeholder API URL `https://api.invalid/api/v1`. They are not publish gates or required checks yet; making them required is a branch-protection change for the owner. Store submission still needs separate written owner authorization.
