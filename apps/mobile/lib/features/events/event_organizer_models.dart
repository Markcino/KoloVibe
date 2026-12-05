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
