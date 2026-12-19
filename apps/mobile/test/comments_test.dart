// Comment screens M-400..M-408 (#421, FP-CM): the repository over a recording fake gateway, the screens with real
// parsing, the closed feature flag and the route range. Response shapes follow the Engagement comments service and
// the Gateway checks (services/engagement/service/comments.py, services/gateway/service/comments.py) and DOC-205.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/app_dependencies.dart';
import 'package:kolovibe/app/app_session.dart';
import 'package:kolovibe/app/routes/account_routes.dart';
import 'package:kolovibe/app/routes/comments_routes.dart';
import 'package:kolovibe/app/routes/route_context.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/core/network/api_client.dart' show ApiFailure;
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/account/live_account_flow.dart';
import 'package:kolovibe/features/account/profile_photo_links.dart';
import 'package:kolovibe/features/comments/comment_manage_screens.dart';
import 'package:kolovibe/features/comments/comment_screens.dart';
import 'package:kolovibe/features/comments/comment_thread_screen.dart';
import 'package:kolovibe/features/comments/comment_ui.dart';
import 'package:kolovibe/features/comments/live_comments_repository.dart';

import 'package:kolovibe/shared/widgets/kolo_media.dart'
    show posterProviderOverride;
import 'support/audit_harness.dart' show AuditViewport, settleAsync;
import 'support/business_harness.dart';
import 'support/business_screen_harness.dart';

const video = '00000000-0000-4000-8000-0000000000a1';
const mine = '00000000-0000-4000-8000-0000000000c1';
const theirs = '00000000-0000-4000-8000-0000000000c2';
const removed = '00000000-0000-4000-8000-0000000000c3';
const posted = '00000000-0000-4000-8000-0000000000c4';
const ama = '00000000-0000-4000-8000-0000000000d1';
const kofi = '00000000-0000-4000-8000-0000000000d2';
const decision = '00000000-0000-4000-8000-0000000000e1';
const photo = '00000000-0000-4000-8000-0000000000f1';
const pixel =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';

Map<String, dynamic> comment(String id,
        {String? text = 'Great video',
        String state = 'published',
        String author = kofi,
        String name = 'Kofi',
        bool own = false,
        bool pinned = false,
        int replies = 0,
        String? parent,
        String? source,
        String? decisionId,
        bool appeal = false,
        String? photo,
        int version = 1}) =>
    {
      'id': id,
      'video_id': video,
      'parent_id': parent,
      'text': text,
      'state': state,
      'version': version,
      'created_at': '2026-12-02T10:00:00+00:00',
      'author': text == null
          ? null
          : {
              'public_account_id': author,
              'display_name': name,
              'avatar_asset_id': photo
            },
      'removal_source': source,
      'decision_id': decisionId,
      'appeal_allowed': appeal,
      'pinned': pinned,
      'visible_reply_count': replies,
      'own': own,
    };

Map<String, dynamic> listOf(List<Map<String, dynamic>> items,
        {bool off = false, String? next}) =>
    {'items': items, 'next_cursor': next, 'comments_off': off};

Map<String, dynamic> settingsJson(
        {bool enabled = true, String? pinned, int version = 3}) =>
    {
      'enabled': enabled,
      'pinned_comment_id': pinned,
      'word_list': ['spam'],
      'version': version
    };

Reply ok(Map<String, dynamic> body, [int status = 200]) =>
    (status: status, body: body);
Reply refused(int status, String code) =>
    (status: status, body: {'detail': 'Refused', 'code': code});

List<Map<String, dynamic>> threeComments() => [
      comment(mine,
          text: 'Mine <b>bold</b> <script>x</script>',
          author: ama,
          name: 'Ama',
          own: true),
      comment(theirs, replies: 2),
      comment(removed,
          text: null,
          state: 'removed',
          source: 'platform',
          own: true,
          decisionId: decision,
          appeal: true),
    ];

Reply viewer(Recorded r) => switch ((r.method, r.path)) {
      ('GET', '/videos/$video/comments') => ok(listOf(threeComments())),
      ('GET', '/creators/me/videos/$video/comment-settings') =>
        refused(404, 'not_found'),
      ('POST', '/videos/$video/comments') => ok(
          comment(posted,
              text: (r.body as Map)['text'] as String,
              author: ama,
              name: 'Ama',
              own: true),
          202),
      ('GET', '/comments/$theirs/replies') => ok({
          'items': [
            comment(posted, parent: theirs, text: 'A reply'),
          ],
          'next_cursor': null
        }),
      _ => failure(404),
    };

class CommentsBed {
  CommentsBed({Reply Function(Recorded)? answer, bool signedIn = true})
      : harness = BusinessHarness(signedIn: signedIn, answer: answer ?? viewer) {
    repository = LiveCommentsRepository(harness.account);
    bed = ScreenBed(harness);
  }
  final BusinessHarness harness;
  late final LiveCommentsRepository repository;
  late final ScreenBed bed;
  List<Recorded> get requests => harness.requests;
  Iterable<Recorded> writes() => requests.where((r) => r.method != 'GET');

  Future<void> sheet(WidgetTester tester,
          {AuditViewport viewport = AuditViewport.standard}) =>
      bed.pump(
          tester,
          (catalog) => CommentThreadScreen.video(
              repository: repository, catalog: catalog, videoId: video),
          viewport: viewport);
}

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
    test('the list is private, bounded and says when comments are off',
        () async {
      final c = CommentsBed();
      final page = await c.repository.list(video, top: true);
      expect(page.items, hasLength(3));
      expect(page.commentsOff, isFalse);
      expect(page.items.first.own, isTrue);
      expect(page.items[2].text, isNull);
      final request = c.requests.single;
      expect(request.headers['Authorization'], 'Bearer access');
      expect(request.query, {'limit': '20', 'order': 'top'});

      final off = CommentsBed(answer: (_) => ok(listOf([], off: true)));
      expect((await off.repository.list(video)).commentsOff, isTrue);
    });

    test('an unexpected or inconsistent answer is a failure, never partial data',
        () async {
      for (final bad in [
        listOf([
          {...comment(theirs), 'author_account_id': ama}
        ]),
        listOf([
          {...comment(theirs)}..remove('own')
        ]),
        listOf([comment(theirs, state: 'removed')]), // text on a removed one
        listOf([
          comment(removed,
              text: null,
              state: 'removed',
              source: 'platform',
              decisionId: decision,
              appeal: true)
        ]), // appeal offered on someone else's comment
        listOf([comment(theirs)], off: true), // off never carries items
        {'items': [], 'next_cursor': null}, // the list must say whether it is off
        listOf([comment(theirs, text: 'x' * 501)]),
      ]) {
        final c = CommentsBed(answer: (_) => ok(bad));
        await expectLater(c.repository.list(video), throwsFormatException,
            reason: '$bad');
      }
    });

    test('posting sends trimmed plain text with a key, and refuses bad text locally',
        () async {
      final c = CommentsBed();
      final result =
          await c.repository.post(video, '  <i>hi</i>  ', key: 'k' * 32);
      expect(result.text, '<i>hi</i>');
      final request = c.requests.single;
      expect(request.body, {'text': '<i>hi</i>'});
      expectKey(request);
      for (final text in ['   ', 'x' * 501]) {
        await expectLater(c.repository.post(video, text, key: 'k' * 32),
            throwsFormatException);
      }
      expect(c.requests, hasLength(1));
    });

    test('report, pin, settings and blocks use their routes and check the answers',
        () async {
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('POST', '/comments/$theirs/reports') => ok({
                    'id': decision,
                    'target': {'type': 'comment', 'id': theirs},
                    'status': 'open',
                    'created_at': '2026-12-02T10:00:00+00:00'
                  }, 202),
                ('PUT', '/creators/me/videos/$video/pinned-comment') =>
                  ok({'comment_id': null, 'version': 4}),
                ('GET', '/creators/me/videos/$video/comment-settings') =>
                  ok(settingsJson()),
                ('POST', '/me/blocks') => ok({
                    'account_id': kofi,
                    'display_name': 'Kofi',
                    'created_at': '2026-12-02T10:00:00+00:00'
                  }, 202),
                _ => failure(404),
              });
      await c.repository.report(theirs, 'spam', key: 'k' * 32);
      expect(c.requests.last.body, {'reason': 'spam'});
      expectKey(c.requests.last);
      await expectLater(c.repository.report(theirs, 'rude', key: 'k' * 32),
          throwsFormatException);
      expect(await c.repository.pin(video, null, version: 3, key: 'k' * 32), 4);
      expect(c.requests.last.body, {'comment_id': null, 'version': 3});
      final settings = await c.repository.settings(video);
      expect(settings.version, 3);
      expect(settings.wordList, ['spam']);
      await c.repository.block(kofi, key: 'k' * 32);
      expect(c.requests.last.body, {'account_id': kofi});
      await expectLater(c.repository.block('not-an-id', key: 'k' * 32),
          throwsArgumentError);
    });
  });

  group('D-10 author photos', () {
    test('a link is asked by id and size, kept until shortly before it expires',
        () async {
      var now = DateTime.utc(2026, 12, 19, 10);
      final asked = <(String, Map<String, String>?)>[];
      var answer = <String, dynamic>{
        'url': 'https://images.example/p?sig=1',
        'expires_in': 300
      };
      final links = ProfilePhotoLinks((path, {query}) async {
        asked.add((path, query));
        return answer;
      }, clock: () => now);
      final first = await links.link(photo);
      expect(first.toString(), 'https://images.example/p?sig=1');
      expect(asked.single.$1, '/profile-photos/$photo');
      expect(asked.single.$2, {'size': 'small'});
      await links.link(photo);
      expect(asked, hasLength(1)); // still fresh
      now = now.add(const Duration(seconds: 271));
      await links.link(photo);
      expect(asked, hasLength(2)); // never kept past expires_in less the margin
      await links.link(photo, size: 'medium');
      expect(asked.last.$2, {'size': 'medium'});
      for (final bad in [
        {'url': 'http://plain', 'expires_in': 300},
        {'url': 'https://x', 'expires_in': 0},
        {'url': 'https://x', 'expires_in': 300, 'extra': 1},
        {'url': 7, 'expires_in': 300},
      ]) {
        now = now.add(const Duration(hours: 1));
        answer = bad;
        expect(await links.link(photo), isNull, reason: '$bad');
      }
      expect(() => links.link('not-an-id'), throwsArgumentError);
      expect(() => links.link(photo, size: 'large'), throwsArgumentError);
    });

    test('a photo taken down is not asked again; an outage is', () async {
      var status = 503;
      var calls = 0;
      final links = ProfilePhotoLinks((path, {query}) async {
        calls++;
        throw ApiFailure(status, 'x');
      });
      expect(await links.link(photo), isNull);
      expect(await links.link(photo), isNull);
      expect(calls, 2);
      status = 404;
      expect(await links.link(photo), isNull);
      expect(await links.link(photo), isNull);
      expect(calls, 3);
    });

    test('the comment author carries the photo id, never a link', () async {
      final c = CommentsBed(
          answer: (_) => ok(listOf([comment(theirs, photo: photo)])));
      final page = await c.repository.list(video);
      expect(page.items.single.author!.photoId, photo);
      final bad = CommentsBed(
          answer: (_) => ok(listOf([comment(theirs, photo: 'https://x')])));
      expect(() => bad.repository.list(video), throwsFormatException);
    });

    testWidgets('a comment shows the approved photo, and the initial without one',
        (tester) async {
      posterProviderOverride = (url) => MemoryImage(base64Decode(pixel));
      addTearDown(() => posterProviderOverride = null);
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('GET', '/videos/$video/comments') => ok(listOf([
                    comment(theirs, photo: photo),
                    comment(mine, author: ama, name: 'Ama', own: true),
                  ])),
                ('GET', '/profile-photos/$photo') => ok(
                    {'url': 'https://images.example/p?sig=1', 'expires_in': 300}),
                _ => failure(404),
              });
      await c.sheet(tester);
      expect(c.requests.where((r) => r.path == '/profile-photos/$photo'),
          hasLength(1));
      expect(find.byKey(const ValueKey('profile-photo-image')), findsOneWidget);
      expect(find.text('A'), findsOneWidget); // Ama has no photo: her initial
      expect(tester.takeException(), isNull);
    });

    testWidgets('a photo that is no longer approved falls back to the initial',
        (tester) async {
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('GET', '/videos/$video/comments') =>
                  ok(listOf([comment(theirs, photo: photo)])),
                _ => refused(404, 'not_found'),
              });
      await c.sheet(tester);
      expect(find.byKey(const ValueKey('profile-photo-image')), findsNothing);
      expect(find.text('K'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  group('M-400 comment sheet', () {
    testWidgets('comments show as plain text with own, removed and reply states',
        (tester) async {
      final c = CommentsBed();
      await c.sheet(tester);
      // CM-R-003: markup is shown as the characters typed, never rendered.
      expect(find.text('Mine <b>bold</b> <script>x</script>'), findsOneWidget);
      expect(find.text('Ama (you)'), findsOneWidget);
      expect(find.text('Removed by KoloVibe for breaking the rules'),
          findsOneWidget);
      expect(find.text('You can appeal this decision.'), findsOneWidget);
      expect(find.text('View 2 replies'), findsOneWidget);
      expect(find.byKey(const ValueKey('open-settings')), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('own comments offer edit and delete; others offer report and block',
        (tester) async {
      final c = CommentsBed();
      await c.sheet(tester);
      await tapKey(tester, 'more-$mine');
      expect(find.text('Edit'), findsOneWidget);
      expect(find.text('Delete'), findsOneWidget);
      expect(find.text('Report'), findsNothing);
      await tester.tapAt(const Offset(10, 10));
      await settleAsync(tester);
      await tapKey(tester, 'more-$theirs');
      expect(find.text('Report'), findsOneWidget);
      expect(find.text('Block Kofi'), findsOneWidget);
      expect(find.text('Edit'), findsNothing);
      expect(find.text('Pin to top'), findsNothing); // not the video's creator
      await tester.tap(find.text('Report'));
      await settleAsync(tester);
      expect(c.bed.last, 'M-404:$theirs');
    });

    testWidgets('M-402: a failed post keeps the text and retries with the same key',
        (tester) async {
      var fail = true;
      final c = CommentsBed(
          answer: (r) => r.method == 'POST' && fail
              ? offline()
              : viewer(r));
      await c.sheet(tester);
      await tester.enterText(
          find.byKey(const ValueKey('comment-field')), 'Hello there');
      await tapKey(tester, 'comment-send');
      expect(find.text('You are offline. Nothing was sent. Try again when you are connected.'),
          findsOneWidget);
      expect(find.text('Hello there'), findsOneWidget); // still in the composer
      fail = false;
      await tapKey(tester, 'comment-send');
      final posts = c.harness.requests.where((r) => r.method == 'POST').toList();
      // Both attempts carry the same key, so a post that did arrive is never made twice.
      expect(posts, hasLength(2));
      expect(posts.map((r) => r.headers['Idempotency-Key']).toSet(), hasLength(1));
      expect(find.byKey(const ValueKey('comment-$posted')), findsOneWidget);
      expect(
          tester
              .widget<TextField>(find.byKey(const ValueKey('comment-field')))
              .controller!
              .text,
          isEmpty);
    });

    testWidgets('a retried post after a refusal reuses the key', (tester) async {
      var attempt = 0;
      final c = CommentsBed(
          answer: (r) => r.method == 'POST' && attempt++ == 0
              ? refused(429, 'rate_limited')
              : viewer(r));
      await c.sheet(tester);
      await tester.enterText(find.byKey(const ValueKey('comment-field')), 'Again');
      await tapKey(tester, 'comment-send');
      expect(find.text('You are commenting too quickly. Wait a moment, then try again.'),
          findsOneWidget);
      await tapKey(tester, 'comment-send');
      final keys = c.harness.requests
          .where((r) => r.method == 'POST')
          .map((r) => r.headers['Idempotency-Key'])
          .toSet();
      expect(keys, hasLength(1));
    });

    testWidgets('M-405: comments off hides the composer; an empty list invites one',
        (tester) async {
      final off = CommentsBed(
          answer: (r) => r.method == 'GET' && r.path.endsWith('/comments')
              ? ok(listOf([], off: true))
              : viewer(r));
      await off.sheet(tester);
      expect(find.byKey(const ValueKey('M-405-off')), findsOneWidget);
      expect(find.byKey(const ValueKey('comment-field')), findsNothing);

      final empty = CommentsBed(
          answer: (r) => r.method == 'GET' && r.path.endsWith('/comments')
              ? ok(listOf([]))
              : viewer(r));
      await empty.sheet(tester);
      expect(find.byKey(const ValueKey('M-405-empty')), findsOneWidget);
      expect(find.byKey(const ValueKey('comment-field')), findsOneWidget);
    });

    testWidgets('the video creator gets settings, pin and remove after the owner read',
        (tester) async {
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('GET', '/creators/me/videos/$video/comment-settings') =>
                  ok(settingsJson()),
                ('PUT', '/creators/me/videos/$video/pinned-comment') =>
                  ok({'comment_id': theirs, 'version': 4}),
                _ => viewer(r),
              });
      await c.sheet(tester);
      expect(find.byKey(const ValueKey('open-settings')), findsOneWidget);
      await tapKey(tester, 'more-$theirs');
      expect(find.text('Remove from my video'), findsOneWidget);
      await tester.tap(find.text('Pin to top'));
      await settleAsync(tester);
      final pin = c.harness.last;
      expect(pin.body, {'comment_id': theirs, 'version': 3});
      expectKey(pin);
      expect(find.textContaining('Pinned'), findsOneWidget);
    });

    testWidgets('an expired session offers sign in that returns to the sheet',
        (tester) async {
      final c = CommentsBed(answer: (_) => failure(401));
      await c.sheet(tester);
      await c.bed.tap(tester, 'Sign in');
      expect(c.bed.pushed.last.screen, 4);
      expect(c.bed.pushed.last.returnTo, CommentScreens.sheet);
      expect(c.bed.pushed.last.returnEntityId, video);
    });

    testWidgets('fits a small phone at large text without overflow',
        (tester) async {
      final c = CommentsBed();
      await c.bed.pump(
          tester,
          (catalog) => CommentThreadScreen.video(
              repository: c.repository, catalog: catalog, videoId: video),
          viewport: AuditViewport.small,
          textScale: 2);
      expect(tester.takeException(), isNull);
    });
  });

  group('M-401 replies', () {
    testWidgets('replies post to their parent with a key', (tester) async {
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('POST', '/comments/$theirs/replies') => ok(
                    comment(posted,
                        parent: theirs, text: 'Thanks', own: true, author: ama),
                    202),
                _ => viewer(r),
              });
      await c.bed.pump(
          tester,
          (catalog) => CommentThreadScreen.replies(
              repository: c.repository, catalog: catalog, parentId: theirs));
      expect(find.text('A reply'), findsOneWidget);
      await tester.enterText(find.byKey(const ValueKey('comment-field')), 'Thanks');
      await tapKey(tester, 'comment-send');
      expect(c.harness.last.body, {'text': 'Thanks'});
      expectKey(c.harness.last);
    });
  });

  group('M-404, M-406, M-407 and M-408', () {
    testWidgets('a report needs a reason and is sent once', (tester) async {
      final c = CommentsBed(
          answer: (r) => ok({
                'id': decision,
                'target': {'type': 'comment', 'id': theirs},
                'status': 'open',
                'created_at': '2026-12-02T10:00:00+00:00'
              }, 202));
      await c.bed.pump(
          tester,
          (catalog) => ReportCommentScreen(
              repository: c.repository, catalog: catalog, commentId: theirs));
      final submit = find.byKey(const ValueKey('report-submit'));
      expect(tester.widget<FilledButton>(submit).onPressed, isNull);
      await tapKey(tester, 'reason-4');
      await tapKey(tester, 'report-submit');
      expect(c.harness.last.body, {'reason': 'spam'});
      expect(find.byKey(const ValueKey('report-sent')), findsOneWidget);
    });

    testWidgets('settings save the version read and show a conflict plainly',
        (tester) async {
      var conflict = false;
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('GET', '/creators/me/videos/$video/comment-settings') =>
                  ok(settingsJson()),
                ('GET', '/creators/me/comment-settings') => ok(
                    {'default_mode': 'open', 'word_list': [], 'version': 1}),
                ('PUT', '/creators/me/videos/$video/comment-settings') =>
                  conflict
                      ? refused(409, 'version_conflict')
                      : ok(settingsJson(enabled: false, version: 4)),
                _ => failure(404),
              });
      await c.bed.pump(
          tester,
          (catalog) => CommentSettingsScreen(
              repository: c.repository, catalog: catalog, videoId: video));
      await tapKey(tester, 'comments-enabled');
      await tester.enterText(
          find.byKey(const ValueKey('held-words')), 'spam\nscam, fraud');
      await tapKey(tester, 'save-video');
      final save = c.harness.last;
      expect(save.body,
          {'enabled': false, 'word_list': ['spam', 'scam', 'fraud'], 'version': 3});
      expectKey(save);
      conflict = true;
      await tapKey(tester, 'save-video');
      expect(c.harness.last.body!.toString(), contains('version: 4'));
      expect(find.textContaining('changed somewhere else'), findsOneWidget);
    });

    testWidgets('held comments can be published', (tester) async {
      final held = comment(theirs, state: 'held', version: 2);
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('GET', '/creators/me/videos/$video/held-comments') => ok({
                    'items': [held],
                    'next_cursor': null
                  }),
                ('POST',
                    '/creators/me/videos/$video/held-comments/$theirs/release') =>
                  ok(comment(theirs, version: 3)),
                _ => failure(404),
              });
      await c.bed.pump(
          tester,
          (catalog) => HeldCommentsScreen(
              repository: c.repository, catalog: catalog, videoId: video));
      expect(find.text('Held for your review'), findsWidgets);
      await tapKey(tester, 'release-$theirs');
      expect(c.harness.last.body, {'version': 2});
      expectKey(c.harness.last);
      expect(find.byKey(const ValueKey('held-empty')), findsOneWidget);
    });

    testWidgets('blocked accounts can be unblocked', (tester) async {
      final c = CommentsBed(
          answer: (r) => switch ((r.method, r.path)) {
                ('GET', '/me/blocks') => ok({
                    'items': [
                      {
                        'account_id': kofi,
                        'display_name': 'Kofi',
                        'created_at': '2026-12-02T10:00:00+00:00'
                      }
                    ],
                    'next_cursor': null
                  }),
                ('DELETE', '/me/blocks/$kofi') => ok({}, 204),
                _ => failure(404),
              });
      await c.bed.pump(
          tester,
          (catalog) => BlockedAccountsScreen(
              repository: c.repository, catalog: catalog));
      expect(c.harness.requests.first.query, {'limit': '50'});
      await tapKey(tester, 'unblock-$kofi');
      expect(c.harness.last.method, 'DELETE');
      expectKey(c.harness.last);
      expect(find.byKey(const ValueKey('blocked-empty')), findsOneWidget);
    });
  });

  group('routes and flag', () {
    late DesignCatalog catalog;
    setUpAll(() async => catalog = await DesignCatalog.load());

    Widget? build(ScreenRoute route, AppDependencies deps) =>
        commentsRoute(RouteContext(
            route: route,
            catalog: catalog,
            dependencies: deps,
            session: AppSession()));

    test('comments own M-400 to M-408 and nothing else', () {
      for (var screen = 400; screen <= 408; screen++) {
        final route = ScreenRoute(screen);
        expect(route.valid && route.isComments && !route.isNotifications,
            isTrue,
            reason: 'M-$screen');
      }
      expect(const ScreenRoute(409).valid, isFalse);
      expect(const ScreenRoute(399).isComments, isFalse);
    });

    test('the flag is closed by default: no repository and no screens', () {
      expect(CommentsFeature.enabled, isFalse);
      final closed = AppDependencies.live('https://api.example.test/api/v1');
      expect(closed.liveComments, isNull);
      for (var screen = 400; screen <= 408; screen++) {
        expect(build(ScreenRoute(screen, entityId: video), closed),
            isA<CommentsUnavailableScreen>(),
            reason: 'M-$screen');
      }
      expect(build(const ScreenRoute(25), closed), isNull);
    });

    test('with the flag open each number gets its screen, and needs a valid id',
        () {
      final open = AppDependencies.live('https://api.example.test/api/v1',
          commentsEnabled: true);
      ScreenRoute at(int screen) => ScreenRoute(screen, entityId: video);
      for (final screen in [400, 402, 403, 405]) {
        expect(build(at(screen), open), isA<CommentThreadScreen>());
      }
      expect(build(at(401), open), isA<CommentThreadScreen>());
      expect(build(at(404), open), isA<ReportCommentScreen>());
      expect(build(at(406), open), isA<CommentSettingsScreen>());
      expect(build(at(407), open), isA<HeldCommentsScreen>());
      expect(build(const ScreenRoute(408), open), isA<BlockedAccountsScreen>());
      expect(build(const ScreenRoute(400), open),
          isA<CommentsUnavailableScreen>());
      expect(build(const ScreenRoute(400, entityId: '../x'), open),
          isA<CommentsUnavailableScreen>());
    });

    test('sign in returns to a comment screen only while the flag is open', () {
      LiveAccountFlowScreen signIn(AppDependencies deps) =>
          accountRoute(RouteContext(
              route: const ScreenRoute(4,
                  returnTo: CommentScreens.sheet, returnEntityId: video),
              catalog: catalog,
              dependencies: deps,
              session: AppSession()))! as LiveAccountFlowScreen;
      final open = signIn(AppDependencies.live(
          'https://api.example.test/api/v1',
          commentsEnabled: true));
      expect((open.returnTo, open.returnEntityId), (400, video));
      final closed =
          signIn(AppDependencies.live('https://api.example.test/api/v1'));
      expect(closed.returnTo, isNull);
    });
  });
}
