import 'package:flutter/material.dart';

import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_models.dart' show ResultPage;
import '../business/business_ui.dart';
import '../system/system_ui.dart' show confirmDestructive;
import 'event_organizer_models.dart';
import 'event_organizer_screens.dart';
import 'event_refund_screens.dart' show reasonLabel;
import 'event_screens.dart';
import 'event_ui.dart';
import 'live_events_repository.dart';

/// The organizer's event publishing screens from the approved Phase 2 Figma baseline (DEC-P2-16): create an event
/// (M-166), publication review (M-169) and cancel an event (M-172). Every action is one Gateway call; the Events service
/// decides who may do it and in which state, and the app only shows its answer.

String managedStateLabel(String state) => switch (state) {
      'draft' => 'Draft',
      'in_review' => 'In review',
      'changes_requested' => 'Changes requested',
      'approved' => 'Approved',
      'published' => 'Published',
      'unpublished' => 'Unpublished',
      'suspended' => 'Suspended',
      'cancelled' => 'Cancelled',
      'completed' => 'Completed',
      _ => state.replaceAll('_', ' '),
    };

String reviewStateLabel(String state) => switch (state) {
      'draft' => 'Not submitted',
      'submitted' => 'Waiting for a reviewer',
      'claimed' => 'Being reviewed',
      'changes_requested' => 'Changes requested',
      'approved' => 'Approved',
      'rejected' => 'Rejected',
      'superseded' => 'Replaced by a newer revision',
      _ => state.replaceAll('_', ' '),
    };

/// The states in which the Events service lets the owner cancel (services/events/service/event_enforcement.py
/// TEAM_CANCELLABLE). Used only to decide whether to offer the screen; the service still decides.
const ownerCancellableStates = {
  'draft',
  'changes_requested',
  'approved',
  'published',
  'unpublished',
};

// ---- M-166 create an event -------------------------------------------------------------------------------------------

class EventCreateScreen extends StatefulWidget {
  const EventCreateScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.organizerId,
    this.now,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String organizerId;

  /// The clock the date pickers start from; tests pass a fixed one.
  final DateTime Function()? now;

  @override
  State<EventCreateScreen> createState() => _EventCreateScreenState();
}

class _EventCreateScreenState extends State<EventCreateScreen> {
  final _title = TextEditingController();
  final _description = TextEditingController();
  final _attempt = AttemptKey();
  late final Future<ResultPage<ManagedVenue>> _venues =
      widget.repository.organizerVenues(widget.organizerId);
  DateTime? _starts;
  DateTime? _ends;
  String? _timezone;
  String? _venueId;
  bool _busy = false;
  Object? _error;
  String? _problem;

  DateTime _now() => (widget.now ?? DateTime.now)();

  @override
  void initState() {
    super.initState();
    final zones = widget.repository.eventTimezones;
    if (zones.length == 1) _timezone = zones.single;
  }

  @override
  void dispose() {
    _title.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<DateTime?> _pick(DateTime initial) async {
    final now = _now();
    final day = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(now.year, now.month, now.day),
      lastDate: DateTime(now.year + 3, 12, 31),
    );
    if (day == null || !mounted) return null;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(initial),
    );
    if (time == null) return null;
    return DateTime(day.year, day.month, day.day, time.hour, time.minute);
  }

  Future<void> _pickStart() async {
    final now = _now();
    final picked = await _pick(
        _starts ?? DateTime(now.year, now.month, now.day + 1, 18));
    if (picked != null && mounted) {
      setState(() {
        _starts = picked;
        _problem = null;
      });
    }
  }

  Future<void> _pickEnd() async {
    final base = _starts ?? _now();
    final picked = await _pick(_ends ?? base.add(const Duration(hours: 3)));
    if (picked != null && mounted) {
      setState(() {
        _ends = picked;
        _problem = null;
      });
    }
  }

  String? _check() {
    if (_title.text.trim().isEmpty) return 'Enter the event name.';
    if (_starts == null || _ends == null) {
      return 'Choose when the event starts and ends.';
    }
    if (!_starts!.isAfter(_now())) return 'The event must start in the future.';
    if (!_starts!.isBefore(_ends!)) return 'The event must end after it starts.';
    if (_timezone == null) return 'Choose the event time zone.';
    return null;
  }

  Future<void> _submit() async {
    if (_busy) return;
    final problem = _check();
    if (problem != null) {
      setState(() => _problem = problem);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    final title = _title.text.trim(), about = _description.text.trim();
    try {
      final event = await widget.repository.createEvent(
        widget.organizerId,
        title: title,
        description: about,
        startsAt: _starts!,
        endsAt: _ends!,
        timezone: _timezone!,
        venueId: _venueId,
        key: _attempt.forContent([
          title,
          about,
          _starts!.toIso8601String(),
          _ends!.toIso8601String(),
          _timezone,
          _venueId,
        ].join('\n')),
      );
      _attempt.reset();
      if (!mounted) return;
      replaceEvents(context, EventScreens.managedEvent,
          entityId: ManagedEventTarget(widget.organizerId, event.id).encoded);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _when(String label, DateTime? value, VoidCallback onTap, String key) =>
      KoloListRow(
        key: ValueKey(key),
        title: label,
        subtitle: value == null ? 'Choose a date and time' : timeLabel(value),
        icon: Icons.event_outlined,
        onTap: _busy ? null : onTap,
      );

  @override
  Widget build(BuildContext context) {
    final zones = widget.repository.eventTimezones;
    return EventPage(
      screen: EventScreens.createEvent,
      catalog: widget.catalog,
      heading: 'Create an event',
      child: zones.isEmpty
          ? const KoloInlineState(
              title: 'Creating events is not available yet',
              message:
                  'The time zones an event may use have not been set for this app version.',
              icon: Icons.event_busy_outlined,
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const KoloNote(
                  title: 'Saved as a draft',
                  message:
                      'The event stays private until KoloVibe has reviewed it and your team publishes it.',
                  icon: Icons.lock_outline,
                ),
                const SizedBox(height: 16),
                KoloTextField(
                  key: const ValueKey('event-create-title'),
                  label: 'Event name',
                  controller: _title,
                  maxLength: 200,
                  readOnly: _busy,
                  onChanged: (_) => setState(() => _problem = null),
                ),
                KoloTextField(
                  key: const ValueKey('event-create-description'),
                  label: 'Description',
                  controller: _description,
                  maxLength: 6000,
                  maxLines: 5,
                  readOnly: _busy,
                  helper: 'Optional.',
                ),
                _when('Starts', _starts, _pickStart, 'event-create-starts'),
                _when('Ends', _ends, _pickEnd, 'event-create-ends'),
                const SizedBox(height: 12),
                Text('Time zone',
                    style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final zone in zones)
                      ChoiceChip(
                        key: ValueKey('event-create-zone-$zone'),
                        label: Text(zone),
                        selected: _timezone == zone,
                        onSelected: _busy
                            ? null
                            : (on) => setState(() {
                                  _timezone = on ? zone : null;
                                  _problem = null;
                                }),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                Text('Venue', style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 8),
                FutureBuilder<ResultPage<ManagedVenue>>(
                  future: _venues,
                  builder: (context, snapshot) {
                    if (snapshot.connectionState != ConnectionState.done) {
                      return const KoloSkeleton(height: 44);
                    }
                    final venues = snapshot.data?.items ?? const [];
                    if (snapshot.hasError || venues.isEmpty) {
                      return Text(
                        snapshot.hasError
                            ? 'Venues could not be loaded. You can create the event without one.'
                            : 'This organizer has no saved venues. You can create the event without one.',
                        style: Theme.of(context).textTheme.bodySmall,
                      );
                    }
                    return Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final venue in venues)
                          ChoiceChip(
                            key: ValueKey('event-create-venue-${venue.id}'),
                            label: Text(venue.name),
                            selected: _venueId == venue.id,
                            onSelected: _busy
                                ? null
                                : (on) => setState(
                                    () => _venueId = on ? venue.id : null),
                          ),
                      ],
                    );
                  },
                ),
                const SizedBox(height: 16),
                if (_problem != null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text(
                      _problem!,
                      key: const ValueKey('event-create-problem'),
                      style: TextStyle(
                          color: Theme.of(context).colorScheme.error),
                    ),
                  ),
                FilledButton(
                  key: const ValueKey('event-create-send'),
                  onPressed: _busy ? null : _submit,
                  child: Text(_busy ? 'Saving…' : 'Save draft event'),
                ),
                if (_error != null)
                  EventSendError(
                    error: _error!,
                    returnTo: EventScreens.createEvent,
                    entityId: widget.organizerId,
                  ),
              ],
            ),
    );
  }
}

// ---- M-169 publication review ----------------------------------------------------------------------------------------

/// The one team command the event's current state allows, if any.
({String command, String label, String note})? publicationAction(
    ManagedEvent event) {
  if ((event.state == 'draft' || event.state == 'changes_requested') &&
      event.reviewState == 'draft') {
    return (
      command: 'submit',
      label: 'Submit for review',
      note:
          'KoloVibe reviews the event before it can be published. You cannot edit it while it is in review.',
    );
  }
  return switch (event.state) {
    'in_review' => (
        command: 'withdraw',
        label: 'Withdraw from review',
        note:
            'Withdrawing returns the event to a draft. Submit it again when it is ready.',
      ),
    'approved' => (
        command: 'publish',
        label: 'Publish event',
        note:
            'Publishing lists the event publicly. Only a verified organizer can publish.',
      ),
    'published' => (
        command: 'unpublish',
        label: 'Unpublish event',
        note:
            'Unpublishing removes the public listing. Tickets already sold stay valid.',
      ),
    _ => null,
  };
}

String _publicationStatus(ManagedEvent event) => switch (event.state) {
      'changes_requested' =>
        'The reviewer asked for changes. Editing an event is not available in this app version.',
      'suspended' => 'KoloVibe has suspended this event. Your team cannot change it.',
      'cancelled' => 'This event is cancelled.',
      'completed' => 'This event has ended.',
      'unpublished' => 'This event is not listed.',
      _ => 'There is nothing to do at this stage.',
    };

class EventPublicationScreen extends StatefulWidget {
  const EventPublicationScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final ManagedEventTarget target;

  @override
  State<EventPublicationScreen> createState() => _EventPublicationScreenState();
}

class _EventPublicationScreenState extends State<EventPublicationScreen> {
  final _attempt = AttemptKey();
  ManagedEvent? _updated;
  bool _busy = false;
  Object? _error;
  int _generation = 0;

  Future<void> _send(ManagedEvent event, String command, String label) async {
    if (_busy) return;
    if (command == 'publish' || command == 'unpublish') {
      final sure = await confirmDestructive(
        context,
        title: '$label?',
        message: command == 'publish'
            ? 'The event will be listed publicly.'
            : 'The event will no longer be listed publicly.',
        confirmLabel: label,
      );
      if (!sure || !mounted) return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await widget.repository.eventCommand(
        widget.target.organizerId,
        widget.target.eventId,
        command,
        event.version,
        key: _attempt.forContent('$command:${event.version}'),
      );
      _attempt.reset();
      if (mounted) setState(() => _updated = result);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// A fresh loader reads the event again, so the next command uses the service's current version.
  void _reload() => setState(() {
        _updated = null;
        _error = null;
        _generation++;
      });

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.publicationReview,
        catalog: widget.catalog,
        heading: 'Publication review',
        child: BusinessLoader<ManagedEvent>(
          key: ValueKey(_generation),
          load: () => widget.repository
              .organizerEvent(widget.target.organizerId, widget.target.eventId),
          onSignIn: () => signInForEvents(
              context, EventScreens.publicationReview,
              entityId: widget.target.encoded),
          builder: (context, loaded, reload) {
            final event = _updated ?? loaded;
            final action = publicationAction(event);
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                KoloHeadline(event.title, size: 22),
                const SizedBox(height: 12),
                EventField(
                    label: 'Event state', value: managedStateLabel(event.state)),
                EventField(
                    label: 'Review', value: reviewStateLabel(event.reviewState)),
                EventField(label: 'Starts', value: timeLabel(event.startsAt)),
                if (_updated != null)
                  const Padding(
                    padding: EdgeInsets.only(bottom: 12),
                    child: KoloNote(
                      title: 'Done',
                      message: 'KoloVibe accepted the change.',
                      icon: Icons.check_circle_outline,
                      tone: KoloNoteTone.success,
                    ),
                  ),
                if (action == null)
                  KoloInlineState(
                    title: managedStateLabel(event.state),
                    message: _publicationStatus(event),
                    icon: Icons.fact_check_outlined,
                  )
                else ...[
                  KoloNote(
                      title: action.label,
                      message: action.note,
                      icon: Icons.fact_check_outlined),
                  const SizedBox(height: 16),
                  FilledButton(
                    key: ValueKey('event-${action.command}'),
                    onPressed: _busy
                        ? null
                        : () => _send(event, action.command, action.label),
                    child: Text(_busy ? 'Working…' : action.label),
                  ),
                ],
                if (_error != null) ...[
                  EventSendError(
                      error: _error!,
                      returnTo: EventScreens.publicationReview,
                      entityId: widget.target.encoded),
                  TextButton(
                    key: const ValueKey('event-publication-reload'),
                    onPressed: _reload,
                    child: const Text('Reload the event'),
                  ),
                ],
              ],
            );
          },
        ),
      );
}

// ---- M-172 cancel an event -------------------------------------------------------------------------------------------

class EventCancelScreen extends StatefulWidget {
  const EventCancelScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final ManagedEventTarget target;

  @override
  State<EventCancelScreen> createState() => _EventCancelScreenState();
}

class _EventCancelScreenState extends State<EventCancelScreen> {
  final _attempt = AttemptKey();
  String? _reason;
  bool _busy = false;
  Object? _error;

  Future<void> _cancel(ManagedEvent event) async {
    final reason = _reason;
    if (_busy || reason == null) return;
    final password = await askPasswordForStepUp(
      context,
      title: 'Cancel this event?',
      message:
          'This cannot be undone. Enter your password to confirm it is you.',
      confirmLabel: 'Cancel event',
    );
    if (password == null || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final proof = await widget.repository
          .confirmCancel(widget.target.eventId, password);
      await widget.repository.cancelEvent(
        widget.target.organizerId,
        widget.target.eventId,
        event.version,
        reason,
        proof: proof,
        key: _attempt.forContent('${event.version}:$reason'),
      );
      _attempt.reset();
      if (!mounted) return;
      replaceEvents(context, EventScreens.managedEvent,
          entityId: widget.target.encoded);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.cancelEvent,
        catalog: widget.catalog,
        heading: 'Cancel event',
        child: BusinessLoader<ManagedEvent>(
          load: () => widget.repository
              .organizerEvent(widget.target.organizerId, widget.target.eventId),
          onSignIn: () => signInForEvents(context, EventScreens.cancelEvent,
              entityId: widget.target.encoded),
          builder: (context, event, reload) {
            final reasons = widget.repository.cancellationReasonCodes;
            final children = <Widget>[
              KoloHeadline(event.title, size: 22),
              const SizedBox(height: 12),
              EventField(
                  label: 'Event state', value: managedStateLabel(event.state)),
              EventField(label: 'Starts', value: timeLabel(event.startsAt)),
            ];
            if (event.state == 'in_review') {
              children.add(const KoloInlineState(
                title: 'Withdraw it from review first',
                message:
                    'An event in review cannot be cancelled. Withdraw it on the publication review screen, then cancel it.',
                icon: Icons.fact_check_outlined,
              ));
            } else if (!ownerCancellableStates.contains(event.state)) {
              children.add(KoloInlineState(
                title: 'This event cannot be cancelled',
                message: event.state == 'suspended'
                    ? 'KoloVibe has suspended this event. Only KoloVibe staff can cancel it now.'
                    : 'The event is already ${managedStateLabel(event.state).toLowerCase()}.',
                icon: Icons.event_busy_outlined,
              ));
            } else if (reasons.isEmpty) {
              children.add(const KoloInlineState(
                title: 'Cancelling is not available yet',
                message:
                    'The cancellation reasons have not been set for this app version.',
                icon: Icons.event_busy_outlined,
              ));
            } else {
              children.addAll([
                const KoloNote(
                  title: 'What cancelling does',
                  message:
                      'Every issued ticket stops working. Each paid order gets a full refund, including the fee, which KoloVibe Finance settles. Nothing is paid from this app. Only an organizer owner can cancel.',
                  icon: Icons.warning_amber_outlined,
                  tone: KoloNoteTone.alert,
                ),
                const SizedBox(height: 16),
                Text('Reason', style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final code in reasons)
                      ChoiceChip(
                        key: ValueKey('event-cancel-reason-$code'),
                        label: Text(reasonLabel(code)),
                        selected: _reason == code,
                        onSelected: _busy
                            ? null
                            : (on) =>
                                setState(() => _reason = on ? code : null),
                      ),
                  ],
                ),
                const SizedBox(height: 16),
                FilledButton(
                  key: const ValueKey('event-cancel-send'),
                  onPressed:
                      _busy || _reason == null ? null : () => _cancel(event),
                  child: Text(_busy ? 'Cancelling…' : 'Cancel event'),
                ),
                if (_error != null)
                  EventSendError(
                      error: _error!,
                      returnTo: EventScreens.cancelEvent,
                      entityId: widget.target.encoded),
              ]);
            }
            return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: children);
          },
        ),
      );
}
