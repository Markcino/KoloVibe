import 'package:flutter/widgets.dart';

import 'ad_consent.dart';
import 'google_test_ads_config.dart';

/// One loaded native ad. [view] renders it; [dispose] frees the platform ad.
abstract interface class SponsoredAdHandle {
  Widget get view;
  void dispose();
}

/// The only seam to Google's SDK, so the rules below are testable without the plugin
/// ([GoogleMobileAdsPlatform] is the real one).
abstract interface class AdsPlatform {
  AdPlatform get platform;

  /// Google UMP: updates consent information, shows the form if Google requires one, and reports whether ads
  /// may be requested (GA-R-001). Never throws; a failure is "cannot request".
  Future<bool> gatherConsent();

  /// Whether Google requires an "Ad privacy choices" entry (GA-R-002).
  Future<bool> privacyOptionsRequired();
  Future<void> showPrivacyOptions();

  /// Initialises the SDK. Called at most once, and only after consent.
  Future<void> initialize();

  /// Requests one non-personalised native ad for [unitId]. Exactly one of the callbacks runs.
  void loadNative(String unitId,
      {required void Function(SponsoredAdHandle ad) onLoaded,
      required VoidCallback onFailed});
}

/// Decides whether sponsored cards may load (GA-R-001, GA-R-012, O5, O6, O12) and owns the SDK lifecycle.
///
/// Ads load only when every condition holds:
/// 1. the build flag [GoogleTestAdsFeature.enabled] is open;
/// 2. a person is signed in (sign-up has the 18+ age gate, O12; a signed-out reader's age is unknown, GA-R-005);
/// 3. that person granted both KoloVibe purposes ([AdConsent.allowsAds]), which are off by default;
/// 4. Google UMP says ads can be requested.
///
/// Google is contacted (UMP or SDK initialisation) only after 1 to 3 hold.
class SponsoredAds extends ChangeNotifier {
  SponsoredAds({
    required this.platform,
    required this.store,
    required this.accountId,
    this.enabled = GoogleTestAdsFeature.enabled,
  });

  final AdsPlatform platform;
  final AdConsentStore store;

  /// The signed-in account, or null.
  final String? Function() accountId;
  final bool enabled;

  AdConsent _consent = AdConsent.none;
  String? _consentFor;
  bool _googleAllows = false, _initialized = false, _privacyOptions = false;
  Future<void>? _preparing;

  AdConsent get consent => _consent;
  bool get privacyOptionsRequired => _privacyOptions;

  /// Whether a slot may request an ad right now.
  bool get canLoadAds =>
      enabled &&
      _signedIn &&
      _consentFor == accountId() &&
      _consent.allowsAds &&
      _googleAllows &&
      _initialized;

  bool get _signedIn => accountId() != null;

  /// Reads the person's consent and, when it allows ads, prepares Google's SDK. Safe to call repeatedly.
  Future<void> refresh() {
    if (!enabled) return Future.value();
    return _preparing ??= _prepare().whenComplete(() => _preparing = null);
  }

  Future<void> _prepare() async {
    final id = accountId();
    if (id == null) {
      _reset();
      return;
    }
    final consent = await store.read(id);
    if (accountId() != id) return;
    _consent = consent;
    _consentFor = id;
    if (!consent.allowsAds) {
      _googleAllows = false;
      notifyListeners();
      return;
    }
    _googleAllows = await platform.gatherConsent();
    _privacyOptions = await platform.privacyOptionsRequired();
    if (_googleAllows && !_initialized) {
      await platform.initialize();
      _initialized = true;
    }
    notifyListeners();
  }

  void _reset() {
    _consent = AdConsent.none;
    _consentFor = null;
    _googleAllows = false;
    notifyListeners();
  }

  /// Saves the person's choice. Withdrawing stops new requests at once and collapses shown cards.
  Future<void> setConsent(AdConsent consent) async {
    final id = accountId();
    if (!enabled || id == null) return;
    await store.write(id, consent);
    _consent = consent;
    _consentFor = id;
    if (!consent.allowsAds) _googleAllows = false;
    notifyListeners();
    if (consent.allowsAds) await refresh();
  }

  Future<void> showPrivacyOptions() async {
    if (!enabled || !_privacyOptions) return;
    await platform.showPrivacyOptions();
    await refresh();
  }

  /// Signing out forgets every account's choice on this phone.
  Future<void> signedOut() async {
    await store.clearAll();
    _reset();
  }

  /// The validated test unit for this platform, or null (the slot then collapses).
  String? get nativeUnit => GoogleTestAdIds.nativeUnit(platform.platform);

  /// Requests one ad for an approved [placement]; returns false, without contacting Google, when not allowed.
  bool load(String placement,
      {required void Function(SponsoredAdHandle ad) onLoaded,
      required VoidCallback onFailed}) {
    final unit = nativeUnit;
    if (!canLoadAds ||
        unit == null ||
        !SponsoredPlacement.approved.contains(placement)) {
      return false;
    }
    platform.loadNative(unit, onLoaded: onLoaded, onFailed: onFailed);
    return true;
  }
}
