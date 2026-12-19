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
/// 3. Identity says that person granted both advertising purposes ([AdConsent.allowsAds]), which are off by
///    default. The server's record is the only authority: nothing is kept on the phone, and a failed or
///    unreadable read is no consent;
/// 4. Google UMP says ads can be requested.
///
/// Google is contacted (UMP or SDK initialisation) only after 1 to 3 hold.
class SponsoredAds extends ChangeNotifier {
  SponsoredAds({
    required this.platform,
    required this.source,
    required this.accountId,
    this.enabled = GoogleTestAdsFeature.enabled,
  });

  final AdsPlatform platform;
  final AdConsentSource source;

  /// The signed-in account, or null.
  final String? Function() accountId;
  final bool enabled;

  AdConsent _consent = AdConsent.none;
  String? _consentFor;
  bool _googleAllows = false, _initialized = false, _privacyOptions = false;
  int _changing = 0;
  Future<void>? _preparing;

  AdConsent get consent => _consent;
  bool get privacyOptionsRequired => _privacyOptions;

  /// Whether the server's consent has been read for the signed-in account.
  bool get loaded => _consentFor != null && _consentFor == accountId();

  /// Whether a slot may request an ad right now. Never while a change is on its way to the server.
  bool get canLoadAds =>
      enabled &&
      _signedIn &&
      loaded &&
      _changing == 0 &&
      _consent.allowsAds &&
      _googleAllows &&
      _initialized;

  bool get _signedIn => accountId() != null;

  /// Reads the person's consent from Identity and, when it allows ads, prepares Google's SDK. Safe to call
  /// repeatedly; every call reads the server again (withdrawal elsewhere takes effect on the next read).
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
    AdConsent consent;
    try {
      consent = await source.read();
    } on Object {
      consent = AdConsent.failed;
    }
    if (accountId() != id) return;
    _consent = consent;
    _consentFor = id;
    await _applyConsent();
  }

  Future<void> _applyConsent() async {
    if (!_consent.allowsAds) {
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

  /// Grants or withdraws one purpose through Identity, for the wording version the server published and the
  /// person was shown. New requests stop while the change is pending; the server's answer then becomes the state.
  /// On any failure the consent is read again from the server (or is none when that read fails too) and the
  /// failure is rethrown, so the screen can say so.
  Future<void> setPurpose(String purpose, bool granted) async {
    final id = accountId();
    final shown = _consent.purposes[purpose];
    if (!enabled || id == null || !loaded || shown == null) return;
    _changing++;
    if (!granted) _googleAllows = false;
    notifyListeners();
    ConsentPurpose? answer;
    Object? error;
    StackTrace? trace;
    try {
      answer = await source.set(purpose,
          granted: granted, version: shown.policyVersion);
    } on Object catch (e, s) {
      error = e;
      trace = s;
    } finally {
      _changing--;
    }
    if (accountId() != id) return;
    if (error != null) {
      await _prepare();
      Error.throwWithStackTrace(error, trace!);
    }
    _consent = _consent.withPurpose(answer!);
    await _applyConsent();
  }

  Future<void> showPrivacyOptions() async {
    if (!enabled || !_privacyOptions) return;
    await platform.showPrivacyOptions();
    await refresh();
  }

  /// Signing out drops the account's consent from memory; the record stays with Identity.
  Future<void> signedOut() async => _reset();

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
