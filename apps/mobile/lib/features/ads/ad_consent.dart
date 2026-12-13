import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// KoloVibe's own advertising consent (DR-AD-40, owner decision O5): opt-in **per purpose**, off by default,
/// withdrawal effective on the next request. Users without both choices see no sponsored items.
///
/// The choice is kept on this phone per signed-in account until the Identity consent record (P2-05) exists; it
/// is never sent to Google and never used as targeting.
class AdConsent {
  const AdConsent({this.delivery = false, this.measurement = false});

  /// `ads_delivery`: sponsored cards may be shown.
  final bool delivery;

  /// `ads_measurement`: the ad network may count the impression and click. Google's SDK measures every ad it
  /// serves, so ads load only when both purposes are granted.
  final bool measurement;

  static const none = AdConsent();

  bool get allowsAds => delivery && measurement;

  AdConsent copyWith({bool? delivery, bool? measurement}) => AdConsent(
      delivery: delivery ?? this.delivery,
      measurement: measurement ?? this.measurement);

  @override
  bool operator ==(Object other) =>
      other is AdConsent &&
      other.delivery == delivery &&
      other.measurement == measurement;

  @override
  int get hashCode => Object.hash(delivery, measurement);

  Map<String, Object> toJson() =>
      {'ads_delivery': delivery, 'ads_measurement': measurement};

  /// Anything unreadable is treated as no consent.
  static AdConsent fromJson(Object? value) => value is Map
      ? AdConsent(
          delivery: value['ads_delivery'] == true,
          measurement: value['ads_measurement'] == true)
      : none;
}

abstract interface class AdConsentStore {
  Future<AdConsent> read(String accountId);
  Future<void> write(String accountId, AdConsent consent);
  Future<void> clearAll();
}

class SecureAdConsentStore implements AdConsentStore {
  const SecureAdConsentStore();
  static const _storage = FlutterSecureStorage();
  static const _key = 'kolovibe.ad_consent.v1';

  Future<Map<String, Object?>> _all() async {
    try {
      final raw = await _storage.read(key: _key);
      final value = raw == null ? null : jsonDecode(raw);
      return value is Map<String, Object?> ? value : {};
    } on Object {
      return {};
    }
  }

  @override
  Future<AdConsent> read(String accountId) async =>
      AdConsent.fromJson((await _all())[accountId]);

  @override
  Future<void> write(String accountId, AdConsent consent) async {
    final all = await _all();
    all[accountId] = consent.toJson();
    await _storage.write(key: _key, value: jsonEncode(all));
  }

  @override
  Future<void> clearAll() => _storage.delete(key: _key);
}

class MemoryAdConsentStore implements AdConsentStore {
  final values = <String, AdConsent>{};
  @override
  Future<AdConsent> read(String accountId) async =>
      values[accountId] ?? AdConsent.none;
  @override
  Future<void> write(String accountId, AdConsent consent) async =>
      values[accountId] = consent;
  @override
  Future<void> clearAll() async => values.clear();
}
