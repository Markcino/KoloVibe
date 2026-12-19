/// Google Mobile Ads in **test mode only** (FP-GA, issue #323, owner decision DEC-P2-27 O6).
///
/// The build carries Google's public sample app ids and demo ad unit ids, and nothing else. No AdMob account
/// exists and no live unit may be configured: the ids are compile-time constants, there is no `--dart-define`
/// or server value that can replace them, and [GoogleTestAdIds.nativeUnit] fails closed for anything that is
/// not on the allowlist. `scripts/test_google_test_ads.py` scans the Android and iOS configuration and the
/// Dart sources so that a non-test id cannot be committed anywhere in the app.
///
/// Sources, read on 13 December 2026:
/// - Android sample app id and demo native unit: https://developers.google.com/admob/android/quick-start and
///   https://developers.google.com/admob/android/test-ads
/// - iOS sample app id and demo native unit: https://developers.google.com/admob/ios/quick-start and
///   https://developers.google.com/admob/ios/test-ads
/// - Flutter plugin and native templates: https://developers.google.com/admob/flutter/quick-start and
///   https://developers.google.com/admob/flutter/native/templates
library;

/// Closed-by-default build flag. While it is closed the plugin is never initialised, no consent request is made
/// to Google and no ad is requested. Open it only in test builds with
/// `--dart-define=KOLOVIBE_GOOGLE_TEST_ADS_ENABLED=true`.
abstract final class GoogleTestAdsFeature {
  static const enabled = bool.fromEnvironment('KOLOVIBE_GOOGLE_TEST_ADS_ENABLED');
}

enum AdPlatform { android, ios }

abstract final class GoogleTestAdIds {
  /// Google's sample AdMob app ids. They must match `com.google.android.gms.ads.APPLICATION_ID` in the Android
  /// manifest and `GADApplicationIdentifier` in the iOS Info.plist.
  static const androidApp = 'ca-app-pub-3940256099942544~3347511713';
  static const iosApp = 'ca-app-pub-3940256099942544~1458002511';

  /// Google's demo native advanced units, the only format KoloVibe uses (O4: native cards only).
  static const androidNative = 'ca-app-pub-3940256099942544/2247696110';
  static const iosNative = 'ca-app-pub-3940256099942544/3986624511';

  /// Every id this build may use. Anything else is refused.
  static const allowlist = {androidApp, iosApp, androidNative, iosNative};

  /// The native unit for [platform], or null when the id is not one of Google's published test ids, so a
  /// slot with a wrong id collapses instead of requesting a live ad.
  static String? nativeUnit(AdPlatform platform, {String? override}) {
    final id = override ??
        switch (platform) {
          AdPlatform.android => androidNative,
          AdPlatform.ios => iosNative,
        };
    return isNativeTestUnit(id) ? id : null;
  }

  static bool isNativeTestUnit(String id) => id == androidNative || id == iosNative;
}

/// Placement rules from DR-AD-30, DR-AD-31 and DR-AD-35 (owner decision O4): native cards in the video feed list
/// and Explore only, the first after the 4th organic item, at most one in six.
abstract final class SponsoredPlacement {
  static const feed = 'feed';
  static const explore = 'explore';
  static const approved = {feed, explore};

  /// Organic items shown before the first sponsored card.
  static const firstAfter = 4;

  /// Organic items between two sponsored cards. Six organic items between ads keeps the share below one in
  /// six under either reading of "at most 1 in 6" (per six items, or per six slots).
  static const spacing = 6;

  /// Whether a sponsored slot follows the [organicCount]-th organic item (counted from 1).
  static bool slotAfter(int organicCount) =>
      organicCount >= firstAfter &&
      (organicCount - firstAfter) % spacing == 0;

  /// Interleaves [organic] widgets with slots built by [slot]; [offset] is how many organic items the screen
  /// already showed above this list, so the count runs over the whole screen.
  static List<T> interleave<T>(List<T> organic, T Function(int index) slot,
      {int offset = 0}) {
    final out = <T>[];
    var ads = 0;
    for (var i = 0; i < organic.length; i++) {
      out.add(organic[i]);
      if (slotAfter(offset + i + 1)) out.add(slot(ads++));
    }
    return out;
  }
}
