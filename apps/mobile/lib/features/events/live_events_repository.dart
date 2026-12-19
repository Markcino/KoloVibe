import 'dart:math';

import '../../core/network/api_client.dart';
import '../account/live_account_repository.dart';
import '../business/business_json.dart';
import '../organizations/organization_models.dart';
import 'event_models.dart';
import 'event_organizer_models.dart';

/// The Events attendee operations the app calls (DOC-205; Gateway capabilities `event_discovery`, `event_checkout` and
/// `event_tickets`), over the one authenticated client.
///
/// Signed-in calls go through [LiveAccountRepository.authenticatedRequest]; the public reads go through
/// [LiveAccountRepository.publicRequest] and work without a session. The app never sends an account, organizer,
/// price, total, state or limit: request bodies are built from named parameters only, and the service decides who
/// the caller is, what is on sale and what everything costs.
class LiveEventsRepository {
  LiveEventsRepository(this.account,
      {List<String>? refundReasonCodes,
      List<String>? cancellationReasonCodes,
      List<String>? eventTimezones})
      : refundReasonCodes = List.unmodifiable(
            (refundReasonCodes ?? configuredRefundReasonCodes())
                .where(_reasonCode.hasMatch)
                .toSet()),
        cancellationReasonCodes = List.unmodifiable(
            (cancellationReasonCodes ?? _configured(_cancelReasonsDefine))
                .where(_reasonCode.hasMatch)
                .toSet()),
        eventTimezones = List.unmodifiable(
            (eventTimezones ?? _configured(_timezonesDefine))
                .where(_timezone.hasMatch)
                .toSet());
  final LiveAccountRepository account;

  /// The reasons an organizer owner may give for cancelling an event (`event_cancellation_reason_codes`, DR-EV-26).
  /// The vocabulary lives in the Events policy file and no route lists it, so a build supplies it with
  /// `--dart-define=KOLOVIBE_EVENT_CANCEL_REASON_CODES=a,b`; without one M-172 says cancelling is not available yet.
  /// The service still checks every code.
  final List<String> cancellationReasonCodes;

  /// The IANA time zones an event may use (`event_timezones`, DR-EV-15), from
  /// `--dart-define=KOLOVIBE_EVENT_TIMEZONES=Area/City`. The app never picks one itself; without the value M-166 says
  /// creating events is not available yet. The service refuses any zone outside its policy.
  final List<String> eventTimezones;

  static const _cancelReasonsDefine =
      String.fromEnvironment('KOLOVIBE_EVENT_CANCEL_REASON_CODES');
  static const _timezonesDefine =
      String.fromEnvironment('KOLOVIBE_EVENT_TIMEZONES');
  static final _timezone = RegExp(r'^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){0,2}$');

  static List<String> _configured(String raw) => raw
      .split(',')
      .map((value) => value.trim())
      .where((value) => value.isNotEmpty && value.length <= 64)
      .toList();

  /// The reasons a buyer may give for a refund request. The vocabulary is an owner decision that is still pending
  /// (`refund_request_reason_codes`, DEC-P2-27 P4) and no service route lists it yet, so the app never ships its own
  /// list: a build supplies it with `--dart-define=KOLOVIBE_REFUND_REASON_CODES=a,b`, and without one the app shows
  /// that refunds are not available yet. The service still checks every code it receives.
  final List<String> refundReasonCodes;

  static final _reasonCode = RegExp(r'^[a-z][a-z0-9_]{0,79}$');

  static List<String> configuredRefundReasonCodes() =>
      const String.fromEnvironment('KOLOVIBE_REFUND_REASON_CODES')
          .split(',')
          .map((code) => code.trim())
          .where((code) => code.isNotEmpty)
          .toList();

  /// Events lists carry descriptions of up to 6,000 characters, so pages are kept small and may be larger than the
  /// client's default response bound.
  static const pageSize = 20;
  static const _listBytes = 262144;
  static final _random = Random.secure();

  static String newKey() {
    final bytes = List<int>.generate(24, (_) => _random.nextInt(256));
    return bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  }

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
    final result = OwnedTicket.fromJson(
        await account.authenticatedRequest('/tickets/$id'));
    if (result.id.toLowerCase() != id.toLowerCase()) {
      throw const FormatException('Invalid ticket');
    }
    return result;
  }

  /// Raise the ticket's credential version so every earlier QR code stops working (DOC-205
  /// p2_post_tickets_id_credential_reissue). [version] is the ticket version the buyer saw; a stale one is refused
  /// with 409. The answer is the ticket, never the credential: nothing here reads or keeps a code.
  Future<OwnedTicket> reissueCredential(String ticketId, int version,
      {required String key}) async {
    final id = _id(ticketId);
    if (version < 1) throw const FormatException('Invalid version');
    final result = OwnedTicket.fromJson(await account.authenticatedRequest(
        '/tickets/$id/credential/reissue',
        method: 'POST',
        body: {'version': version},
        idempotencyKey: key));
    if (result.id.toLowerCase() != id.toLowerCase()) {
      throw const FormatException('Invalid ticket');
    }
    return result;
  }

  // ---- refunds (issue 319) -------------------------------------------------------------------------------------

  /// The organizer's refund terms for an event. DOC-205 does not define this read yet (issue 319 slice C adds it
  /// with the Gateway routes); the app asks the planned path and treats any refusal as "terms not shown".
  Future<RefundTerms> refundTerms(String eventId) async {
    final id = _id(eventId);
    final result = RefundTerms.fromJson(
        await account.authenticatedRequest('/events/$id/refund-terms'));
    if (result.eventId.toLowerCase() != id.toLowerCase()) {
      throw const FormatException('Invalid refund terms');
    }
    return result;
  }

  /// Ask for named tickets of the buyer's own order back (DOC-205 p2_post_orders_id_refund_request). The service
  /// decides ownership, the amount, the platform fee and whether it is approved at once or reviewed.
  Future<RefundView> requestRefund(
      String orderId, List<String> ticketIds, String reasonCode,
      {required String key}) async {
    final order = _id(orderId);
    final tickets = ticketIds.map(_id).toList();
    if (tickets.isEmpty ||
        tickets.length > 50 ||
        tickets.toSet().length != tickets.length ||
        !refundReasonCodes.contains(reasonCode)) {
      throw const FormatException('Invalid refund request');
    }
    final result = RefundView.fromJson(await account.authenticatedRequest(
        '/orders/$order/refund-request',
        method: 'POST',
        body: {'ticket_ids': tickets, 'reason_code': reasonCode},
        idempotencyKey: key));
    if (result.orderId.toLowerCase() != order.toLowerCase()) {
      throw const FormatException('Invalid refund');
    }
    return result;
  }

  Future<RefundView> refund(String refundId) async {
    final id = _id(refundId);
    final result =
        RefundView.fromJson(await account.authenticatedRequest('/refunds/$id'));
    if (result.id.toLowerCase() != id.toLowerCase()) {
      throw const FormatException('Invalid refund');
    }
    return result;
  }

  /// The signed-in buyer's issued tickets of one order, following at most a few pages of their tickets.
  Future<List<OwnedTicket>> orderTickets(String orderId) async {
    final id = _id(orderId).toLowerCase();
    final found = <OwnedTicket>[];
    String? next;
    for (var page = 0; page < 5; page++) {
      final result = await tickets(cursor: next);
      found.addAll(result.items.where((t) => t.orderId.toLowerCase() == id));
      next = result.nextCursor;
      if (next == null) break;
    }
    return List.unmodifiable(found);
  }

  // ---- organizer workspace -------------------------------------------------------------------------------------

  static const _organizerRoles = {'owner', 'manager', 'checkin'};

  Future<ResultPage<OrganizationAccount>> organizers({String? cursor}) async =>
      _parsePage(
        await account.authenticatedRequest('/organizers/mine',
            query: _page(cursor)),
        'organizers',
        (value) => OrganizationAccount.fromJson(value,
            what: 'organizer', withDescription: true, roles: _organizerRoles),
      );

  Future<OrganizationAccount> organizer(String organizerId) async {
    final result = OrganizationAccount.fromJson(
      await account.authenticatedRequest('/organizers/${_id(organizerId)}'),
      what: 'organizer',
      withDescription: true,
      roles: _organizerRoles,
    );
    if (result.id.toLowerCase() != organizerId.toLowerCase()) {
      throw const FormatException('Invalid organizer');
    }
    return result;
  }

  Future<OrganizationAccount> registerOrganizer(
      {required String displayName,
      required String description,
      required String key}) async {
    final name = displayName.trim();
    final about = description.trim();
    if (name.isEmpty ||
        name.length > 160 ||
        about.length > 3000 ||
        name.contains('\n') ||
        _control.hasMatch(about.replaceAll('\n', ''))) {
      throw const FormatException('Invalid organizer');
    }
    return OrganizationAccount.fromJson(
      await account.authenticatedRequest('/organizers',
          method: 'POST',
          body: {
            'display_name': name,
            if (about.isNotEmpty) 'description': about,
          },
          idempotencyKey: key),
      what: 'organizer',
      withDescription: true,
      roles: _organizerRoles,
    );
  }

  Future<OrganizationMember> redeemOrganizerInvitation(String code,
      {required String key}) async {
    final cleaned = code.trim();
    if (cleaned.isEmpty || cleaned.length > 256 || _control.hasMatch(cleaned)) {
      throw const FormatException('Invalid invitation');
    }
    return OrganizationMember.fromJson(
      await account.authenticatedRequest('/organizers/invitations/redeem',
          method: 'POST', body: {'code': cleaned}, idempotencyKey: key),
      'organizer membership',
      _organizerRoles,
    );
  }

  Future<OrganizerDashboard> organizerDashboard(String organizerId) async =>
      OrganizerDashboard.fromJson(await account
          .authenticatedRequest('/organizers/${_id(organizerId)}/dashboard'));

  Future<OrganizationVerification> organizerVerification(
      String organizerId) async {
    final result = OrganizationVerification.fromJson(
      await account
          .authenticatedRequest('/organizers/${_id(organizerId)}/verification'),
      'organizer verification',
    );
    if (result.organizationId.toLowerCase() != organizerId.toLowerCase()) {
      throw const FormatException('Invalid organizer verification');
    }
    return result;
  }

  Future<ResultPage<OrganizationMember>> organizerMembers(String organizerId,
          {String? cursor}) async =>
      _parsePage(
        await account.authenticatedRequest(
            '/organizers/${_id(organizerId)}/members',
            query: _page(cursor)),
        'organizer members',
        (value) => OrganizationMember.fromJson(
            value, 'organizer membership', _organizerRoles),
      );

  Future<ResultPage<ManagedVenue>> organizerVenues(String organizerId,
      {String? cursor}) async {
    final result = _parsePage(
      await account.authenticatedRequest(
          '/organizers/${_id(organizerId)}/venues',
          query: _page(cursor)),
      'venues',
      ManagedVenue.fromJson,
    );
    if (result.items.any((venue) =>
        venue.organizerId.toLowerCase() != organizerId.toLowerCase())) {
      throw const FormatException('Invalid organizer venue');
    }
    return result;
  }

  Future<ResultPage<ManagedEvent>> organizerEvents(String organizerId,
          {String? cursor}) async =>
      _parsePage(
        await account.authenticatedRequest(
            '/organizers/${_id(organizerId)}/events',
            query: _page(cursor)),
        'managed events',
        ManagedEvent.fromJson,
      );

  Future<ManagedEvent> organizerEvent(
      String organizerId, String eventId) async {
    final result = ManagedEvent.fromJson(await account.authenticatedRequest(
        '/organizers/${_id(organizerId)}/events/${_id(eventId)}'));
    if (result.id.toLowerCase() != eventId.toLowerCase()) {
      throw const FormatException('Invalid managed event');
    }
    return result;
  }

  Future<ResultPage<TicketType>> organizerTicketTypes(
          String organizerId, String eventId,
          {String? cursor}) async =>
      _parsePage(
        await account.authenticatedRequest(
            '/organizers/${_id(organizerId)}/events/${_id(eventId)}/ticket-types',
            query: _page(cursor)),
        'organizer ticket types',
        TicketType.fromJson,
      );

  Future<ResultPage<OrganizerOrder>> organizerOrders(
          String organizerId, String eventId,
          {String? cursor}) async =>
      _parsePage(
        await account.authenticatedRequest(
            '/organizers/${_id(organizerId)}/events/${_id(eventId)}/orders',
            query: _page(cursor)),
        'organizer orders',
        OrganizerOrder.fromJson,
      );

  // ---- event publishing (M-166, M-169, M-172) -------------------------------------------------------------------

  ManagedEvent _sameEvent(Map<String, dynamic> body, String eventId) {
    final result = ManagedEvent.fromJson(body);
    if (result.id.toLowerCase() != eventId.toLowerCase()) {
      throw const FormatException('Invalid managed event');
    }
    return result;
  }

  /// Create a draft event (DOC-205 p2_post_organizers_id_events). Times go as UTC instants; [timezone] must be one
  /// of [eventTimezones]. The service checks the zone, the times and the maximum length against its own policy.
  Future<ManagedEvent> createEvent(
    String organizerId, {
    required String title,
    required String description,
    required DateTime startsAt,
    required DateTime endsAt,
    required String timezone,
    String? venueId,
    required String key,
  }) async {
    final name = title.trim();
    final about = description.trim();
    if (name.isEmpty ||
        name.length > 200 ||
        name.contains('\n') ||
        _control.hasMatch(name) ||
        about.length > 6000 ||
        _control.hasMatch(about.replaceAll('\n', '')) ||
        !eventTimezones.contains(timezone) ||
        !startsAt.isBefore(endsAt)) {
      throw const FormatException('Invalid event');
    }
    return ManagedEvent.fromJson(await account.authenticatedRequest(
      '/organizers/${_id(organizerId)}/events',
      method: 'POST',
      body: {
        'title': name,
        if (about.isNotEmpty) 'description': about,
        'starts_at': startsAt.toUtc().toIso8601String(),
        'ends_at': endsAt.toUtc().toIso8601String(),
        'timezone': timezone,
        if (venueId != null) 'venue_id': _id(venueId),
      },
      idempotencyKey: key,
    ));
  }

  static const _commands = {'submit', 'withdraw', 'publish', 'unpublish'};

  /// One team state command on the event at the [version] the person saw (DOC-205 P2StateCommand): `submit` a draft
  /// to review, `withdraw` it from review, `publish` an approved event or `unpublish` a published one. The service
  /// decides whether the state and the caller's role allow it; a stale version is refused with 409.
  Future<ManagedEvent> eventCommand(
      String organizerId, String eventId, String command, int version,
      {required String key}) async {
    if (!_commands.contains(command) || version < 1) {
      throw ArgumentError('Invalid event command');
    }
    return _sameEvent(
        await account.authenticatedRequest(
            '/organizers/${_id(organizerId)}/events/${_id(eventId)}/$command',
            method: 'POST',
            body: {'version': version},
            idempotencyKey: key),
        eventId);
  }

  static const cancelPurpose = 'p2_post_organizers_id_events_event_cancel';

  /// Decision G: the password proof for cancelling this one event. Identity binds it to the session, the purpose and
  /// the event; the Gateway binds it to the exact command it forwards when it consumes it.
  Future<StepUpProof> confirmCancel(String eventId, String password) =>
      account.stepUp(password, cancelPurpose, resourceId: _id(eventId));

  /// The owner cancels the event (DOC-205 p2_post_organizers_id_events_event_cancel; owner only, step-up). The
  /// service revokes issued tickets and opens the automatic refunds itself; the app sends no amount.
  Future<ManagedEvent> cancelEvent(
      String organizerId, String eventId, int version, String reasonCode,
      {required StepUpProof proof, required String key}) async {
    if (proof.purpose != cancelPurpose) {
      throw ArgumentError('Wrong security check');
    }
    if (version < 1 || !cancellationReasonCodes.contains(reasonCode)) {
      throw const FormatException('Invalid cancellation');
    }
    return _sameEvent(
        await account.authenticatedRequest(
            '/organizers/${_id(organizerId)}/events/${_id(eventId)}/cancel',
            method: 'POST',
            body: {'version': version, 'reason_code': reasonCode},
            idempotencyKey: key,
            stepUpToken: proof.take()),
        eventId);
  }

  // ---- check-in (M-173 to M-176) ----------------------------------------------------------------------------------

  /// The organizer's active `checkin` members, following at most a few pages of the team.
  Future<List<OrganizationMember>> checkinMembers(String organizerId) async {
    final found = <OrganizationMember>[];
    String? next;
    for (var page = 0; page < 5; page++) {
      final result = await organizerMembers(organizerId, cursor: next);
      found.addAll(
          result.items.where((m) => m.role == OrganizationRole.checkin));
      next = result.nextCursor;
      if (next == null) break;
    }
    return List.unmodifiable(found);
  }

  /// Assign one check-in member to scan this event (DOC-205 p2_post_organizers_id_events_event_checkin_staff).
  Future<OrganizationMember> assignCheckinStaff(
      String organizerId, String eventId, String accountId,
      {required String key}) async {
    final result = OrganizationMember.fromJson(
      await account.authenticatedRequest(
          '/organizers/${_id(organizerId)}/events/${_id(eventId)}/checkin-staff',
          method: 'POST',
          body: {'account_id': _id(accountId)},
          idempotencyKey: key),
      'check-in assignment',
      _organizerRoles,
    );
    if (result.accountId.toLowerCase() != accountId.toLowerCase() ||
        result.role != OrganizationRole.checkin) {
      throw const FormatException('Invalid check-in assignment');
    }
    return result;
  }

  /// End an assignment at once (DOC-205 p2_delete_organizers_id_events_event_checkin_staff; the member is a query
  /// parameter because a DELETE carries no body).
  Future<void> removeCheckinStaff(
      String organizerId, String eventId, String accountId,
      {required String key}) async {
    await account.authenticatedRequest(
        '/organizers/${_id(organizerId)}/events/${_id(eventId)}/checkin-staff',
        method: 'DELETE',
        query: {'account_id': _id(accountId)},
        idempotencyKey: key);
  }

  /// One online scan (DOC-205 p2_post_events_event_checkin). [credential] is the scanned QR text, passed on
  /// unchanged and never stored; [gate] is an optional gate label. A refusal comes back as a result, not an error.
  Future<CheckinResult> checkin(String eventId, String credential,
      {String? gate, required String key}) async {
    if (credential.isEmpty ||
        credential.length > 4096 ||
        _control.hasMatch(credential) ||
        (gate != null && !checkinGate.hasMatch(gate))) {
      throw const FormatException('Invalid scan');
    }
    return CheckinResult.fromJson(await account.authenticatedRequest(
        '/events/${_id(eventId)}/checkin',
        method: 'POST',
        body: {'credential': credential, if (gate != null) 'gate': gate},
        idempotencyKey: key));
  }

  Future<CheckinSummary> checkinSummary(String eventId) async =>
      CheckinSummary.fromJson(await account
          .authenticatedRequest('/events/${_id(eventId)}/checkin/summary'));
}
