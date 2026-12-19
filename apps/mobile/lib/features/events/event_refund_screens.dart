import 'package:flutter/material.dart';

import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../../shared/widgets/live_state_view.dart';
import '../business/business_ui.dart';
import 'event_models.dart';
import 'event_screens.dart';
import 'event_ui.dart';
import 'live_events_repository.dart';

/// Buyer refunds (issue 319; DEC-P2-27 O2; DOC-205 p2_post_orders_id_refund_request and p2_get_refunds_id). The
/// service decides ownership, the amount, the platform fee and whether a request is approved at once or reviewed;
/// these screens only show what it answers.

const _expired = ApiFailure(401, 'Sign in again to continue.');

/// Said plainly wherever a buyer asks for money back (O2): a buyer's request keeps the platform fee.
const refundFeeNote = KoloNote(
  title: 'The platform fee is not refunded',
  message:
      'When you ask for a refund, you get back what you paid for the tickets, but not the platform fee. If the organizer cancels the event, you get everything back, including the fee.',
);

const _refundsUnavailable = KoloInlineState(
  title: 'Refunds aren\'t available yet',
  message:
      'You can\'t ask for a refund in the app yet. Your tickets are still valid. If the organizer cancels the event, you are refunded automatically.',
  icon: Icons.schedule,
);

/// A reason code as words: `changed_plans` reads "Changed plans". The codes come from the build or the service.
String reasonLabel(String code) {
  final words = code.replaceAll('_', ' ').trim();
  return words.isEmpty ? code : words[0].toUpperCase() + words.substring(1);
}

String refundStateLabel(RefundState state) => switch (state) {
      RefundState.underReview => 'In review',
      RefundState.approved => 'Approved',
      RefundState.processing => 'Processing',
      RefundState.refunded => 'Refunded',
      RefundState.rejected => 'Not approved',
      RefundState.failed => 'Failed',
    };

String _refundStateMessage(RefundState state) => switch (state) {
      RefundState.underReview =>
        'KoloVibe is reviewing your request. Your tickets cannot be used for entry while it is open.',
      RefundState.approved =>
        'Your refund is approved and waiting to be paid back. The tickets it names can no longer be used.',
      RefundState.processing =>
        'Your refund is being paid back to the way you paid.',
      RefundState.refunded => 'Your refund has been paid back.',
      RefundState.rejected =>
        'This request was not approved. Tickets it named that are still valid can be used.',
      RefundState.failed =>
        'The refund could not be paid back. KoloVibe is checking this order. Contact support if it does not resolve.',
    };

/// The organizer's refund terms in words, or a calm notice when the app cannot show them.
class RefundTermsView extends StatelessWidget {
  const RefundTermsView({super.key, required this.terms});
  final RefundTerms? terms;

  @override
  Widget build(BuildContext context) {
    final value = terms;
    if (value == null) {
      return const EventField(
          label: 'Refund terms',
          value:
              'The organizer\'s refund terms can\'t be shown in the app yet. Your request is checked against them.');
    }
    return switch (value.policy) {
      RefundPolicy.noRefund => const EventField(
          label: 'Refund terms',
          value:
              'The organizer does not offer refunds for this event. You can still ask: KoloVibe reviews every request.'),
      RefundPolicy.refundUntil => EventField(
          label: 'Refund terms',
          value:
              'Refunds are approved at once until ${timeLabel(value.refundUntil!)}. After that, KoloVibe reviews each request.'),
    };
  }
}

// ---- M-155 Request a refund -----------------------------------------------------------------------------------------

typedef _RefundForm = ({
  TicketOrder order,
  RefundTerms? terms,
  List<OwnedTicket> tickets,
  String owner
});

class EventRefundRequestScreen extends StatefulWidget {
  const EventRefundRequestScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.orderId});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String orderId;

  @override
  State<EventRefundRequestScreen> createState() =>
      _EventRefundRequestScreenState();
}

class _EventRefundRequestScreenState extends State<EventRefundRequestScreen> {
  final _attempt = AttemptKey();
  final Set<String> _selected = {};
  String? _reason;
  bool _busy = false, _unavailable = false;
  Object? _error;

  Future<_RefundForm> _load() async {
    final order = await widget.repository.order(widget.orderId);
    RefundTerms? terms;
    try {
      terms = await widget.repository.refundTerms(order.eventId);
    } on ApiFailure catch (error) {
      if (error.status == 401) rethrow;
      // The terms read is not routed yet (issue 319 slice C): show the calm notice instead.
    } on FormatException {
      // A malformed answer is never shown as terms.
    }
    final tickets = (await widget.repository.orderTickets(order.id))
        .where((t) => t.state == OwnedTicketState.issued)
        .toList();
    final owner = widget.repository.account.signedInAccountId;
    if (owner == null) throw _expired;
    _selected.retainAll(tickets.map((t) => t.id));
    return (order: order, terms: terms, tickets: tickets, owner: owner);
  }

  Future<void> _send(_RefundForm form) async {
    final reason = _reason;
    if (_busy || reason == null || _selected.isEmpty) return;
    if (widget.repository.account.signedInAccountId != form.owner) {
      setState(() => _error = _expired);
      return;
    }
    final tickets = _selected.toList()..sort();
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final refund = await widget.repository.requestRefund(
          form.order.id, tickets, reason,
          key: _attempt
              .forContent('${form.order.id}:${tickets.join(',')}:$reason'));
      if (!mounted) return;
      replaceEvents(context, EventScreens.refundStatus, entityId: refund.id);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        if (error is ApiFailure && error.status == 503) {
          _unavailable = true;
        } else {
          _error = error;
        }
      });
    }
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.refundRequest,
        catalog: widget.catalog,
        heading: 'Request a refund',
        scroll: false,
        child: BusinessLoader<_RefundForm>(
          load: _load,
          onSignIn: () => signInForEvents(context, EventScreens.refundRequest,
              entityId: widget.orderId),
          builder: (context, form, reload) {
            if (widget.repository.account.signedInAccountId != form.owner) {
              return LiveStateView.failure(_expired,
                  onSignIn: () => signInForEvents(
                      context, EventScreens.refundRequest,
                      entityId: widget.orderId));
            }
            final reasons = widget.repository.refundReasonCodes;
            final unavailable = _unavailable || reasons.isEmpty;
            return ListView(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
              children: [
                const EventHeading('Request a refund'),
                EventField(
                    label: 'Order', value: orderStateLabel(form.order.state)),
                EventField(label: 'Total paid', value: form.order.total.label),
                RefundTermsView(terms: form.terms),
                refundFeeNote,
                const SizedBox(height: 12),
                if (unavailable)
                  _refundsUnavailable
                else if (form.tickets.isEmpty)
                  const KoloInlineState(
                    title: 'No tickets to refund',
                    message:
                        'Only unused, valid tickets of this order can be refunded.',
                    icon: Icons.confirmation_number_outlined,
                  )
                else ...[
                  Text('Tickets',
                      style: Theme.of(context).textTheme.titleSmall),
                  for (final (index, ticket) in form.tickets.indexed)
                    CheckboxListTile(
                      key: ValueKey('refund-ticket-${ticket.id}'),
                      contentPadding: EdgeInsets.zero,
                      value: _selected.contains(ticket.id),
                      onChanged: _busy
                          ? null
                          : (on) => setState(() => on == true
                              ? _selected.add(ticket.id)
                              : _selected.remove(ticket.id)),
                      title: Text('Ticket ${index + 1}'),
                      subtitle: Text(
                          '${ticket.title} · ${timeLabel(ticket.startsAt)}'),
                    ),
                  const SizedBox(height: 12),
                  Text('Reason', style: Theme.of(context).textTheme.titleSmall),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final code in reasons)
                        ChoiceChip(
                          key: ValueKey('refund-reason-$code'),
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
                    key: const ValueKey('event-refund-send'),
                    onPressed: _busy || _reason == null || _selected.isEmpty
                        ? null
                        : () => _send(form),
                    child: Text(_busy ? 'Working…' : 'Request refund'),
                  ),
                  if (_error != null)
                    EventSendError(
                        error: _error!,
                        returnTo: EventScreens.refundRequest,
                        entityId: widget.orderId),
                ],
              ],
            );
          },
        ),
      );
}

// ---- M-156 Refund status ------------------------------------------------------------------------------------------

class EventRefundStatusScreen extends StatelessWidget {
  const EventRefundStatusScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.refundId});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String refundId;

  Future<({RefundView refund, String owner})> _load() async {
    final refund = await repository.refund(refundId);
    final owner = repository.account.signedInAccountId;
    if (owner == null) throw _expired;
    return (refund: refund, owner: owner);
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.refundStatus,
        catalog: catalog,
        heading: 'Refund status',
        scroll: false,
        child: BusinessLoader<({RefundView refund, String owner})>(
          load: _load,
          onSignIn: () => signInForEvents(context, EventScreens.refundStatus,
              entityId: refundId),
          builder: (context, result, reload) {
            if (repository.account.signedInAccountId != result.owner) {
              return LiveStateView.failure(_expired,
                  onSignIn: () => signInForEvents(
                      context, EventScreens.refundStatus,
                      entityId: refundId));
            }
            final refund = result.refund;
            final cancelled = refund.kind == RefundKind.eventCancellation;
            final count = refund.ticketIds.length;
            return ListView(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
              children: [
                const EventHeading('Refund status'),
                EventField(
                    label: 'Status', value: refundStateLabel(refund.state)),
                KoloNote(
                  title: refundStateLabel(refund.state),
                  message: _refundStateMessage(refund.state),
                  tone: switch (refund.state) {
                    RefundState.refunded => KoloNoteTone.success,
                    RefundState.failed => KoloNoteTone.alert,
                    _ => KoloNoteTone.info,
                  },
                ),
                if (refund.money != null)
                  EventField(label: 'Amount', value: refund.money!.label),
                if (count > 0)
                  EventField(
                      label: 'Tickets',
                      value: count == 1 ? '1 ticket' : '$count tickets'),
                EventField(
                    label: 'Reason',
                    value: cancelled
                        ? 'The event was cancelled'
                        : reasonLabel(refund.reasonCode)),
                EventField(
                    label: 'Requested', value: timeLabel(refund.createdAt)),
                if (cancelled)
                  const KoloNote(
                    title: 'Everything is refunded',
                    message:
                        'The organizer cancelled the event, so you get back everything you paid, including the platform fee.',
                  )
                else
                  refundFeeNote,
                const SizedBox(height: 12),
                OutlinedButton(
                  onPressed: reload,
                  child: const Text('Refresh status'),
                ),
                const SizedBox(height: 8),
                TextButton(
                  onPressed: () => openEvents(context, EventScreens.order,
                      entityId: refund.orderId),
                  child: const Text('View order'),
                ),
              ],
            );
          },
        ),
      );
}
