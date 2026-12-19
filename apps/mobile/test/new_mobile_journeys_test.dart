import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/app_dependencies.dart';
import 'package:kolovibe/app/app_session.dart';
import 'package:kolovibe/app/routes/advertising_routes.dart';
import 'package:kolovibe/app/routes/events_routes.dart';
import 'package:kolovibe/app/routes/route_context.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/advertising/advertising_models.dart';
import 'package:kolovibe/features/advertising/advertising_team_screens.dart';
import 'package:kolovibe/features/advertising/advertising_ui.dart';
import 'package:kolovibe/features/advertising/live_advertising_repository.dart';
import 'package:kolovibe/features/events/event_organizer_screens.dart';
import 'package:kolovibe/features/events/live_events_repository.dart';
import 'package:kolovibe/features/events/event_screens.dart';
import 'package:kolovibe/features/advertising/advertising_screens.dart';
import 'package:kolovibe/shared/widgets/kolo_components.dart';

import 'support/business_harness.dart';
import 'support/business_screen_harness.dart';
import 'support/audit_harness.dart' show settleAsync;

const organizerId = '00000000-0000-4000-8000-0000000001a1';
const advertiserId = '00000000-0000-4000-8000-0000000001b1';
const eventId = '00000000-0000-4000-8000-0000000001c1';
const campaignId = '00000000-0000-4000-8000-0000000001d1';
const memberId = '00000000-0000-4000-8000-0000000001e1';
const accountId = '00000000-0000-4000-8000-0000000001f1';
const placementId = '00000000-0000-4000-8000-0000000002a1';
const creativeId = '00000000-0000-4000-8000-0000000002b1';
const venueId = '00000000-0000-4000-8000-0000000002c1';
const revisionId = '00000000-0000-4000-8000-0000000002d1';

Map<String, dynamic> organizerJson({String id = organizerId}) => {
  'id': id,
  'state': 'pending_verification',
  'version': 1,
  'display_name': 'City Events',
  'description': 'Organized community events.',
  'membership_role': 'owner',
  'verification_state': 'not_submitted',
};

Map<String, dynamic> advertiserJson({String id = advertiserId}) => {
  'id': id,
  'state': 'verified',
  'version': 1,
  'display_name': 'River Shop',
  'membership_role': 'owner',
  'verification_state': 'approved',
};

Map<String, dynamic> memberJson({String role = 'manager'}) => {
  'id': memberId,
  'account_id': accountId,
  'role': role,
  'state': 'active',
  'joined_at': '2026-12-01T09:00:00+00:00',
};

Map<String, dynamic> campaignJson({String id = campaignId}) => {
  'id': id,
  'state': 'draft',
  'version': 1,
  'name': 'December launch',
  'starts_at': '2099-12-10T10:00:00+00:00',
  'ends_at': '2099-12-20T10:00:00+00:00',
  'placement_id': placementId,
  'budget': {'amount': '125.00', 'currency': 'USD'},
  'review_state': 'not_submitted',
  'creative_ids': [creativeId],
};

Map<String, dynamic> managedEventJson({String id = eventId}) => {
  'id': id,
  'state': 'draft',
  'version': 1,
  'title': 'Harbor market',
  'description': 'Local food and music.',
  'starts_at': '2099-12-20T18:00:00+00:00',
  'ends_at': '2099-12-20T22:00:00+00:00',
  'timezone': 'Africa/Monrovia',
  'revision_id': revisionId,
  'review_state': 'draft',
  'venue': {
    'name': 'Harbor Hall',
    'address': 'Water Street',
    'county': 'montserrado',
    'city': 'Monrovia',
  },
};

({int status, Map<String, dynamic> body}) ok(
  Map<String, dynamic> body, [
  int status = 200,
]) => (status: status, body: body);

({int status, Map<String, dynamic> body}) page(
  List<Map<String, dynamic>> items,
) => ok({'items': items, 'next_cursor': null});

class EventsTeamBed {
  EventsTeamBed({
    ({int status, Map<String, dynamic> body}) Function(Recorded)? answer,
  }) : harness = BusinessHarness(answer: answer ?? standardEvents) {
    repository = LiveEventsRepository(harness.account);
    bed = ScreenBed(harness);
  }
  final BusinessHarness harness;
  late final LiveEventsRepository repository;
  late final ScreenBed bed;
}

({int status, Map<String, dynamic> body}) standardEvents(Recorded request) =>
    switch ((request.method, request.path)) {
      ('GET', '/organizers/mine') => page([organizerJson()]),
      ('GET', '/organizers/$organizerId') => ok(organizerJson()),
      ('POST', '/organizers') => ok(organizerJson(), 202),
      ('GET', '/organizers/$organizerId/dashboard') => ok({
        'as_of': '2026-12-05T12:00:00+00:00',
        'counts': {
          'members_owner': 1,
          'members_manager': 1,
          'members_checkin': 0,
          'invitations_pending': 0,
        },
      }),
      ('GET', '/organizers/$organizerId/events') => page([managedEventJson()]),
      ('GET', '/organizers/$organizerId/events/$eventId') => ok(
        managedEventJson(),
      ),
      ('GET', '/organizers/$organizerId/members') => page([memberJson()]),
      ('GET', '/organizers/$organizerId/venues') => page([
        {
          'id': venueId,
          'organizer_id': organizerId,
          'name': 'Harbor Hall',
          'address': 'Water Street',
          'county': 'montserrado',
          'version': 1,
        },
      ]),
      _ => failure(404),
    };

class AdvertisingBed {
  AdvertisingBed({
    ({int status, Map<String, dynamic> body}) Function(Recorded)? answer,
  }) : harness = BusinessHarness(answer: answer ?? standardAdvertising) {
    repository = LiveAdvertisingRepository(harness.account);
    bed = ScreenBed(harness);
  }
  final BusinessHarness harness;
  late final LiveAdvertisingRepository repository;
  late final ScreenBed bed;
}

({int status, Map<String, dynamic> body}) standardAdvertising(
  Recorded request,
) => switch ((request.method, request.path)) {
  ('GET', '/advertisers/mine') => page([advertiserJson()]),
  ('GET', '/advertisers/$advertiserId') => ok(advertiserJson()),
  ('POST', '/advertisers') => ok(advertiserJson(), 202),
  ('GET', '/advertisers/$advertiserId/members') => page([
    memberJson(role: 'manager'),
  ]),
  ('GET', '/advertisers/$advertiserId/campaigns') => page([campaignJson()]),
  ('GET', '/advertisers/$advertiserId/campaigns/$campaignId') => ok(
    campaignJson(),
  ),
  _ => failure(404),
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('Events organizer repository', () {
    test('reads only authenticated owner or membership projections', () async {
      final flow = EventsTeamBed();
      expect((await flow.repository.organizers()).items.single.id, organizerId);
      expect(flow.harness.last.headers['Authorization'], 'Bearer access');
      expect(flow.harness.last.path, '/organizers/mine');

      expect(
        (await flow.repository.organizerDashboard(organizerId))
            .pendingInvitations,
        0,
      );
      expect(
        (await flow.repository.organizerEvents(organizerId)).items.single.id,
        eventId,
      );
      final venue = (await flow.repository.organizerVenues(organizerId))
          .items
          .single;
      expect(venue.organizerId, organizerId);
      expect(flow.harness.last.query, {'limit': '20'});
    });

    test(
      'registration sends named profile fields and an idempotency key',
      () async {
        final flow = EventsTeamBed();
        final created = await flow.repository.registerOrganizer(
          displayName: ' City Events ',
          description: ' Organized community events. ',
          key: 'organizer-registration-key',
        );
        expect(created.id, organizerId);
        expect(flow.harness.last.path, '/organizers');
        expect(flow.harness.last.body, {
          'display_name': 'City Events',
          'description': 'Organized community events.',
        });
        expect(flow.harness.last.headers['Idempotency-Key'], isNotNull);
        expect(
          (flow.harness.last.body as Map).containsKey('account_id'),
          isFalse,
        );
      },
    );

    test('rejects a detail projection for another organizer', () async {
      final flow = EventsTeamBed(
        answer: (_) => ok(organizerJson(id: advertiserId)),
      );
      await expectLater(
        flow.repository.organizer(organizerId),
        throwsFormatException,
      );
    });
  });

  group('Events organizer routes and widgets', () {
    test('supports only dependency-ready screen numbers', () {
      for (final screen in {
        158,
        159,
        160,
        161,
        162,
        163,
        164,
        165,
        166,
        167,
        169,
        170,
        171,
        172,
        173,
        174,
        175,
        176,
      }) {
        expect(
          ScreenRoute(screen).valid && ScreenRoute(screen).isEvents,
          isTrue,
          reason: 'M-$screen',
        );
      }
      expect(const ScreenRoute(157).valid, isFalse);
      // M-168 stays out until Events accepts an event image (`image_asset_id` is refused today).
      expect(const ScreenRoute(168).valid, isFalse);
      expect(const ScreenRoute(177).valid, isFalse);
    });

    testWidgets('organizer list navigates only to its own dashboard', (
      tester,
    ) async {
      final flow = EventsTeamBed();
      await flow.bed.pump(
        tester,
        (catalog) => EventMyOrganizersScreen(
          repository: flow.repository,
          catalog: catalog,
        ),
      );
      expect(find.text('City Events'), findsOneWidget);
      await flow.bed.tap(tester, 'City Events');
      expect(flow.bed.last, 'M-163:$organizerId');
    });

    testWidgets('check-in members do not get an owner dashboard action', (
      tester,
    ) async {
      final flow = EventsTeamBed(
        answer: (_) => page([
          {...organizerJson(), 'membership_role': 'checkin'},
        ]),
      );
      await flow.bed.pump(
        tester,
        (catalog) => EventMyOrganizersScreen(
          repository: flow.repository,
          catalog: catalog,
        ),
      );
      final row = tester.widget<KoloListRow>(
        find.widgetWithText(KoloListRow, 'City Events'),
      );
      expect(row.onTap, isNull);
      expect(find.textContaining('Check-in'), findsOneWidget);
    });

    testWidgets('register form and navigation preserve the server answer', (
      tester,
    ) async {
      final flow = EventsTeamBed();
      await flow.bed.pump(
        tester,
        (catalog) => EventRegisterOrganizerScreen(
          repository: flow.repository,
          catalog: catalog,
        ),
      );
      final semantics = tester.ensureSemantics();
      expect(find.bySemanticsLabel('Organizer name'), findsOneWidget);
      await tester.enterText(find.byType(TextFormField).first, 'City Events');
      await tester.tap(find.text('Register organizer'));
      await settleAsync(tester);
      expect(flow.harness.last.path, '/organizers');
      expect(flow.bed.last, 'M-163:$organizerId');
      semantics.dispose();
    });

    testWidgets('organizer detail sign-in preserves its entity route', (
      tester,
    ) async {
      final flow = EventsTeamBed(answer: (_) => failure(401));
      await flow.bed.pump(
        tester,
        (catalog) => EventOrganizerVerificationScreen(
          repository: flow.repository,
          catalog: catalog,
          organizerId: organizerId,
        ),
      );
      await flow.bed.tap(tester, 'Sign in');
      expect(flow.bed.pushed.last.screen, 4);
      expect(flow.bed.pushed.last.returnTo, EventScreens.organizerVerification);
      expect(flow.bed.pushed.last.returnEntityId, organizerId);
    });

    testWidgets('empty organizer invitation is disabled and field-labelled', (
      tester,
    ) async {
      final flow = EventsTeamBed();
      await flow.bed.pump(
        tester,
        (catalog) => EventJoinOrganizerScreen(
          repository: flow.repository,
          catalog: catalog,
        ),
      );
      final semantics = tester.ensureSemantics();
      expect(find.bySemanticsLabel('Invitation code'), findsOneWidget);
      expect(
        tester
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Join organizer team'),
            )
            .onPressed,
        isNull,
      );
      semantics.dispose();
    });

    testWidgets('closed Events flag serves an unavailable route without I/O', (
      tester,
    ) async {
      final catalog = await tester.runAsync(DesignCatalog.load);
      final session = AppSession();
      final context = RouteContext(
        route: const ScreenRoute(158),
        catalog: catalog!,
        dependencies: const AppDependencies.unavailable(),
        session: session,
      );
      final screen = eventsRoute(context);
      await flowPump(tester, screen!);
      expect(find.text('Events are not available'), findsOneWidget);
      session.dispose();
    });
  });

  group('Advertising repository', () {
    test('reads member-scoped advertiser and campaign projections', () async {
      final flow = AdvertisingBed();
      expect(
        (await flow.repository.advertisers()).items.single.id,
        advertiserId,
      );
      expect(flow.harness.last.headers['Authorization'], 'Bearer access');
      expect(
        (await flow.repository.campaigns(advertiserId)).items.single.id,
        campaignId,
      );
      expect(flow.harness.last.path, '/advertisers/$advertiserId/campaigns');
      expect(flow.harness.last.query, {'limit': '20'});
    });

    test('fails closed on another advertiser or campaign detail', () async {
      final wrongAdvertiser = AdvertisingBed(
        answer: (_) => ok(advertiserJson(id: organizerId)),
      );
      await expectLater(
        wrongAdvertiser.repository.advertiser(advertiserId),
        throwsFormatException,
      );
      final wrongCampaign = AdvertisingBed(
        answer: (_) => ok(campaignJson(id: organizerId)),
      );
      await expectLater(
        wrongCampaign.repository.campaign(advertiserId, campaignId),
        throwsFormatException,
      );
    });

    test('rejects unexpected campaign response fields', () {
      expect(
        () =>
            AdvertisingCampaign.fromJson({...campaignJson(), 'spend': '0.00'}),
        throwsFormatException,
      );
    });
  });

  group('Advertising routes and widgets', () {
    test('advertising routes are registered and gaps remain invalid', () {
      for (final screen in {220, 221, 222, 224, 225, 226, 227, 230}) {
        final route = ScreenRoute(screen);
        expect(route.valid && route.isAdvertising, isTrue, reason: 'M-$screen');
      }
      // M-223 to M-243 are registered too (advertising_campaign_journeys_test.dart); the range ends at M-243.
      expect(const ScreenRoute(244).isAdvertising, isFalse);
    });

    testWidgets('advertiser list opens the read-only dashboard', (
      tester,
    ) async {
      final flow = AdvertisingBed();
      await flow.bed.pump(
        tester,
        (catalog) => AdvertisingMyAdvertisersScreen(
          repository: flow.repository,
          catalog: catalog,
        ),
      );
      await flow.bed.tap(tester, 'River Shop');
      expect(flow.bed.last, 'M-226:$advertiserId');
    });

    testWidgets('advertiser detail sign-in preserves its entity route', (
      tester,
    ) async {
      final flow = AdvertisingBed(answer: (_) => failure(401));
      await flow.bed.pump(
        tester,
        (catalog) => AdvertisingDashboardScreen(
          repository: flow.repository,
          catalog: catalog,
          advertiserId: advertiserId,
        ),
      );
      await flow.bed.tap(tester, 'Sign in');
      expect(flow.bed.pushed.last.screen, 4);
      expect(flow.bed.pushed.last.returnTo, AdvertisingScreens.dashboard);
      expect(flow.bed.pushed.last.returnEntityId, advertiserId);
    });

    testWidgets('advertiser invitation is disabled until code entry', (
      tester,
    ) async {
      final flow = AdvertisingBed();
      await flow.bed.pump(
        tester,
        (catalog) => AdvertisingJoinTeamScreen(
          repository: flow.repository,
          catalog: catalog,
        ),
      );
      final semantics = tester.ensureSemantics();
      expect(find.bySemanticsLabel('Invitation code'), findsOneWidget);
      expect(
        tester
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Join advertiser team'),
            )
            .onPressed,
        isNull,
      );
      semantics.dispose();
    });

    testWidgets(
      'campaign detail states that delivery and payment stay closed',
      (tester) async {
        final flow = AdvertisingBed();
        await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignDetailScreen(
            repository: flow.repository,
            catalog: catalog,
            target: const AdvertisingCampaignTarget(advertiserId, campaignId),
          ),
        );
        expect(find.text('December launch'), findsOneWidget);
        expect(
          find.text('No delivery or payment in this version'),
          findsOneWidget,
        );
        expect(find.text('USD 125.00'), findsOneWidget);
        expect(
          flow.harness.last.path,
          '/advertisers/$advertiserId/campaigns/$campaignId',
        );
      },
    );

    testWidgets('analysts do not see owner or manager team controls', (
      tester,
    ) async {
      final flow = AdvertisingBed(
        answer: (request) => request.path == '/advertisers/$advertiserId'
            ? ok({...advertiserJson(), 'membership_role': 'analyst'})
            : standardAdvertising(request),
      );
      await flow.bed.pump(
        tester,
        (catalog) => AdvertisingDashboardScreen(
          repository: flow.repository,
          catalog: catalog,
          advertiserId: advertiserId,
        ),
      );
      expect(find.text('Campaigns'), findsOneWidget);
      expect(find.text('Team'), findsNothing);
      expect(find.text('Verification'), findsNothing);
    });

    testWidgets('closed Advertising flag serves no repository route', (
      tester,
    ) async {
      final catalog = await tester.runAsync(DesignCatalog.load);
      final session = AppSession();
      final context = RouteContext(
        route: const ScreenRoute(220),
        catalog: catalog!,
        dependencies: const AppDependencies.unavailable(),
        session: session,
      );
      final screen = advertisingRoute(context);
      await flowPump(tester, screen!);
      expect(find.text('Advertising is not available'), findsOneWidget);
      session.dispose();
    });
  });
}

Future<void> flowPump(WidgetTester tester, Widget screen) async {
  await tester.pumpWidget(MaterialApp(home: screen));
  await tester.pumpAndSettle();
}
