import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../../core/network/api_client.dart';
import '../account/live_account_repository.dart';

/// The two advertising purposes of DEC-P2-27 O5 (DR-AD-40 option A), in DOC-205 `P2ConsentPurpose` spelling.
abstract final class AdPurpose {
  /// Sponsored cards may be shown.
  static const delivery = 'ads_delivery';

  /// The ad network may count the impression and click.
  static const measurement = 'ads_measurement';

  static const all = [delivery, measurement];
}

/// DOC-205 `P2ConsentView`: Identity's current record for one purpose and the exact wording it publishes for it.
///
/// Everything here comes from the server. The app never writes its own consent wording: [title] and [text] are
/// shown as Identity sends them, with [policyVersion] and [status] (every text is a draft until `approved`).
class ConsentPurpose {
  const ConsentPurpose({
    required this.purpose,
    required this.granted,
    required this.policyVersion,
    required this.revision,
    required this.recordedAt,
    required this.title,
    required this.status,
    required this.wordingSha256,
    required this.text,
  });

  final String purpose;
  final bool granted;

  /// The published wording version; a PUT must name it or Identity answers 409 `consent_version_outdated`.
  final String policyVersion;

  /// That wording's integer revision (`version` on the wire).
  final int revision;

  /// When the person last chose; null when they never did (not granted).
  final DateTime? recordedAt;
  final String title, status, wordingSha256, text;

  bool get pendingLegalReview => status != 'approved';

  static const _purposes = {
    'personalized_ads',
    'marketing_push',
    'marketing_email',
    'ads_delivery',
    'ads_measurement',
  };
  static const _fields = {
    'purpose',
    'granted',
    'policy_version',
    'version',
    'recorded_at',
    'title',
    'status',
    'wording_sha256',
    'text',
  };
  static final _sha = RegExp(r'^[0-9a-f]{64}$');
  static final _zoned = RegExp(r'(Z|[+-]\d\d:\d\d)$');

  /// Strict: any unexpected field, type or bound is refused, so a fault cannot be read as a grant.
  factory ConsentPurpose.fromJson(Object? value, {String? purpose}) {
    if (value is! Map<String, dynamic> ||
        value.length != _fields.length ||
        !_fields.containsAll(value.keys)) {
      throw const FormatException('Invalid consent');
    }
    final name = value['purpose'], granted = value['granted'];
    final version = value['policy_version'], revision = value['version'];
    final recorded = value['recorded_at'], title = value['title'];
    final status = value['status'], sha = value['wording_sha256'];
    final text = value['text'];
    if (name is! String ||
        !_purposes.contains(name) ||
        (purpose != null && name != purpose) ||
        granted is! bool ||
        version is! String ||
        version.isEmpty ||
        version.length > 40 ||
        revision is! int ||
        revision < 1 ||
        (recorded != null &&
            (recorded is! String ||
                recorded.length > 64 ||
                !_zoned.hasMatch(recorded) ||
                DateTime.tryParse(recorded) == null)) ||
        title is! String ||
        title.isEmpty ||
        title.length > 80 ||
        status is! String ||
        !{'pending_legal_review', 'approved'}.contains(status) ||
        sha is! String ||
        !_sha.hasMatch(sha) ||
        text is! String ||
        text.isEmpty ||
        text.length > 8192) {
      throw const FormatException('Invalid consent');
    }
    return ConsentPurpose(
      purpose: name,
      granted: granted,
      policyVersion: version,
      revision: revision,
      recordedAt: recorded == null ? null : DateTime.parse(recorded as String),
      title: title,
      status: status,
      wordingSha256: sha,
      text: text,
    );
  }
}

/// The signed-in person's advertising consent as Identity reports it (GD-06: Identity is the one authority).
///
/// A purpose counts only when the server's record for it says granted. A purpose the server does not publish, a
/// failed read or an unreadable answer is "not granted": with no answer there are no sponsored items and no
/// measurement.
class AdConsent {
  const AdConsent({this.purposes = const {}, this.readFailed = false});

  /// The server's view per advertising purpose; a purpose missing here is not published and not granted.
  final Map<String, ConsentPurpose> purposes;

  /// The last read failed, so everything is treated as not granted.
  final bool readFailed;

  static const none = AdConsent();
  static const failed = AdConsent(readFailed: true);

  bool granted(String purpose) => purposes[purpose]?.granted ?? false;

  /// `ads_delivery`: sponsored cards may be requested.
  bool get delivery => granted(AdPurpose.delivery);

  /// `ads_measurement`: the ad network may count impressions and clicks.
  bool get measurement => granted(AdPurpose.measurement);

  /// Google's SDK measures every ad it serves, so a Google test ad needs both purposes.
  bool get allowsAds => delivery && measurement;

  AdConsent withPurpose(ConsentPurpose value) =>
      AdConsent(purposes: {...purposes, value.purpose: value});

  /// Reads a DOC-205 `P2ConsentViewList`, keeping only the advertising purposes.
  factory AdConsent.fromJson(Map<String, dynamic> value) {
    final items = value['items'];
    if (value.length != 2 ||
        !value.containsKey('next_cursor') ||
        value['next_cursor'] != null ||
        items is! List ||
        items.length > 100) {
      throw const FormatException('Invalid consent list');
    }
    final purposes = <String, ConsentPurpose>{};
    for (final item in items) {
      final parsed = ConsentPurpose.fromJson(item);
      if (purposes.containsKey(parsed.purpose)) {
        throw const FormatException('Invalid consent list');
      }
      purposes[parsed.purpose] = parsed;
    }
    purposes.removeWhere((name, _) => !AdPurpose.all.contains(name));
    return AdConsent(purposes: purposes);
  }
}

/// Where the consent comes from; [LiveAdConsentRepository] is the real one.
abstract interface class AdConsentSource {
  /// The current consent of the signed-in person. Throws when it cannot be read.
  Future<AdConsent> read();

  /// Grants or withdraws [purpose] for the wording [version] that was shown, and returns the server's new view.
  Future<ConsentPurpose> set(String purpose,
      {required bool granted, required String version});
}

/// DOC-205 `GET /me/consents` and `PUT /me/consents/{purpose}` through the Gateway, with the signed-in session.
/// The client sends only `{granted, version}`; Identity writes the record and every piece of evidence.
class LiveAdConsentRepository implements AdConsentSource {
  LiveAdConsentRepository(this.account, {String Function()? newKey})
      : _newKey = newKey ?? _randomKey;
  final LiveAccountRepository account;
  final String Function() _newKey;

  /// A transport bound that matches the Gateway's (four times the text limit per purpose), not a policy value.
  static const listMaxBytes = 4 * 8192 * 5;
  static const itemMaxBytes = 4 * 8192;
  static final _random = Random.secure();

  static String _randomKey() =>
      List.generate(32, (_) => _random.nextInt(16).toRadixString(16)).join();

  @override
  Future<AdConsent> read() async => AdConsent.fromJson(await account
      .authenticatedRequest('/me/consents', maxBytes: listMaxBytes));

  @override
  Future<ConsentPurpose> set(String purpose,
      {required bool granted, required String version}) async {
    if (!AdPurpose.all.contains(purpose) ||
        version.isEmpty ||
        version.length > 40) {
      throw const FormatException('Invalid consent');
    }
    return ConsentPurpose.fromJson(
        await account.authenticatedRequest('/me/consents/$purpose',
            method: 'PUT',
            body: {'granted': granted, 'version': version},
            idempotencyKey: _newKey(),
            maxBytes: itemMaxBytes),
        purpose: purpose);
  }
}

/// Before Identity kept the record, a build kept the choice on the phone under this key. It is never read again;
/// [clearLegacyLocalAdConsent] removes it so no device-local consent survives.
const legacyLocalAdConsentKey = 'kolovibe.ad_consent.v1';

Future<void> clearLegacyLocalAdConsent() async {
  try {
    await const FlutterSecureStorage().delete(key: legacyLocalAdConsentKey);
  } on Object {
    // Nothing reads the key any more, so a failed delete changes no decision.
  }
}

/// Whether [failure] says the wording shown is no longer the published one.
bool isOutdatedConsent(Object failure) =>
    failure is ApiFailure &&
    failure.status == 409 &&
    failure.code == 'consent_version_outdated';
