// Events organizer publishing and check-in (audit MB-02): M-166 create, M-169 publication review, M-172 cancel with
// step-up, M-173 check-in staff, M-174 scan, M-175 result and M-176 summary, plus MB-11 (release builds need a
// gateway). Response shapes follow the Events service (services/events/service/drafts.py, publication.py,
// event_enforcement.py and tickets.py) and the Gateway step-up table of the Events backend branch (audit BE-01).
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/app_dependencies.dart';
import 'package:kolovibe/app/app_session.dart';
import 'package:kolovibe/app/routes/events_routes.dart';
import 'package:kolovibe/app/routes/route_context.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/app/startup_config.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/events/event_checkin_screens.dart';
import 'package:kolovibe/features/events/event_discovery_screens.dart'
    show EventsUnavailableScreen;
import 'package:kolovibe/features/events/event_organizer_models.dart';
import 'package:kolovibe/features/events/event_organizer_screens.dart';
import 'package:kolovibe/features/events/event_publishing_screens.dart';
import 'package:kolovibe/features/events/event_screens.dart';
import 'package:kolovibe/features/events/live_events_repository.dart';

import 'support/audit_harness.dart' show AuditViewport, settleAsync;
import 'support/business_harness.dart';
import 'support/business_screen_harness.dart';

const organizerId = '00000000-0000-4000-8000-0000000003a1';
const eventId = '00000000-0000-4000-8000-0000000003b1';
const revisionId = '00000000-0000-4000-8000-0000000003c1';
const venueId = '00000000-0000-4000-8000-0000000003d1';
const checkinAccount = '00000000-0000-4000-8000-0000000003e1';
const managerAccount = '00000000-0000-4000-8000-0000000003e2';
const typeId = '00000000-0000-4000-8000-0000000003f1';

/// Clearly fake policy values: the real time zones and cancellation reasons are owner policy and never in the app.
const zones = ['Test/Zone_A'];
const reasons = ['test_reason_a', 'test_reason_b'];

/// A clearly fake QR text, built at runtime; real credentials are signed by the Events service.
final scanned = 'kvt1.${'0' * 12}.test';
final stepUpToken = 's' * 48;
final typed = 'y' * 12;

const target = ManagedEventTarget(organizerId, eventId);

Map<String, dynamic> managedJson(
        {String state = 'draft', String review = 'draft', int version = 1}) =>
    {
      'id': eventId,
      'state': state,
      'version': version,
      'title': 'Harbor Concert',
      'description': '',
      'starts_at': '2027-02-01T18:00:00+00:00',
      'ends_at': '2027-02-01T21:00:00+00:00',
      'timezone': 'Test/Zone_A',
      'revision_id': revisionId,
      'review_state': review,
    };

Map<String, dynamic> memberJson(String account, String role) => {
      'id': account.replaceFirst('3e', '4e'),
      'account_id': account,
      'role': role,
      'state': 'active',
      'joined_at': '2026-12-01T09:00:00+00:00',
    };

Reply ok(Map<String, dynamic> body, [int status = 200]) =>
    (status: status, body: body);
Reply refused(int status, String code, [String detail = 'Refused']) =>
    (status: status, body: {'detail': detail, 'code': code});
Reply stepUp(String purpose) => (
      status: 200,
      body: {
        'step_up_token': stepUpToken,
        'purpose': purpose,
        'expires_at': DateTime.now()
            .toUtc()
            .add(const Duration(minutes: 5))
            .toIso8601String()
      }
    );

Reply Function(Recorded) answers(
        {Map<String, dynamic>? event,
        Reply Function(Recorded)? override}) =>
    (r) {
      final special = override?.call(r);
      if (special != null && special.status != 0) return special;
      return switch ((r.method, r.path)) {
        ('GET', '/organizers/$organizerId/events/$eventId') =>
          ok(event ?? managedJson()),
        ('GET', '/organizers/$organizerId/events') =>
          ok({'items': [event ?? managedJson()], 'next_cursor': null}),
        ('GET', '/organizers/$organizerId/venues') => ok({
            'items': [
              {
                'id': venueId,
                'organizer_id': organizerId,
                'name': 'Harbor Hall',
                'address': 'Water Street',
                'county': 'test_county',
                'version': 1,
              }
            ],
            'next_cursor': null
          }),
        ('POST', '/organizers/$organizerId/events') => ok(managedJson(), 202),
        ('GET', '/organizers/$organizerId/members') => ok({
            'items': [
              memberJson(managerAccount, 'manager'),
              memberJson(checkinAccount, 'checkin'),
            ],
            'next_cursor': null
          }),
        ('POST', '/me/step-up') =>
          stepUp((r.body! as Map)['purpose'] as String),
        ('POST', '/events/$eventId/checkin') => ok({
            'result': 'admitted',
            'admitted_at': '2027-02-01T18:05:00+00:00',
            'gate': 'north_gate',
            'ticket_type': {'id': typeId, 'name': 'General'},
          }, 202),
        ('GET', '/events/$eventId/checkin/summary') => ok({
            'as_of': '2027-02-01T19:00:00+00:00',
            'counts': {
              'issued': 40,
              'admitted': 12,
              'revoked': 1,
              'refunded': 2,
              'scans_refused': 3,
            },
          }),
        _ => failure(404),
      };
    };

const _none = (status: 0, body: <String, dynamic>{});

class Bed {
  Bed(
      {Reply Function(Recorded)? answer,
      List<String> timezones = zones,
      List<String> cancelReasons = reasons})
      : harness = BusinessHarness(answer: answer ?? answers()) {
    repository = LiveEventsRepository(harness.account,
        refundReasonCodes: const [],
        cancellationReasonCodes: cancelReasons,
        eventTimezones: timezones);
    bed = ScreenBed(harness);
  }
  final BusinessHarness harness;
  late final LiveEventsRepository repository;
  late final ScreenBed bed;
  List<Recorded> get requests => harness.requests;
  Iterable<Recorded> sent(String method) =>
      requests.where((r) => r.method == method && r.path != '/me/step-up');
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final target = find.byKey(ValueKey(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await settleAsync(tester);
}

Future<void> confirmPassword(WidgetTester tester) async {
  await tester.enterText(find.byKey(const ValueKey('step-up-password')), typed);
  await tester.tap(find.byKey(const ValueKey('step-up-confirm')));
  await settleAsync(tester);
}

/// A stand-in for the camera: one button that "reads" [scanned].
Widget fakeScanner(BuildContext context, ValueChanged<String> onCode) =>
    TextButton(
        key: const ValueKey('fake-scan'),
        onPressed: () => onCode(scanned),
        child: const Text('Simulate scan'));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('repository', () {
    test('create sends UTC times, the configured zone and the venue', () async {
      final b = Bed();
      final created = await b.repository.createEvent(organizerId,
          title: ' Harbor Concert ',
          description: '',
          startsAt: DateTime.utc(2027, 2, 1, 18),
          endsAt: DateTime.utc(2027, 2, 1, 21),
          timezone: 'Test/Zone_A',
          venueId: venueId,
          key: 'create-key-0000000001');
      expect(created.id, eventId);
      final r = b.harness.last;
      expect(r.path, '/organizers/$organizerId/events');
      expect(r.body, {
        'title': 'Harbor Concert',
        'starts_at': '2027-02-01T18:00:00.000Z',
        'ends_at': '2027-02-01T21:00:00.000Z',
        'timezone': 'Test/Zone_A',
        'venue_id': venueId,
      });
      expectKey(r);
    });

    test('create refuses an unconfigured zone or reversed times before sending',
        () async {
      final b = Bed();
      await expectLater(
          b.repository.createEvent(organizerId,
              title: 'x',
              description: '',
              startsAt: DateTime.utc(2027, 2, 1, 18),
              endsAt: DateTime.utc(2027, 2, 1, 21),
              timezone: 'Other/Zone',
              key: 'k' * 20),
          throwsFormatException);
      await expectLater(
          b.repository.createEvent(organizerId,
              title: 'x',
              description: '',
              startsAt: DateTime.utc(2027, 2, 1, 21),
              endsAt: DateTime.utc(2027, 2, 1, 18),
              timezone: 'Test/Zone_A',
              key: 'k' * 20),
          throwsFormatException);
      expect(b.requests, isEmpty);
    });

    test('state commands send only the version; unknown commands are refused',
        () async {
      final b = Bed(
          answer: answers(
              override: (r) => r.path.endsWith('/submit')
                  ? ok(managedJson(state: 'in_review', review: 'submitted'),
                      202)
                  : _none));
      final result = await b.repository
          .eventCommand(organizerId, eventId, 'submit', 3, key: 'k' * 20);
      expect(result.state, 'in_review');
      expect(b.harness.last.path,
          '/organizers/$organizerId/events/$eventId/submit');
      expect(b.harness.last.body, {'version': 3});
      expect(
          () => b.repository
              .eventCommand(organizerId, eventId, 'approve', 3, key: 'k' * 20),
          throwsArgumentError);
    });

    test('cancel asks Identity for the event-bound proof and sends it once',
        () async {
      final b = Bed(
          answer: answers(
              override: (r) => r.path.endsWith('/cancel')
                  ? ok(managedJson(state: 'cancelled', version: 2), 202)
                  : _none));
      final proof = await b.repository.confirmCancel(eventId, typed);
      final issue = b.harness.last;
      expect(issue.path, '/me/step-up');
      expect(issue.body, {
        'current_password': typed,
        'purpose': 'p2_post_organizers_id_events_event_cancel',
        'resource_id': eventId,
      });
      final cancelled = await b.repository.cancelEvent(
          organizerId, eventId, 1, 'test_reason_a',
          proof: proof, key: 'k' * 20);
      expect(cancelled.state, 'cancelled');
      final r = b.harness.last;
      expect(r.headers['X-Step-Up-Token'], stepUpToken);
      expect(r.body, {'version': 1, 'reason_code': 'test_reason_a'});
      // The proof was taken: a second send needs a fresh confirmation.
      await expectLater(
          b.repository.cancelEvent(organizerId, eventId, 1, 'test_reason_a',
              proof: proof, key: 'k' * 20),
          throwsA(anything));
      await expectLater(
          b.repository.cancelEvent(organizerId, eventId, 1, 'unlisted_reason',
              proof: proof, key: 'k' * 20),
          throwsFormatException);
    });

    test('check-in staff: members are filtered, assignment and removal shapes',
        () async {
      final b = Bed(
          answer: answers(
              override: (r) => switch ((r.method, r.path)) {
                    ('POST', '/organizers/$organizerId/events/$eventId/checkin-staff') =>
                      ok(memberJson(checkinAccount, 'checkin'), 202),
                    ('DELETE', '/organizers/$organizerId/events/$eventId/checkin-staff') =>
                      ok({}, 204),
                    _ => _none,
                  }));
      final members = await b.repository.checkinMembers(organizerId);
      expect(members.map((m) => m.accountId), [checkinAccount]);
      await b.repository.assignCheckinStaff(organizerId, eventId, checkinAccount,
          key: 'k' * 20);
      expect(b.harness.last.body, {'account_id': checkinAccount});
      await b.repository.removeCheckinStaff(organizerId, eventId, checkinAccount,
          key: 'k' * 20);
      expect(b.harness.last.method, 'DELETE');
      expect(b.harness.last.query, {'account_id': checkinAccount});
      expect(b.harness.last.body, isNull);
      expectKey(b.harness.last);
    });

    test('a scan sends the credential and gate and parses every outcome',
        () async {
      final b = Bed();
      final result = await b.repository
          .checkin(eventId, scanned, gate: 'north_gate', key: 'k' * 20);
      expect(result.outcome, CheckinOutcome.admitted);
      expect(result.ticketTypeName, 'General');
      expect(b.harness.last.body, {'credential': scanned, 'gate': 'north_gate'});
      expectKey(b.harness.last);
      for (final code in [
        'invalid',
        'wrong_event',
        'revoked',
        'refunded',
        'not_open'
      ]) {
        expect(CheckinResult.fromJson({'result': code}).admittedAt, isNull);
      }
      await expectLater(
          b.repository.checkin(eventId, scanned, gate: 'North Gate', key: 'k' * 20),
          throwsFormatException);
    });

    test('a scan answer that names a refused ticket breaks the contract', () {
      expect(
          () => CheckinResult.fromJson({
                'result': 'wrong_event',
                'ticket_type': {'id': typeId, 'name': 'General'},
                'admitted_at': '2027-02-01T18:05:00+00:00',
              }),
          throwsFormatException);
      expect(() => CheckinResult.fromJson({'result': 'admitted'}),
          throwsFormatException);
      expect(() => CheckinResult.fromJson({'result': 'other'}),
          throwsFormatException);
      expect(
          () => CheckinResult.fromJson({'result': 'invalid', 'buyer': 'x'}),
          throwsFormatException);
    });
  });

  group('M-165 and M-167 entry points', () {
    testWidgets('My events offers Create an event for the organizer',
        (tester) async {
      final b = Bed();
      await b.bed.pump(
          tester,
          (c) => EventOrganizerEventsScreen(
              repository: b.repository, catalog: c, organizerId: organizerId));
      await tapKey(tester, 'event-create-open');
      expect(b.bed.last, 'M-166:$organizerId');
    });

    testWidgets('the managed event links to publishing and check-in screens',
        (tester) async {
      final b = Bed();
      await b.bed.pump(
          tester,
          (c) => EventManagedEventScreen(
              repository: b.repository, catalog: c, target: target));
      for (final (key, expected) in [
        ('managed-publication', 'M-169:${target.encoded}'),
        ('managed-checkin-staff', 'M-173:${target.encoded}'),
        ('managed-scan', 'M-174:$eventId'),
        ('managed-checkin-summary', 'M-176:$eventId'),
        ('managed-cancel', 'M-172:${target.encoded}'),
      ]) {
        await tapKey(tester, key);
        expect(b.bed.last, expected);
        await b.bed.back(tester);
      }
    });

    testWidgets('a cancelled event offers no cancellation', (tester) async {
      final b = Bed(answer: answers(event: managedJson(state: 'cancelled')));
      await b.bed.pump(
          tester,
          (c) => EventManagedEventScreen(
              repository: b.repository, catalog: c, target: target));
      expect(find.byKey(const ValueKey('managed-cancel')), findsNothing);
    });
  });

  group('M-166 create an event', () {
    testWidgets('without configured time zones nothing can be sent',
        (tester) async {
      final b = Bed(timezones: const []);
      await b.bed.pump(
          tester,
          (c) => EventCreateScreen(
              repository: b.repository, catalog: c, organizerId: organizerId));
      expect(find.text('Creating events is not available yet'), findsOneWidget);
      expect(find.byKey(const ValueKey('event-create-send')), findsNothing);
      expect(b.sent('POST'), isEmpty);
    });

    testWidgets('checks the form, then saves a draft and opens it',
        (tester) async {
      final b = Bed();
      await b.bed.pump(
          tester,
          (c) => EventCreateScreen(
              repository: b.repository,
              catalog: c,
              organizerId: organizerId,
              now: () => DateTime(2027, 1, 10, 12)));
      await tapKey(tester, 'event-create-send');
      expect(find.text('Enter the event name.'), findsOneWidget);
      await tester.enterText(
          find.descendant(
              of: find.byKey(const ValueKey('event-create-title')),
              matching: find.byType(TextField)),
          'Harbor Concert');
      await tapKey(tester, 'event-create-starts');
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tapKey(tester, 'event-create-ends');
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tapKey(tester, 'event-create-venue-$venueId');
      await tapKey(tester, 'event-create-send');
      final post = b.sent('POST').single;
      final body = post.body! as Map;
      expect(body['title'], 'Harbor Concert');
      expect(body['timezone'], 'Test/Zone_A');
      expect(body['venue_id'], venueId);
      expect(DateTime.parse(body['starts_at'] as String),
          DateTime(2027, 1, 11, 18).toUtc());
      expect(DateTime.parse(body['ends_at'] as String),
          DateTime(2027, 1, 11, 21).toUtc());
      expectKey(post);
      expect(b.bed.last, 'M-167:${target.encoded}');
    });

    testWidgets('a service refusal is explained and the form stays',
        (tester) async {
      final b = Bed(
          answer: answers(
              override: (r) => r.method == 'POST'
                  ? refused(409, 'draft_limit')
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventCreateScreen(
              repository: b.repository,
              catalog: c,
              organizerId: organizerId,
              now: () => DateTime(2027, 1, 10, 12)));
      await tester.enterText(
          find.descendant(
              of: find.byKey(const ValueKey('event-create-title')),
              matching: find.byType(TextField)),
          'Harbor Concert');
      for (final key in ['event-create-starts', 'event-create-ends']) {
        await tapKey(tester, key);
        await tester.tap(find.text('OK'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('OK'));
        await tester.pumpAndSettle();
      }
      await tapKey(tester, 'event-create-send');
      expect(find.textContaining('as many draft events'), findsOneWidget);
      expect(b.bed.pushed, isEmpty);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      final b = Bed();
      await b.bed.pump(
          tester,
          (c) => EventCreateScreen(
              repository: b.repository, catalog: c, organizerId: organizerId),
          viewport: AuditViewport.small,
          textScale: 2);
      expect(tester.takeException(), isNull);
    });
  });

  group('M-169 publication review', () {
    testWidgets('a draft is submitted at the version shown', (tester) async {
      final b = Bed(
          answer: answers(
              event: managedJson(version: 4),
              override: (r) => r.path.endsWith('/submit')
                  ? ok(managedJson(
                      state: 'in_review', review: 'submitted', version: 5), 202)
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventPublicationScreen(
              repository: b.repository, catalog: c, target: target));
      await tapKey(tester, 'event-submit');
      expect(b.sent('POST').single.body, {'version': 4});
      expect(find.text('In review'), findsOneWidget);
      expect(find.byKey(const ValueKey('event-withdraw')), findsOneWidget);
    });

    testWidgets('publishing asks first and a stale version offers a reload',
        (tester) async {
      final b = Bed(
          answer: answers(
              event: managedJson(state: 'approved', review: 'approved'),
              override: (r) => r.path.endsWith('/publish')
                  ? refused(409, 'stale_version')
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventPublicationScreen(
              repository: b.repository, catalog: c, target: target));
      await tapKey(tester, 'event-publish');
      expect(b.sent('POST'), isEmpty);
      await tester.tap(find.text('Publish event').last);
      await settleAsync(tester);
      expect(b.sent('POST').single.path, endsWith('/publish'));
      expect(find.textContaining('has changed since you opened it'),
          findsOneWidget);
      await tapKey(tester, 'event-publication-reload');
      expect(
          b.requests.where((r) => r.method == 'GET').length, 2);
    });

    testWidgets('changes requested says editing is not in the app',
        (tester) async {
      final b = Bed(
          answer: answers(
              event: managedJson(
                  state: 'changes_requested', review: 'changes_requested')));
      await b.bed.pump(
          tester,
          (c) => EventPublicationScreen(
              repository: b.repository, catalog: c, target: target));
      expect(find.byType(FilledButton), findsNothing);
      expect(find.textContaining('Editing an event is not available'),
          findsOneWidget);
    });

    testWidgets('a member who may not see the event gets the not-found state',
        (tester) async {
      final b = Bed(answer: (_) => failure(404));
      await b.bed.pump(
          tester,
          (c) => EventPublicationScreen(
              repository: b.repository, catalog: c, target: target));
      expect(find.text('Not found'), findsOneWidget);
      expect(find.byType(FilledButton), findsNothing);
    });
  });

  group('M-172 cancel an event', () {
    testWidgets('a reason and the password are needed, then the event is opened',
        (tester) async {
      final b = Bed(
          answer: answers(
              event: managedJson(state: 'published', review: 'approved'),
              override: (r) => r.path.endsWith('/cancel')
                  ? ok(managedJson(state: 'cancelled', version: 2), 202)
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventCancelScreen(
              repository: b.repository, catalog: c, target: target));
      final send = find.byKey(const ValueKey('event-cancel-send'));
      expect(tester.widget<FilledButton>(send).onPressed, isNull);
      await tapKey(tester, 'event-cancel-reason-test_reason_b');
      await tapKey(tester, 'event-cancel-send');
      expect(find.byKey(const ValueKey('step-up-dialog')), findsOneWidget);
      await confirmPassword(tester);
      final cancel = b.sent('POST').single;
      expect(cancel.body, {'version': 1, 'reason_code': 'test_reason_b'});
      expect(cancel.headers['X-Step-Up-Token'], stepUpToken);
      expect(b.bed.last, 'M-167:${target.encoded}');
    });

    testWidgets('closing the password dialog sends nothing', (tester) async {
      final b = Bed();
      await b.bed.pump(
          tester,
          (c) => EventCancelScreen(
              repository: b.repository, catalog: c, target: target));
      await tapKey(tester, 'event-cancel-reason-test_reason_a');
      await tapKey(tester, 'event-cancel-send');
      await tester.tap(find.text('Cancel').last);
      await settleAsync(tester);
      expect(b.requests.where((r) => r.method == 'POST'), isEmpty);
    });

    testWidgets('a refused proof or a non-owner is explained', (tester) async {
      final b = Bed(
          answer: answers(
              override: (r) => r.path.endsWith('/cancel')
                  ? refused(403, 'step_up_required')
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventCancelScreen(
              repository: b.repository, catalog: c, target: target));
      await tapKey(tester, 'event-cancel-reason-test_reason_a');
      await tapKey(tester, 'event-cancel-send');
      await confirmPassword(tester);
      expect(find.text('Confirm your password again to make this change.'),
          findsOneWidget);
      expect(b.bed.pushed, isEmpty);
    });

    testWidgets('a wrong password is said plainly', (tester) async {
      final b = Bed(
          answer: answers(
              override: (r) => r.path == '/me/step-up'
                  ? failure(400)
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventCancelScreen(
              repository: b.repository, catalog: c, target: target));
      await tapKey(tester, 'event-cancel-reason-test_reason_a');
      await tapKey(tester, 'event-cancel-send');
      await confirmPassword(tester);
      expect(find.textContaining('password is not correct'), findsOneWidget);
      expect(b.sent('POST'), isEmpty);
    });

    testWidgets('an event in review must be withdrawn first', (tester) async {
      final b = Bed(
          answer:
              answers(event: managedJson(state: 'in_review', review: 'submitted')));
      await b.bed.pump(
          tester,
          (c) => EventCancelScreen(
              repository: b.repository, catalog: c, target: target));
      expect(find.text('Withdraw it from review first'), findsOneWidget);
      expect(find.byKey(const ValueKey('event-cancel-send')), findsNothing);
    });

    testWidgets('without configured reasons cancelling is not offered',
        (tester) async {
      final b = Bed(cancelReasons: const []);
      await b.bed.pump(
          tester,
          (c) => EventCancelScreen(
              repository: b.repository, catalog: c, target: target));
      expect(find.text('Cancelling is not available yet'), findsOneWidget);
      expect(find.byKey(const ValueKey('event-cancel-send')), findsNothing);
    });
  });

  group('M-173 check-in staff', () {
    testWidgets('lists only check-in members; assigns and removes',
        (tester) async {
      final b = Bed(
          answer: answers(
              override: (r) => switch (r.method) {
                    'POST' when r.path.endsWith('/checkin-staff') =>
                      refused(409, 'already_assigned'),
                    'DELETE' => ok({}, 204),
                    _ => _none,
                  }));
      await b.bed.pump(
          tester,
          (c) => EventCheckinStaffScreen(
              repository: b.repository, catalog: c, target: target));
      expect(find.text('Check-in member 1'), findsOneWidget);
      expect(find.text('Check-in member 2'), findsNothing);
      await tapKey(tester, 'checkin-assign-$checkinAccount');
      expect(find.text('Assigned to this event'), findsOneWidget);
      expect(find.byKey(const ValueKey('checkin-assign-$checkinAccount')),
          findsNothing);
      await tapKey(tester, 'checkin-remove-$checkinAccount');
      expect(b.harness.last.method, 'DELETE');
      expect(find.text('Not assigned to this event'), findsOneWidget);
    });

    testWidgets('no check-in members says how to add one', (tester) async {
      final b = Bed(
          answer: answers(
              override: (r) => r.path.endsWith('/members')
                  ? ok({
                      'items': [memberJson(managerAccount, 'manager')],
                      'next_cursor': null
                    })
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventCheckinStaffScreen(
              repository: b.repository, catalog: c, target: target));
      expect(find.text('No check-in members'), findsOneWidget);
    });

    testWidgets('a refusal is shown in place', (tester) async {
      final b = Bed(
          answer: answers(
              override: (r) => r.method == 'POST'
                  ? refused(409, 'state_conflict')
                  : _none));
      await b.bed.pump(
          tester,
          (c) => EventCheckinStaffScreen(
              repository: b.repository, catalog: c, target: target));
      await tapKey(tester, 'checkin-assign-$checkinAccount');
      expect(find.text('Not done'), findsOneWidget);
    });
  });

  group('M-174 and M-175 scanning', () {
    Future<Bed> open(WidgetTester tester, {Reply Function(Recorded)? answer}) async {
      final b = Bed(answer: answer);
      await b.bed.pump(
          tester,
          (c) => EventScanTicketScreen(
              repository: b.repository,
              catalog: c,
              eventId: eventId,
              scanner: fakeScanner));
      return b;
    }

    testWidgets('a scan shows the result; Scan next returns to the camera',
        (tester) async {
      final b = await open(tester);
      await tester.enterText(
          find.descendant(
              of: find.byKey(const ValueKey('checkin-gate')),
              matching: find.byType(TextField)),
          'north_gate');
      await tapKey(tester, 'fake-scan');
      expect(b.sent('POST').single.body,
          {'credential': scanned, 'gate': 'north_gate'});
      expect(find.byType(EventCheckinResultScreen), findsOneWidget);
      expect(find.text('Admit'), findsOneWidget);
      expect(find.text('General'), findsOneWidget);
      await tapKey(tester, 'checkin-scan-next');
      expect(find.byKey(const ValueKey('fake-scan')), findsOneWidget);
      // The same code read again at once is ignored, so one ticket is not scanned twice by accident.
      await tapKey(tester, 'fake-scan');
      expect(b.sent('POST').length, 1);
    });

    testWidgets('an already admitted ticket shows its first admission',
        (tester) async {
      await open(tester,
          answer: answers(
              override: (r) => r.path.endsWith('/checkin')
                  ? ok({
                      'result': 'already_admitted',
                      'admitted_at': '2027-02-01T18:05:00+00:00',
                      'ticket_type': {'id': typeId, 'name': 'General'},
                    }, 202)
                  : _none));
      await tapKey(tester, 'fake-scan');
      expect(find.text('Already checked in'), findsOneWidget);
      expect(find.text('First admitted'), findsOneWidget);
    });

    testWidgets('a refused ticket shows nothing about the ticket',
        (tester) async {
      await open(tester,
          answer: answers(
              override: (r) => r.path.endsWith('/checkin')
                  ? ok({'result': 'wrong_event'}, 202)
                  : _none));
      await tapKey(tester, 'fake-scan');
      expect(find.text('Ticket for another event'), findsOneWidget);
      expect(find.text('Ticket type'), findsNothing);
    });

    testWidgets('a bad gate label is refused before sending', (tester) async {
      final b = await open(tester);
      await tester.enterText(
          find.descendant(
              of: find.byKey(const ValueKey('checkin-gate')),
              matching: find.byType(TextField)),
          'North Gate');
      await tapKey(tester, 'fake-scan');
      expect(b.sent('POST'), isEmpty);
      expect(find.textContaining('lowercase letters'), findsOneWidget);
    });

    testWidgets('someone not allowed to scan sees the refusal, and offline retries',
        (tester) async {
      final b = await open(tester, answer: (_) => failure(404));
      await tapKey(tester, 'fake-scan');
      expect(find.text('Not done'), findsOneWidget);
      expect(find.byType(EventCheckinResultScreen), findsNothing);
      await tapKey(tester, 'fake-scan');
      // A retry of the same code after a failure is the same attempt: one idempotency key.
      final keys = b.sent('POST').map((r) => r.headers['Idempotency-Key']);
      expect(keys.length, 2);
      expect(keys.toSet().length, 1);
    });

    testWidgets('links to the summary', (tester) async {
      final b = await open(tester);
      await tapKey(tester, 'checkin-open-summary');
      expect(b.bed.last, 'M-176:$eventId');
    });
  });

  group('M-176 check-in summary', () {
    testWidgets('shows counts only and refreshes', (tester) async {
      final b = Bed();
      await b.bed.pump(
          tester,
          (c) => EventCheckinSummaryScreen(
              repository: b.repository, catalog: c, eventId: eventId));
      expect(find.text('12'), findsOneWidget);
      expect(find.text('40'), findsOneWidget);
      await tapKey(tester, 'checkin-summary-refresh');
      expect(b.requests.length, 2);
    });

    testWidgets('a forbidden answer is the not-available state', (tester) async {
      final b = Bed(answer: (_) => failure(403, 'You do not have access.'));
      await b.bed.pump(
          tester,
          (c) => EventCheckinSummaryScreen(
              repository: b.repository, catalog: c, eventId: eventId));
      expect(find.text('Not available'), findsOneWidget);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      final b = Bed();
      await b.bed.pump(
          tester,
          (c) => EventCheckinSummaryScreen(
              repository: b.repository, catalog: c, eventId: eventId),
          viewport: AuditViewport.small,
          textScale: 2);
      expect(tester.takeException(), isNull);
    });
  });

  group('routes', () {
    late DesignCatalog catalog;
    setUpAll(() async => catalog = await DesignCatalog.load());

    Widget? build(int screen, AppDependencies deps, {String? id}) =>
        eventsRoute(
            RouteContext(
                route: ScreenRoute(screen, entityId: id),
                catalog: catalog,
                dependencies: deps,
                session: AppSession()),
            scanner: fakeScanner);

    test('the new numbers are Events routes; M-168 stays unbuilt', () {
      expect(EventScreens.last, 176);
      for (final screen in [166, 169, 172, 173, 174, 175, 176]) {
        expect(ScreenRoute(screen).valid && ScreenRoute(screen).isEvents,
            isTrue,
            reason: 'M-$screen');
      }
      expect(const ScreenRoute(168).valid, isFalse);
      expect(const ScreenRoute(177).valid, isFalse);
    });

    test('closed flag: every new number shows only the unavailable notice', () {
      final closed = AppDependencies.live('https://api.example.test/api/v1');
      for (final screen in [166, 169, 172, 173, 174, 175, 176]) {
        expect(build(screen, closed, id: eventId),
            isA<EventsUnavailableScreen>());
      }
    });

    test('open flag: each number gets its screen with the right identifier', () {
      final open = AppDependencies.live('https://api.example.test/api/v1',
          eventsEnabled: true);
      expect(build(166, open, id: organizerId), isA<EventCreateScreen>());
      expect(build(169, open, id: target.encoded),
          isA<EventPublicationScreen>());
      expect(build(172, open, id: target.encoded), isA<EventCancelScreen>());
      expect(build(173, open, id: target.encoded),
          isA<EventCheckinStaffScreen>());
      expect(build(174, open, id: eventId), isA<EventScanTicketScreen>());
      expect(build(175, open, id: eventId), isA<EventScanTicketScreen>());
      expect(build(176, open, id: eventId),
          isA<EventCheckinSummaryScreen>());
      // Without the identifier the API needs, the screen falls back.
      for (final screen in [166, 169, 172, 173, 174, 176]) {
        expect(build(screen, open), isNot(isA<EventCreateScreen>()));
      }
      expect(build(174, open, id: target.encoded),
          isNot(isA<EventScanTicketScreen>()));
    });
  });

  group('MB-11 startup configuration', () {
    test('a release build without a gateway fails at start', () {
      expect(() => startupDependencies('', release: true), throwsStateError);
      expect(() => startupDependencies('  ', release: true), throwsStateError);
    });

    test('a development build without a gateway runs unavailable', () {
      expect(startupDependencies('', release: false).liveAccount, isNull);
    });

    test('a configured gateway is used in either mode', () {
      expect(
          startupDependencies('https://api.example.test/api/v1', release: true)
              .liveAccount,
          isNotNull);
    });
  });
}
