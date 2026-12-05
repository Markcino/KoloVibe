import '../../core/network/api_client.dart';
import '../account/live_account_repository.dart';
import '../business/business_json.dart';
import 'event_models.dart';

/// The Events attendee operations the app calls (DOC-205; Gateway capabilities `event_discovery`, `event_checkout` and
/// `event_tickets`), over the one authenticated client.
///
/// Signed-in calls go through [LiveAccountRepository.authenticatedRequest]; the public reads go through
/// [LiveAccountRepository.publicRequest] and work without a session. The app never sends an account, organizer,
/// price, total, state or limit: request bodies are built from named parameters only, and the service decides who
/// the caller is, what is on sale and what everything costs.
class LiveEventsRepository {
  LiveEventsRepository(this.account);
  final LiveAccountRepository account;

  /// Events lists carry descriptions of up to 6,000 characters, so pages are kept small and may be larger than the
  /// client's default response bound.
  static const pageSize = 20;
  static const _listBytes = 262144;

  static final _control = RegExp(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]');

  static String _id(String value) {
    if (!isApiId(value)) throw ArgumentError('Invalid identifier');
    return value;
  }

  static Map<String, String> _page(String? cursor) {
    final params = {'limit': '$pageSize'};
    if (cursor != null) {
      if (cursor.isEmpty || cursor.length > 512) {
        throw const FormatException('Invalid cursor');
      }
      params['cursor'] = cursor;
    }
    return params;
  }

  static ResultPage<T> _parsePage<T>(
      Map<String, dynamic> body, String what, T Function(Object?) item) {
    final data = exact(body, what, {'items', 'next_cursor'});
    return ResultPage(listOf(data['items'], what, item, max: 100),
        cursor(data['next_cursor'], what));
  }

  // ---- discovery (public) -------------------------------------------------------------------------------------

  /// Published events that have not ended, soonest first. [filters] may narrow by words and a date window; the
  /// service refuses a window wider than its policy allows (`date_range_invalid`).
  Future<ResultPage<PublicEvent>> discover(
      {EventFilters filters = const EventFilters(), String? cursor}) async {
    final params = _page(cursor);
    final words = filters.query?.trim();
    if (words != null && words.isNotEmpty) {
      if (words.length > 200 || _control.hasMatch(words)) {
        throw const FormatException('Invalid search');
      }
      params['q'] = words;
    }
    final from = filters.from, to = filters.to;
    if (from != null && to != null && to.isBefore(from)) {
      throw const FormatException('Invalid date range');
    }
    if (from != null) params['from'] = from.toUtc().toIso8601String();
    if (to != null) params['to'] = to.toUtc().toIso8601String();
    return _parsePage(
        await account.publicRequest('/events',
            query: params, maxBytes: _listBytes),
        'events',
        PublicEvent.fromJson);
  }

  Future<PublicEvent> event(String eventId) async => PublicEvent.fromJson(
      await account.publicRequest('/events/${_id(eventId)}'));

  /// The ticket types of a listed event, each with an availability band and never an exact count.
  Future<ResultPage<TicketType>> ticketTypes(String eventId,
          {String? cursor}) async =>
      _parsePage(
          await account.publicRequest('/events/${_id(eventId)}/ticket-types',
              query: _page(cursor), maxBytes: _listBytes),
          'ticket types',
          TicketType.fromJson);

  /// Every ticket type of the event, following the pages. Bounded so a misbehaving service cannot loop the app.
  Future<List<TicketType>> allTicketTypes(String eventId) async {
    final all = <TicketType>[];
    String? next;
    for (var page = 0; page < 10; page++) {
      final result = await ticketTypes(eventId, cursor: next);
      all.addAll(result.items);
      next = result.nextCursor;
      if (next == null) return List.unmodifiable(all);
    }
    throw const FormatException('Too many ticket types');
  }

  // ---- reservations and orders (signed in) --------------------------------------------------------------------

  /// Hold tickets: [quantities] maps a ticket type id to how many. Needs a verified email. [key] is one idempotency
  /// key per attempt, reused on retry.
  Future<Reservation> reserve(String eventId, Map<String, int> quantities,
      {required String key}) async {
    final items = [
      for (final entry in quantities.entries)
        if (entry.value > 0)
          {'ticket_type_id': _id(entry.key), 'quantity': entry.value},
    ];
    if (items.isEmpty ||
        items.length > 50 ||
        quantities.values.any((q) => q < 0 || q > 1000000)) {
      throw const FormatException('Invalid quantities');
    }
    return Reservation.fromJson(await account.authenticatedRequest(
        '/events/${_id(eventId)}/reservations',
        method: 'POST',
        body: {'items': items},
        idempotencyKey: key));
  }

  Future<Reservation> reservation(String reservationId) async =>
      Reservation.fromJson(await account
          .authenticatedRequest('/reservations/${_id(reservationId)}'));

  /// Give the held tickets back. The service refuses while an order waits on the hold (`order_pending`).
  Future<void> release(String reservationId, {required String key}) async {
    await account.authenticatedRequest('/reservations/${_id(reservationId)}',
        method: 'DELETE', idempotencyKey: key);
  }

  /// Turn an active reservation into an order waiting for payment. Needs a verified email.
  Future<TicketOrder> placeOrder(String eventId, String reservationId,
          {required String key}) async =>
      TicketOrder.fromJson(await account.authenticatedRequest(
          '/events/${_id(eventId)}/orders',
          method: 'POST',
          body: {'reservation_id': _id(reservationId)},
          idempotencyKey: key));

  Future<ResultPage<TicketOrder>> orders({String? cursor}) async => _parsePage(
      await account.authenticatedRequest('/orders', query: _page(cursor)),
      'orders',
      TicketOrder.fromJson);

  Future<TicketOrder> order(String orderId) async => TicketOrder.fromJson(
      await account.authenticatedRequest('/orders/${_id(orderId)}'));

  /// The server derives ticket ownership from the authenticated account; the client never supplies an owner id.
  Future<ResultPage<OwnedTicket>> tickets({String? cursor}) async => _parsePage(
      await account.authenticatedRequest('/tickets', query: _page(cursor)),
      'tickets',
      OwnedTicket.fromJson);

  Future<OwnedTicket> ticket(String ticketId) async {
    final id = _id(ticketId);
    final result =
        OwnedTicket.fromJson(await account.authenticatedRequest('/tickets/$id'));
    if (result.id.toLowerCase() != id.toLowerCase()) {
      throw const FormatException('Invalid ticket');
    }
    return result;
  }
}
