// Push device registration (#309, DEC-P2-27 O10): POST /me/devices from M-423, the denied screen M-424, refreshed
// tokens, sign-in and sign-out. Shapes follow services/gateway/service/notifications.py and DOC-205 P2Device.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/notifications/notification_screens.dart';
import 'package:kolovibe/features/notifications/push_registration.dart';
import 'package:kolovibe/features/notifications/push_screens.dart';

import 'fl_a_support.dart';
import 'support/audit_harness.dart' show settleAsync;

const deviceId = '00000000-0000-4000-8000-0000000000d1';

class FakeSource implements PushTokenSource {
  FakeSource({this.current = PushPermission.notDetermined, this.answer});
  PushPermission current;
  PushPermission? answer;
  String? value = 'token-one';
  int prompts = 0, deletes = 0;
  final refreshes = StreamController<String>.broadcast();

  @override
  Future<PushPermission> permission() async => current;
  @override
  Future<PushPermission> requestPermission() async {
    prompts++;
    return current = answer ?? current;
  }

  @override
  Future<String?> token() async => value;
  @override
  Stream<String> get refreshed => refreshes.stream;
  @override
  Future<void> deleteToken() async => deletes++;
}

Map<String, Object?> receipt(
        {String platform = 'android', String state = 'active'}) =>
    {
      'id': deviceId,
      'platform': platform,
      'state': state,
      'registered_at': '2026-12-12T10:00:00+00:00',
    };

AccountFixture gateway(
        {Map<String, Object?> Function()? answer, int status = 202}) =>
    AccountFixture(handler: (request) async {
      if (request.url.path.endsWith('/me/devices')) {
        return jsonResponse((answer ?? receipt)(), status);
      }
      return jsonResponse({});
    });

Iterable<http.Request> registrations(AccountFixture f) =>
    f.requests.where((r) => r.url.path.endsWith('/me/devices'));

void main() {
  group('registration', () {
    test('nothing is sent until the phone allows push', () async {
      final f = gateway();
      final push = PushRegistration(f.account, FakeSource(), TestDevice(),
          platform: 'android');
      expect(await push.sync(), isFalse);
      expect(registrations(f), isEmpty);
    });

    test(
        'an allowed phone sends exactly the token, platform, version and locale once',
        () async {
      final f = gateway();
      final source = FakeSource(current: PushPermission.granted);
      final push = PushRegistration(f.account, source, TestDevice(),
          platform: 'android');
      expect(await push.sync(), isTrue);
      expect(await push.sync(), isTrue);
      final sent = registrations(f).single;
      expect(sent.method, 'POST');
      expect(sent.url.path, '/api/v1/me/devices');
      expect(
          sent.headers['Idempotency-Key'], matches(RegExp(r'^[0-9a-f]{48}$')));
      final body = jsonDecode(sent.body) as Map<String, dynamic>;
      expect(body.keys.toSet(), {'token', 'platform', 'app_version', 'locale'});
      expect((body['token'], body['platform'], body['app_version']),
          ('token-one', 'android', '1.2.3+12'));
      expect(push.deviceId, deviceId);
    });

    test('a rotated token is registered again', () async {
      final f = gateway();
      final source = FakeSource(current: PushPermission.granted);
      final push = PushRegistration(f.account, source, TestDevice(),
          platform: 'android');
      await push.sync();
      source.refreshes.add('token-two');
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(Duration.zero);
      expect(registrations(f).map((r) => jsonDecode(r.body)['token']),
          ['token-one', 'token-two']);
    });

    test('an unexpected receipt is refused', () async {
      for (final bad in [
        () => receipt(platform: 'ios'),
        () => receipt(state: 'disabled'),
        () => {...receipt(), 'token': 'echo'},
        () => {...receipt(), 'id': 'not-an-id'},
      ]) {
        final f = gateway(answer: bad);
        final push = PushRegistration(f.account,
            FakeSource(current: PushPermission.granted), TestDevice(),
            platform: 'android');
        await expectLater(push.sync(), throwsA(isA<FormatException>()));
        expect(push.deviceId, isNull);
      }
    });

    test('an oversized or empty token is never sent', () async {
      for (final token in ['', 'x' * 4097, null]) {
        final f = gateway();
        final source = FakeSource(current: PushPermission.granted)
          ..value = token;
        expect(
            await PushRegistration(f.account, source, TestDevice(),
                    platform: 'android')
                .sync(),
            isFalse);
        expect(registrations(f), isEmpty);
      }
    });

    test('forgetting drops the token on the phone and sends nothing', () async {
      final f = gateway();
      final source = FakeSource(current: PushPermission.granted);
      final push = PushRegistration(f.account, source, TestDevice(),
          platform: 'android');
      await push.sync();
      await push.forget();
      expect((push.deviceId, source.deletes), (null, 1));
      source.refreshes.add('token-three');
      await Future<void>.delayed(Duration.zero);
      expect(registrations(f), hasLength(1),
          reason: 'refreshes stop after sign-out');
    });

    test('a sign-in registers an allowed phone through the session hook',
        () async {
      final f = gateway();
      final push = PushRegistration(
          f.account, FakeSource(current: PushPermission.granted), TestDevice(),
          platform: 'android');
      f.account.onSessionStarted = push.sync;
      await f.account.currentAccount();
      await Future<void>.delayed(const Duration(milliseconds: 10));
      expect(registrations(f), hasLength(1));
    });
  });

  group('M-423 and M-424', () {
    late DesignCatalog catalog;
    setUpAll(() async => catalog = await DesignCatalog.load());

    Future<void> open(WidgetTester tester, PushRegistration push,
        {int screen = NotificationScreens.enablePush}) async {
      await tester.pumpWidget(MaterialApp(
        home: PushSetupScreen(push: push, catalog: catalog, screen: screen),
        onGenerateRoute: (settings) => MaterialPageRoute<void>(
            settings: settings,
            builder: (_) =>
                Scaffold(body: Text('Destination ${settings.name}'))),
      ));
      await settleAsync(tester);
    }

    testWidgets(
        'the prompt is shown only after the person chooses to turn push on',
        (tester) async {
      final f = gateway();
      final source = FakeSource(answer: PushPermission.granted);
      await open(
          tester,
          PushRegistration(f.account, source, TestDevice(),
              platform: 'android'));
      expect(source.prompts, 0);
      await tester.tap(find.byKey(const ValueKey('enable-push')));
      await settleAsync(tester);
      expect(source.prompts, 1);
      expect(find.byKey(const ValueKey('push-on')), findsOneWidget);
      expect(registrations(f), hasLength(1));
    });

    testWidgets(
        'a refusal opens M-424, which offers the phone settings and never prompts',
        (tester) async {
      final f = gateway();
      final source = FakeSource(answer: PushPermission.denied);
      await open(
          tester,
          PushRegistration(f.account, source, TestDevice(),
              platform: 'android'));
      await tester.tap(find.byKey(const ValueKey('enable-push')));
      await settleAsync(tester);
      expect(find.text('Destination /mobile/M-424'), findsOneWidget);
      expect(registrations(f), isEmpty);
    });

    testWidgets('M-424 opens the settings and checks again without a prompt',
        (tester) async {
      final f = gateway();
      final device = TestDevice();
      final source = FakeSource(current: PushPermission.denied);
      await open(tester,
          PushRegistration(f.account, source, device, platform: 'android'),
          screen: NotificationScreens.pushDenied);
      expect(find.byKey(const ValueKey('push-denied')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('open-settings')));
      await settleAsync(tester);
      expect(device.settingsCalls, 1);
      source.current = PushPermission.granted;
      await tester.tap(find.byKey(const ValueKey('check-again')));
      await settleAsync(tester);
      expect(find.byKey(const ValueKey('push-on')), findsOneWidget);
      expect(source.prompts, 0);
    });

    testWidgets('a failed registration offers a retry', (tester) async {
      final f = gateway(answer: () => {'detail': 'down'}, status: 503);
      await open(
          tester,
          PushRegistration(f.account,
              FakeSource(current: PushPermission.granted), TestDevice(),
              platform: 'android'));
      expect(find.byKey(const ValueKey('push-failed')), findsOneWidget);
      expect(find.byKey(const ValueKey('retry-push')), findsOneWidget);
    });
  });
}
