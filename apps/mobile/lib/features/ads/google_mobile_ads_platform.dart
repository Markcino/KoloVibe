import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:google_mobile_ads/google_mobile_ads.dart';

import '../../core/theme/kolovibe_theme.dart';
import 'google_test_ads_config.dart';
import 'sponsored_ads.dart';

/// The only file that imports `google_mobile_ads`. Nothing here runs unless [SponsoredAds] has checked the build
/// flag, the signed-in account and both consent purposes first.
///
/// Requests are non-personalised and contextual only (O4, DR-AD-32): no KoloVibe data is passed to Google as
/// targeting, and the build declares no advertising-ID permission (Android) and no tracking prompt (iOS).
class GoogleMobileAdsPlatform implements AdsPlatform {
  GoogleMobileAdsPlatform();

  @override
  AdPlatform get platform => defaultTargetPlatform == TargetPlatform.iOS
      ? AdPlatform.ios
      : AdPlatform.android;

  @override
  Future<bool> gatherConsent() async {
    final updated = Completer<bool>();
    try {
      ConsentInformation.instance.requestConsentInfoUpdate(
          ConsentRequestParameters(),
          () => updated.complete(true),
          (_) => updated.complete(false));
      if (await updated.future) {
        final shown = Completer<void>();
        await ConsentForm.loadAndShowConsentFormIfRequired(
            (_) => shown.complete());
        await shown.future;
      }
      // A failed update still lets UMP answer from the last stored status (Google's recommended flow).
      return await ConsentInformation.instance.canRequestAds();
    } on Object {
      return false;
    }
  }

  @override
  Future<bool> privacyOptionsRequired() async {
    try {
      return await ConsentInformation.instance
              .getPrivacyOptionsRequirementStatus() ==
          PrivacyOptionsRequirementStatus.required;
    } on Object {
      return false;
    }
  }

  @override
  Future<void> showPrivacyOptions() async {
    final done = Completer<void>();
    try {
      await ConsentForm.showPrivacyOptionsForm((_) => done.complete());
      await done.future;
    } on Object {
      // The entry stays; Google's form can be retried.
    }
  }

  @override
  Future<void> initialize() async {
    await MobileAds.instance.initialize();
  }

  @override
  void loadNative(String unitId,
      {required void Function(SponsoredAdHandle ad) onLoaded,
      required VoidCallback onFailed}) {
    // Belt and braces: the controller already validated the id, and a non-test id must never reach the SDK.
    if (!GoogleTestAdIds.isNativeTestUnit(unitId)) {
      onFailed();
      return;
    }
    late final NativeAd ad;
    ad = NativeAd(
      adUnitId: unitId,
      request: const AdRequest(nonPersonalizedAds: true),
      nativeTemplateStyle: NativeTemplateStyle(
          templateType: TemplateType.small,
          mainBackgroundColor: Colors.white,
          cornerRadius: KoloVibeRadii.tile,
          callToActionTextStyle: NativeTemplateTextStyle(
              textColor: Colors.white,
              backgroundColor: KoloVibeColors.navy,
              size: 14)),
      listener: NativeAdListener(
        onAdLoaded: (_) => onLoaded(_GoogleNativeHandle(ad)),
        onAdFailedToLoad: (failed, _) {
          failed.dispose();
          onFailed();
        },
      ),
    );
    ad.load();
  }
}

class _GoogleNativeHandle implements SponsoredAdHandle {
  _GoogleNativeHandle(this.ad);
  final NativeAd ad;
  // One AdWidget per ad: the plugin refuses the same ad in the tree twice.
  @override
  late final Widget view = AdWidget(ad: ad);
  @override
  void dispose() => ad.dispose();
}
