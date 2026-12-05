// Notifications inbox and preferences M-420..M-425 (#309, Flutter scope): the repository over a recording fake
// gateway, the screens with real parsing, the closed feature flag and the route range. Response shapes follow the
// merged Identity notifications service and Gateway checks (services/identity/service/notifications.py,
// services/gateway/service/notifications.py) and DOC-205.
import 'dart:async';
import 'dart:ui' show SemanticsAction;
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:kolovibe/app/app_dependencies.dart';
import 'package:kolovibe/app/app_session.dart';
import 'package:kolovibe/app/kolovibe_app.dart';
import 'package:kolovibe/app/routes/account_routes.dart';
import 'package:kolovibe/app/routes/notifications_routes.dart';
import 'package:kolovibe/app/routes/route_context.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/core/network/api_client.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/notifications/live_notifications_repository.dart';
import 'package:kolovibe/features/account/live_account_flow.dart';
import 'package:kolovibe/features/notifications/notification_inbox_screen.dart';
import 'package:kolovibe/features/notifications/notification_models.dart';
import 'package:kolovibe/features/notifications/notification_preferences_screens.dart';
import 'package:kolovibe/features/notifications/notification_screens.dart';
import 'package:kolovibe/features/notifications/notification_ui.dart';

import 'support/audit_harness.dart' show AuditViewport, settleAsync;
import 'support/business_harness.dart';
import 'support/business_screen_harness.dart';
import 'fl_a_support.dart' show legalState;

const videoNotice = '00000000-0000-4000-8000-0000000000a1';
const plainNotice = '00000000-0000-4000-8000-0000000000a2';
const eventNotice = '00000000-0000-4000-8000-0000000000a3';
const privacyNotice = '00000000-0000-4000-8000-0000000000a4';
const videoId = '00000000-0000-4000-8000-0000000000b1';
const eventId = '00000000-0000-4000-8000-0000000000b2';
const privacyRequestId = '00000000-0000-4000-8000-0000000000b3';

Map<String, dynamic> noticeJson(String id,
        {String key = 'NT-CR-UPLOAD',
        String title = 'There is an update on your video',
        String created = '2026-12-03T10:00:00+00:00',
        String? read,
        Map<String, dynamic>? target}) =>
    {
      'id': id,
      'key': key,
      'created_at': created,
      'read_at': read,
      'title': title,
      'target': target,
    };

Map<String, dynamic> target(String type, String id,
        [Map<String, dynamic> context = const {}]) =>
    {'type': type, 'id': id, 'context': context};

List<Map<String, dynamic>> threeNotices() => [
      noticeJson(videoNotice, target: target('video', videoId)),
      noticeJson(plainNotice,
          key: 'NT-SEC',
          title: 'There was a security change on your account',
          created: '2026-12-02T09:00:00+00:00',
          read: '2026-12-02T09:05:00+00:00'),
      noticeJson(eventNotice,
          key: 'NT-EV',
          title: 'There is an update on your event or ticket',
          created: '2026-12-01T08:00:00+00:00',
          target: target('event', eventId)),
    ];

Map<String, dynamic> prefsJson(
        {int version = 3,
        bool activityPush = true,
        Map<String, dynamic> quiet = const {'enabled': false}}) =>
    {
      'categories': [
        {'category': 'security', 'inbox': true, 'push': false, 'email': true},
        {
          'category': 'account_safety',
          'inbox': true,
          'push': true,
          'email': true
        },
        {
          'category': 'activity',
          'inbox': true,
          'push': activityPush,
          'email': false
        },
        {
          'category': 'transactional',
          'inbox': true,
          'push': true,
          'email': true
        },
        {
          'category': 'marketing',
          'inbox': false,
          'push': false,
          'email': false
        },
      ],
      'quiet_hours': quiet,
      'version': version,
    };

Reply ok(Map<String, dynamic> body, [int status = 200]) =>
    (status: status, body: body);
Reply refused(int status, String code, [String detail = 'Refused']) =>
    (status: status, body: {'detail': detail, 'code': code});

Reply standard(Recorded r) => switch ((r.method, r.path)) {
      ('GET', '/me/notifications') =>
        ok({'items': threeNotices(), 'next_cursor': null}),
      ('GET', '/me/notifications/unread-count') => ok({'unread_count': 2}),
      ('POST', '/me/notifications/$videoNotice/read') => ok({
          'notification_id': videoNotice,
          'read_at': '2026-12-03T11:00:00+00:00'
        }, 202),
      ('POST', '/me/notifications/$eventNotice/read') => ok({
          'notification_id': eventNotice,
          'read_at': '2026-12-03T11:00:00+00:00'
        }, 202),
      ('POST', '/me/notifications/$privacyNotice/read') => ok({
          'notification_id': privacyNotice,
          'read_at': '2026-12-03T11:00:00+00:00'
        }, 202),
      ('POST', '/me/notifications/read-all') => ok({
          'through_created_at': '2026-12-03T10:00:00+00:00',
          'read_at': '2026-12-03T11:00:00+00:00',
          'updated_count': 2
        }, 202),
      ('DELETE', '/me/notifications/$plainNotice') => ok({}, 204),
      ('GET', '/me/notification-preferences') => ok(prefsJson()),
      ('GET', '/me/privacy-requests') => ok({
          'items': [
            {
              'id': privacyRequestId,
              'kind': 'deletion',
              'status': 'in_review',
              'created_at': '2026-12-01T08:00:00+00:00'
            }
          ]
        }),
      ('PUT', '/me/notification-preferences') => ok(prefsJson(
          version: 4,
          activityPush: false,
          quiet: (r.body as Map)['quiet_hours'] as Map<String, dynamic>? ??
              const {'enabled': false})),
      _ => failure(404),
    };

class NotificationsBed {
  NotificationsBed({Reply Function(Recorded)? answer, bool signedIn = true})
      : harness =
            BusinessHarness(signedIn: signedIn, answer: answer ?? standard) {
    repository = LiveNotificationsRepository(harness.account);
    bed = ScreenBed(harness);
  }
  final BusinessHarness harness;
  late final LiveNotificationsRepository repository;
  late final ScreenBed bed;
  List<Recorded> get requests => harness.requests;
  Iterable<Recorded> writes() => requests.where((r) => r.method != 'GET');
}

class LateCountExpiredReadRepository extends LiveNotificationsRepository {
  LateCountExpiredReadRepository(super.account);
  final pendingCount = Completer<int>();

  @override
  Future<int> unreadCount() => pendingCount.future;

  @override
  Future<DateTime> markRead(String notificationId, {required String key}) =>
      Future.error(const ApiFailure(401, 'Session expired'));
}

void noOverflow(WidgetTester tester) => expect(tester.takeException(), isNull);

Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(ValueKey(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await settleAsync(tester);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('repository', () {
    test('the inbox is private: session, bounded page and unread filter',
        () async {
      final n = NotificationsBed();
      final page = await n.repository.inbox(unreadOnly: true);
      expect(page.items, hasLength(3));
      expect(page.items.first.unread, isTrue);
      expect(page.items.first.target!.type, 'video');
      expect(page.items[1].unread, isFalse);
      final request = n.requests.single;
      expect(request.headers['Authorization'], 'Bearer access');
      expect(request.query, {'limit': '20', 'unread_only': 'true'});
    });

    test('an unexpected field or unknown key is a failure, never partial data',
        () async {
      for (final bad in [
        {...noticeJson(videoNotice), 'body': 'private text'},
        noticeJson(videoNotice, key: 'NT-UNKNOWN'),
        noticeJson(videoNotice, target: target('url', videoId)),
        noticeJson(videoNotice,
            target: target('video', videoId, {'account_id': videoId})),
        noticeJson(videoNotice, created: '2026-12-03T10:00:00'),
      ]) {
        final n = NotificationsBed(
            answer: (_) => ok({
                  'items': [bad],
                  'next_cursor': null
                }));
        await expectLater(n.repository.inbox(), throwsFormatException);
      }
    });

    test('mark read sends no body, with a key, and checks the answer',
        () async {
      final n = NotificationsBed();
      final when = await n.repository.markRead(videoNotice, key: 'k' * 32);
      expect(when, DateTime.utc(2026, 12, 3, 11));
      final request = n.requests.single;
      expect((request.method, request.path),
          ('POST', '/me/notifications/$videoNotice/read'));
      expect(request.body, isNull);
      expectKey(request);

      final wrong = NotificationsBed(
          answer: (_) => ok({
                'notification_id': plainNotice,
                'read_at': '2026-12-03T11:00:00+00:00'
              }, 202));
      await expectLater(wrong.repository.markRead(videoNotice, key: 'k' * 32),
          throwsFormatException);
    });

    test('mark all read names the newest time exactly as the service sent it',
        () async {
      final n = NotificationsBed();
      final result = await n.repository
          .markAllRead('2026-12-03T10:00:00+00:00', key: 'k' * 32);
      expect(result.updated, 2);
      expect(n.requests.single.body,
          {'through_created_at': '2026-12-03T10:00:00+00:00'});
      expectKey(n.requests.single);
      await expectLater(n.repository.markAllRead('yesterday', key: 'k' * 32),
          throwsFormatException);
      expect(n.requests, hasLength(1));
    });

    test('remove sends DELETE with a key; a bad id is refused before sending',
        () async {
      final n = NotificationsBed();
      await n.repository.remove(plainNotice, key: 'k' * 32);
      expect((n.harness.last.method, n.harness.last.path),
          ('DELETE', '/me/notifications/$plainNotice'));
      expectKey(n.harness.last);
      expect(() => n.repository.remove('../me', key: 'k' * 32),
          throwsArgumentError);
      expect(n.requests, hasLength(1));
    });

    test(
        'preferences parse; a save sends categories and version, quiet hours '
        'only when asked', () async {
      final n = NotificationsBed();
      final prefs = await n.repository.preferences();
      expect(prefs.version, 3);
      expect(prefs[NotificationCategory.activity]!.push, isTrue);
      expect(prefs.quietHours.enabled, isFalse);

      await n.repository.save(
          prefs.withChoice(prefs[NotificationCategory.activity]!
              .withChannel(NotificationChannel.push, false)),
          key: 'k' * 32);
      final body = n.harness.last.body as Map<String, dynamic>;
      expect(body.keys.toSet(), {'categories', 'version'});
      expect(body['version'], 3);
      expect((body['categories'] as List)[2], {
        'category': 'activity',
        'push': false,
        'email': false,
        'inbox': true
      });
      expectKey(n.harness.last);

      await n.repository.save(prefs,
          quietHours: const QuietHours.on(
              timezone: 'Africa/Monrovia', start: '22:00', end: '07:00'),
          key: 'k' * 32);
      expect((n.harness.last.body as Map)['quiet_hours'], {
        'enabled': true,
        'timezone': 'Africa/Monrovia',
        'start': '22:00',
        'end': '07:00'
      });
    });

    test('preferences with a broken shape are refused', () async {
      for (final bad in [
        {...prefsJson(), 'extra': 1},
        prefsJson(quiet: {'enabled': true}),
        prefsJson(quiet: {
          'enabled': true,
          'timezone': 'UTC',
          'start': '25:00',
          'end': '07:00'
        }),
        {
          ...prefsJson(),
          'categories': [
            {
              'category': 'activity',
              'inbox': true,
              'push': true,
              'email': false
            },
            {
              'category': 'activity',
              'inbox': true,
              'push': true,
              'email': false
            },
          ]
        },
        prefsJson(version: 0),
      ]) {
        final n = NotificationsBed(answer: (_) => ok(bad));
        await expectLater(n.repository.preferences(), throwsFormatException);
      }
    });
  });

  group('destinations', () {
    NotificationTarget t(String type,
            [Map<String, String> context = const {}]) =>
        NotificationTarget(type, videoId, context);

    test('known targets open their screen; others open nothing', () {
      expect(destinationFor(t('video'), events: false)!.name, '/mobile/M-025');
      expect(
          destinationFor(t('creator'), events: false)!.name, '/mobile/M-026');
      // Identity currently projects comment targets with an empty context, so
      // a video id cannot be inferred safely from the comment id.
      expect(destinationFor(t('comment', {'video_id': eventId}), events: false),
          isNull);
      expect(destinationFor(t('comment'), events: false), isNull);
      // The target id must be resolved against the account's own receipts
      // before selecting the access or deletion screen.
      expect(destinationFor(t('privacy_request'), events: false), isNull);
      expect(destinationFor(t('event'), events: false), isNull);
      expect(destinationFor(t('event'), events: true)!.name, '/mobile/M-147');
      expect(destinationFor(t('order'), events: true)!.name, '/mobile/M-152');
      expect(destinationFor(t('payout'), events: true), isNull);
      expect(destinationFor(t('privacy_request'), events: true), isNull);
      expect(destinationFor(null, events: true), isNull);
    });
  });

  group('M-420 inbox', () {
    Future<NotificationsBed> pump(WidgetTester tester,
        {Reply Function(Recorded)? answer,
        bool events = false,
        bool signedIn = true,
        AuditViewport viewport = AuditViewport.standard,
        double textScale = 1}) async {
      final n = NotificationsBed(answer: answer, signedIn: signedIn);
      await n.bed.pump(
          tester,
          (c) => NotificationInboxScreen(
              repository: n.repository, catalog: c, events: events),
          viewport: viewport,
          textScale: textScale);
      return n;
    }

    testWidgets('shows the notices, the unread count and the new marks',
        (tester) async {
      await pump(tester);
      expect(find.text('Your inbox'), findsOneWidget);
      expect(find.text('2 unread notices'), findsOneWidget);
      expect(find.text('There is an update on your video'), findsOneWidget);
      expect(find.text('There was a security change on your account'),
          findsOneWidget);
      expect(find.text('New'), findsNWidgets(2));
      expect(
          find.bySemanticsLabel(RegExp(
              r'^Unread\. There is an update on your video\. Activity\.')),
          findsOneWidget);
      noOverflow(tester);
    });

    testWidgets('opening an unread notice marks it read, then opens its target',
        (tester) async {
      final n = await pump(tester);
      await n.bed.tap(tester, 'There is an update on your video');
      final read = n.writes().single;
      expect(read.path, '/me/notifications/$videoNotice/read');
      expectKey(read);
      expect(n.bed.last, 'M-025:$videoId');
      await n.bed.back(tester);
      // Tapping scrolled the notice to the top; scroll back up to the header.
      await tester.scrollUntilVisible(find.text('1 unread notice'), -100,
          scrollable: find.byType(Scrollable).first);
      expect(find.text('1 unread notice'), findsOneWidget);
      expect(find.text('New'), findsOneWidget);
    });

    testWidgets('notice exposes an accessible tap action', (tester) async {
      final handle = tester.ensureSemantics();
      await pump(tester);
      final notice = find.bySemanticsLabel(
          RegExp(r'^Unread\. There is an update on your video\. Activity\.'));
      expect(
          tester
              .getSemantics(notice)
              .getSemanticsData()
              .hasAction(SemanticsAction.tap),
          isTrue);
      expect(tester.getSemantics(notice).getSemanticsData().hint,
          'Mark read and open');
      final readNotice = find.bySemanticsLabel(
          RegExp(r'^There was a security change on your account\. Security\.'));
      expect(
          tester
              .getSemantics(readNotice)
              .getSemanticsData()
              .hasAction(SemanticsAction.tap),
          isFalse);
      handle.dispose();
    });

    testWidgets('a read notice with no screen sends nothing and opens nothing',
        (tester) async {
      final n = await pump(tester);
      await n.bed.tap(tester, 'There was a security change on your account');
      expect(n.writes(), isEmpty);
      expect(n.bed.pushed, isEmpty);
    });

    testWidgets('a read notice with no destination is not an accessible button',
        (tester) async {
      final handle = tester.ensureSemantics();
      await pump(tester);
      final notice = find.bySemanticsLabel(
          RegExp(r'^There was a security change on your account'));
      final data = tester.getSemantics(notice).getSemanticsData();
      expect(data.hasAction(SemanticsAction.tap), isFalse);
      expect(data.flagsCollection.isButton, isFalse);
      handle.dispose();
    });

    testWidgets('an unread notice without a destination says mark as read',
        (tester) async {
      final handle = tester.ensureSemantics();
      await pump(tester,
          answer: (r) => r.path == '/me/notifications'
              ? ok({
                  'items': [
                    noticeJson(videoNotice,
                        title: 'A notice with no destination', target: null)
                  ],
                  'next_cursor': null
                })
              : standard(r));
      final notice = find
          .bySemanticsLabel(RegExp(r'^Unread\. A notice with no destination'));
      final data = tester.getSemantics(notice).getSemanticsData();
      expect(data.hasAction(SemanticsAction.tap), isTrue);
      expect(data.hint, 'Mark read');
      expect(find.text('Mark as read'), findsOneWidget);
      expect(find.text('Open'), findsNothing);
      handle.dispose();
    });

    testWidgets('privacy request notice resolves its exact receipt first',
        (tester) async {
      final n = await pump(tester,
          answer: (r) => r.path == '/me/notifications'
              ? ok({
                  'items': [
                    noticeJson(privacyNotice,
                        key: 'NT-PV-REQUEST',
                        title: 'There is an update on your privacy request',
                        target: target('privacy_request', privacyRequestId))
                  ],
                  'next_cursor': null
                })
              : standard(r));
      await n.bed.tap(tester, 'There is an update on your privacy request');
      expect(n.bed.last, 'M-093:$privacyRequestId');
      expect(n.requests.any((r) => r.path == '/me/privacy-requests'), isTrue);
      expect(n.writes().single.path, '/me/notifications/$privacyNotice/read');
    });

    testWidgets('unresolved privacy request never opens another request',
        (tester) async {
      final n = await pump(tester,
          answer: (r) => r.path == '/me/notifications'
              ? ok({
                  'items': [
                    noticeJson(privacyNotice,
                        key: 'NT-PV-REQUEST',
                        title: 'There is an update on your privacy request',
                        target: target('privacy_request', eventId))
                  ],
                  'next_cursor': null
                })
              : standard(r));
      await n.bed.tap(tester, 'There is an update on your privacy request');
      expect(n.bed.pushed, isEmpty);
      expect(n.writes().single.path, '/me/notifications/$privacyNotice/read');
    });

    testWidgets('an event notice opens Events only while Events are open',
        (tester) async {
      var n = await pump(tester);
      await n.bed.tap(tester, 'There is an update on your event or ticket');
      expect(n.writes().single.path, '/me/notifications/$eventNotice/read');
      expect(n.bed.pushed, isEmpty);

      n = await pump(tester, events: true);
      await n.bed.tap(tester, 'There is an update on your event or ticket');
      expect(n.bed.last, 'M-147:$eventId');
    });

    testWidgets('a failed read is explained, and a retry reuses the same key',
        (tester) async {
      var fail = true;
      final n = await pump(tester,
          answer: (r) => r.method == 'POST' && fail
              ? refused(503, 'identity_unavailable')
              : standard(r));
      await n.bed.tap(tester, 'There is an update on your event or ticket');
      expect(find.text('Not done'), findsOneWidget);
      fail = false;
      await n.bed.tap(tester, 'There is an update on your event or ticket');
      final keys = n.writes().map((r) => r.headers['Idempotency-Key']).toList();
      expect(keys, hasLength(2));
      expect(keys[0], keys[1]);
    });

    testWidgets('mark all as read asks first, then names the newest notice',
        (tester) async {
      final n = await pump(tester);
      await tapKey(tester, 'mark-all-read');
      expect(find.byKey(const ValueKey('read-all-dialog')), findsOneWidget);
      await tester.tap(find.text('Cancel'));
      await settleAsync(tester);
      expect(n.writes(), isEmpty);

      await tapKey(tester, 'mark-all-read');
      await tapKey(tester, 'read-all-confirm');
      final write = n.writes().single;
      expect(write.path, '/me/notifications/read-all');
      expect(write.body, {'through_created_at': '2026-12-03T10:00:00+00:00'});
      expectKey(write);
      expect(find.text('New'), findsNothing);
      expect(find.text('2 notices marked read.'), findsOneWidget);
    });

    testWidgets('removing asks first, then removes the notice', (tester) async {
      final n = await pump(tester);
      await tapKey(tester, 'remove-$plainNotice');
      expect(find.text('Remove this notice?'), findsOneWidget);
      await tester.tap(find.text('Keep'));
      await settleAsync(tester);
      expect(n.writes(), isEmpty);

      await tapKey(tester, 'remove-$plainNotice');
      await tapKey(tester, 'remove-confirm');
      final write = n.writes().single;
      expect((write.method, write.path),
          ('DELETE', '/me/notifications/$plainNotice'));
      expectKey(write);
      expect(find.text('There was a security change on your account'),
          findsNothing);
    });

    testWidgets('unread only asks the service for unread notices',
        (tester) async {
      final n = await pump(tester);
      await tapKey(tester, 'unread-only');
      final lists =
          n.requests.where((r) => r.path == '/me/notifications').toList();
      expect(lists.last.query['unread_only'], 'true');
    });

    testWidgets('M-421 an empty inbox says so and still offers the choices',
        (tester) async {
      await pump(tester,
          answer: (r) => r.path == '/me/notifications'
              ? ok({'items': [], 'next_cursor': null})
              : r.path.endsWith('unread-count')
                  ? ok({'unread_count': 0})
                  : standard(r));
      expect(find.text('You are all caught up'), findsOneWidget);
      expect(find.text('No unread notices'), findsOneWidget);
      expect(find.text('Notification choices'), findsOneWidget);
      expect(
          tester
              .widget<OutlinedButton>(find.ancestor(
                  of: find.text('Mark all as read'),
                  matching: find.byType(OutlinedButton)))
              .onPressed,
          isNull);
    });

    testWidgets('M-421 offline shows the offline state and retries',
        (tester) async {
      var down = true;
      final n =
          await pump(tester, answer: (r) => down ? offline() : standard(r));
      expect(find.text('You are offline'), findsOneWidget);
      down = false;
      await n.bed.tap(tester, 'Try again');
      expect(find.text('There is an update on your video'), findsOneWidget);
    });

    testWidgets('an unread count that fails does not hide the inbox',
        (tester) async {
      await pump(tester,
          answer: (r) => r.path.endsWith('unread-count')
              ? refused(503, 'identity_unavailable')
              : standard(r));
      expect(find.text('There is an update on your video'), findsOneWidget);
      expect(find.byKey(const ValueKey('unread-count')), findsNothing);
    });

    testWidgets('an expired unread-count session clears private notices',
        (tester) async {
      final n = await pump(tester,
          answer: (r) => r.path.endsWith('unread-count')
              ? refused(401, 'expired')
              : standard(r));
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.text('There is an update on your video'), findsNothing);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.returnTo, NotificationScreens.inbox);
    });

    testWidgets('an expired read action clears notices and offers sign in',
        (tester) async {
      final n = await pump(tester,
          answer: (r) => r.method == 'POST' && r.path.endsWith('/read')
              ? refused(401, 'expired')
              : standard(r));
      await n.bed.tap(tester, 'There is an update on your video');
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.text('There is an update on your video'), findsNothing);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.returnTo, NotificationScreens.inbox);
    });

    testWidgets('a late unread count cannot survive a newer expired session',
        (tester) async {
      final n = NotificationsBed();
      final repository = LateCountExpiredReadRepository(n.harness.account);
      await n.bed.pump(tester,
          (c) => NotificationInboxScreen(repository: repository, catalog: c),
          viewport: AuditViewport.standard);
      await settleAsync(tester);
      await n.bed.tap(tester, 'There is an update on your video');
      expect(find.text('Session expired'), findsOneWidget);
      repository.pendingCount.complete(2);
      await settleAsync(tester);
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.text('There is an update on your video'), findsNothing);
      expect(find.byKey(const ValueKey('unread-count')), findsNothing);
    });

    testWidgets('an expired remove action clears notices and offers sign in',
        (tester) async {
      final n = await pump(tester,
          answer: (r) =>
              r.method == 'DELETE' ? refused(401, 'expired') : standard(r));
      await tapKey(tester, 'remove-$plainNotice');
      await tapKey(tester, 'remove-confirm');
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.text('There was a security change on your account'),
          findsNothing);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.returnTo, NotificationScreens.inbox);
    });

    testWidgets('an expired read-all action clears notices and offers sign in',
        (tester) async {
      final n = await pump(tester,
          answer: (r) => r.path.endsWith('/read-all')
              ? refused(401, 'expired')
              : standard(r));
      await tapKey(tester, 'mark-all-read');
      await tapKey(tester, 'read-all-confirm');
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.text('There is an update on your video'), findsNothing);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.returnTo, NotificationScreens.inbox);
    });

    testWidgets('a signed-out person is offered sign in', (tester) async {
      final n = await pump(tester, signedIn: false);
      expect(find.text('Session expired'), findsOneWidget);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.screen, 4);
      expect(n.bed.pushed.last.returnTo, NotificationScreens.inbox);
    });

    testWidgets('pages load with Show more', (tester) async {
      final n = await pump(tester,
          answer: (r) => r.path == '/me/notifications'
              ? (r.query['cursor'] == null
                  ? ok({
                      'items': [threeNotices().first],
                      'next_cursor': 'next-page'
                    })
                  : ok({
                      'items': [threeNotices()[1]],
                      'next_cursor': null
                    }))
              : standard(r));
      await n.bed.tap(tester, 'Show more');
      expect(find.text('There was a security change on your account'),
          findsOneWidget);
      expect(find.text('Show more'), findsNothing);
    });

    testWidgets('an expired session while loading more offers sign in',
        (tester) async {
      final n = await pump(tester, answer: (r) {
        if (r.path != '/me/notifications') return standard(r);
        if (r.query['cursor'] != null) return refused(401, 'expired');
        return ok({
          'items': [threeNotices().first],
          'next_cursor': 'next-page'
        });
      });
      await n.bed.tap(tester, 'Show more');
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.text('There is an update on your video'), findsNothing);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.returnTo, NotificationScreens.inbox);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      await pump(tester, viewport: AuditViewport.small, textScale: 2);
      noOverflow(tester);
    });
  });

  group('M-422 preferences', () {
    Future<NotificationsBed> pump(WidgetTester tester,
        {Reply Function(Recorded)? answer,
        AuditViewport viewport = AuditViewport.standard,
        double textScale = 1}) async {
      final n = NotificationsBed(answer: answer);
      await n.bed.pump(
          tester,
          (c) => NotificationPreferencesScreen(
              repository: n.repository, catalog: c),
          viewport: viewport,
          textScale: textScale);
      return n;
    }

    SwitchListTile tile(WidgetTester tester, String key) =>
        tester.widget<SwitchListTile>(find.byKey(ValueKey(key)));

    testWidgets('required channels are on and cannot be changed',
        (tester) async {
      await pump(tester);
      expect(find.text('Notification choices'), findsOneWidget);
      expect(find.text('Notification preferences'), findsOneWidget);
      for (final key in [
        'switch-security-inbox',
        'switch-security-email',
        'switch-account_safety-inbox'
      ]) {
        await tester.ensureVisible(find.byKey(ValueKey(key)));
        expect(tile(tester, key).value, isTrue, reason: key);
        expect(tile(tester, key).onChanged, isNull, reason: key);
      }
      expect(tile(tester, 'switch-security-push').onChanged, isNotNull);
      // Marketing is never sent (NT-D2): no switches.
      expect(find.byKey(const ValueKey('switch-marketing-push')), findsNothing);
    });

    testWidgets('a change saves every category at the version that was read',
        (tester) async {
      final n = await pump(tester);
      await tapKey(tester, 'switch-activity-push');
      final write = n.writes().single;
      expect(write.method, 'PUT');
      expect(write.path, '/me/notification-preferences');
      final body = write.body as Map<String, dynamic>;
      expect(body['version'], 3);
      expect(body.containsKey('quiet_hours'), isFalse);
      expect(
          (body['categories'] as List)
              .firstWhere((c) => c['category'] == 'activity')['push'],
          isFalse);
      expectKey(write);
      expect(find.text('Notification choices saved.'), findsOneWidget);
      expect(tile(tester, 'switch-activity-push').value, isFalse);
    });

    testWidgets('a version conflict reloads the latest choices and says so',
        (tester) async {
      var reads = 0;
      final n = await pump(tester, answer: (r) {
        if (r.method == 'PUT') return refused(409, 'version_conflict');
        if (r.method == 'GET') {
          reads++;
          return ok(prefsJson(version: reads == 1 ? 3 : 7));
        }
        return standard(r);
      });
      await tapKey(tester, 'switch-activity-push');
      expect(find.textContaining('changed somewhere else'), findsOneWidget);
      expect(reads, 2);
      await tapKey(tester, 'switch-activity-push');
      final puts = n.writes().toList();
      expect((puts.last.body as Map)['version'], 7);
      expect(puts.first.headers['Idempotency-Key'],
          isNot(puts.last.headers['Idempotency-Key']));
    });

    testWidgets('a failed conflict reload hides stale choices until retry',
        (tester) async {
      var reads = 0;
      final n = await pump(tester, answer: (r) {
        if (r.method == 'PUT') return refused(409, 'version_conflict');
        if (r.method == 'GET') {
          reads++;
          if (reads == 2) return offline();
          return ok(prefsJson(version: reads == 1 ? 3 : 7));
        }
        return standard(r);
      });
      await tapKey(tester, 'switch-activity-push');
      expect(find.text('You are offline'), findsOneWidget);
      expect(find.textContaining('latest choices are shown'), findsNothing);
      expect(find.byKey(const ValueKey('switch-activity-push')), findsNothing);
      await n.bed.tap(tester, 'Try again');
      expect(tile(tester, 'switch-activity-push').value, isTrue);
      await tapKey(tester, 'switch-activity-push');
      expect((n.writes().last.body as Map)['version'], 7);
    });

    testWidgets('a refused required channel is explained', (tester) async {
      await pump(tester,
          answer: (r) => r.method == 'PUT'
              ? refused(400, 'mandatory_channel')
              : standard(r));
      await tapKey(tester, 'switch-security-push');
      expect(
          find.text(
              'Required security and account notices cannot be turned off.'),
          findsOneWidget);
    });

    testWidgets(
        'an expired preference write hides stale choices and offers sign in',
        (tester) async {
      final n = await pump(tester,
          answer: (r) =>
              r.method == 'PUT' ? refused(401, 'expired') : standard(r));
      await tapKey(tester, 'switch-activity-push');
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.byKey(const ValueKey('switch-activity-push')), findsNothing);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.returnTo, NotificationScreens.preferences);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      await pump(tester, viewport: AuditViewport.small, textScale: 2);
      noOverflow(tester);
    });
  });

  group('M-425 quiet hours', () {
    Future<NotificationsBed> pump(WidgetTester tester,
        {Reply Function(Recorded)? answer,
        AuditViewport viewport = AuditViewport.standard,
        double textScale = 1}) async {
      final n = NotificationsBed(answer: answer);
      await n.bed.pump(
          tester, (c) => QuietHoursScreen(repository: n.repository, catalog: c),
          viewport: viewport, textScale: textScale);
      return n;
    }

    Future<void> enter(WidgetTester tester, String key, String value) async {
      final field = find.descendant(
          of: find.byKey(ValueKey(key)), matching: find.byType(TextFormField));
      await tester.ensureVisible(field);
      await tester.enterText(field, value);
      await tester.pump();
    }

    testWidgets('turning on without a zone and times sends nothing',
        (tester) async {
      final n = await pump(tester);
      await tapKey(tester, 'quiet-hours-switch');
      await tapKey(tester, 'quiet-save');
      expect(find.text('Enter a time zone.'), findsOneWidget);
      expect(
          find.text('Enter a 24-hour time such as 22:00.'), findsNWidgets(2));
      expect(n.writes(), isEmpty);
    });

    testWidgets('the same start and end is refused before sending',
        (tester) async {
      final n = await pump(tester);
      await tapKey(tester, 'quiet-hours-switch');
      await enter(tester, 'quiet-timezone', 'Africa/Monrovia');
      await enter(tester, 'quiet-start', '22:00');
      await enter(tester, 'quiet-end', '22:00');
      await tapKey(tester, 'quiet-save');
      expect(find.text('The start and end must be different times.'),
          findsOneWidget);
      expect(n.writes(), isEmpty);
    });

    testWidgets('saves the window with the categories and version',
        (tester) async {
      final n = await pump(tester);
      await tapKey(tester, 'quiet-hours-switch');
      await enter(tester, 'quiet-timezone', 'Africa/Monrovia');
      await enter(tester, 'quiet-start', '22:00');
      await enter(tester, 'quiet-end', '07:00');
      await tapKey(tester, 'quiet-save');
      final write = n.writes().single;
      final body = write.body as Map<String, dynamic>;
      expect(body['quiet_hours'], {
        'enabled': true,
        'timezone': 'Africa/Monrovia',
        'start': '22:00',
        'end': '07:00'
      });
      expect(body['version'], 3);
      expect(body['categories'], hasLength(5));
      expectKey(write);
      expect(find.text('Quiet hours saved.'), findsOneWidget);
    });

    testWidgets('a saved window is shown, and turning it off sends only off',
        (tester) async {
      final n = await pump(tester,
          answer: (r) => r.method == 'GET'
              ? ok(prefsJson(quiet: {
                  'enabled': true,
                  'timezone': 'UTC',
                  'start': '23:00',
                  'end': '06:30'
                }))
              : standard(r));
      expect(find.text('UTC'), findsOneWidget);
      expect(find.text('06:30'), findsOneWidget);
      await tapKey(tester, 'quiet-hours-switch');
      await tapKey(tester, 'quiet-save');
      expect(
          (n.writes().single.body as Map)['quiet_hours'], {'enabled': false});
    });

    testWidgets('a zone the service does not know is explained',
        (tester) async {
      await pump(tester,
          answer: (r) => r.method == 'PUT'
              ? refused(400, 'invalid_quiet_hours')
              : standard(r));
      await tapKey(tester, 'quiet-hours-switch');
      await enter(tester, 'quiet-timezone', 'Mars/Olympus');
      await enter(tester, 'quiet-start', '22:00');
      await enter(tester, 'quiet-end', '07:00');
      await tapKey(tester, 'quiet-save');
      expect(
          find.textContaining('Check the time zone and times'), findsOneWidget);
    });

    testWidgets(
        'an expired quiet-hours write hides saved choices and offers sign in',
        (tester) async {
      final n = await pump(tester,
          answer: (r) =>
              r.method == 'PUT' ? refused(401, 'expired') : standard(r));
      await tapKey(tester, 'quiet-save');
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.byKey(const ValueKey('quiet-hours-switch')), findsNothing);
      await n.bed.tap(tester, 'Sign in');
      expect(n.bed.pushed.last.returnTo, NotificationScreens.quietHours);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      await pump(tester, viewport: AuditViewport.small, textScale: 2);
      noOverflow(tester);
    });
  });

  group('flag and routes', () {
    late DesignCatalog catalog;
    setUpAll(() async => catalog = await DesignCatalog.load());

    Widget? build(int screen, AppDependencies deps) =>
        notificationsRoute(RouteContext(
            route: ScreenRoute(screen),
            catalog: catalog,
            dependencies: deps,
            session: AppSession()));

    test('Notifications own M-420 to M-425 and nothing else', () {
      for (var screen = 420; screen <= 425; screen++) {
        final route = ScreenRoute(screen);
        expect(route.valid && route.isNotifications && !route.isEvents, isTrue,
            reason: 'M-$screen');
      }
      expect(const ScreenRoute(419).valid, isFalse);
      expect(const ScreenRoute(426).valid, isFalse);
      expect(const ScreenRoute(153).isEvents, isTrue);
      expect(const ScreenRoute(154).isEvents, isTrue);
      expect(const ScreenRoute(153).isNotifications, isFalse);
      expect(const ScreenRoute(154).isNotifications, isFalse);
      expect(const ScreenRoute(155).valid, isFalse);
      expect(const ScreenRoute(86).isNotifications, isFalse);
    });

    test('the flag is closed by default: no repository and no screens', () {
      expect(NotificationsFeature.enabled, isFalse);
      final closed = AppDependencies.live('https://api.example.test/api/v1');
      expect(closed.liveNotifications, isNull);
      for (var screen = 420; screen <= 425; screen++) {
        expect(build(screen, closed), isA<NotificationsUnavailableScreen>(),
            reason: 'M-$screen');
      }
      // M-086 stays with the Profile settings while the flag is closed.
      expect(build(86, closed), isNull);
      expect(build(85, closed), isNull);
      expect(build(420, const AppDependencies.unavailable()),
          isA<NotificationsUnavailableScreen>());
    });

    test('with the flag open each number gets its screen', () {
      final open = AppDependencies.live('https://api.example.test/api/v1',
          notificationsEnabled: true);
      expect(open.liveNotifications, isNotNull);
      expect(build(420, open), isA<NotificationInboxScreen>());
      expect(build(421, open), isA<NotificationInboxScreen>());
      expect(build(422, open), isA<NotificationPreferencesScreen>());
      expect(build(86, open), isA<NotificationPreferencesScreen>());
      expect(build(423, open), isA<NotificationsUnavailableScreen>());
      expect(build(424, open), isA<NotificationsUnavailableScreen>());
      expect(build(425, open), isA<QuietHoursScreen>());
      expect(build(85, open), isNull);
    });

    test('account navigation only changes return behavior for notifications',
        () {
      final deps = AppDependencies.live('https://api.example.test/api/v1');
      LiveAccountFlowScreen route(int destination) => accountRoute(RouteContext(
          route: ScreenRoute(4, returnTo: destination),
          catalog: catalog,
          dependencies: deps,
          session: AppSession()))! as LiveAccountFlowScreen;
      expect(
          route(NotificationScreens.inbox).returnTo, NotificationScreens.inbox);
      expect(route(NotificationScreens.settingsPreferences).returnTo, 86);
      expect(route(147).returnTo, isNull);
    });

    testWidgets('sign-in returns to the inbox after a failed attempt',
        (tester) async {
      var attempts = 0;
      final credentials = MemoryCredentials()..value = null;
      final client = MockClient((request) async {
        final path = request.url.path.replaceFirst('/api/v1', '');
        if (path == '/auth/login') {
          attempts++;
          return attempts == 1
              ? http.Response(jsonEncode({'detail': 'Invalid sign in'}), 401)
              : http.Response(
                  jsonEncode({
                    'access_token': 'access',
                    'refresh_token': 'refresh',
                    'user': {'id': '00000000-0000-4000-8000-000000000001'}
                  }),
                  200);
        }
        if (path == '/me/legal') {
          return http.Response(jsonEncode(legalState()), 200);
        }
        if (path == '/me/notifications') {
          return http.Response(
              jsonEncode({'items': threeNotices(), 'next_cursor': null}), 200);
        }
        if (path == '/me/notifications/unread-count') {
          return http.Response(jsonEncode({'unread_count': 2}), 200);
        }
        return http.Response('{}', 404);
      });
      final deps = AppDependencies.live('https://api.example.test/api/v1',
          client: client,
          credentialStore: credentials,
          notificationsEnabled: true);
      await tester.pumpWidget(KoloVibeApp(
          dependencies: deps, initialScreen: 420, catalog: catalog));
      await settleAsync(tester);
      expect(find.text('Session expired'), findsOneWidget);
      await tester.tap(find.text('Sign in'));
      await settleAsync(tester);
      await tester.enterText(
          find.byKey(const ValueKey('Email address')), 'mark@example.test');
      await tester.enterText(
          find.byKey(const ValueKey('Password')), 'test-password');
      final signIn = find.widgetWithText(FilledButton, 'Sign in');
      await tester.ensureVisible(signIn);
      await tester.pumpAndSettle();
      await tester.tap(signIn);
      await settleAsync(tester);
      expect(attempts, 1);
      expect(find.text('We couldn’t\nsign you in.'), findsOneWidget);
      await tester.enterText(
          find.byKey(const ValueKey('Password')), 'test-password');
      final retry = find.widgetWithText(FilledButton, 'Try signing in again');
      await tester.ensureVisible(retry);
      await tester.pumpAndSettle();
      await tester.tap(retry);
      await settleAsync(tester);
      expect(find.text('There is an update on your video'), findsOneWidget);
      expect(attempts, 2);
    });

    testWidgets('the unavailable notice sends nothing and offers no action',
        (tester) async {
      final n = NotificationsBed();
      await n.bed.pump(
          tester,
          (c) => NotificationsUnavailableScreen(
              route: const ScreenRoute(420), catalog: c));
      expect(find.text('Notifications are not available'), findsOneWidget);
      expect(find.byType(FilledButton), findsNothing);
      expect(n.requests, isEmpty);
    });

    testWidgets('the push screens say push is not set up and send nothing',
        (tester) async {
      final n = NotificationsBed();
      await n.bed.pump(
          tester,
          (c) => NotificationsUnavailableScreen.push(
              route: const ScreenRoute(423), catalog: c));
      expect(find.text('Push notifications are not set up'), findsOneWidget);
      expect(n.requests, isEmpty);
    });
  });
}
