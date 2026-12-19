import '../business/business_json.dart';
import 'event_models.dart';

class OrganizerDashboard {
  const OrganizerDashboard(this.asOf, this.ownerCount, this.managerCount,
      this.checkinCount, this.pendingInvitations);
  final DateTime asOf;
  final int ownerCount;
  final int managerCount;
  final int checkinCount;
  final int pendingInvitations;

  static OrganizerDashboard fromJson(Object? value) {
    final data = exact(value, 'organizer dashboard', {'as_of', 'counts'});
    final counts = exact(data['counts'], 'organizer counts', {
      'members_owner',
      'members_manager',
      'members_checkin',
      'invitations_pending',
    });
    return OrganizerDashboard(
      moment(data['as_of'], 'organizer dashboard'),
      whole(counts['members_owner'], 'organizer dashboard'),
      whole(counts['members_manager'], 'organizer dashboard'),
      whole(counts['members_checkin'], 'organizer dashboard'),
      whole(counts['invitations_pending'], 'organizer dashboard'),
    );
  }
}

class ManagedVenue {
  const ManagedVenue(this.id, this.organizerId, this.name, this.address,
      this.county, this.version);
  final String id;
  final String organizerId;
  final String name;
  final String address;
  final String county;
  final int version;

  static ManagedVenue fromJson(Object? value) {
    final data = exact(value, 'venue', {
      'id',
      'organizer_id',
      'name',
      'address',
      'county',
      'version',
    });
    return ManagedVenue(
      ident(data['id'], 'venue'),
      ident(data['organizer_id'], 'venue'),
      text(data['name'], 'venue', min: 1, max: 200),
      text(data['address'], 'venue', max: 500),
      text(data['county'], 'venue', min: 1, max: 80),
      whole(data['version'], 'venue', min: 1),
    );
  }
}

class ManagedEvent {
  const ManagedEvent(
      this.id,
      this.state,
      this.version,
      this.title,
      this.description,
      this.startsAt,
      this.endsAt,
      this.timezone,
      this.revisionId,
      this.reviewState,
      this.venue);
  final String id;
  final String state;
  final int version;
  final String title;
  final String description;
  final DateTime startsAt;
  final DateTime endsAt;
  final String timezone;
  final String revisionId;
  final String reviewState;
  final EventVenue? venue;

  static const _states = {
    'draft',
    'in_review',
    'changes_requested',
    'approved',
    'published',
    'unpublished',
    'suspended',
    'cancelled',
    'completed',
  };
  static const _reviewStates = {
    'draft',
    'submitted',
    'claimed',
    'changes_requested',
    'approved',
    'rejected',
    'superseded',
  };

  static ManagedEvent fromJson(Object? value) {
    final data = exact(value, 'managed event', {
      'id',
      'state',
      'version',
      'title',
      'description',
      'starts_at',
      'ends_at',
      'timezone',
      'revision_id',
      'review_state',
    }, optional: {
      'venue'
    });
    final state = text(data['state'], 'managed event', max: 24);
    final reviewState = text(data['review_state'], 'managed event', max: 24);
    if (!_states.contains(state) || !_reviewStates.contains(reviewState)) {
      throw const FormatException('Invalid managed event state');
    }
    final starts = moment(data['starts_at'], 'managed event');
    final ends = moment(data['ends_at'], 'managed event');
    if (!starts.isBefore(ends)) {
      throw const FormatException('Invalid managed event times');
    }
    return ManagedEvent(
      ident(data['id'], 'managed event'),
      state,
      whole(data['version'], 'managed event', min: 1),
      text(data['title'], 'managed event', min: 1, max: 200),
      text(data['description'], 'managed event', max: 6000),
      starts,
      ends,
      text(data['timezone'], 'managed event', min: 1, max: 64),
      ident(data['revision_id'], 'managed event'),
      reviewState,
      data['venue'] == null ? null : EventVenue.fromJson(data['venue']),
    );
  }
}

class OrganizerOrder {
  const OrganizerOrder(this.id, this.eventId, this.state, this.total,
      this.createdAt);
  final String id;
  final String eventId;
  final String state;
  final Money total;
  final DateTime createdAt;

  static OrganizerOrder fromJson(Object? value) {
    final data = exact(value, 'organizer order',
        {'id', 'event_id', 'state', 'total', 'created_at'});
    final state = text(data['state'], 'organizer order', max: 24);
    if (!const {
      'pending_payment',
      'paid',
      'expired',
      'cancelled',
      'refund_pending',
      'partially_refunded',
      'refunded',
      'exception',
    }.contains(state)) {
      throw const FormatException('Invalid organizer order state');
    }
    return OrganizerOrder(
      ident(data['id'], 'organizer order'),
      ident(data['event_id'], 'organizer order'),
      state,
      Money.fromJson(data['total']),
      moment(data['created_at'], 'organizer order'),
    );
  }
}

/// The answer to one online scan (DOC-205 P2CheckinResult; services/events/service/tickets.py `checkin`). A refusal
/// is an answer, not an error. The ticket type and the admission time are present only when the ticket is for the
/// scanned event and is or was admitted; nothing ever names the buyer.
enum CheckinOutcome {
  admitted,
  alreadyAdmitted,
  invalid,
  wrongEvent,
  revoked,
  refunded,
  notOpen,
}

class CheckinResult {
  const CheckinResult(
      this.outcome, this.admittedAt, this.gate, this.ticketTypeName);
  final CheckinOutcome outcome;
  final DateTime? admittedAt;
  final String? gate;
  final String? ticketTypeName;

  static const _outcomes = {
    'admitted': CheckinOutcome.admitted,
    'already_admitted': CheckinOutcome.alreadyAdmitted,
    'invalid': CheckinOutcome.invalid,
    'wrong_event': CheckinOutcome.wrongEvent,
    'revoked': CheckinOutcome.revoked,
    'refunded': CheckinOutcome.refunded,
    'not_open': CheckinOutcome.notOpen,
  };

  static CheckinResult fromJson(Object? value) {
    final data = exact(value, 'check-in result', {'result'},
        optional: {'admitted_at', 'gate', 'ticket_type'});
    final outcome = choice(data['result'], 'check-in result', _outcomes);
    final seen = outcome == CheckinOutcome.admitted ||
        outcome == CheckinOutcome.alreadyAdmitted;
    // Admission facts belong only to an admitted ticket of this event; anything else is a contract break.
    if (seen != (data['admitted_at'] != null && data['ticket_type'] != null) ||
        (!seen && data['gate'] != null)) {
      throw const FormatException('Invalid check-in result');
    }
    String? typeName;
    if (data['ticket_type'] != null) {
      final type =
          exact(data['ticket_type'], 'check-in ticket type', {'id', 'name'});
      ident(type['id'], 'check-in ticket type');
      typeName = text(type['name'], 'check-in ticket type', min: 1, max: 200);
    }
    final gate = textOrNull(data['gate'], 'check-in result', min: 1, max: 80);
    if (gate != null && !checkinGate.hasMatch(gate)) {
      throw const FormatException('Invalid check-in gate');
    }
    return CheckinResult(outcome, momentOrNull(data['admitted_at'], 'check-in'),
        gate, typeName);
  }
}

/// The gate label a scanner may give: the service's reason-code shape (validation.py CODE).
final checkinGate = RegExp(r'^[a-z][a-z0-9_]{0,79}$');

/// Counts only (DOC-205 P2Counters; tickets.py `checkin_summary`): tickets by admission state and refused scans.
class CheckinSummary {
  const CheckinSummary(this.asOf, this.issued, this.admitted, this.revoked,
      this.refunded, this.scansRefused);
  final DateTime asOf;
  final int issued;
  final int admitted;
  final int revoked;
  final int refunded;
  final int scansRefused;

  static CheckinSummary fromJson(Object? value) {
    final data = exact(value, 'check-in summary', {'as_of', 'counts'});
    final counts = exact(data['counts'], 'check-in counts',
        {'issued', 'admitted', 'revoked', 'refunded', 'scans_refused'});
    int count(String name) => whole(counts[name], 'check-in counts');
    return CheckinSummary(
      moment(data['as_of'], 'check-in summary'),
      count('issued'),
      count('admitted'),
      count('revoked'),
      count('refunded'),
      count('scans_refused'),
    );
  }
}
