import 'package:flutter/material.dart';

import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_ui.dart';
import 'event_discovery_screens.dart' show TicketTypeTile;
import 'event_models.dart';
import 'event_screens.dart';
import 'event_ui.dart';
import 'live_events_repository.dart';

/// The words every hold and order screen shows while no payment exists in the app: Finance owns payment
/// (DEC-P2-24), and no client-facing Finance payment endpoint is merged yet.
const _paymentNote = KoloNote(
  title: 'Payment is not available in the app yet',
  message:
      'An order waits for payment while your tickets are held. When the hold ends, an unpaid order expires and the tickets are released.',
);

// ---- M-149 Reserve tickets ----------------------------------------------------------------------------------------

class EventReserveScreen extends StatefulWidget {
  const EventReserveScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.eventId});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String eventId;
  @override
  State<EventReserveScreen> createState() => _EventReserveScreenState();
}

class _EventReserveScreenState extends State<EventReserveScreen> {
  late Future<List<TicketType>> _types =
      widget.repository.allTicketTypes(widget.eventId);
  final Map<String, int> _quantities = {};
  final _attempt = AttemptKey();
  bool _busy = false;
  Object? _error;

  /// The service's engineering bound on one ticket type's inventory; the real per-order and per-account limits are
  /// owner policy that only the service knows, and it answers `order_limit` or `account_limit` when one is passed.
  static const _maxQuantity = 1000000;

  int get _count => _quantities.values.fold(0, (sum, q) => sum + q);

  void _change(TicketType type, int delta) => setState(() {
        _error = null;
        final next = ((_quantities[type.id] ?? 0) + delta)
            .clamp(0, _maxQuantity)
            .toInt();
        if (next == 0) {
          _quantities.remove(type.id);
        } else {
          _quantities[type.id] = next;
        }
      });

  Future<void> _reserve() async {
    if (_busy || _count == 0) return;
    final chosen = Map<String, int>.from(_quantities);
    final ids = chosen.keys.toList()..sort();
    final key =
        _attempt.forContent(ids.map((id) => '$id=${chosen[id]}').join('&'));
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final reservation =
          await widget.repository.reserve(widget.eventId, chosen, key: key);
      if (!mounted) return;
      _attempt.reset();
      replaceEvents(context, EventScreens.reservation,
          entityId: reservation.id);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = error;
      });
    }
  }

  Widget _stepper(TicketType type) {
    final quantity = _quantities[type.id] ?? 0;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        IconButton(
          tooltip: 'Fewer ${type.name}',
          onPressed: _busy || quantity == 0 ? null : () => _change(type, -1),
          icon: const Icon(Icons.remove_circle_outline),
        ),
        Semantics(
          liveRegion: true,
          label: '$quantity ${type.name} selected',
          excludeSemantics: true,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minWidth: 32),
            child: Text('$quantity',
                textAlign: TextAlign.center,
                style: KoloVibeText.body(16,
                    weight: FontWeight.w700, color: KoloVibeColors.navy)),
          ),
        ),
        IconButton(
          tooltip: 'More ${type.name}',
          onPressed:
              _busy || quantity >= _maxQuantity ? null : () => _change(type, 1),
          icon: const Icon(Icons.add_circle_outline),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.reserve,
        catalog: widget.catalog,
        heading: 'Reserve tickets',
        child: FutureBuilder<List<TicketType>>(
          future: _types,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) {
              return const KoloSkeleton(height: 120);
            }
            if (snapshot.hasError) {
              return KoloInlineState(
                title: 'Could not load the tickets',
                message: eventFailureText(snapshot.error!),
                icon: Icons.error_outline,
                actionLabel: 'Try again',
                onAction: () => setState(() {
                  _types = widget.repository.allTicketTypes(widget.eventId);
                }),
              );
            }
            final open = snapshot.data!.where((t) => t.reservable).toList();
            if (open.isEmpty) {
              return const KoloInlineState(
                title: 'No tickets on sale',
                message:
                    'None of this event\'s tickets can be reserved right now. Check again later.',
                icon: Icons.confirmation_number_outlined,
              );
            }
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Semantics(
                  header: true,
                  child:
                      Text('Choose tickets', style: KoloVibeText.heading(18)),
                ),
                const SizedBox(height: 12),
                for (final type in open)
                  TicketTypeTile(type: type, trailing: _stepper(type)),
                Semantics(
                  liveRegion: true,
                  child: Text(
                      _count == 1
                          ? '1 ticket selected'
                          : '$_count tickets selected',
                      style: KoloVibeText.body(14,
                          weight: FontWeight.w600, color: KoloVibeColors.navy)),
                ),
                const SizedBox(height: 12),
                const KoloNote(
                  title: 'Tickets are held for a limited time',
                  message:
                      'Reserving holds these tickets for you. The price and the total come from KoloVibe when you reserve.',
                ),
                FilledButton(
                  key: const ValueKey('event-reserve-submit'),
                  onPressed: _busy || _count == 0 ? null : _reserve,
                  child: Text(_busy ? 'Reserving…' : 'Reserve tickets'),
                ),
                if (_count == 0)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text('Choose at least one ticket.',
                        style: KoloVibeText.body(12)),
                  ),
                if (_error != null)
                  EventSendError(
                      error: _error!,
                      returnTo: EventScreens.reserve,
                      entityId: widget.eventId),
              ],
            );
          },
        ),
      );
}

// ---- M-150 Reservation --------------------------------------------------------------------------------------------

/// One reservation, opened from the hold just made or from an order. The service has no "my reservations" list yet,
/// so this screen shows one hold at a time.
class EventReservationScreen extends StatefulWidget {
  const EventReservationScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.reservationId,
      this.now});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String reservationId;

  /// The current time, for tests.
  final DateTime Function()? now;
  @override
  State<EventReservationScreen> createState() => _EventReservationScreenState();
}

typedef _Hold = ({Reservation reservation, Map<String, String> names});

class _EventReservationScreenState extends State<EventReservationScreen> {
  final _order = AttemptKey();
  final _release = AttemptKey();
  bool _busy = false;
  Object? _error;

  Future<_Hold> _load() async {
    final reservation =
        await widget.repository.reservation(widget.reservationId);
    var names = <String, String>{};
    try {
      final types = await widget.repository.allTicketTypes(reservation.eventId);
      names = {for (final type in types) type.id: type.name};
    } catch (_) {
      // Names are a convenience: a hold whose event is no longer listed still shows its lines and total.
    }
    return (reservation: reservation, names: names);
  }

  Future<void> _placeOrder(Reservation reservation) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final order = await widget.repository.placeOrder(
          reservation.eventId, reservation.id,
          key: _order.forContent(reservation.id));
      if (!mounted) return;
      replaceEvents(context, EventScreens.order, entityId: order.id);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = error;
      });
    }
  }

  Future<void> _releaseHold(
      Reservation reservation, VoidCallback reload) async {
    if (_busy) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Release these tickets?'),
        content: const Text(
            'The tickets go back on sale and your hold ends. You can reserve again if tickets are still available.'),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(context).pop(false),
              child: const Text('Keep them')),
          FilledButton(
              onPressed: () => Navigator.of(context).pop(true),
              child: const Text('Release tickets')),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.repository
          .release(reservation.id, key: _release.forContent(reservation.id));
      if (!mounted) return;
      setState(() => _busy = false);
      reload();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = error;
      });
      // An expired hold is recorded as expired: show its state.
      if (error is ApiFailure && error.code == 'reservation_expired') reload();
    }
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.reservation,
        catalog: widget.catalog,
        heading: 'Your reservation',
        scroll: false,
        child: BusinessLoader<_Hold>(
          load: _load,
          onSignIn: () => signInForEvents(context, EventScreens.reservation,
              entityId: widget.reservationId),
          builder: (context, hold, reload) {
            final reservation = hold.reservation;
            final now = (widget.now ?? DateTime.now)();
            final active = reservation.state == ReservationState.active &&
                reservation.expiresAt.isAfter(now);
            return ListView(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
              children: [
                const EventHeading('Your reservation'),
                EventField(
                    label: 'Status',
                    value:
                        active || reservation.state != ReservationState.active
                            ? reservationStateLabel(reservation.state)
                            : reservationStateLabel(ReservationState.expired)),
                if (reservation.state == ReservationState.active)
                  EventField(
                      label: active ? 'Held until' : 'Hold ended',
                      value: timeLabel(reservation.expiresAt)),
                for (final line in reservation.items)
                  EventField(
                    label: hold.names[line.ticketTypeId] ?? 'Ticket',
                    value: '${line.quantity} × ${line.unitPrice.label} each',
                  ),
                EventField(label: 'Total', value: reservation.total.label),
                _paymentNote,
                if (active) ...[
                  FilledButton(
                    key: const ValueKey('event-place-order'),
                    onPressed: _busy ? null : () => _placeOrder(reservation),
                    child: Text(_busy ? 'Working…' : 'Place order'),
                  ),
                  const SizedBox(height: 8),
                  OutlinedButton(
                    key: const ValueKey('event-release'),
                    onPressed:
                        _busy ? null : () => _releaseHold(reservation, reload),
                    child: const Text('Release tickets'),
                  ),
                ] else
                  FilledButton(
                    onPressed: () => openEvents(
                        context, EventScreens.ticketTypes,
                        entityId: reservation.eventId),
                    child: const Text('See tickets'),
                  ),
                const SizedBox(height: 8),
                TextButton(
                  onPressed: () => openEvents(context, EventScreens.myOrders),
                  child: const Text('My orders'),
                ),
                if (_error != null)
                  EventSendError(
                      error: _error!,
                      returnTo: EventScreens.reservation,
                      entityId: widget.reservationId),
              ],
            );
          },
        ),
      );
}

// ---- M-151 My orders ----------------------------------------------------------------------------------------------

class EventMyOrdersScreen extends StatelessWidget {
  const EventMyOrdersScreen(
      {super.key, required this.repository, required this.catalog});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.myOrders,
        catalog: catalog,
        heading: 'My orders',
        scroll: false,
        child: BusinessPagedList<TicketOrder>(
          fetch: (cursor) => repository.orders(cursor: cursor),
          onSignIn: () => signInForEvents(context, EventScreens.myOrders),
          header: const EventHeading('My orders'),
          itemBuilder: (context, order) => KoloListRow(
            title: order.total.label,
            subtitle:
                '${orderStateLabel(order.state)} · Ordered ${timeLabel(order.createdAt)}',
            onTap: () =>
                openEvents(context, EventScreens.order, entityId: order.id),
          ),
          empty: const KoloInlineState(
            title: 'No orders yet',
            message: 'Ticket orders you place appear here.',
            icon: Icons.receipt_long_outlined,
          ),
        ),
      );
}

// ---- M-152 Order status -------------------------------------------------------------------------------------------

typedef _OrderView = ({TicketOrder order, PublicEvent? event});

class EventOrderScreen extends StatelessWidget {
  const EventOrderScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.orderId});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String orderId;

  Future<_OrderView> _load() async {
    final order = await repository.order(orderId);
    PublicEvent? event;
    try {
      event = await repository.event(order.eventId);
    } catch (_) {
      // The event may no longer be listed; the order is still the buyer's.
    }
    return (order: order, event: event);
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.order,
        catalog: catalog,
        heading: 'Order status',
        scroll: false,
        child: BusinessLoader<_OrderView>(
          load: _load,
          onSignIn: () =>
              signInForEvents(context, EventScreens.order, entityId: orderId),
          builder: (context, view, reload) {
            final order = view.order;
            return ListView(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
              children: [
                const EventHeading('Order status'),
                EventField(
                    label: 'Status', value: orderStateLabel(order.state)),
                EventField(
                    label: 'Event',
                    value: view.event?.title ?? 'No longer listed'),
                EventField(label: 'Total', value: order.total.label),
                EventField(label: 'Ordered', value: timeLabel(order.createdAt)),
                if (order.state == OrderState.pendingPayment) _paymentNote,
                if (order.state == OrderState.exception)
                  const KoloNote(
                    title: 'This order needs attention',
                    message:
                        'KoloVibe is checking this order. Contact support if it does not resolve.',
                    tone: KoloNoteTone.alert,
                  ),
                if (order.state == OrderState.paid ||
                    order.state == OrderState.partiallyRefunded ||
                    order.state == OrderState.refundPending) ...[
                  FilledButton(
                    key: const ValueKey('event-order-refund'),
                    onPressed: () => openEvents(
                        context, EventScreens.refundRequest,
                        entityId: order.id),
                    child: const Text('Request a refund'),
                  ),
                  const SizedBox(height: 8),
                ],
                OutlinedButton(
                  onPressed: () => openEvents(context, EventScreens.reservation,
                      entityId: order.reservationId),
                  child: const Text('View reservation'),
                ),
                if (view.event != null) ...[
                  const SizedBox(height: 8),
                  TextButton(
                    onPressed: () => openEvents(context, EventScreens.detail,
                        entityId: order.eventId),
                    child: const Text('Event detail'),
                  ),
                ],
              ],
            );
          },
        ),
      );
}
