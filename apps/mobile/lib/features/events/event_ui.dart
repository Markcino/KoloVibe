import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_page.dart';
import '../business/business_ui.dart';
import 'event_models.dart';

/// The shared frame of every Events screen, as drawn in the approved Phase 2 frames (M-145 to M-152): an
/// "Events & tickets" app bar with Back, a large screen heading, and the primary navigation. It reuses the Business
/// frame rather than keeping a second copy.
class EventPage extends StatelessWidget {
  const EventPage({
    super.key,
    required this.screen,
    required this.catalog,
    required this.heading,
    required this.child,
    this.scroll = true,
  });
  final int screen;
  final DesignCatalog catalog;
  final String heading;
  final Widget child;

  /// False when [child] manages its own scrolling (lists); the child then shows [EventHeading] itself.
  final bool scroll;

  @override
  Widget build(BuildContext context) => BusinessPage(
        screen: screen,
        catalog: catalog,
        title: 'Events & tickets',
        scroll: scroll,
        child: scroll
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [EventHeading(heading), child],
              )
            : child,
      );
}

class EventHeading extends StatelessWidget {
  const EventHeading(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 16),
        child: KoloHeadline(text),
      );
}

/// Pushes an Events screen. [entityId] carries the event, reservation, order or encoded filters.
void openEvents(BuildContext context, int screen,
    {String? entityId, int? returnTo}) {
  final route = ScreenRoute(screen, entityId: entityId, returnTo: returnTo);
  Navigator.of(context).pushNamed(route.name, arguments: route);
}

/// Replaces the current screen, so Back does not return to a finished form.
void replaceEvents(BuildContext context, int screen, {String? entityId}) {
  final route = ScreenRoute(screen, entityId: entityId);
  Navigator.of(context).pushReplacementNamed(route.name, arguments: route);
}

/// Opens the one sign-in screen (M-004); afterwards the person returns to [returnTo].
void signInForEvents(BuildContext context, int returnTo) =>
    openEvents(context, 4, returnTo: returnTo);

// ---- wording ------------------------------------------------------------------------------------------------------

String _two(int value) => value.toString().padLeft(2, '0');

/// A date and time in the device's time zone, for example "5 Dec 2026, 18:30".
String timeLabel(DateTime when) {
  final local = when.toLocal();
  return '${dateLabel(local)}, ${_two(local.hour)}:${_two(local.minute)}';
}

String eventWhenLabel(PublicEvent event) =>
    '${timeLabel(event.startsAt)} to ${timeLabel(event.endsAt)}';

String bandLabel(AvailabilityBand band) => switch (band) {
      AvailabilityBand.available => 'Available',
      AvailabilityBand.limited => 'Few left',
      AvailabilityBand.soldOut => 'Sold out',
      AvailabilityBand.paused => 'Sales paused',
      AvailabilityBand.notOpen => 'Not on sale now',
    };

String reservationStateLabel(ReservationState state) => switch (state) {
      ReservationState.active => 'Held for you',
      ReservationState.converted => 'Ordered',
      ReservationState.released => 'Released',
      ReservationState.expired => 'Expired',
    };

String orderStateLabel(OrderState state) => switch (state) {
      OrderState.pendingPayment => 'Waiting for payment',
      OrderState.paid => 'Paid',
      OrderState.expired => 'Expired',
      OrderState.cancelled => 'Cancelled',
      OrderState.refundPending => 'Refund pending',
      OrderState.partiallyRefunded => 'Partly refunded',
      OrderState.refunded => 'Refunded',
      OrderState.exception => 'Needs attention',
    };

String venueLabel(EventVenue venue) => [
      venue.name,
      if (venue.city != null && venue.city!.isNotEmpty) venue.city!,
      if (venue.county != null) countyLabel(venue.county!),
    ].join(', ');

/// What a refused or failed Events request says, in words an attendee can act on. Events reason codes get their own
/// sentence; everything else uses the shared wording, which never shows raw service text for server errors.
String eventFailureText(Object error) {
  if (error is ApiFailure) {
    switch (error.code) {
      case 'sold_out':
        return 'Not enough tickets are left. Choose fewer tickets or another type.';
      case 'ticket_type_unavailable':
        return 'One of these ticket types is no longer on sale.';
      case 'order_limit':
        return 'That is more tickets than one order allows. Choose fewer tickets.';
      case 'account_limit':
        return 'You already hold the most tickets one account can hold for this event.';
      case 'currency_mismatch':
        return 'Tickets priced in different currencies must be reserved separately.';
      case 'reservation_expired':
        return 'Your hold on these tickets has ended. Reserve them again.';
      case 'order_exists':
        return 'This reservation already has an order.';
      case 'order_pending':
        return 'An order is waiting on these tickets, so they cannot be released here.';
      case 'free_order_unsupported':
        return 'Free tickets cannot be ordered in the app yet.';
      case 'fee_exceeds_price':
        return 'This order cannot be placed. Choose different tickets.';
      case 'date_range_invalid':
        return 'Choose a shorter date range, with the start before the end.';
      case 'field_not_supported':
        return 'That filter is not available yet.';
      case 'policy_unavailable':
        return 'Ticket sales are not available right now. Try again later.';
      case 'state_conflict':
        return 'This has changed since you opened it. Go back and try again.';
    }
  }
  return failureText(error);
}

// ---- shared pieces ------------------------------------------------------------------------------------------------

/// One event in a list: title, time and place. Plain text only; one accessible button.
class EventTile extends StatelessWidget {
  const EventTile({super.key, required this.event, required this.onTap});
  final PublicEvent event;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final venue = event.venue;
    final cancelled = event.state == PublicEventState.cancelled;
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Semantics(
        button: true,
        label: [
          event.title,
          if (cancelled) 'Cancelled',
          eventWhenLabel(event),
          if (venue != null) venueLabel(venue),
        ].join('. '),
        excludeSemantics: true,
        child: Material(
          color: Colors.white,
          shape: RoundedRectangleBorder(
              side: const BorderSide(color: KoloVibeColors.line),
              borderRadius: BorderRadius.circular(KoloVibeRadii.tile)),
          child: InkWell(
            borderRadius: BorderRadius.circular(KoloVibeRadii.tile),
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(event.title,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: KoloVibeText.body(16,
                          weight: FontWeight.w700, color: KoloVibeColors.navy)),
                  if (cancelled) ...[
                    const SizedBox(height: 6),
                    const KoloBadge('Cancelled'),
                  ],
                  const SizedBox(height: 4),
                  Text(timeLabel(event.startsAt),
                      style: KoloVibeText.body(13,
                          weight: FontWeight.w600, color: KoloVibeColors.navy)),
                  if (venue != null) ...[
                    const SizedBox(height: 2),
                    Text(venueLabel(venue), style: KoloVibeText.body(13)),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A labelled value, as the approved detail frames draw them: a bold label over muted text, read as one phrase.
class EventField extends StatelessWidget {
  const EventField({super.key, required this.label, required this.value});
  final String label, value;
  @override
  Widget build(BuildContext context) => Semantics(
        container: true,
        label: '$label: $value',
        excludeSemantics: true,
        child: Padding(
          padding: const EdgeInsets.only(bottom: 18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label,
                  style: KoloVibeText.body(15,
                      weight: FontWeight.w700, color: KoloVibeColors.navy)),
              const SizedBox(height: 4),
              Text(value, style: KoloVibeText.body(14, height: 1.4)),
            ],
          ),
        ),
      );
}

/// A send failure shown in place, with Sign in when the session has ended.
class EventSendError extends StatelessWidget {
  const EventSendError(
      {super.key, required this.error, required this.returnTo});
  final Object error;
  final int returnTo;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: KoloInlineState(
          title: 'Not done',
          message: eventFailureText(error),
          icon: Icons.error_outline,
          actionLabel: needsSignIn(error) ? 'Sign in' : null,
          onAction: needsSignIn(error)
              ? () => signInForEvents(context, returnTo)
              : null,
        ),
      );
}
