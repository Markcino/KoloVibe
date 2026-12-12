import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';

import '../../core/platform/device_bridge.dart';
import '../account/live_account_repository.dart';
import '../business/business_json.dart';
import '../business/live_business_repository.dart';

/// Whether the phone lets KoloVibe show notifications.
enum PushPermission { granted, denied, notDetermined }

/// Where a push token comes from. Firebase in the app; a fake in tests.
abstract class PushTokenSource {
  Future<PushPermission> permission();

  /// Shows the system prompt where the platform still allows one.
  Future<PushPermission> requestPermission();
  Future<String?> token();
  Stream<String> get refreshed;
  Future<void> deleteToken();
}

/// Firebase project values for push (DEC-P2-27 O10: FCM, with iOS through APNs). They are public client identifiers,
/// not secrets, and come from the build: `--dart-define=KOLOVIBE_FCM_PROJECT_ID=...` and the four others below. With
/// any value missing, push stays off and no Firebase code runs.
class PushConfig {
  const PushConfig._();
  static const projectId = String.fromEnvironment('KOLOVIBE_FCM_PROJECT_ID');
  static const senderId = String.fromEnvironment('KOLOVIBE_FCM_SENDER_ID');
  static const apiKey = String.fromEnvironment('KOLOVIBE_FCM_API_KEY');
  static const androidAppId =
      String.fromEnvironment('KOLOVIBE_FCM_ANDROID_APP_ID');
  static const iosAppId = String.fromEnvironment('KOLOVIBE_FCM_IOS_APP_ID');

  /// The platform this build registers as, or null where push is not offered.
  static String? get platform => kIsWeb
      ? null
      : switch (defaultTargetPlatform) {
          TargetPlatform.android => 'android',
          TargetPlatform.iOS => 'ios',
          _ => null,
        };

  static bool get configured =>
      platform != null &&
      [projectId, senderId, apiKey].every((v) => v.isNotEmpty) &&
      (platform == 'android' ? androidAppId : iosAppId).isNotEmpty;

  static FirebaseOptions get options => FirebaseOptions(
        apiKey: apiKey,
        appId: platform == 'android' ? androidAppId : iosAppId,
        messagingSenderId: senderId,
        projectId: projectId,
      );
}

class FirebasePushTokenSource implements PushTokenSource {
  FirebasePushTokenSource();
  Future<FirebaseMessaging>? _ready;

  Future<FirebaseMessaging> get _messaging => _ready ??= () async {
        if (Firebase.apps.isEmpty) {
          await Firebase.initializeApp(options: PushConfig.options);
        }
        final messaging = FirebaseMessaging.instance;
        // No automatic registration before the person turns push on.
        await messaging.setAutoInitEnabled(false);
        return messaging;
      }();

  static PushPermission _map(AuthorizationStatus status) => switch (status) {
        AuthorizationStatus.authorized ||
        AuthorizationStatus.provisional =>
          PushPermission.granted,
        AuthorizationStatus.denied ||
        AuthorizationStatus.deniedPermanently =>
          PushPermission.denied,
        AuthorizationStatus.notDetermined => PushPermission.notDetermined,
      };

  @override
  Future<PushPermission> permission() async => _map(
      (await (await _messaging).getNotificationSettings()).authorizationStatus);

  @override
  Future<PushPermission> requestPermission() async =>
      _map((await (await _messaging).requestPermission()).authorizationStatus);

  // The registration-token calls are deprecated in favour of installation-id (FID) direct send. Identity's FCM HTTP
  // v1 sender targets registration tokens (`message.token`), so the app keeps sending one until both sides move
  // together; tracked on #309.
  @override
  // ignore: deprecated_member_use
  Future<String?> token() async => (await _messaging).getToken();

  @override
  // ignore: deprecated_member_use
  Stream<String> get refreshed => FirebaseMessaging.instance.onTokenRefresh;

  @override
  // ignore: deprecated_member_use
  Future<void> deleteToken() async => (await _messaging).deleteToken();
}

/// Registers this phone for push against the signed-in session (POST /me/devices, FP-NT NT-R-005).
///
/// Identity binds the token to the session and removes it when the session ends, so signing out needs no request:
/// [forget] only drops the token on the phone. Push is asked for in context, from M-423, never at launch; after that
/// the registration is refreshed whenever the app signs in or Firebase rotates the token.
class PushRegistration {
  PushRegistration(this.account, this.source, this.device, {String? platform})
      : platform = platform ?? PushConfig.platform ?? 'android';

  final LiveAccountRepository account;
  final PushTokenSource source;
  final DeviceBridge device;
  final String platform;

  String? deviceId;
  String? _token;
  StreamSubscription<String>? _refresh;

  Future<PushPermission> status() => source.permission();

  /// M-423: ask, then register when allowed. Returns the permission the phone gave.
  Future<PushPermission> enable() async {
    final permission = await source.requestPermission();
    if (permission == PushPermission.granted) await sync();
    return permission;
  }

  /// Registers when push is already allowed. Returns whether this phone is registered.
  Future<bool> sync() async {
    if (await source.permission() != PushPermission.granted) return false;
    final token = await source.token();
    if (token == null || token.isEmpty || token.length > 4096) return false;
    await _register(token);
    _refresh ??= source.refreshed.listen((next) {
      _register(next).catchError((Object _) {});
    });
    return true;
  }

  Future<void> _register(String token) async {
    if (token.isEmpty || token.length > 4096) return;
    if (token == _token && deviceId != null) return;
    final version = await device.appVersion();
    final appVersion =
        version == null ? '' : _clip('${version.version}+${version.build}', 40);
    final locale = PlatformDispatcher.instance.locale.toLanguageTag();
    final data = exact(
        await account.authenticatedRequest('/me/devices',
            method: 'POST',
            idempotencyKey: LiveBusinessRepository.newKey(),
            body: {
              'token': token,
              'platform': platform,
              'app_version': appVersion,
              'locale': _clip(locale, 30),
            }),
        'device',
        {'id', 'platform', 'state', 'registered_at'});
    final id = ident(data['id'], 'device');
    if (choice(data['platform'], 'device', _platforms) != platform ||
        !choice(data['state'], 'device', _states)) {
      throw const FormatException('Invalid device');
    }
    moment(data['registered_at'], 'device');
    deviceId = id;
    _token = token;
  }

  /// After sign-out: Identity has already removed the device with the session.
  Future<void> forget() async {
    await _refresh?.cancel();
    _refresh = null;
    deviceId = null;
    _token = null;
    try {
      await source.deleteToken();
    } catch (_) {
      // A token that cannot be deleted is still unbound on the server.
    }
  }
}

const _platforms = {'android': 'android', 'ios': 'ios'};
const _states = {'active': true, 'disabled': false};

String _clip(String value, int max) =>
    value.length > max ? value.substring(0, max) : value;
