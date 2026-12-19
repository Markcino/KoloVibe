import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:image_picker/image_picker.dart';
import 'package:kolovibe/core/network/api_client.dart';
import 'package:kolovibe/core/security/credential_store.dart';
import 'package:kolovibe/features/account/live_account_repository.dart';
import 'package:kolovibe/features/account/live_profile_photo_repository.dart';
import 'package:kolovibe/features/account/profile_photo_sheet.dart';

class _Credentials implements CredentialStore {
  String? value = 'local-refresh';
  @override
  Future<void> clearRefreshToken() async => value = null;
  @override
  Future<String?> readRefreshToken() async => value;
  @override
  Future<void> writeRefreshToken(String token) async => value = token;
}

const account = '11111111-1111-4111-8111-111111111111';
const asset = '22222222-2222-4222-8222-222222222222';
const derivative = '33333333-3333-4333-8333-333333333333';
const photoId = '44444444-4444-4444-8444-444444444444';
final png = Uint8List.fromList(
    [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1, 2, 3, 4]);

Map<String, Object?> view(String state, {String? reason}) => {
      'id': photoId,
      'state': state,
      'derivative_id': derivative,
      'submitted_at': '2026-12-13T08:00:00+00:00',
      if (reason != null) 'reason_code': reason,
    };

Map<String, Object?> handoff({Map<String, String>? headers}) => {
      'asset_id': asset,
      'upload_url': 'https://r2.example.test/q?sig=1',
      'expires_at': DateTime.now()
          .toUtc()
          .add(const Duration(minutes: 10))
          .toIso8601String(),
      'upload_headers': headers ??
          {
            'Content-Type': 'image/png',
            'Content-Length': '${png.length}',
            'If-None-Match': '*'
          },
    };

class Harness {
  Harness(
      {this.handoffBody,
      this.states = const ['processing', 'ready'],
      this.putStatus = 200});
  final Map<String, Object?>? handoffBody;
  final List<String> states;
  final int putStatus;
  final requests = <http.BaseRequest>[];
  final bodies = <String, Object?>{};
  var _poll = 0;

  LiveProfilePhotoRepository repository() {
    final api = ApiClient('https://api.example.test/api/v1',
        client: MockClient((request) async {
      final path = request.url.path;
      if (path.endsWith('/auth/refresh')) {
        return http.Response(
            jsonEncode({'access_token': 'access', 'refresh_token': 'r2'}), 200);
      }
      requests.add(request);
      expect(request.headers['Authorization'], 'Bearer access');
      if (path.endsWith('/me/image-assets')) {
        bodies['intent'] = jsonDecode(request.body);
        bodies['intent_key'] = request.headers['Idempotency-Key'];
        return http.Response(jsonEncode(handoffBody ?? handoff()), 202);
      }
      if (path.contains('/me/image-assets/')) {
        final state = states[_poll < states.length ? _poll : states.length - 1];
        _poll++;
        return http.Response(
            jsonEncode({
              'id': asset,
              'state': state,
              'purpose': 'avatar_profile',
              'subject_id': account,
              if (state == 'ready') 'derivative_id': derivative,
              if (state == 'rejected') 'reason_code': 'unsupported_format',
            }),
            path.endsWith('/complete') ? 202 : 200);
      }
      if (path.endsWith('/me/profile-photo')) {
        if (request.method == 'PUT') {
          bodies['submit'] = jsonDecode(request.body);
          return http.Response(
              jsonEncode({'photo': null, 'review': view('pending')}), 201);
        }
        return http.Response(jsonEncode({'photo': null, 'review': null}), 200);
      }
      return http.Response('{}', 404);
    }));
    final uploads = MockClient((request) async {
      bodies['put_url'] = request.url.toString();
      bodies['put_headers'] = request.headers;
      bodies['put_body'] = request.bodyBytes;
      return http.Response('', putStatus);
    });
    return LiveProfilePhotoRepository(
        LiveAccountRepository(api, _Credentials()),
        uploadClient: uploads,
        pollInterval: Duration.zero);
  }
}

/// Lets the real (mock) network finish; pumpAndSettle cannot while a spinner runs.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 30; i++) {
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(milliseconds: 5)));
    await tester.pump(const Duration(milliseconds: 1));
  }
}

void main() {
  test('replace uploads with the signed headers, waits for ready and submits',
      () async {
    final harness = Harness();
    final state = await harness.repository().replace(account, png, 'image/png');
    expect(state.pending, isTrue);
    expect(harness.bodies['intent'], {
      'purpose': 'avatar_profile',
      'subject_id': account,
      'content_type': 'image/png',
      'size_bytes': png.length,
      'sha256': sha256.convert(png).toString(),
    });
    expect(
        harness.bodies['intent_key'], matches(RegExp(r'^[A-Za-z0-9_-]{32}$')));
    expect(harness.bodies['put_url'], 'https://r2.example.test/q?sig=1');
    final headers = harness.bodies['put_headers'] as Map<String, String>;
    expect(headers['Content-Type'], startsWith('image/png'));
    expect(headers['If-None-Match'], '*');
    expect(headers.containsKey('Authorization'), isFalse);
    expect(harness.bodies['put_body'], png);
    expect(harness.bodies['submit'], {'asset_id': asset});
    expect(harness.requests.map((r) => '${r.method} ${r.url.path}').toList(), [
      'POST /api/v1/me/image-assets',
      'POST /api/v1/me/image-assets/$asset/complete',
      'GET /api/v1/me/image-assets/$asset',
      'PUT /api/v1/me/profile-photo',
    ]);
  });

  test('a mismatched handoff, failed upload or rejected image stops early',
      () async {
    for (final bad in [
      handoff(headers: {
        'Content-Type': 'image/jpeg',
        'Content-Length': '${png.length}',
        'If-None-Match': '*'
      }),
      {...handoff(), 'upload_url': 'http://r2.example.test/q'},
      {...handoff(), 'extra': 1},
    ]) {
      final harness = Harness(handoffBody: bad);
      await expectLater(harness.repository().replace(account, png, 'image/png'),
          throwsA(isA<ApiFailure>()));
      expect(harness.bodies.containsKey('put_url'), isFalse);
    }
    final failed = Harness(putStatus: 403);
    await expectLater(failed.repository().replace(account, png, 'image/png'),
        throwsA(isA<ApiFailure>()));
    expect(failed.bodies.containsKey('submit'), isFalse);
    final rejected = Harness(states: ['rejected']);
    await expectLater(
        rejected.repository().replace(account, png, 'image/png'),
        throwsA(
            isA<ApiFailure>().having((f) => f.code, 'code', 'image_rejected')));
    expect(rejected.bodies.containsKey('submit'), isFalse);
  });

  test('invalid local input never reaches the server', () async {
    final harness = Harness();
    for (final call in [
      () => harness.repository().replace('me', png, 'image/png'),
      () => harness.repository().replace(account, png, 'image/gif'),
      () => harness.repository().replace(account, Uint8List(0), 'image/png'),
      () => harness
          .repository()
          .replace(account, Uint8List(profilePhotoMaxBytes + 1), 'image/png'),
    ]) {
      await expectLater(call(), throwsA(isA<FormatException>()));
    }
    expect(harness.requests, isEmpty);
  });

  test('photo state answers are checked strictly', () {
    expect(
        ProfilePhotoState.fromJson({'photo': view('approved'), 'review': null})
            .photo!
            .state,
        'approved');
    for (final bad in [
      {'photo': view('pending'), 'review': null},
      {'photo': null, 'review': view('approved')},
      {
        'photo': null,
        'review': {...view('pending'), 'account_id': account}
      },
      {'photo': null, 'review': view('pending', reason: 'spam')},
      {'photo': null},
    ]) {
      expect(() => ProfilePhotoState.fromJson(bad), throwsFormatException,
          reason: '$bad');
    }
  });

  test('image types come from the bytes, not the name', () {
    expect(sniffImageType(png), 'image/png');
    expect(sniffImageType(Uint8List.fromList([0xFF, 0xD8, 0xFF, 0xE0])),
        'image/jpeg');
    expect(
        sniffImageType(Uint8List.fromList(
            [...'RIFF'.codeUnits, 0, 0, 0, 0, ...'WEBP'.codeUnits])),
        'image/webp');
    expect(sniffImageType(Uint8List.fromList('GIF89a'.codeUnits)), isNull);
  });

  testWidgets('the sheet submits a chosen photo and shows it waits for review',
      (tester) async {
    final harness = Harness();
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(
            body: ProfilePhotoSheet(
                repository: harness.repository(),
                accountId: account,
                pick: () async => XFile.fromData(png, name: 'me.gif')))));
    await settle(tester);
    expect(find.text('You have no profile photo. People see your initial.'),
        findsOneWidget);
    await tester.tap(find.text('Choose a photo'));
    await settle(tester);
    expect(find.textContaining('waiting for review'), findsOneWidget);
    expect(harness.bodies['submit'], {'asset_id': asset});
    final choose = tester.widget<FilledButton>(find.byType(FilledButton));
    expect(choose.onPressed, isNull);
    expect(find.text('Remove photo'), findsOneWidget);
  });

  testWidgets('an unavailable service explains itself without a crash',
      (tester) async {
    final api = ApiClient('https://api.example.test/api/v1',
        client: MockClient((request) async {
      if (request.url.path.endsWith('/auth/refresh')) {
        return http.Response(
            jsonEncode({'access_token': 'access', 'refresh_token': 'r2'}), 200);
      }
      return http.Response(
          jsonEncode({'detail': 'Images temporarily unavailable'}), 503);
    }));
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(
            body: ProfilePhotoSheet(
                repository: LiveProfilePhotoRepository(
                    LiveAccountRepository(api, _Credentials())),
                accountId: account))));
    await settle(tester);
    expect(find.text('Profile photos are not available yet. Try again later.'),
        findsOneWidget);
  });
}
