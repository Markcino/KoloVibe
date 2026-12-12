// Copyright workflow in the app (#154): the creator's counter-notice on M-078, the rights holder's formal claim in
// the report flow, and the creator's strike count. Shapes follow services/gateway/service/moderation.py.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/core/theme/kolovibe_theme.dart';
import 'package:kolovibe/features/moderation/live_appeal_screen.dart';
import 'package:kolovibe/features/moderation/live_moderation_repository.dart';
import 'package:kolovibe/features/moderation/report_controller.dart';

import 'fl_a_support.dart' hide accountId;
import 'support/audit_harness.dart';
import 'support/report_fakes.dart';
import 'support/standing_fakes.dart';
import 'support/upload_fakes.dart';

Map<String, Object?> receiptJson() => {
      'id': '00000000-0000-4000-8000-000000000a01',
      'video_id': videoId,
      'status': 'open',
      'created_at': '2026-11-20T10:00:00Z',
    };

({LiveModerationRepository repo, List<http.Request> requests}) gateway(
    {Map<String, Object?> Function(http.Request)? answer, int status = 201}) {
  final fixture = AccountFixture(handler: (request) async {
    if (request.url.path.endsWith('/creators/me/copyright')) {
      return jsonResponse(answer?.call(request) ?? {'strike_count': 2});
    }
    return jsonResponse(answer?.call(request) ?? receiptJson(), status);
  });
  return (
    repo: LiveModerationRepository(fixture.account),
    requests: fixture.requests
  );
}

List<http.Request> sent(
        ({LiveModerationRepository repo, List<http.Request> requests}) g) =>
    g.requests.where((r) => !r.url.path.endsWith('/auth/refresh')).toList();

Map<String, dynamic> body(http.Request r) =>
    jsonDecode(r.body) as Map<String, dynamic>;

void main() {
  group('repository', () {
    test(
        'a counter-notice sends the statement, the accuracy confirmation and a key',
        () async {
      final g = gateway();
      final key = 'k' * 24;
      final receipt = await g.repo.counterNotice(
          videoId: videoId, reason: '  I own this recording.  ', key: key);
      expect(receipt.videoId, videoId);
      final request = sent(g).single;
      expect((request.method, request.url.path),
          ('POST', '/api/v1/videos/$videoId/counter-notices'));
      expect(request.headers['Idempotency-Key'], key);
      expect(body(request),
          {'reason': 'I own this recording.', 'accuracy_attested': true});
    });

    test(
        'a formal claim sends exactly the work, details and authority confirmation',
        () async {
      final g = gateway();
      await g.repo.copyrightReport(
          videoId: videoId,
          workReference: ' Song title, ISRC X ',
          details: 'Full copy.',
          key: 'k' * 24);
      final request = sent(g).single;
      expect(request.url.path, '/api/v1/copyright/reports');
      expect(body(request), {
        'video_id': videoId,
        'work_reference': 'Song title, ISRC X',
        'details': 'Full copy.',
        'authority_attested': true,
      });
    });

    test('invalid input is refused before anything is sent', () async {
      final g = gateway();
      for (final call in <Future<Object?> Function()>[
        () => g.repo
            .counterNotice(videoId: videoId, reason: 'short', key: 'k' * 24),
        () => g.repo.counterNotice(
            videoId: 'nope', reason: 'Long enough text', key: 'k' * 24),
        () => g.repo.counterNotice(
            videoId: videoId, reason: 'Long enough text', key: 'bad'),
        () => g.repo.copyrightReport(
            videoId: videoId, workReference: '  ', details: '', key: 'k' * 24),
        () => g.repo.copyrightReport(
            videoId: videoId,
            workReference: 'x' * 501,
            details: '',
            key: 'k' * 24),
        () => g.repo.copyrightReport(
            videoId: videoId,
            workReference: 'Work',
            details: 'x' * 1401,
            key: 'k' * 24),
      ]) {
        await expectLater(call(), throwsA(isA<FormatException>()));
      }
      expect(sent(g), isEmpty);
    });

    test('the strike count is read strictly', () async {
      expect(await gateway().repo.copyrightStrikes(), 2);
      for (final bad in [
        {'strike_count': -1},
        {'strike_count': '2'},
        {'strike_count': 2, 'extra': true},
      ]) {
        await expectLater(gateway(answer: (_) => bad).repo.copyrightStrikes(),
            throwsA(isA<FormatException>()));
      }
    });
  });

  group('M-078 counter-notice', () {
    late DesignCatalog catalog;
    setUpAll(() async {
      catalog = await DesignCatalog.load();
      await loadBrandFonts();
    });

    Future<void> pump(WidgetTester tester, LiveModerationRepository moderation,
        {String code = 'COPYRIGHT_TAKEDOWN'}) async {
      useViewport(tester, AuditViewport.standard);
      await tester.pumpWidget(MaterialApp(
          theme: KoloVibeTheme.light(),
          home: LiveAppealScreen(
              route: const ScreenRoute(78, entityId: videoId),
              catalog: catalog,
              standing: ScriptedStanding()
                ..noticeValue = videoNotice(appealable: true, code: code),
              moderation: moderation)));
      await settleAsync(tester);
    }

    Future<void> send(WidgetTester tester) async {
      final button = find.text('Send counter-notice');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await settleAsync(tester);
    }

    testWidgets(
        'a copyright takedown asks for a counter-notice and the accuracy confirmation',
        (tester) async {
      final g = gateway();
      await pump(tester, g.repo);
      expect(
          find.byKey(const ValueKey('counter-notice-intro')), findsOneWidget);
      await tester.enterText(
          find.byType(TextFormField), 'I recorded this song myself.');
      await send(tester);
      expect(sent(g), isEmpty,
          reason: 'nothing is sent without the confirmation');
      expect(
          find.text('Confirm that your counter-notice is accurate to send it.'),
          findsOneWidget);
      await tester
          .ensureVisible(find.byKey(const ValueKey('counter-notice-accuracy')));
      await tester.tap(find.byKey(const ValueKey('counter-notice-accuracy')));
      await settleAsync(tester);
      await send(tester);
      final request = sent(g).single;
      expect(request.url.path, '/api/v1/videos/$videoId/counter-notices');
      expect(body(request)['accuracy_attested'], isTrue);
      expect(find.text('Counter-notice received.'), findsOneWidget);
    });

    testWidgets('a retry after a failure reuses the key for the same statement',
        (tester) async {
      final g = gateway(answer: (_) => {'detail': 'down'}, status: 503);
      await pump(tester, g.repo);
      await tester.enterText(
          find.byType(TextFormField), 'I recorded this song myself.');
      await tester
          .ensureVisible(find.byKey(const ValueKey('counter-notice-accuracy')));
      await tester.tap(find.byKey(const ValueKey('counter-notice-accuracy')));
      await settleAsync(tester);
      await send(tester);
      final retry = find.text('Try again');
      await tester.ensureVisible(retry);
      await tester.tap(retry);
      await settleAsync(tester);
      final keys = sent(g).map((r) => r.headers['Idempotency-Key']).toSet();
      expect(sent(g).length, greaterThanOrEqualTo(2));
      expect(keys, hasLength(1));
    });

    testWidgets('other removals keep the ordinary review request',
        (tester) async {
      final g = gateway();
      await pump(tester, g.repo, code: 'REVIEWED_REMOVE');
      expect(find.byKey(const ValueKey('counter-notice-intro')), findsNothing);
      expect(find.text('Send review request'), findsOneWidget);
    });
  });

  group('formal claim in the report flow', () {
    Future<ReportController> controller(LiveModerationRepository repo) async {
      final c = ReportController(ScriptedVideos(), repo, videoId,
          newKey: () => 'k' * 24);
      await c.load();
      c
        ..choose(reportReasons.firstWhere((r) => r.code == 'copyright'))
        ..toDetails();
      return c;
    }

    test(
        'a claim needs the work and the authority confirmation, then goes to the claims endpoint',
        () async {
      final g = gateway();
      final c = (await controller(g.repo))..setFormalClaim(true);
      await c.submit();
      expect(c.claimProblem, 'Name or link the work you hold the rights to.');
      c.setWorkReference('Song title');
      await c.submit();
      expect(c.claimProblem, startsWith('Confirm that you hold the rights'));
      expect(sent(g), isEmpty);
      c.setAuthorityAttested(true);
      await c.submit();
      expect(sent(g).single.url.path, '/api/v1/copyright/reports');
      expect(c.stage, ReportStage.submitted);
    });

    test('without the claim switch a rights concern stays an ordinary report',
        () async {
      final g = gateway();
      await (await controller(g.repo)).submit();
      expect(sent(g).single.url.path, '/api/v1/reports');
      expect(body(sent(g).single)['reason'], 'copyright');
    });
  });
}
