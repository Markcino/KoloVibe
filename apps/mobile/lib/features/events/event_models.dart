import '../business/business_json.dart';

export '../business/business_models.dart' show ResultPage;

/// Events answers (DOC-205 P2PublicEvent, P2TicketTypeView, P2ReservationView, P2OrderView and P2TicketView), parsed
/// strictly with the shared shape-checking helpers: a missing or unexpected key, a wrong type or an out-of-range value
/// is a [FormatException], which the screens show as an ordinary failure, never as partial data.

final _amount = RegExp(r'^(0|[1-9][0-9]{0,17})(\.[0-9]{1,8})?$');
final _currency = RegExp(r'^[A-Z]{3}$');
final _hash = RegExp(r'^[0-9a-f]{64}$');
final _code = RegExp(r'^[a-z][a-z0-9_]{0,79}$');

/// An exact amount in one currency, as the service sent it. The app never rounds, converts or does arithmetic on it.
class Money {
  const Money(this.amount, this.currency);
  final String amount;
  final String currency;

  static Money fromJson(Object? value) {
    final data = exact(value, 'money', {'amount', 'currency'});
    final amount = text(data['amount'], 'money', min: 1, max: 40);
    final currency = text(data['currency'], 'money', min: 3, max: 3);
    if (!_amount.hasMatch(amount) || !_currency.hasMatch(currency)) {
      throw const FormatException('Invalid money');
    }
    return Money(amount, currency);
  }

  String get label => '$currency $amount';
}

class EventVenue {
  const EventVenue(this.name, this.address, this.county, this.city);
  final String name;
  final String address;
  final String? county;
  final String? city;

  static EventVenue fromJson(Object? value) {
    final data = exact(value, 'venue', {'name', 'address'},
        optional: {'county', 'city'});
    final county = textOrNull(data['county'], 'venue', min: 1, max: 80);
    if (county != null && !_code.hasMatch(county)) {
      throw const FormatException('Invalid venue');
    }
    return EventVenue(
        text(data['name'], 'venue', min: 1, max: 200),
        text(data['address'], 'venue', max: 500),
        county,
        textOrNull(data['city'], 'venue', max: 200));
  }
}

enum PublicEventState { published, cancelled }

/// A publicly listed event. It carries no organizer, account or inventory identifier.
class PublicEvent {
  const PublicEvent(this.id, this.state, this.version, this.title,
      this.description, this.startsAt, this.endsAt, this.timezone, this.venue);
  final String id;
  final PublicEventState state;
  final int version;
  final String title;
  final String description;
  final DateTime startsAt;
  final DateTime endsAt;
  final String timezone;
  final EventVenue? venue;

  static PublicEvent fromJson(Object? value) {
    final data = exact(value, 'event',
        {'id', 'state', 'version', 'title', 'starts_at', 'ends_at', 'timezone'},
        optional: {'description', 'venue', 'image_asset_id'});
    identOrNull(data['image_asset_id'], 'event');
    final startsAt = moment(data['starts_at'], 'event');
    final endsAt = moment(data['ends_at'], 'event');
    if (endsAt.isBefore(startsAt)) throw const FormatException('Invalid event');
    return PublicEvent(
      ident(data['id'], 'event'),
      choice(data['state'], 'event', const {
        'published': PublicEventState.published,
        'cancelled': PublicEventState.cancelled,
      }),
      whole(data['version'], 'event', min: 1),
      text(data['title'], 'event', min: 1, max: 200),
      textOrNull(data['description'], 'event', max: 6000) ?? '',
      startsAt,
      endsAt,
      text(data['timezone'], 'event', min: 1, max: 200),
      data['venue'] == null ? null : EventVenue.fromJson(data['venue']),
    );
  }
}

enum AvailabilityBand { available, limited, soldOut, paused, notOpen }

class TicketType {
  const TicketType(this.id, this.version, this.name, this.price, this.band,
      this.salesStart, this.salesEnd);
  final String id;
  final int version;
  final String name;
  final Money price;
  final AvailabilityBand band;
  final DateTime? salesStart;
  final DateTime? salesEnd;

  /// Only a type the service says is available (or limited) can be held.
  bool get reservable =>
      band == AvailabilityBand.available || band == AvailabilityBand.limited;

  static TicketType fromJson(Object? value) {
    final data = exact(value, 'ticket type',
        {'id', 'state', 'version', 'name', 'price', 'availability_band'},
        optional: {'sales_start', 'sales_end'});
    choice(data['state'], 'ticket type', const {'active': 0, 'paused': 1});
    return TicketType(
      ident(data['id'], 'ticket type'),
      whole(data['version'], 'ticket type', min: 1),
      text(data['name'], 'ticket type', min: 1, max: 200),
      Money.fromJson(data['price']),
      choice(data['availability_band'], 'ticket type', const {
        'available': AvailabilityBand.available,
        'limited': AvailabilityBand.limited,
        'sold_out': AvailabilityBand.soldOut,
        'paused': AvailabilityBand.paused,
        'not_open': AvailabilityBand.notOpen,
      }),
      momentOrNull(data['sales_start'], 'ticket type'),
      momentOrNull(data['sales_end'], 'ticket type'),
    );
  }
}

enum ReservationState { active, converted, released, expired }

class ReservationLine {
  const ReservationLine(this.ticketTypeId, this.quantity, this.unitPrice);
  final String ticketTypeId;
  final int quantity;
  final Money unitPrice;

  static ReservationLine fromJson(Object? value) {
    final data = exact(value, 'reservation item',
        {'ticket_type_id', 'quantity', 'unit_price'});
    return ReservationLine(
        ident(data['ticket_type_id'], 'reservation item'),
        whole(data['quantity'], 'reservation item', min: 1, max: 1000000),
        Money.fromJson(data['unit_price']));
  }
}

/// A hold on tickets for the signed-in account, until [expiresAt].
class Reservation {
  const Reservation(this.id, this.state, this.version, this.eventId, this.items,
      this.expiresAt, this.total);
  final String id;
  final ReservationState state;
  final int version;
  final String eventId;
  final List<ReservationLine> items;
  final DateTime expiresAt;
  final Money total;

  static Reservation fromJson(Object? value) {
    final data = exact(value, 'reservation', {
      'id',
      'state',
      'version',
      'event_id',
      'items',
      'expires_at',
      'pricing_snapshot_hash',
      'total'
    });
    if (!_hash.hasMatch(text(data['pricing_snapshot_hash'], 'reservation'))) {
      throw const FormatException('Invalid reservation');
    }
    final items =
        listOf(data['items'], 'reservation', ReservationLine.fromJson, max: 50);
    if (items.isEmpty) throw const FormatException('Invalid reservation');
    return Reservation(
      ident(data['id'], 'reservation'),
      choice(data['state'], 'reservation', const {
        'active': ReservationState.active,
        'converted': ReservationState.converted,
        'released': ReservationState.released,
        'expired': ReservationState.expired,
      }),
      whole(data['version'], 'reservation', min: 1),
      ident(data['event_id'], 'reservation'),
      items,
      moment(data['expires_at'], 'reservation'),
      Money.fromJson(data['total']),
    );
  }
}

enum OrderState {
  pendingPayment,
  paid,
  expired,
  cancelled,
  refundPending,
  partiallyRefunded,
  refunded,
  exception,
}

/// A buyer's own ticket order. Its price was frozen by the service when it was created.
class TicketOrder {
  const TicketOrder(this.id, this.state, this.version, this.eventId,
      this.reservationId, this.total, this.createdAt);
  final String id;
  final OrderState state;
  final int version;
  final String eventId;
  final String reservationId;
  final Money total;
  final DateTime createdAt;

  static TicketOrder fromJson(Object? value) {
    final data = exact(value, 'order', {
      'id',
      'state',
      'version',
      'event_id',
      'reservation_id',
      'total',
      'pricing_snapshot_hash',
      'created_at'
    }, optional: {
      'payment_id',
      'refund_ids'
    });
    if (!_hash.hasMatch(text(data['pricing_snapshot_hash'], 'order'))) {
      throw const FormatException('Invalid order');
    }
    identOrNull(data['payment_id'], 'order');
    if (data['refund_ids'] != null) {
      listOf(data['refund_ids'], 'order', (id) => ident(id, 'order'), max: 100);
    }
    return TicketOrder(
      ident(data['id'], 'order'),
      choice(data['state'], 'order', const {
        'pending_payment': OrderState.pendingPayment,
        'paid': OrderState.paid,
        'expired': OrderState.expired,
        'cancelled': OrderState.cancelled,
        'refund_pending': OrderState.refundPending,
        'partially_refunded': OrderState.partiallyRefunded,
        'refunded': OrderState.refunded,
        'exception': OrderState.exception,
      }),
      whole(data['version'], 'order', min: 1),
      ident(data['event_id'], 'order'),
      ident(data['reservation_id'], 'order'),
      Money.fromJson(data['total']),
      moment(data['created_at'], 'order'),
    );
  }
}

/// A ticket in the authenticated buyer's own ticket projection.
enum OwnedTicketState { issued, admitted, revoked, refunded }

class OwnedTicket {
  const OwnedTicket(this.id, this.eventId, this.orderId, this.title,
      this.startsAt, this.state,
      {this.version = 1});
  final String id, eventId, orderId, title;
  final DateTime startsAt;
  final OwnedTicketState state;

  /// The ticket's version, sent back as the precondition of a credential reissue.
  final int version;

  static OwnedTicket fromJson(Object? value) {
    final data = exact(value, 'ticket', {
      'id',
      'state',
      'version',
      'event_id',
      'order_id',
      'ticket_type_id',
      'event_title',
      'starts_at',
      'admission_state',
    });
    final state = choice(data['state'], 'ticket', const {
      'issued': OwnedTicketState.issued,
      'admitted': OwnedTicketState.admitted,
      'revoked': OwnedTicketState.revoked,
      'refunded': OwnedTicketState.refunded,
    });
    final admission = choice(data['admission_state'], 'ticket', const {
      'not_admitted': OwnedTicketState.issued,
      'admitted': OwnedTicketState.admitted,
      'revoked': OwnedTicketState.revoked,
      'refunded': OwnedTicketState.refunded,
    });
    if (state != admission) throw const FormatException('Invalid ticket');
    final version = whole(data['version'], 'ticket', min: 1);
    ident(data['ticket_type_id'], 'ticket');
    return OwnedTicket(
      ident(data['id'], 'ticket'),
      ident(data['event_id'], 'ticket'),
      ident(data['order_id'], 'ticket'),
      text(data['event_title'], 'ticket', min: 1, max: 200),
      moment(data['starts_at'], 'ticket'),
      state,
      version: version,
    );
  }
}

// ---- refunds (issue 319; DOC-205 P2RefundView) ---------------------------------------------------------------------

enum RefundPolicy { noRefund, refundUntil }

/// The organizer's refund terms for one event: no refund, or refunds approved at once until a deadline. The service
/// shape is `{event_id, policy, version, refund_until}` (services/events/service/refunds.py).
class RefundTerms {
  const RefundTerms(this.eventId, this.policy, this.refundUntil);
  final String eventId;
  final RefundPolicy policy;
  final DateTime? refundUntil;

  static RefundTerms fromJson(Object? value) {
    final data = exact(value, 'refund terms', {'event_id', 'policy', 'version'},
        optional: {'refund_until'});
    final policy = choice(data['policy'], 'refund terms', const {
      'no_refund': RefundPolicy.noRefund,
      'refund_until': RefundPolicy.refundUntil,
    });
    whole(data['version'], 'refund terms', min: 1);
    final until = momentOrNull(data['refund_until'], 'refund terms');
    if ((policy == RefundPolicy.refundUntil) != (until != null)) {
      throw const FormatException('Invalid refund terms');
    }
    return RefundTerms(ident(data['event_id'], 'refund terms'), policy, until);
  }
}

enum RefundState {
  underReview,
  approved,
  processing,
  refunded,
  rejected,
  failed
}

enum RefundKind { buyerRequest, eventCancellation }

/// One refund as the buyer may see it. It names ids, state and Events' amount only, never a reviewer.
class RefundView {
  const RefundView(this.id, this.state, this.orderId, this.money,
      this.reasonCode, this.createdAt, this.kind, this.ticketIds);
  final String id;
  final RefundState state;
  final String orderId;
  final Money? money;
  final String reasonCode;
  final DateTime createdAt;
  final RefundKind? kind;
  final List<String> ticketIds;

  static RefundView fromJson(Object? value) {
    final data = exact(value, 'refund', {
      'id',
      'state',
      'version',
      'order_id',
      'reason_code',
      'created_at'
    }, optional: {
      'payment_id',
      'money',
      'kind',
      'ticket_ids',
      'approvals',
      'approvals_required'
    });
    final state = choice(data['state'], 'refund', const {
      'under_review': RefundState.underReview,
      'approved': RefundState.approved,
      'processing': RefundState.processing,
      'refunded': RefundState.refunded,
      'rejected': RefundState.rejected,
      'failed': RefundState.failed,
    });
    whole(data['version'], 'refund', min: 1);
    identOrNull(data['payment_id'], 'refund');
    final reason = text(data['reason_code'], 'refund', min: 1, max: 80);
    if (!_code.hasMatch(reason)) throw const FormatException('Invalid refund');
    final kind = data['kind'] == null
        ? null
        : choice(data['kind'], 'refund', const {
            'buyer_request': RefundKind.buyerRequest,
            'event_cancellation': RefundKind.eventCancellation,
          });
    final tickets = data['ticket_ids'] == null
        ? const <String>[]
        : listOf(data['ticket_ids'], 'refund', (item) => ident(item, 'refund'),
            max: 50);
    return RefundView(
      ident(data['id'], 'refund'),
      state,
      ident(data['order_id'], 'refund'),
      data['money'] == null ? null : Money.fromJson(data['money']),
      reason,
      moment(data['created_at'], 'refund'),
      kind,
      List.unmodifiable(tickets),
    );
  }
}

/// The discovery search a route carries: optional words and an optional date window. It is encoded into the route's
/// entity string so that Back returns to the same results.
class EventFilters {
  const EventFilters({this.query, this.from, this.to});
  final String? query;
  final DateTime? from;
  final DateTime? to;

  bool get isEmpty => query == null && from == null && to == null;

  String? encode() {
    if (isEmpty) return null;
    return Uri(queryParameters: {
      if (query != null) 'q': query!,
      if (from != null) 'from': from!.toUtc().toIso8601String(),
      if (to != null) 'to': to!.toUtc().toIso8601String(),
    }).query;
  }

  /// Anything unreadable becomes no filter rather than a failure.
  static EventFilters decode(String? value) {
    if (value == null || value.isEmpty || value.length > 600) {
      return const EventFilters();
    }
    try {
      final params = Uri.splitQueryString(value);
      final query = params['q']?.trim();
      return EventFilters(
        query:
            query == null || query.isEmpty || query.length > 200 ? null : query,
        from: params['from'] == null ? null : DateTime.parse(params['from']!),
        to: params['to'] == null ? null : DateTime.parse(params['to']!),
      );
    } on FormatException {
      return const EventFilters();
    } on ArgumentError {
      return const EventFilters();
    }
  }
}
