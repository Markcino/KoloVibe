import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_ui.dart';
import 'event_models.dart';
import 'event_screens.dart';
import 'event_ui.dart';
import 'live_events_repository.dart';

// ---- M-145 Discover events ----------------------------------------------------------------------------------------

class EventDiscoverScreen extends StatefulWidget {
  const EventDiscoverScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      this.encodedFilters});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String? encodedFilters;
  @override
  State<EventDiscoverScreen> createState() => _EventDiscoverScreenState();
}

class _EventDiscoverScreenState extends State<EventDiscoverScreen> {
  late EventFilters _filters = EventFilters.decode(widget.encodedFilters);
  late final _search = TextEditingController(text: _filters.query ?? '');

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  void _apply(EventFilters next) => setState(() {
        _filters = next;
        _search.text = next.query ?? '';
      });

  void _submit() {
    final words = _search.text.trim();
    _apply(EventFilters(
        query: words.isEmpty ? null : words,
        from: _filters.from,
        to: _filters.to));
  }

  Future<void> _openFilters() async {
    final route =
        ScreenRoute(EventScreens.filters, entityId: _filters.encode());
    final result = await Navigator.of(context)
        .pushNamed<EventFilters>(route.name, arguments: route);
    if (result != null && mounted) _apply(result);
  }

  Widget _header() => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const EventHeading('Discover events'),
          KoloTextField(
            key: const ValueKey('event-search'),
            label: 'Search events',
            controller: _search,
            hint: 'Event name or description',
            maxLength: 200,
            textInputAction: TextInputAction.search,
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: 4),
          Wrap(
            alignment: WrapAlignment.end,
            spacing: 8,
            runSpacing: 8,
            children: [
              KoloPillButton(label: 'Dates', onPressed: _openFilters),
              KoloPillButton(label: 'Search', onPressed: _submit),
            ],
          ),
          if (!_filters.isEmpty) ...[
            const SizedBox(height: 12),
            KoloInlineState(
              title: 'Filters on',
              message: _filterSummary(_filters),
              icon: Icons.filter_list,
              actionLabel: 'Clear filters',
              onAction: () => _apply(const EventFilters()),
            ),
          ],
          const SizedBox(height: 8),
          KoloListRow(
            title: 'My orders',
            subtitle: 'Ticket orders you have placed',
            onTap: () => openEvents(context, EventScreens.myOrders),
          ),
          KoloListRow(
            title: 'My tickets',
            subtitle: 'Tickets issued to your account',
            onTap: () => openEvents(context, EventScreens.myTickets),
          ),
          KoloListRow(
            title: 'My organizers',
            subtitle: 'Manage the organizer teams you belong to',
            onTap: () => openEvents(context, EventScreens.myOrganizers),
          ),
          const SizedBox(height: 16),
        ],
      );

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.discover,
        catalog: widget.catalog,
        heading: 'Discover events',
        scroll: false,
        child: BusinessPagedList<PublicEvent>(
          key: ValueKey(_filters.encode()),
          fetch: (cursor) =>
              widget.repository.discover(filters: _filters, cursor: cursor),
          header: _header(),
          itemBuilder: (context, event) => EventTile(
              event: event,
              onTap: () =>
                  openEvents(context, EventScreens.detail, entityId: event.id)),
          empty: KoloInlineState(
            title: 'No events to show',
            message: _filters.isEmpty
                ? 'Published events appear here. Check again later.'
                : 'No published events match these filters. Try other words or dates.',
            icon: Icons.event_busy_outlined,
          ),
        ),
      );
}

String _filterSummary(EventFilters filters) => [
      if (filters.query != null) 'Words: ${filters.query}',
      if (filters.from != null) 'From ${dateLabel(filters.from!)}',
      if (filters.to != null) 'Until ${dateLabel(filters.to!)}',
    ].join('. ');

// ---- M-146 Event filters ------------------------------------------------------------------------------------------

/// The filters the service accepts today: words and a date window. Category and county filters are not offered: the
/// service refuses a category filter until events carry one, and the county list is owner policy that the app
/// cannot read.
class EventFiltersScreen extends StatefulWidget {
  const EventFiltersScreen(
      {super.key, required this.catalog, this.encodedFilters, this.now});
  final DesignCatalog catalog;
  final String? encodedFilters;

  /// The current time, for tests.
  final DateTime Function()? now;
  @override
  State<EventFiltersScreen> createState() => _EventFiltersScreenState();
}

class _EventFiltersScreenState extends State<EventFiltersScreen> {
  late final _initial = EventFilters.decode(widget.encodedFilters);
  late DateTime? _from = _initial.from?.toLocal();
  late DateTime? _to = _initial.to?.toLocal();
  String? _error;

  DateTime get _today {
    final now = (widget.now ?? DateTime.now)();
    return DateTime(now.year, now.month, now.day);
  }

  Future<void> _pick({required bool start}) async {
    final today = _today;
    final current = start ? _from : _to;
    final picked = await showDatePicker(
      context: context,
      initialDate: current == null || current.isBefore(today) ? today : current,
      firstDate: today,
      lastDate: DateTime(today.year + 5, 12, 31),
      helpText: start ? 'Events from' : 'Events until',
    );
    if (picked == null || !mounted) return;
    setState(() {
      _error = null;
      if (start) {
        _from = DateTime(picked.year, picked.month, picked.day);
      } else {
        _to = DateTime(picked.year, picked.month, picked.day, 23, 59, 59);
      }
    });
  }

  void _show() {
    if (_from != null && _to != null && _to!.isBefore(_from!)) {
      setState(
          () => _error = 'The end date must be on or after the start date.');
      return;
    }
    Navigator.of(context)
        .pop(EventFilters(query: _initial.query, from: _from, to: _to));
  }

  Widget _dateRow(String label, DateTime? value, bool start) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Row(
          children: [
            Expanded(
              child: EventField(
                  label: label,
                  value: value == null ? 'Any date' : dateLabel(value)),
            ),
            const SizedBox(width: 8),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                KoloPillButton(
                  label: 'Choose',
                  onPressed: () => _pick(start: start),
                ),
                if (value != null)
                  TextButton(
                    onPressed: () => setState(() {
                      _error = null;
                      if (start) {
                        _from = null;
                      } else {
                        _to = null;
                      }
                    }),
                    child: Text('Clear', semanticsLabel: 'Clear $label'),
                  ),
              ],
            ),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.filters,
        catalog: widget.catalog,
        heading: 'Event filters',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _dateRow('From', _from, true),
            _dateRow('Until', _to, false),
            const KoloNote(
              title: 'Date range',
              message:
                  'KoloVibe searches a limited number of days at a time. If a range is too long, choose a shorter one.',
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Semantics(
                  liveRegion: true,
                  child: Text(_error!,
                      style: KoloVibeText.body(13,
                          weight: FontWeight.w600, color: KoloVibeColors.red)),
                ),
              ),
            FilledButton(onPressed: _show, child: const Text('Show events')),
            TextButton(
              onPressed: () => setState(() {
                _from = null;
                _to = null;
                _error = null;
              }),
              child: const Text('Reset dates'),
            ),
          ],
        ),
      );
}

// ---- M-147 Event detail -------------------------------------------------------------------------------------------

class EventDetailScreen extends StatelessWidget {
  const EventDetailScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.eventId});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String eventId;

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.detail,
        catalog: catalog,
        heading: 'Event detail',
        scroll: false,
        child: BusinessLoader<PublicEvent>(
          load: () => repository.event(eventId),
          builder: (context, event, reload) {
            final venue = event.venue;
            final cancelled = event.state == PublicEventState.cancelled;
            return ListView(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
              children: [
                const EventHeading('Event detail'),
                Semantics(
                  header: true,
                  child: Text(event.title,
                      style: KoloVibeText.heading(22, height: 1.2)),
                ),
                const SizedBox(height: 16),
                if (cancelled)
                  const KoloNote(
                    title: 'This event is cancelled',
                    message: 'Tickets are no longer sold for this event.',
                    tone: KoloNoteTone.alert,
                  ),
                if (event.description.isNotEmpty)
                  EventField(label: 'About', value: event.description),
                EventField(
                    label: 'Starts at', value: timeLabel(event.startsAt)),
                EventField(label: 'Ends at', value: timeLabel(event.endsAt)),
                EventField(
                    label: 'Time zone',
                    value:
                        '${event.timezone}. Times are shown in your device time.'),
                if (venue != null) ...[
                  EventField(label: 'Venue', value: venue.name),
                  if (venue.address.isNotEmpty)
                    EventField(label: 'Address', value: venue.address),
                  if (venue.city != null && venue.city!.isNotEmpty)
                    EventField(label: 'City', value: venue.city!),
                  if (venue.county != null)
                    EventField(
                        label: 'County', value: countyLabel(venue.county!)),
                ],
                const SizedBox(height: 8),
                if (!cancelled)
                  FilledButton(
                    key: const ValueKey('event-tickets'),
                    onPressed: () => openEvents(
                        context, EventScreens.ticketTypes,
                        entityId: event.id),
                    child: const Text('See tickets'),
                  ),
              ],
            );
          },
        ),
      );
}

// ---- M-148 Ticket types -------------------------------------------------------------------------------------------

class EventTicketTypesScreen extends StatelessWidget {
  const EventTicketTypesScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.eventId});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String eventId;

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.ticketTypes,
        catalog: catalog,
        heading: 'Ticket types',
        scroll: false,
        child: BusinessPagedList<TicketType>(
          fetch: (cursor) => repository.ticketTypes(eventId, cursor: cursor),
          header: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const EventHeading('Ticket types'),
              FilledButton(
                key: const ValueKey('event-reserve'),
                onPressed: () => openEvents(context, EventScreens.reserve,
                    entityId: eventId),
                child: const Text('Reserve tickets'),
              ),
              const SizedBox(height: 16),
            ],
          ),
          itemBuilder: (context, type) => TicketTypeTile(type: type),
          empty: const KoloInlineState(
            title: 'No ticket types to show',
            message:
                'This event has no tickets on sale yet. Check again later.',
            icon: Icons.confirmation_number_outlined,
          ),
        ),
      );
}

String _salesWindow(TicketType type) {
  final start = type.salesStart, end = type.salesEnd;
  if (start != null && end != null) {
    return 'On sale ${timeLabel(start)} to ${timeLabel(end)}';
  }
  if (start != null) return 'On sale from ${timeLabel(start)}';
  if (end != null) return 'On sale until ${timeLabel(end)}';
  return '';
}

/// One ticket type: name, price, availability and sales window, read as one phrase.
class TicketTypeTile extends StatelessWidget {
  const TicketTypeTile({super.key, required this.type, this.trailing});
  final TicketType type;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final window = _salesWindow(type);
    final details = Semantics(
      container: true,
      label: [
        type.name,
        type.price.label,
        bandLabel(type.band),
        if (window.isNotEmpty) window,
      ].join('. '),
      excludeSemantics: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(type.name,
              style: KoloVibeText.body(16,
                  weight: FontWeight.w700, color: KoloVibeColors.navy)),
          const SizedBox(height: 4),
          Text(type.price.label,
              style: KoloVibeText.body(14,
                  weight: FontWeight.w600, color: KoloVibeColors.navy)),
          const SizedBox(height: 4),
          Text(bandLabel(type.band),
              style: KoloVibeText.body(12,
                  weight: FontWeight.w600,
                  color: type.reservable
                      ? KoloVibeColors.green
                      : KoloVibeColors.muted)),
          if (window.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(window, style: KoloVibeText.body(12)),
          ],
        ],
      ),
    );
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
          color: Colors.white,
          border: Border.all(color: KoloVibeColors.line),
          borderRadius: BorderRadius.circular(KoloVibeRadii.tile)),
      child: trailing == null
          ? details
          : Wrap(
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 12,
              runSpacing: 8,
              children: [details, trailing!],
            ),
    );
  }
}

/// Shown for an Events route while the Events flag is closed or no gateway is configured. No data, no action.
class EventsUnavailableScreen extends StatelessWidget {
  const EventsUnavailableScreen(
      {super.key, required this.route, required this.catalog});
  final ScreenRoute route;
  final DesignCatalog catalog;

  @override
  Widget build(BuildContext context) => EventPage(
        screen: route.screen,
        catalog: catalog,
        heading: 'Events',
        child: const KoloNote(
          title: 'Events are not available',
          message: 'Events and tickets are not available in this version.',
        ),
      );
}
