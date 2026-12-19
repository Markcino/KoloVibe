// Events attendee flows M-145..M-154 (#324 partial scope): the repository over a recording fake gateway, the screens
// with real parsing, the closed feature flag and the route range. Response shapes follow the merged Events service
// (services/events/service/discovery.py, ticketing.py, orders.py) and DOC-205.
import 'dart:ui' show SemanticsAction;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/app_dependencies.dart';
import 'package:kolovibe/app/app_session.dart';
import 'package:kolovibe/app/routes/events_routes.dart';
import 'package:kolovibe/app/routes/route_context.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/events/event_checkout_screens.dart';
import 'package:kolovibe/features/events/event_discovery_screens.dart';
import 'package:kolovibe/features/events/event_models.dart';
import 'package:kolovibe/features/events/event_refund_screens.dart';
import 'package:kolovibe/features/events/event_screens.dart';
import 'package:kolovibe/features/events/event_ticket_screens.dart';
import 'package:kolovibe/features/events/live_events_repository.dart';
import 'package:kolovibe/shared/widgets/kolo_components.dart';

import 'support/audit_harness.dart' show AuditViewport, settleAsync;
import 'support/business_harness.dart';
import 'support/business_screen_harness.dart';

const eventId = '00000000-0000-4000-8000-0000000000f1';
const typeA = '00000000-0000-4000-8000-0000000000a1';
const typeB = '00000000-0000-4000-8000-0000000000a2';
const typeC = '00000000-0000-4000-8000-0000000000a3';
const reservationId = '00000000-0000-4000-8000-0000000000b2';
const orderId = '00000000-0000-4000-8000-0000000000c2';
const ownedTicketId = '00000000-0000-4000-8000-0000000000d2';
const secondTicketId = '00000000-0000-4000-8000-0000000000d3';
const refundId = '00000000-0000-4000-8000-0000000000e2';

/// A clearly fake pricing snapshot digest: 64 lowercase hex characters (the shape DOC-205 requires), built at runtime
/// from a repeated pattern so it carries no real hash or secret-like entropy.
final hash = '0a' * 32;

Map<String, dynamic> eventJson(
        {String id = eventId, String title = 'Monrovia Jazz Night'}) =>
    {
      'id': id,
      'state': 'published',
      'version': 1,
      'title': title,
      'description': 'An evening of live jazz by the river.',
      'starts_at': '2026-12-20T18:00:00+00:00',
      'ends_at': '2026-12-20T22:00:00+00:00',
      'timezone': 'Africa/Monrovia',
      'venue': {
        'name': 'City Hall',
        'address': 'Capitol Hill',
        'county': 'montserrado',
        'city': 'Monrovia'
      },
    };

Map<String, dynamic> typeJson(String id, String name, String band,
        {String amount = '10.00'}) =>
    {
      'id': id,
      'state': band == 'paused' ? 'paused' : 'active',
      'version': 1,
      'name': name,
      'price': {'amount': amount, 'currency': 'USD'},
      'availability_band': band,
    };

Map<String, dynamic> reservationJson(
        {String state = 'active',
        String expires = '2099-01-01T00:00:00+00:00'}) =>
    {
      'id': reservationId,
      'state': state,
      'version': 1,
      'event_id': eventId,
      'items': [
        {
          'ticket_type_id': typeA,
          'quantity': 2,
          'unit_price': {'amount': '10.00', 'currency': 'USD'}
        }
      ],
      'expires_at': expires,
      'pricing_snapshot_hash': hash,
      'total': {'amount': '20.00', 'currency': 'USD'},
    };

Map<String, dynamic> orderJson({String state = 'pending_payment'}) => {
      'id': orderId,
      'state': state,
      'version': 1,
      'event_id': eventId,
      'reservation_id': reservationId,
      'total': {'amount': '21.25', 'currency': 'USD'},
      'pricing_snapshot_hash': hash,
      'created_at': '2026-12-03T10:00:00+00:00',
    };

Map<String, dynamic> ownedTicketJson(
        {String id = ownedTicketId,
        String state = 'issued',
        String admission = 'not_admitted'}) =>
    {
      'id': id,
      'state': state,
      'version': 1,
      'event_id': eventId,
      'order_id': orderId,
      'ticket_type_id': typeA,
      'event_title': 'Monrovia Jazz Night',
      'starts_at': '2026-12-20T18:00:00+00:00',
      'admission_state': admission,
    };

Reply ok(Map<String, dynamic> body, [int status = 200]) =>
    (status: status, body: body);
Reply page(List<Map<String, dynamic>> items, [String? next]) =>
    ok({'items': items, 'next_cursor': next});
Reply refused(int status, String code, [String detail = 'Refused']) =>
    (status: status, body: {'detail': detail, 'code': code});

Reply standard(Recorded r) => switch ((r.method, r.path)) {
      ('GET', '/events') => page([eventJson()]),
      ('GET', '/events/$eventId') => ok(eventJson()),
      ('GET', '/events/$eventId/ticket-types') => page([
          typeJson(typeA, 'General', 'available'),
          typeJson(typeB, 'VIP', 'sold_out', amount: '50.00'),
          typeJson(typeC, 'Early bird', 'not_open'),
        ]),
      ('POST', '/events/$eventId/reservations') => ok(reservationJson(), 202),
      ('GET', '/reservations/$reservationId') => ok(reservationJson()),
      ('DELETE', '/reservations/$reservationId') => ok({}, 204),
      ('POST', '/events/$eventId/orders') => ok(orderJson(), 202),
      ('GET', '/orders') => page([orderJson()]),
      ('GET', '/orders/$orderId') => ok(orderJson()),
      ('GET', '/tickets') => page([ownedTicketJson()]),
      ('GET', '/tickets/$ownedTicketId') => ok(ownedTicketJson()),
      _ => failure(404),
    };

/// Clearly fake refund reason codes: the real vocabulary is a pending owner decision (P4) and is never in the app.
const testReasons = ['test_reason_a', 'test_reason_b'];

class EventsBed {
  EventsBed(
      {Reply Function(Recorded)? answer,
      bool signedIn = true,
      List<String> reasons = testReasons})
      : harness =
            BusinessHarness(signedIn: signedIn, answer: answer ?? standard) {
    repository =
        LiveEventsRepository(harness.account, refundReasonCodes: reasons);
    bed = ScreenBed(harness);
  }
  final BusinessHarness harness;
  late final LiveEventsRepository repository;
  late final ScreenBed bed;
  List<Recorded> get requests => harness.requests;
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
    test('own ticket reads use authenticated routes and bounded pagination',
        () async {
      final events = EventsBed();
      final first = await events.repository.tickets(cursor: 'next');
      expect(first.items.single.id, ownedTicketId);
      expect(events.requests.last.path, '/tickets');
      expect(events.requests.last.query, {'limit': '20', 'cursor': 'next'});
      expect(events.requests.last.headers['Authorization'], 'Bearer access');
      expect((await events.repository.ticket(ownedTicketId)).title,
          'Monrovia Jazz Night');
      expect(events.requests.last.path, '/tickets/$ownedTicketId');
      await expectLater(
          events.repository.ticket('not-an-id'), throwsArgumentError);
      expect(events.requests.length, 2);
    });

    test('rejects malformed or contradictory ticket data', () {
      expect(
          () => OwnedTicket.fromJson(
              {...ownedTicketJson(), 'admission_state': 'refunded'}),
          throwsFormatException);
      expect(() => OwnedTicket.fromJson({...ownedTicketJson(), 'extra': true}),
          throwsFormatException);
      expect(
          () => OwnedTicket.fromJson({...ownedTicketJson(), 'state': 'other'}),
          throwsFormatException);
    });

    test('rejects a ticket detail response for another identifier', () async {
      final events =
          EventsBed(answer: (_) => ok(ownedTicketJson(id: secondTicketId)));
      await expectLater(
          events.repository.ticket(ownedTicketId), throwsFormatException);
    });

    test('discovery is public: no session, bounded page, words and dates sent',
        () async {
      final events = EventsBed(signedIn: false);
      final result = await events.repository.discover(
          filters: EventFilters(
              query: '  jazz ',
              from: DateTime.utc(2026, 12, 1),
              to: DateTime.utc(2026, 12, 31)));
      expect(result.items.single.title, 'Monrovia Jazz Night');
      expect(result.items.single.venue!.county, 'montserrado');
      final request = events.requests.single;
      expect(request.headers.containsKey('Authorization'), isFalse);
      expect(request.query, {
        'limit': '20',
        'q': 'jazz',
        'from': '2026-12-01T00:00:00.000Z',
        'to': '2026-12-31T00:00:00.000Z',
      });
    });

    test('a date range that ends before it starts is refused before sending',
        () async {
      final events = EventsBed();
      await expectLater(
          events.repository.discover(
              filters: EventFilters(
                  from: DateTime.utc(2026, 12, 2),
                  to: DateTime.utc(2026, 12, 1))),
          throwsFormatException);
      expect(events.requests, isEmpty);
    });

    test('an answer with an unexpected field is a failure, never partial data',
        () async {
      final events = EventsBed(
          answer: (_) => page([
                {...eventJson(), 'organizer_id': typeA}
              ]));
      await expectLater(events.repository.discover(), throwsFormatException);
    });

    test(
        'reserve sends only ticket type ids and positive quantities, with a key',
        () async {
      final events = EventsBed();
      final hold = await events.repository
          .reserve(eventId, {typeA: 2, typeB: 0}, key: 'k' * 32);
      expect(hold.total.label, 'USD 20.00');
      final request = events.requests.single;
      expect(request.method, 'POST');
      expect(request.path, '/events/$eventId/reservations');
      expect(request.body, {
        'items': [
          {'ticket_type_id': typeA, 'quantity': 2}
        ]
      });
      expectKey(request);
    });

    test('reserving nothing or a bad id sends nothing', () async {
      final events = EventsBed();
      await expectLater(
          events.repository.reserve(eventId, {typeA: 0}, key: 'k' * 32),
          throwsFormatException);
      await expectLater(
          events.repository.reserve(eventId, {'not-an-id': 1}, key: 'k' * 32),
          throwsArgumentError);
      expect(events.requests, isEmpty);
    });

    test('place order, release, list and read orders use the merged routes',
        () async {
      final events = EventsBed();
      final order = await events.repository
          .placeOrder(eventId, reservationId, key: 'o' * 32);
      expect(order.state, OrderState.pendingPayment);
      expect(events.requests.last.body, {'reservation_id': reservationId});
      expectKey(events.requests.last);
      await events.repository.release(reservationId, key: 'r' * 32);
      expect(events.requests.last.method, 'DELETE');
      expectKey(events.requests.last);
      final orders = await events.repository.orders();
      expect(orders.items.single.total.label, 'USD 21.25');
      expect(events.requests.last.query, {'limit': '20'});
      expect(events.requests.last.headers['Authorization'], 'Bearer access');
      final one = await events.repository.order(orderId);
      expect(one.reservationId, reservationId);
    });

    test('money, bands and hashes are checked strictly', () {
      expect(() => Money.fromJson({'amount': '1.5.0', 'currency': 'USD'}),
          throwsFormatException);
      expect(() => Money.fromJson({'amount': '10', 'currency': 'usd'}),
          throwsFormatException);
      expect(
          () => TicketType.fromJson(
              {...typeJson(typeA, 'A', 'available'), 'quantity_total': 9}),
          throwsFormatException);
      expect(TicketType.fromJson(typeJson(typeA, 'A', 'limited')).reservable,
          isTrue);
      expect(TicketType.fromJson(typeJson(typeA, 'A', 'paused')).reservable,
          isFalse);
      expect(
          () => Reservation.fromJson(
              {...reservationJson(), 'pricing_snapshot_hash': 'abc'}),
          throwsFormatException);
      expect(TicketOrder.fromJson({...orderJson(), 'payment_id': typeA}).state,
          OrderState.pendingPayment);
    });

    test('filters survive the route and garbage becomes no filter', () {
      final filters =
          EventFilters(query: 'jazz & blues', from: DateTime.utc(2026, 12, 1));
      final decoded = EventFilters.decode(filters.encode());
      expect(decoded.query, 'jazz & blues');
      expect(decoded.from, DateTime.utc(2026, 12, 1));
      expect(decoded.to, isNull);
      expect(EventFilters.decode('from=yesterday').isEmpty, isTrue);
      expect(const EventFilters().encode(), isNull);
    });
  });

  group('M-145 discover', () {
    testWidgets('lists published events and opens one', (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) =>
              EventDiscoverScreen(repository: events.repository, catalog: c));
      expect(find.text('Discover events'), findsOneWidget);
      expect(find.text('Events & tickets'), findsOneWidget);
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
      expect(find.text('City Hall, Monrovia, Montserrado'), findsOneWidget);
      await events.bed.tap(tester, 'Monrovia Jazz Night');
      expect(events.bed.last, 'M-147:$eventId');
      await events.bed.back(tester);
      await events.bed.tap(tester, 'My orders');
      expect(events.bed.last, 'M-151:');
      await events.bed.back(tester);
      await events.bed.tap(tester, 'My tickets');
      expect(events.bed.last, 'M-153:');
    });

    testWidgets('a search sends the words and an empty answer says so',
        (tester) async {
      final events = EventsBed(
          answer: (r) => r.query.containsKey('q') ? page([]) : standard(r));
      await events.bed.pump(
          tester,
          (c) =>
              EventDiscoverScreen(repository: events.repository, catalog: c));
      await tester.enterText(find.byType(TextField).first, 'gospel');
      await events.bed.tap(tester, 'Search');
      expect(events.requests.last.query['q'], 'gospel');
      expect(find.text('No events to show'), findsOneWidget);
      expect(find.text('Filters on'), findsOneWidget);
      await events.bed.tap(tester, 'Clear filters');
      expect(events.requests.last.query.containsKey('q'), isFalse);
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
    });

    testWidgets('a failure offers a retry that recovers', (tester) async {
      var fail = true;
      final events =
          EventsBed(answer: (r) => fail ? failure(503) : standard(r));
      await events.bed.pump(
          tester,
          (c) =>
              EventDiscoverScreen(repository: events.repository, catalog: c));
      expect(find.text('Something went wrong'), findsOneWidget);
      fail = false;
      await events.bed.tap(tester, 'Try again');
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      final events = EventsBed();
      await events.bed.pump(tester,
          (c) => EventDiscoverScreen(repository: events.repository, catalog: c),
          viewport: AuditViewport.small, textScale: 2);
      noOverflow(tester);
    });
  });

  group('M-146 filters', () {
    testWidgets('dates start empty, and Show events returns the filters',
        (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventFiltersScreen(
              catalog: c,
              encodedFilters: const EventFilters(query: 'jazz').encode()));
      expect(find.text('Any date'), findsNWidgets(2));
      expect(find.text('Show events'), findsOneWidget);
      expect(events.requests, isEmpty);
      noOverflow(tester);
    });
  });

  group('M-147 detail', () {
    testWidgets('shows the listing and links to its tickets', (tester) async {
      final events = EventsBed(signedIn: false);
      await events.bed.pump(
          tester,
          (c) => EventDetailScreen(
              repository: events.repository, catalog: c, eventId: eventId));
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
      expect(
          find.text('An evening of live jazz by the river.'), findsOneWidget);
      expect(find.text('City Hall'), findsOneWidget);
      expect(find.text('Montserrado'), findsOneWidget);
      expect(
          find.bySemanticsLabel(RegExp(r'^Venue: City Hall$')), findsOneWidget);
      await events.bed.tap(tester, 'See tickets');
      expect(events.bed.last, 'M-148:$eventId');
    });

    testWidgets('an unlisted event is not found', (tester) async {
      final events = EventsBed(answer: (_) => failure(404));
      await events.bed.pump(
          tester,
          (c) => EventDetailScreen(
              repository: events.repository, catalog: c, eventId: eventId));
      expect(find.text('Not found'), findsOneWidget);
      expect(find.text('See tickets'), findsNothing);
    });
  });

  group('M-148 ticket types', () {
    testWidgets('shows price and availability bands, never counts',
        (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventTicketTypesScreen(
              repository: events.repository, catalog: c, eventId: eventId));
      expect(find.text('General'), findsOneWidget);
      expect(find.text('USD 10.00'), findsNWidgets(2));
      expect(find.text('Available'), findsOneWidget);
      expect(find.text('Sold out'), findsOneWidget);
      expect(find.text('Not on sale now'), findsOneWidget);
      expect(find.bySemanticsLabel('VIP. USD 50.00. Sold out'), findsOneWidget);
      await events.bed.tap(tester, 'Reserve tickets');
      expect(events.bed.last, 'M-149:$eventId');
    });

    testWidgets('an event without ticket types says so', (tester) async {
      final events = EventsBed(answer: (_) => page([]));
      await events.bed.pump(
          tester,
          (c) => EventTicketTypesScreen(
              repository: events.repository, catalog: c, eventId: eventId));
      expect(find.text('No ticket types to show'), findsOneWidget);
    });
  });

  group('M-149 reserve', () {
    Future<EventsBed> pumpReserve(WidgetTester tester,
        {Reply Function(Recorded)? answer, double textScale = 1}) async {
      final events = EventsBed(answer: answer);
      await events.bed.pump(
          tester,
          (c) => EventReserveScreen(
              repository: events.repository, catalog: c, eventId: eventId),
          viewport:
              textScale > 1 ? AuditViewport.small : AuditViewport.standard,
          textScale: textScale);
      return events;
    }

    testWidgets('offers only reservable types and needs at least one ticket',
        (tester) async {
      final events = await pumpReserve(tester);
      expect(find.text('General'), findsOneWidget);
      expect(find.text('VIP'), findsNothing);
      expect(find.text('Early bird'), findsNothing);
      expect(find.text('Choose at least one ticket.'), findsOneWidget);
      final submit = find.byKey(const ValueKey('event-reserve-submit'));
      expect(tester.widget<FilledButton>(submit).onPressed, isNull);
      expect(find.byTooltip('More General'), findsOneWidget);
      expect(find.byTooltip('Fewer General'), findsOneWidget);
      await tester.tap(find.byTooltip('More General'));
      await tester.tap(find.byTooltip('More General'));
      await tester.pump();
      expect(find.text('2 tickets selected'), findsOneWidget);
      expect(find.bySemanticsLabel('2 General selected'), findsOneWidget);
      await tapKey(tester, 'event-reserve-submit');
      final post = events.requests.last;
      expect(post.method, 'POST');
      expect(post.body, {
        'items': [
          {'ticket_type_id': typeA, 'quantity': 2}
        ]
      });
      expectKey(post);
      expect(events.bed.last, 'M-150:$reservationId');
    });

    testWidgets('a refusal is explained and a retry reuses the same key',
        (tester) async {
      final events = await pumpReserve(tester,
          answer: (r) =>
              r.method == 'POST' ? refused(409, 'sold_out') : standard(r));
      await tester.tap(find.byTooltip('More General'));
      await tester.pump();
      await tapKey(tester, 'event-reserve-submit');
      expect(
          find.text(
              'Not enough tickets are left. Choose fewer tickets or another type.'),
          findsOneWidget);
      final first = events.requests.last.headers['Idempotency-Key'];
      await tapKey(tester, 'event-reserve-submit');
      expect(events.requests.last.headers['Idempotency-Key'], first);
    });

    testWidgets('an unverified email is told what to do', (tester) async {
      await pumpReserve(tester,
          answer: (r) => r.method == 'POST'
              ? failure(403, 'A verified email is required')
              : standard(r));
      await tester.tap(find.byTooltip('More General'));
      await tester.pump();
      await tapKey(tester, 'event-reserve-submit');
      expect(
          find.text(
              'Verify your email address in your profile settings to do this.'),
          findsOneWidget);
    });

    testWidgets('a signed-out person is offered sign in', (tester) async {
      final events = EventsBed(signedIn: false);
      await events.bed.pump(
          tester,
          (c) => EventReserveScreen(
              repository: events.repository, catalog: c, eventId: eventId));
      await tester.tap(find.byTooltip('More General'));
      await tester.pump();
      await tapKey(tester, 'event-reserve-submit');
      expect(find.text('Sign in'), findsOneWidget);
      await events.bed.tap(tester, 'Sign in');
      expect(events.bed.pushed.last.screen, 4);
      expect(events.bed.pushed.last.returnTo, EventScreens.reserve);
      expect(events.bed.pushed.last.returnEntityId, eventId);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      await pumpReserve(tester, textScale: 2);
      noOverflow(tester);
    });
  });

  group('M-150 reservation', () {
    testWidgets('shows the hold with names and places an order',
        (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventReservationScreen(
              repository: events.repository,
              catalog: c,
              reservationId: reservationId));
      expect(find.text('Held for you'), findsOneWidget);
      expect(find.text('General'), findsOneWidget);
      expect(find.text('2 × USD 10.00 each'), findsOneWidget);
      expect(find.text('USD 20.00'), findsOneWidget);
      expect(
          find.text('Payment is not available in the app yet'), findsOneWidget);
      await events.bed.tap(tester, 'Place order');
      final post = events.requests.last;
      expect(post.path, '/events/$eventId/orders');
      expect(post.body, {'reservation_id': reservationId});
      expectKey(post);
      expect(events.bed.last, 'M-152:$orderId');
    });

    testWidgets('releasing asks first, then sends the release', (tester) async {
      var released = false;
      final events = EventsBed(answer: (r) {
        if (r.method == 'DELETE') released = true;
        if (r.path == '/reservations/$reservationId' && r.method == 'GET') {
          return ok(reservationJson(state: released ? 'released' : 'active'));
        }
        return standard(r);
      });
      await events.bed.pump(
          tester,
          (c) => EventReservationScreen(
              repository: events.repository,
              catalog: c,
              reservationId: reservationId));
      await tapKey(tester, 'event-release');
      expect(find.text('Release these tickets?'), findsOneWidget);
      await tester.tap(find.text('Keep them'));
      await settleAsync(tester);
      expect(released, isFalse);
      await tapKey(tester, 'event-release');
      await tester.tap(find.text('Release tickets').last);
      await settleAsync(tester);
      expect(released, isTrue);
      expect(events.requests.where((r) => r.method == 'DELETE'), hasLength(1));
      expect(find.text('Released'), findsOneWidget);
      expect(find.text('Place order'), findsNothing);
    });

    testWidgets('an expired hold offers no order', (tester) async {
      final events = EventsBed(
          answer: (r) => r.path == '/reservations/$reservationId'
              ? ok(reservationJson(expires: '2020-01-01T00:00:00+00:00'))
              : standard(r));
      await events.bed.pump(
          tester,
          (c) => EventReservationScreen(
              repository: events.repository,
              catalog: c,
              reservationId: reservationId));
      expect(find.text('Expired'), findsOneWidget);
      expect(find.text('Place order'), findsNothing);
      expect(find.text('See tickets'), findsOneWidget);
    });

    testWidgets('an order that already exists is explained', (tester) async {
      final events = EventsBed(
          answer: (r) =>
              r.method == 'POST' ? refused(409, 'order_exists') : standard(r));
      await events.bed.pump(
          tester,
          (c) => EventReservationScreen(
              repository: events.repository,
              catalog: c,
              reservationId: reservationId));
      await events.bed.tap(tester, 'Place order');
      expect(
          find.text('This reservation already has an order.'), findsOneWidget);
    });
  });

  group('M-151 my orders', () {
    testWidgets('lists the buyer\'s orders and opens one', (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) =>
              EventMyOrdersScreen(repository: events.repository, catalog: c));
      expect(find.text('USD 21.25'), findsOneWidget);
      expect(find.textContaining('Waiting for payment'), findsOneWidget);
      await events.bed.tap(tester, 'USD 21.25');
      expect(events.bed.last, 'M-152:$orderId');
    });

    testWidgets('no orders says so', (tester) async {
      final events = EventsBed(answer: (_) => page([]));
      await events.bed.pump(
          tester,
          (c) =>
              EventMyOrdersScreen(repository: events.repository, catalog: c));
      expect(find.text('No orders yet'), findsOneWidget);
    });

    testWidgets('signed out asks to sign in', (tester) async {
      final events = EventsBed(signedIn: false);
      await events.bed.pump(
          tester,
          (c) =>
              EventMyOrdersScreen(repository: events.repository, catalog: c));
      expect(find.text('Session expired'), findsOneWidget);
      expect(find.text('Sign in'), findsOneWidget);
    });
  });

  group('M-153 and M-154 tickets', () {
    testWidgets('lists own tickets and opens the ticket id', (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) =>
              EventMyTicketsScreen(repository: events.repository, catalog: c));
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
      expect(events.requests.single.headers['Authorization'], 'Bearer access');
      await events.bed.tap(tester, 'Monrovia Jazz Night');
      expect(events.bed.last, 'M-154:$ownedTicketId');
    });

    testWidgets('ticket row exposes a screen-reader tap action',
        (tester) async {
      final handle = tester.ensureSemantics();
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) =>
              EventMyTicketsScreen(repository: events.repository, catalog: c));
      final semantics =
          tester.getSemantics(find.byType(KoloListRow)).getSemanticsData();
      expect(semantics.hasAction(SemanticsAction.tap), isTrue);
      expect(semantics.label, contains('Monrovia Jazz Night'));
      expect(semantics.label, contains('Issued'));
      handle.dispose();
    });

    testWidgets('empty and recoverable error states', (tester) async {
      var fail = true;
      final events = EventsBed(answer: (_) => fail ? failure(503) : page([]));
      await events.bed.pump(
          tester,
          (c) =>
              EventMyTicketsScreen(repository: events.repository, catalog: c));
      expect(find.text('Something went wrong'), findsOneWidget);
      fail = false;
      await events.bed.tap(tester, 'Try again');
      expect(find.text('No tickets yet'), findsOneWidget);
    });

    testWidgets('a signed-out user sends no ticket request', (tester) async {
      final events = EventsBed(signedIn: false);
      await events.bed.pump(
          tester,
          (c) =>
              EventMyTicketsScreen(repository: events.repository, catalog: c));
      expect(find.text('Session expired'), findsOneWidget);
      expect(events.requests, isEmpty);
    });

    testWidgets('pagination appends the next page', (tester) async {
      final events = EventsBed(
          answer: (r) => r.query.containsKey('cursor')
              ? page([ownedTicketJson(id: secondTicketId)])
              : page([ownedTicketJson()], 'next'));
      await events.bed.pump(
          tester,
          (c) =>
              EventMyTicketsScreen(repository: events.repository, catalog: c));
      await events.bed.tap(tester, 'Show more');
      expect(find.text('Monrovia Jazz Night'), findsNWidgets(2));
      expect(events.requests.last.query['cursor'], 'next');
    });

    testWidgets('pagination clears private data when the session expires',
        (tester) async {
      final events = EventsBed(
          answer: (r) => r.query.containsKey('cursor')
              ? refused(401, 'unauthorized')
              : page([ownedTicketJson()], 'next'));
      await events.bed.pump(
          tester,
          (c) =>
              EventMyTicketsScreen(repository: events.repository, catalog: c));
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
      await events.bed.tap(tester, 'Show more');
      expect(find.text('Monrovia Jazz Night'), findsNothing);
      expect(find.text('Session expired'), findsOneWidget);
      await events.bed.tap(tester, 'Sign in');
      expect(events.bed.last, 'M-004:');
    });

    testWidgets('detail shows truthful information without a QR request',
        (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventOwnedTicketScreen(
              repository: events.repository,
              catalog: c,
              ticketId: ownedTicketId));
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
      expect(find.text('Issued'), findsOneWidget);
      expect(
          find.bySemanticsLabel('Event: Monrovia Jazz Night'), findsOneWidget);
      expect(find.text('QR credential unavailable'), findsOneWidget);
      expect(events.requests.single.path, '/tickets/$ownedTicketId');
      noOverflow(tester);
    });

    testWidgets('a missing or unauthorized ticket is not displayed',
        (tester) async {
      final events = EventsBed(answer: (_) => failure(404));
      await events.bed.pump(
          tester,
          (c) => EventOwnedTicketScreen(
              repository: events.repository,
              catalog: c,
              ticketId: ownedTicketId));
      expect(find.text('Not found'), findsOneWidget);
      expect(find.text('QR credential unavailable'), findsNothing);
    });

    testWidgets('ticket detail retries a recoverable failure', (tester) async {
      var fail = true;
      final events =
          EventsBed(answer: (_) => fail ? failure(503) : ok(ownedTicketJson()));
      await events.bed.pump(
          tester,
          (c) => EventOwnedTicketScreen(
              repository: events.repository,
              catalog: c,
              ticketId: ownedTicketId));
      expect(find.text('Something went wrong'), findsOneWidget);
      fail = false;
      await events.bed.tap(tester, 'Try again');
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
      expect(events.requests.map((request) => request.path),
          ['/tickets/$ownedTicketId', '/tickets/$ownedTicketId']);
    });

    testWidgets('small screen and large text do not overflow', (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventOwnedTicketScreen(
              repository: events.repository,
              catalog: c,
              ticketId: ownedTicketId),
          viewport: AuditViewport.small,
          textScale: 2);
      noOverflow(tester);
    });
  });

  group('M-152 order status', () {
    testWidgets('shows the status, event, total and the payment note',
        (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventOrderScreen(
              repository: events.repository, catalog: c, orderId: orderId));
      expect(find.text('Waiting for payment'), findsOneWidget);
      expect(find.text('Monrovia Jazz Night'), findsOneWidget);
      expect(find.text('USD 21.25'), findsOneWidget);
      expect(
          find.text('Payment is not available in the app yet'), findsOneWidget);
      await events.bed.tap(tester, 'View reservation');
      expect(events.bed.last, 'M-150:$reservationId');
    });

    testWidgets('an event that is no longer listed still shows the order',
        (tester) async {
      final events = EventsBed(
          answer: (r) =>
              r.path == '/events/$eventId' ? failure(404) : standard(r));
      await events.bed.pump(
          tester,
          (c) => EventOrderScreen(
              repository: events.repository, catalog: c, orderId: orderId));
      expect(find.text('No longer listed'), findsOneWidget);
      expect(find.text('Event detail'), findsNothing);
    });
  });

  group('M-154 get a new code (issue 320)', () {
    Future<EventsBed> open(WidgetTester tester,
        {Reply Function(Recorded)? reissue, String state = 'issued'}) async {
      var version = 1;
      final events = EventsBed(answer: (r) {
        if (r.method == 'POST' &&
            r.path == '/tickets/$ownedTicketId/credential/reissue') {
          final reply = reissue?.call(r);
          if (reply != null) return reply;
          version++;
          return ok({...ownedTicketJson(), 'version': version}, 202);
        }
        if (r.path == '/tickets/$ownedTicketId') {
          return ok({
            ...ownedTicketJson(
                state: state,
                admission: state == 'issued' ? 'not_admitted' : state),
            'version': version
          });
        }
        return standard(r);
      });
      await events.bed.pump(
          tester,
          (c) => EventOwnedTicketScreen(
              repository: events.repository,
              catalog: c,
              ticketId: ownedTicketId));
      return events;
    }

    testWidgets('asks first, sends the version once, then refreshes',
        (tester) async {
      final events = await open(tester);
      await tapKey(tester, 'event-reissue');
      expect(find.text('Get a new code?'), findsOneWidget);
      await events.bed.tap(tester, 'Keep current code');
      expect(events.requests.where((r) => r.method == 'POST'), isEmpty);
      await tapKey(tester, 'event-reissue');
      await tapKey(tester, 'event-reissue-confirm');
      final post = events.requests.singleWhere((r) => r.method == 'POST');
      expect(post.path, '/tickets/$ownedTicketId/credential/reissue');
      expect(post.body, {'version': 1});
      expect(post.headers['Idempotency-Key'], isNotEmpty);
      expect(find.text('New code ready'), findsOneWidget);
      // The ticket is read again; the credential itself is never requested.
      expect(events.requests.last.path, '/tickets/$ownedTicketId');
      expect(events.requests.where((r) => r.path.endsWith('/credential')),
          isEmpty);
      // A second reissue sends the refreshed version with a new key.
      await tapKey(tester, 'event-reissue');
      await tapKey(tester, 'event-reissue-confirm');
      final posts = events.requests.where((r) => r.method == 'POST').toList();
      expect(posts.last.body, {'version': 2});
      expect(posts.last.headers['Idempotency-Key'],
          isNot(posts.first.headers['Idempotency-Key']));
      noOverflow(tester);
    });

    testWidgets('a version conflict explains and refreshes the ticket',
        (tester) async {
      final events = await open(tester,
          reissue: (_) => refused(409, 'state_conflict', 'Stale'));
      await tapKey(tester, 'event-reissue');
      await tapKey(tester, 'event-reissue-confirm');
      expect(
          find.textContaining('changed since you opened it'), findsOneWidget);
      expect(find.text('New code ready'), findsNothing);
      expect(events.requests.last.path, '/tickets/$ownedTicketId');
    });

    testWidgets('a ticket that is no longer valid says so', (tester) async {
      await open(tester,
          reissue: (_) => refused(409, 'ticket_not_valid', 'Not valid'));
      await tapKey(tester, 'event-reissue');
      await tapKey(tester, 'event-reissue-confirm');
      expect(find.text('This ticket can no longer get a new code.'),
          findsOneWidget);
    });

    testWidgets('unavailable codes are a calm failure', (tester) async {
      await open(tester,
          reissue: (_) => refused(503, 'credential_unavailable', 'Off'));
      await tapKey(tester, 'event-reissue');
      await tapKey(tester, 'event-reissue-confirm');
      expect(find.textContaining('not available right now'), findsOneWidget);
    });

    testWidgets('a ticket that is not issued offers no new code or refund',
        (tester) async {
      await open(tester, state: 'admitted');
      expect(find.byKey(const ValueKey('event-reissue')), findsNothing);
      expect(find.byKey(const ValueKey('event-ticket-refund')), findsNothing);
    });

    testWidgets('Request a refund opens M-155 for the ticket\'s order',
        (tester) async {
      final events = await open(tester);
      await tapKey(tester, 'event-ticket-refund');
      expect(events.bed.last, 'M-155:$orderId');
    });

    test('repository refuses a bad id or version before sending', () async {
      final events = EventsBed();
      await expectLater(events.repository.reissueCredential('bad', 1, key: 'k'),
          throwsArgumentError);
      await expectLater(
          events.repository.reissueCredential(ownedTicketId, 0, key: 'k'),
          throwsFormatException);
      expect(events.requests, isEmpty);
    });
  });

  group('M-155 and M-156 refunds (issue 319)', () {
    Map<String, dynamic> termsJson(
            {String policy = 'refund_until',
            String? until = '2026-12-19T18:00:00+00:00'}) =>
        {
          'event_id': eventId,
          'policy': policy,
          'version': 1,
          'refund_until': until
        };

    Map<String, dynamic> refundJson(
            {String state = 'under_review', String kind = 'buyer_request'}) =>
        {
          'id': refundId,
          'state': state,
          'version': 1,
          'order_id': orderId,
          'payment_id': '00000000-0000-4000-8000-0000000000e3',
          'money': {'amount': '10.00', 'currency': 'USD'},
          'reason_code': kind == 'event_cancellation'
              ? 'event_cancelled'
              : 'test_reason_a',
          'created_at': '2026-12-05T10:00:00+00:00',
          'kind': kind,
          'ticket_ids': [ownedTicketId],
        };

    Reply refunds(Recorded r, {Reply? terms, Reply? send, Reply? status}) =>
        switch ((r.method, r.path)) {
          ('GET', '/orders/$orderId') => ok(orderJson(state: 'paid')),
          ('GET', '/events/$eventId/refund-terms') => terms ?? ok(termsJson()),
          ('GET', '/tickets') => page([
              ownedTicketJson(),
              ownedTicketJson(
                  id: secondTicketId, state: 'admitted', admission: 'admitted'),
            ]),
          ('POST', '/orders/$orderId/refund-request') =>
            send ?? ok(refundJson(), 202),
          ('GET', '/refunds/$refundId') => status ?? ok(refundJson()),
          _ => standard(r),
        };

    Future<EventsBed> openRequest(WidgetTester tester,
        {Reply? terms,
        Reply? send,
        List<String> reasons = testReasons,
        AuditViewport viewport = AuditViewport.standard,
        double textScale = 1}) async {
      final events = EventsBed(
          answer: (r) => refunds(r, terms: terms, send: send),
          reasons: reasons);
      await events.bed.pump(
          tester,
          (c) => EventRefundRequestScreen(
              repository: events.repository, catalog: c, orderId: orderId),
          viewport: viewport,
          textScale: textScale);
      return events;
    }

    testWidgets('shows the terms and fee, then sends chosen tickets and reason',
        (tester) async {
      final events = await openRequest(tester);
      expect(find.textContaining('Refunds are approved at once until'),
          findsOneWidget);
      expect(find.text('The platform fee is not refunded'), findsOneWidget);
      // Only the issued ticket of this order is offered.
      expect(find.byKey(const ValueKey('refund-ticket-$ownedTicketId')),
          findsOneWidget);
      expect(find.byKey(const ValueKey('refund-ticket-$secondTicketId')),
          findsNothing);
      final sendKey = find.byKey(const ValueKey('event-refund-send'));
      await tester.scrollUntilVisible(sendKey, 200,
          scrollable: find.byType(Scrollable).first);
      FilledButton send() => tester.widget<FilledButton>(sendKey);
      expect(send().onPressed, isNull);
      await tapKey(tester, 'refund-ticket-$ownedTicketId');
      expect(send().onPressed, isNull);
      await tapKey(tester, 'refund-reason-test_reason_a');
      expect(find.text('Test reason a'), findsOneWidget);
      await tapKey(tester, 'event-refund-send');
      final post = events.requests.singleWhere((r) => r.method == 'POST');
      expect(post.path, '/orders/$orderId/refund-request');
      expect(post.body, {
        'ticket_ids': [ownedTicketId],
        'reason_code': 'test_reason_a'
      });
      expect(post.headers['Idempotency-Key'], isNotEmpty);
      expect(events.bed.last, 'M-156:$refundId');
      noOverflow(tester);
    });

    testWidgets('no-refund terms say a request is still reviewed',
        (tester) async {
      await openRequest(tester,
          terms: ok(termsJson(policy: 'no_refund', until: null)));
      expect(find.textContaining('does not offer refunds'), findsOneWidget);
    });

    testWidgets('terms the app cannot read become a calm notice',
        (tester) async {
      await openRequest(tester, terms: failure(404));
      expect(find.textContaining('can\'t be shown in the app yet'),
          findsOneWidget);
      await tester.scrollUntilVisible(
          find.byKey(const ValueKey('event-refund-send')), 200,
          scrollable: find.byType(Scrollable).first);
      expect(find.byKey(const ValueKey('event-refund-send')), findsOneWidget);
    });

    testWidgets('without a reason vocabulary refunds are not available yet',
        (tester) async {
      final events = await openRequest(tester, reasons: const []);
      expect(find.text('Refunds aren\'t available yet'), findsOneWidget);
      expect(find.byKey(const ValueKey('event-refund-send')), findsNothing);
      expect(events.requests.where((r) => r.method == 'POST'), isEmpty);
    });

    testWidgets('a 503 policy refusal becomes the calm unavailable state',
        (tester) async {
      await openRequest(tester,
          send: refused(503, 'policy_unavailable', 'No policy'));
      await tapKey(tester, 'refund-ticket-$ownedTicketId');
      await tapKey(tester, 'refund-reason-test_reason_b');
      await tapKey(tester, 'event-refund-send');
      expect(find.text('Refunds aren\'t available yet'), findsOneWidget);
      expect(find.byKey(const ValueKey('event-refund-send')), findsNothing);
    });

    testWidgets('an open refund is explained and a retry reuses the key',
        (tester) async {
      final events = await openRequest(tester,
          send: refused(409, 'refund_exists', 'Exists'));
      await tapKey(tester, 'refund-ticket-$ownedTicketId');
      await tapKey(tester, 'refund-reason-test_reason_a');
      await tapKey(tester, 'event-refund-send');
      expect(find.text('A refund is already open for one of these tickets.'),
          findsOneWidget);
      await tapKey(tester, 'event-refund-send');
      final posts = events.requests.where((r) => r.method == 'POST').toList();
      expect(posts, hasLength(2));
      expect(posts.last.headers['Idempotency-Key'],
          posts.first.headers['Idempotency-Key']);
    });

    testWidgets('fits a small phone at 200% text without overflow',
        (tester) async {
      await openRequest(tester, viewport: AuditViewport.small, textScale: 2);
      noOverflow(tester);
    });

    testWidgets('a paid order links to the refund request', (tester) async {
      final events = EventsBed(answer: refunds);
      await events.bed.pump(
          tester,
          (c) => EventOrderScreen(
              repository: events.repository, catalog: c, orderId: orderId));
      await tapKey(tester, 'event-order-refund');
      expect(events.bed.last, 'M-155:$orderId');
    });

    testWidgets('an unpaid order offers no refund', (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventOrderScreen(
              repository: events.repository, catalog: c, orderId: orderId));
      expect(find.byKey(const ValueKey('event-order-refund')), findsNothing);
    });

    for (final (state, label) in const [
      ('under_review', 'In review'),
      ('approved', 'Approved'),
      ('processing', 'Processing'),
      ('refunded', 'Refunded'),
      ('rejected', 'Not approved'),
      ('failed', 'Failed'),
    ]) {
      testWidgets('status $state reads "$label"', (tester) async {
        final events = EventsBed(
            answer: (r) => refunds(r, status: ok(refundJson(state: state))));
        await events.bed.pump(
            tester,
            (c) => EventRefundStatusScreen(
                repository: events.repository, catalog: c, refundId: refundId));
        expect(find.text(label), findsWidgets);
        expect(find.text('USD 10.00'), findsOneWidget);
        expect(find.text('The platform fee is not refunded'), findsOneWidget);
        expect(events.requests.single.path, '/refunds/$refundId');
      });
    }

    testWidgets('a cancellation refund says the fee is included',
        (tester) async {
      final events = EventsBed(
          answer: (r) => refunds(r,
              status: ok(
                  refundJson(state: 'approved', kind: 'event_cancellation'))));
      await events.bed.pump(
          tester,
          (c) => EventRefundStatusScreen(
              repository: events.repository, catalog: c, refundId: refundId));
      expect(find.text('Everything is refunded'), findsOneWidget);
      expect(find.text('The platform fee is not refunded'), findsNothing);
      await events.bed.tap(tester, 'Refresh status');
      expect(events.requests.length, 2);
      await events.bed.tap(tester, 'View order');
      expect(events.bed.last, 'M-152:$orderId');
    });

    testWidgets('another buyer\'s refund is not found', (tester) async {
      final events = EventsBed(answer: (_) => failure(404));
      await events.bed.pump(
          tester,
          (c) => EventRefundStatusScreen(
              repository: events.repository, catalog: c, refundId: refundId));
      expect(find.text('Not found'), findsOneWidget);
    });

    test('models and repository check shapes strictly', () async {
      expect(() => RefundView.fromJson({...refundJson(), 'state': 'other'}),
          throwsFormatException);
      expect(() => RefundView.fromJson({...refundJson(), 'reviewer': 'x'}),
          throwsFormatException);
      expect(() => RefundTerms.fromJson(termsJson(until: null)),
          throwsFormatException);
      expect(
          () => RefundTerms.fromJson(
              termsJson(policy: 'no_refund', until: '2026-12-19T18:00:00Z')),
          throwsFormatException);
      final events = EventsBed(
          answer: (r) =>
              refunds(r, status: ok({...refundJson(), 'id': secondTicketId})));
      await expectLater(
          events.repository.refund(refundId), throwsFormatException);
      await expectLater(
          events.repository
              .requestRefund(orderId, [ownedTicketId], 'unknown', key: 'k'),
          throwsFormatException);
      await expectLater(
          events.repository.requestRefund(
              orderId, [ownedTicketId, ownedTicketId], 'test_reason_a',
              key: 'k'),
          throwsFormatException);
      expect(events.requests.where((r) => r.method == 'POST'), isEmpty);
      expect(
          LiveEventsRepository(events.harness.account,
                  refundReasonCodes: ['ok_code', 'Bad Code', 'ok_code'])
              .refundReasonCodes,
          ['ok_code']);
    });
  });

  group('flag and routes', () {
    late DesignCatalog catalog;
    setUpAll(() async => catalog = await DesignCatalog.load());

    Widget? build(int screen, AppDependencies deps, {String? id}) =>
        eventsRoute(RouteContext(
            route: ScreenRoute(screen, entityId: id),
            catalog: catalog,
            dependencies: deps,
            session: AppSession()));

    test('Events own only implemented attendee and organizer screens', () {
      expect(EventScreens.first, 145);
      expect(EventScreens.last, 176);
      for (final screen in {
        145,
        146,
        147,
        148,
        149,
        150,
        151,
        152,
        153,
        154,
        155,
        156,
        158,
        159,
        160,
        161,
        162,
        163,
        164,
        165,
        167,
        170,
        171,
      }) {
        final route = ScreenRoute(screen);
        expect(route.valid && route.isEvents && !route.isBusiness, isTrue,
            reason: 'M-$screen');
      }
      expect(const ScreenRoute(144).isEvents, isFalse);
      expect(const ScreenRoute(157).valid, isFalse);
      expect(const ScreenRoute(168).valid, isFalse);
    });

    test('the flag is closed by default: no repository and no Events screens',
        () {
      expect(EventsFeature.enabled, isFalse);
      final closed = AppDependencies.live('https://api.example.test/api/v1');
      expect(closed.liveEvents, isNull);
      for (var screen = 145; screen <= 156; screen++) {
        expect(
            build(screen, closed, id: eventId), isA<EventsUnavailableScreen>(),
            reason: 'M-$screen');
      }
      expect(build(145, const AppDependencies.unavailable()),
          isA<EventsUnavailableScreen>());
      expect(build(144, closed), isNull);
    });

    test('with the flag open each number gets its screen', () {
      final open = AppDependencies.live('https://api.example.test/api/v1',
          eventsEnabled: true);
      expect(open.liveEvents, isNotNull);
      expect(build(145, open), isA<EventDiscoverScreen>());
      expect(build(146, open), isA<EventFiltersScreen>());
      expect(build(147, open, id: eventId), isA<EventDetailScreen>());
      expect(build(148, open, id: eventId), isA<EventTicketTypesScreen>());
      expect(build(149, open, id: eventId), isA<EventReserveScreen>());
      expect(
          build(150, open, id: reservationId), isA<EventReservationScreen>());
      expect(build(151, open), isA<EventMyOrdersScreen>());
      expect(build(152, open, id: orderId), isA<EventOrderScreen>());
      expect(build(153, open), isA<EventMyTicketsScreen>());
      expect(
          build(154, open, id: ownedTicketId), isA<EventOwnedTicketScreen>());
      expect(build(155, open, id: orderId), isA<EventRefundRequestScreen>());
      expect(build(156, open, id: refundId), isA<EventRefundStatusScreen>());
      expect(build(155, open), isA<EventDiscoverScreen>());
      // A screen about one thing without its id falls back to discovery.
      expect(build(147, open), isA<EventDiscoverScreen>());
    });

    testWidgets('the unavailable notice sends nothing and offers no action',
        (tester) async {
      final events = EventsBed();
      await events.bed.pump(
          tester,
          (c) => EventsUnavailableScreen(
              route: const ScreenRoute(145), catalog: c));
      expect(find.text('Events are not available'), findsOneWidget);
      expect(find.byType(FilledButton), findsNothing);
      expect(events.requests, isEmpty);
    });
  });
}
