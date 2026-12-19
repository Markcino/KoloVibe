import 'package:flutter/material.dart';

import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_ui.dart';
import '../organizations/organization_models.dart';
import 'event_models.dart';
import 'event_organizer_models.dart';
import 'event_publishing_screens.dart' show ownerCancellableStates;
import 'event_screens.dart';
import 'event_ui.dart';
import 'live_events_repository.dart';

class ManagedEventTarget {
  const ManagedEventTarget(this.organizerId, this.eventId);
  final String organizerId;
  final String eventId;

  String get encoded => '$organizerId/$eventId';

  static ManagedEventTarget? decode(String? value) {
    final parts = value?.split('/');
    if (parts == null || parts.length != 2 || !parts.every(isApiId)) {
      return null;
    }
    return ManagedEventTarget(parts[0], parts[1]);
  }
}

String _managedState(String value) => value.replaceAll('_', ' ');

class EventMyOrganizersScreen extends StatelessWidget {
  const EventMyOrganizersScreen({
    super.key,
    required this.repository,
    required this.catalog,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.myOrganizers,
    catalog: catalog,
    heading: 'My organizers',
    scroll: false,
    child: BusinessPagedList<OrganizationAccount>(
      fetch: (cursor) => repository.organizers(cursor: cursor),
      onSignIn: () => signInForEvents(context, EventScreens.myOrganizers),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const EventHeading('My organizers'),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              KoloPillButton(
                label: 'Register an organizer',
                onPressed: () =>
                    openEvents(context, EventScreens.registerOrganizer),
              ),
              KoloPillButton(
                label: 'Join a team',
                onPressed: () =>
                    openEvents(context, EventScreens.joinOrganizer),
              ),
            ],
          ),
          const SizedBox(height: 16),
        ],
      ),
      empty: const KoloInlineState(
        title: 'No organizers yet',
        message: 'Register an organizer if your account has been invited, or join an existing team.',
        icon: Icons.event_note_outlined,
      ),
      itemBuilder: (context, organizer) => KoloListRow(
        title: organizer.displayName,
        subtitle:
            '${organizationRoleLabel(organizer.role)} · ${organizationStateLabel(organizer.state)}',
        onTap: organizer.role == OrganizationRole.checkin
            ? null
            : () => openEvents(
                context,
                EventScreens.organizerDashboard,
                entityId: organizer.id,
              ),
      ),
    ),
  );
}

class EventRegisterOrganizerScreen extends StatefulWidget {
  const EventRegisterOrganizerScreen({
    super.key,
    required this.repository,
    required this.catalog,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  @override
  State<EventRegisterOrganizerScreen> createState() =>
      _EventRegisterOrganizerScreenState();
}

class _EventRegisterOrganizerScreenState
    extends State<EventRegisterOrganizerScreen> {
  final _name = TextEditingController();
  final _description = TextEditingController();
  final _attempt = AttemptKey();
  bool _busy = false;
  Object? _error;
  String? _problem;

  @override
  void dispose() {
    _name.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final name = _name.text.trim();
    final description = _description.text.trim();
    if (name.isEmpty) {
      setState(() => _problem = 'Enter the organizer name.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    try {
      final organizer = await widget.repository.registerOrganizer(
        displayName: name,
        description: description,
        key: _attempt.forContent('$name\n$description'),
      );
      _attempt.reset();
      if (!mounted) return;
      replaceEvents(
        context,
        EventScreens.organizerDashboard,
        entityId: organizer.id,
      );
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.registerOrganizer,
    catalog: widget.catalog,
    heading: 'Register an organizer',
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const KoloNote(
          title: 'Registration is by invitation',
          message: 'KoloVibe refuses registration unless an administrator has granted your account organizer registration.',
          icon: Icons.mail_outline,
        ),
        const SizedBox(height: 16),
        KoloTextField(
          label: 'Organizer name',
          controller: _name,
          maxLength: 160,
          readOnly: _busy,
          errorText: _problem,
          onChanged: (_) => setState(() => _problem = null),
        ),
        KoloTextField(
          label: 'Description',
          controller: _description,
          maxLength: 3000,
          maxLines: 5,
          readOnly: _busy,
          helper: 'Optional.',
          onChanged: (_) => setState(() {}),
        ),
        if (_error != null)
          EventSendError(
            error: _error!,
            returnTo: EventScreens.registerOrganizer,
          ),
        FilledButton(
          onPressed: _busy ? null : _submit,
          child: Text(_busy ? 'Registering…' : 'Register organizer'),
        ),
      ],
    ),
  );
}

class EventJoinOrganizerScreen extends StatefulWidget {
  const EventJoinOrganizerScreen({
    super.key,
    required this.repository,
    required this.catalog,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  @override
  State<EventJoinOrganizerScreen> createState() =>
      _EventJoinOrganizerScreenState();
}

class _EventJoinOrganizerScreenState extends State<EventJoinOrganizerScreen> {
  final _code = TextEditingController();
  final _attempt = AttemptKey();
  bool _busy = false;
  Object? _error;
  String? _problem;
  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    if (_code.text.trim().isEmpty) {
      setState(() => _problem = 'Enter the invitation code.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    try {
      await widget.repository.redeemOrganizerInvitation(
        _code.text,
        key: _attempt.forContent(_code.text.trim()),
      );
      _attempt.reset();
      if (!mounted) return;
      replaceEvents(context, EventScreens.myOrganizers);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.joinOrganizer,
    catalog: widget.catalog,
    heading: 'Join an organizer team',
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        KoloTextField(
          label: 'Invitation code',
          controller: _code,
          maxLength: 256,
          readOnly: _busy,
          errorText: _problem,
          onChanged: (_) => setState(() => _problem = null),
          onSubmitted: (_) => _submit(),
        ),
        if (_error != null)
          EventSendError(error: _error!, returnTo: EventScreens.joinOrganizer),
        FilledButton(
          onPressed: _busy || _code.text.trim().isEmpty ? null : _submit,
          child: Text(_busy ? 'Joining…' : 'Join organizer team'),
        ),
      ],
    ),
  );
}

class EventOrganizerDashboardScreen extends StatelessWidget {
  const EventOrganizerDashboardScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.organizerId,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String organizerId;

  Future<(OrganizationAccount, OrganizerDashboard)> _load() async {
    final organizer = await repository.organizer(organizerId);
    final dashboard = await repository.organizerDashboard(organizerId);
    return (organizer, dashboard);
  }

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.organizerDashboard,
    catalog: catalog,
    heading: 'Organizer dashboard',
    child: BusinessLoader<(OrganizationAccount, OrganizerDashboard)>(
      load: _load,
      onSignIn: () => signInForEvents(
        context,
        EventScreens.organizerDashboard,
        entityId: organizerId,
      ),
      builder: (context, value, reload) {
        final organizer = value.$1;
        final dashboard = value.$2;
        void open(int screen) =>
            openEvents(context, screen, entityId: organizerId);
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            KoloHeadline(organizer.displayName, size: 24),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                KoloBadge(organizationRoleLabel(organizer.role)),
                KoloBadge(organizationStateLabel(organizer.state)),
                KoloBadge(verificationStateLabel(organizer.verificationState)),
              ],
            ),
            const SizedBox(height: 16),
            EventField(
              label: 'Team',
              value:
                  '${dashboard.ownerCount} owners · ${dashboard.managerCount} managers · ${dashboard.checkinCount} check-in staff',
            ),
            EventField(
              label: 'Pending invitations',
              value: '${dashboard.pendingInvitations}',
            ),
            EventField(label: 'Updated', value: timeLabel(dashboard.asOf)),
            KoloListRow(
              title: 'Events',
              onTap: () => open(EventScreens.organizerEvents),
            ),
            KoloListRow(
              title: 'Venues',
              onTap: () => open(EventScreens.organizerVenues),
            ),
            KoloListRow(
              title: 'Team',
              onTap: () => open(EventScreens.organizerTeam),
            ),
            KoloListRow(
              title: 'Verification',
              divider: false,
              onTap: () => open(EventScreens.organizerVerification),
            ),
          ],
        );
      },
    ),
  );
}

class EventOrganizerVerificationScreen extends StatelessWidget {
  const EventOrganizerVerificationScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.organizerId,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String organizerId;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.organizerVerification,
    catalog: catalog,
    heading: 'Organizer verification',
    child: BusinessLoader<OrganizationVerification>(
      load: () => repository.organizerVerification(organizerId),
      onSignIn: () => signInForEvents(
        context,
        EventScreens.organizerVerification,
        entityId: organizerId,
      ),
      errorBuilder: (context, error) =>
          error is ApiFailure && error.code == 'verification_not_found'
          ? const KoloInlineState(
              title: 'Not submitted',
              message: 'No organizer verification case has been submitted. Evidence submission stays unavailable in this app version.',
              icon: Icons.verified_outlined,
            )
          : null,
      builder: (context, verification, reload) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          EventField(
            label: 'Status',
            value: verificationStateLabel(verification.state),
          ),
          EventField(
            label: 'Submitted',
            value: timeLabel(verification.submittedAt),
          ),
          if (verification.reasonCode != null)
            EventField(
              label: 'Service reason',
              value: verification.reasonCode!.replaceAll('_', ' '),
            ),
          const KoloNote(
            title: 'Review decisions come from KoloVibe',
            message: 'This screen shows the server state. It does not make a verification decision.',
          ),
        ],
      ),
    ),
  );
}

class EventOrganizerTeamScreen extends StatelessWidget {
  const EventOrganizerTeamScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.organizerId,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String organizerId;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.organizerTeam,
    catalog: catalog,
    heading: 'Organizer team',
    scroll: false,
    child: BusinessPagedList<OrganizationMember>(
      fetch: (cursor) =>
          repository.organizerMembers(organizerId, cursor: cursor),
      onSignIn: () => signInForEvents(
        context,
        EventScreens.organizerTeam,
        entityId: organizerId,
      ),
      header: const EventHeading('Organizer team'),
      empty: const KoloInlineState(
        title: 'No team members',
        message: 'Active organizer members appear here.',
        icon: Icons.groups_outlined,
      ),
      itemBuilder: (context, member) => KoloListRow(
        title: organizationRoleLabel(member.role),
        subtitle: 'Joined ${dateLabel(member.joinedAt)}',
      ),
    ),
  );
}

class EventOrganizerVenuesScreen extends StatelessWidget {
  const EventOrganizerVenuesScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.organizerId,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String organizerId;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.organizerVenues,
    catalog: catalog,
    heading: 'Venues',
    scroll: false,
    child: BusinessPagedList<ManagedVenue>(
      fetch: (cursor) =>
          repository.organizerVenues(organizerId, cursor: cursor),
      onSignIn: () => signInForEvents(
        context,
        EventScreens.organizerVenues,
        entityId: organizerId,
      ),
      header: const EventHeading('Venues'),
      empty: const KoloInlineState(
        title: 'No venues',
        message: 'Venues saved for this organizer appear here.',
        icon: Icons.place_outlined,
      ),
      itemBuilder: (context, venue) => KoloListRow(
        title: venue.name,
        subtitle: '${venue.address} · ${venue.county}',
      ),
    ),
  );
}

class EventOrganizerEventsScreen extends StatelessWidget {
  const EventOrganizerEventsScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.organizerId,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String organizerId;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.organizerEvents,
    catalog: catalog,
    heading: 'My events',
    scroll: false,
    child: BusinessPagedList<ManagedEvent>(
      fetch: (cursor) =>
          repository.organizerEvents(organizerId, cursor: cursor),
      onSignIn: () => signInForEvents(
        context,
        EventScreens.organizerEvents,
        entityId: organizerId,
      ),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const EventHeading('My events'),
          Align(
            alignment: Alignment.centerLeft,
            child: KoloPillButton(
              key: const ValueKey('event-create-open'),
              label: 'Create an event',
              onPressed: () => openEvents(context, EventScreens.createEvent,
                  entityId: organizerId),
            ),
          ),
          const SizedBox(height: 16),
        ],
      ),
      empty: const KoloInlineState(
        title: 'No events yet',
        message: 'Events owned by this organizer appear here.',
        icon: Icons.event_outlined,
      ),
      itemBuilder: (context, event) => KoloListRow(
        title: event.title,
        subtitle:
            '${timeLabel(event.startsAt)} · ${_managedState(event.state)}',
        onTap: () => openEvents(
          context,
          EventScreens.managedEvent,
          entityId: ManagedEventTarget(organizerId, event.id).encoded,
        ),
      ),
    ),
  );
}

class EventManagedEventScreen extends StatelessWidget {
  const EventManagedEventScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final ManagedEventTarget target;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.managedEvent,
    catalog: catalog,
    heading: 'Event',
    child: BusinessLoader<ManagedEvent>(
      load: () => repository.organizerEvent(target.organizerId, target.eventId),
      onSignIn: () => signInForEvents(
        context,
        EventScreens.managedEvent,
        entityId: target.encoded,
      ),
      builder: (context, event, reload) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          EventField(label: 'Name', value: event.title),
          EventField(label: 'State', value: _managedState(event.state)),
          EventField(label: 'Review', value: _managedState(event.reviewState)),
          EventField(label: 'Starts', value: timeLabel(event.startsAt)),
          EventField(label: 'Ends', value: timeLabel(event.endsAt)),
          if (event.description.isNotEmpty)
            EventField(label: 'Description', value: event.description),
          if (event.venue != null)
            EventField(label: 'Venue', value: venueLabel(event.venue!)),
          KoloListRow(
            title: 'Ticket inventory',
            onTap: () => openEvents(
              context,
              EventScreens.ticketInventory,
              entityId: target.encoded,
            ),
          ),
          KoloListRow(
            title: 'Order summary',
            onTap: () => openEvents(
              context,
              EventScreens.eventOrders,
              entityId: target.encoded,
            ),
          ),
          KoloListRow(
            key: const ValueKey('managed-publication'),
            title: 'Publication review',
            onTap: () => openEvents(
              context,
              EventScreens.publicationReview,
              entityId: target.encoded,
            ),
          ),
          KoloListRow(
            key: const ValueKey('managed-checkin-staff'),
            title: 'Check-in staff',
            onTap: () => openEvents(
              context,
              EventScreens.checkinStaff,
              entityId: target.encoded,
            ),
          ),
          KoloListRow(
            key: const ValueKey('managed-scan'),
            title: 'Scan tickets',
            onTap: () => openEvents(
              context,
              EventScreens.scanTicket,
              entityId: target.eventId,
            ),
          ),
          KoloListRow(
            key: const ValueKey('managed-checkin-summary'),
            title: 'Check-in summary',
            divider: ownerCancellableStates.contains(event.state) ||
                event.state == 'in_review',
            onTap: () => openEvents(
              context,
              EventScreens.checkinSummary,
              entityId: target.eventId,
            ),
          ),
          if (ownerCancellableStates.contains(event.state) ||
              event.state == 'in_review')
            KoloListRow(
              key: const ValueKey('managed-cancel'),
              title: 'Cancel event',
              destructive: true,
              divider: false,
              onTap: () => openEvents(
                context,
                EventScreens.cancelEvent,
                entityId: target.encoded,
              ),
            ),
        ],
      ),
    ),
  );
}

class EventTicketInventoryScreen extends StatelessWidget {
  const EventTicketInventoryScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final ManagedEventTarget target;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.ticketInventory,
    catalog: catalog,
    heading: 'Ticket inventory',
    scroll: false,
    child: BusinessPagedList<TicketType>(
      fetch: (cursor) => repository.organizerTicketTypes(
        target.organizerId,
        target.eventId,
        cursor: cursor,
      ),
      onSignIn: () => signInForEvents(
        context,
        EventScreens.ticketInventory,
        entityId: target.encoded,
      ),
      header: const EventHeading('Ticket inventory'),
      empty: const KoloInlineState(
        title: 'No ticket types',
        message: 'Ticket types created for this event appear here.',
        icon: Icons.confirmation_number_outlined,
      ),
      itemBuilder: (context, ticket) => KoloListRow(
        title: ticket.name,
        subtitle: '${ticket.price.label} · ${bandLabel(ticket.band)}',
      ),
    ),
  );
}

class EventOrganizerOrdersScreen extends StatelessWidget {
  const EventOrganizerOrdersScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final ManagedEventTarget target;

  @override
  Widget build(BuildContext context) => EventPage(
    screen: EventScreens.eventOrders,
    catalog: catalog,
    heading: 'Order summary',
    scroll: false,
    child: BusinessPagedList<OrganizerOrder>(
      fetch: (cursor) => repository.organizerOrders(
        target.organizerId,
        target.eventId,
        cursor: cursor,
      ),
      onSignIn: () => signInForEvents(
        context,
        EventScreens.eventOrders,
        entityId: target.encoded,
      ),
      header: const Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          EventHeading('Order summary'),
          KoloNote(
            title: 'Sales facts only',
            message: 'Buyer identity is not included. Money remains owned by Finance.',
            icon: Icons.lock_outline,
          ),
          SizedBox(height: 16),
        ],
      ),
      empty: const KoloInlineState(
        title: 'No orders yet',
        message: 'Orders for this event will appear here.',
        icon: Icons.receipt_long_outlined,
      ),
      itemBuilder: (context, order) => KoloListRow(
        title: order.total.label,
        subtitle:
            '${_managedState(order.state)} · ${dateLabel(order.createdAt)}',
      ),
    ),
  );
}
