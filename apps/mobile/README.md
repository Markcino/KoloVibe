# KoloVibe for Android and iOS

The Flutter application implements KoloVibe's five primary navigation destinations: Home, Explore, Create, Videos and Profile.

The canonical UI reference is the [approved KoloVibe Figma design](https://www.figma.com/design/ANaV0jnwjZ0LEcByTc98HP/KoloVibe?node-id=0-1), comprising 108 mobile screen and state designs.

## Run

```bash
flutter pub get
flutter analyze
flutter test
flutter run
```

Run these commands from `apps/mobile`. The application uses `lib/main.dart`; `flutter run` selects it by default. The explicit equivalent is:

```bash
flutter run --target lib/main.dart
```

IDE launch configurations must also target `lib/main.dart`.

Use a team-approved Flutter SDK version and verify Android/iOS signing, bundle identifiers and platform configuration before distributing a build.

## Run on a physical iPhone

The simulator build does not need a signing certificate. A physical iPhone does. In Xcode, open `ios/Runner.xcworkspace`, then:

1. Sign in under **Xcode > Settings > Apple Accounts** using the Apple Account that will sign this development build.
2. Select the **Runner** project and **Runner** target, then **Signing & Capabilities**. Keep **Automatically manage signing** enabled and select your **Team**. If Xcode reports that `com.kolovibe.kolovibe` is unavailable, choose a unique development bundle identifier for that team.
3. Select the connected iPhone as the run destination. Let Xcode register the device and create a development certificate and provisioning profile; use **Register** or **Set Up Signing** if Xcode offers those actions.
4. Run the app once from Xcode, then retry `flutter run -d <device-id>` from this directory. Follow any trust or Developer Mode prompts on the iPhone.

Signing certificates, private keys, Apple Account credentials and provisioning profiles belong in the local Xcode/keychain setup, not in this repository. A Personal Team can be used for device testing; its provisioning expires and must be renewed periodically.

### Retest session restore on staging (SEC-05)

Use `main` at a commit containing [PR #30](https://github.com/Markcino/KoloVibe/pull/30) and run from `apps/mobile` after completing signing above. Replace `<device-id>` with the ID shown by `flutter devices`.

```bash
flutter pub get --enforce-lockfile
flutter run --release -d <device-id> --dart-define=KOLOVIBE_API_URL=https://mobile-api.cabetechs.shop/api/v1
```

Sign in with a verified staging tester account, force-close without signing out, then relaunch from the app icon. Expect Home and the same account in Profile without entering credentials again. Record the Git commit and device result in the [R1 tracker](../../docs/engineering/R1_Application_Tracker.md#aws-staging-acceptance-on-10-november-2026).

## Application structure

- `lib/app` — app configuration.
- `lib/core/theme` — KoloVibe colors and Material 3 theming.
- `lib/features` — mobile product features.
- `lib/shared/widgets` — reusable interface elements.
- `test` — automated widget checks.

By default, `lib/main.dart` uses unavailable-service adapters and opens Welcome. A configured build checks the saved account session before routing. A restored session opens Home. An absent or rejected session opens Welcome. A failed check offers Retry. Set the compile-time `KOLOVIBE_API_URL` to a verified HTTPS gateway URL ending in `/api/v1` to opt into account, public-video and reviewed-creator metadata adapters. Debug builds also accept loopback HTTP for local simulator testing. They do not provide media playback, publishing, points or moderation. AWS staging account UAT is recorded in the R1 tracker. Production authentication and transport acceptance remain open. There is no built-in test account.

Events attendee screens (M-145 to M-152: discovery, event detail, ticket types, reservations and ticket orders; issue #324) are behind a closed flag. They open only in a build that also sets `--dart-define=KOLOVIBE_EVENTS_ENABLED=true`, and the Gateway capabilities `event_discovery` and `event_checkout` must be open on the server. With the flag closed, Home shows no Events entry and no Events request is sent. Payment is not offered: Finance owns payment (DEC-P2-24) and no client-facing payment endpoint is merged yet.

The notification inbox and preferences (M-420 to M-425; issue #309) are behind a closed flag as well. They open only in a build that sets `--dart-define=KOLOVIBE_NOTIFICATIONS_ENABLED=true`, and the Gateway capability `notifications` must be open on the server. With the flag open, Home shows a Notifications button, the inbox lists the account's own notices (mark read, mark all read, remove), and M-086 opens the redesigned category and channel choices (M-422) with quiet hours (M-425). With the flag closed, no notifications request is sent and M-086 keeps its earlier email and push switches. Push registration (M-423, M-424) is not built: it waits for owner decision NT-D1, and the app has no FCM or APNs dependency.

Google Mobile Ads runs in **test mode only** (FP-GA, issue #323, owner decision DEC-P2-27 O6) and is behind a closed flag. It opens only in a build that sets `--dart-define=KOLOVIBE_GOOGLE_TEST_ADS_ENABLED=true`. The build carries Google's public sample app ids and demo native units only (`lib/features/ads/google_test_ads_config.dart`); no AdMob account or live unit exists, ids cannot be set at build time, and `scripts/test_google_test_ads.py` fails CI if any other `ca-app-pub-` id appears in the Android or iOS configuration, the Dart sources or the workflows. With the flag closed, no ad controller is built, the plugin is never initialised and no consent or ad request goes to Google. With it open, sponsored native cards appear only in the Trending feed list (M-020) and Explore (M-019): the first after the 4th organic item, then six organic items between cards (O4), collapsed when there is no fill. They load only for a signed-in account (18+ sign-up, O12) that turned on both purposes in Privacy, then Ad privacy choices (delivery and measurement, both off by default, O5), and only when Google's UMP consent flow allows ad requests. Requests are non-personalised; the Android `AD_ID` permission is removed and iOS declares no tracking prompt. The app calls `MobileAds.instance.initialize()` and loads ads only when the open flag and full consent allow. The native SDK is still linked into every build, and what its own start-up code does before that call has not been verified on a device or with network capture; that check is open.

See [implementation and verification](../../docs/mobile-ui-implementation.md) and [design coverage](../../docs/mobile-design-coverage.md).

The live adapter serializes refresh rotation, retries expired access once, and reports unconfirmed server logout separately from local credential removal. Discovery supports cursor pagination without discarding loaded items on a failed next page. See the [API test roadmap](../../docs/engineering/API_Test_Deployment_Roadmap.md#reproducible-isolated-local-acceptance) for isolated local evidence and remaining device/deployment gates.
