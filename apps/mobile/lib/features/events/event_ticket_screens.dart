import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/platform/secure_window.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../../shared/widgets/live_state_view.dart';
import '../business/business_ui.dart';
import 'event_models.dart';
import 'event_screens.dart';
import 'event_ui.dart';
import 'live_events_repository.dart';

String _ticketState(OwnedTicketState state) => switch (state) {
      OwnedTicketState.issued => 'Issued',
      OwnedTicketState.admitted => 'Admitted',
      OwnedTicketState.revoked => 'Revoked',
      OwnedTicketState.refunded => 'Refunded',
    };

const _expired = ApiFailure(401, 'Sign in again to continue.');

/// M-153: tickets issued to the signed-in buyer, as provided by the owner-only Events API.
class EventMyTicketsScreen extends StatefulWidget {
  const EventMyTicketsScreen(
      {super.key, required this.repository, required this.catalog});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;

  @override
  State<EventMyTicketsScreen> createState() => _EventMyTicketsScreenState();
}

class _EventMyTicketsScreenState extends State<EventMyTicketsScreen> {
  final List<OwnedTicket> _items = [];
  String? _cursor, _owner;
  Object? _error;
  bool _loading = true, _moreFailed = false;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool more = false}) async {
    final generation = ++_generation;
    if (more &&
        (_owner == null ||
            widget.repository.account.signedInAccountId != _owner)) {
      setState(() {
        _items.clear();
        _cursor = null;
        _owner = null;
        _loading = false;
        _error = _expired;
      });
      return;
    }
    setState(() {
      _loading = true;
      _moreFailed = false;
      _error = null;
      if (!more) {
        _items.clear();
        _cursor = null;
        _owner = null;
      }
    });
    try {
      final page =
          await widget.repository.tickets(cursor: more ? _cursor : null);
      if (!mounted || generation != _generation) return;
      final owner = widget.repository.account.signedInAccountId;
      if (owner == null || (more && owner != _owner)) throw _expired;
      setState(() {
        _owner = owner;
        _items.addAll(page.items);
        _cursor = page.nextCursor;
        _loading = false;
      });
    } catch (error) {
      if (!mounted || generation != _generation) return;
      setState(() {
        _loading = false;
        if (error is ApiFailure && error.status == 401) {
          _items.clear();
          _cursor = null;
          _owner = null;
          _error = error;
        } else if (more) {
          _moreFailed = true;
        } else {
          _error = error;
        }
      });
    }
  }

  Future<void> _open(OwnedTicket ticket) async {
    if (widget.repository.account.signedInAccountId != _owner) {
      await _load();
      return;
    }
    final route = ScreenRoute(EventScreens.ticket, entityId: ticket.id);
    await Navigator.of(context).pushNamed(route.name, arguments: route);
    if (mounted) await _load();
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.myTickets,
        catalog: widget.catalog,
        heading: 'My tickets',
        scroll: false,
        child: _loading && _items.isEmpty
            ? const LiveStateView.loading()
            : _error != null
                ? LiveStateView.failure(_error!,
                    onRetry: _load, onSignIn: () => openEvents(context, 4))
                : ListView(
                    padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
                    children: [
                      const EventHeading('My tickets'),
                      if (_items.isEmpty)
                        const KoloInlineState(
                          title: 'No tickets yet',
                          message:
                              'Tickets issued to your account appear here.',
                          icon: Icons.confirmation_number_outlined,
                        ),
                      for (final ticket in _items)
                        Semantics(
                          button: true,
                          label:
                              '${ticket.title}. ${timeLabel(ticket.startsAt)}. ${_ticketState(ticket.state)}',
                          onTap: () => _open(ticket),
                          excludeSemantics: true,
                          child: KoloListRow(
                            title: ticket.title,
                            subtitle:
                                '${timeLabel(ticket.startsAt)} · ${_ticketState(ticket.state)}',
                            onTap: () => _open(ticket),
                          ),
                        ),
                      if (_moreFailed)
                        KoloInlineState(
                          title: 'Could not load more',
                          message: 'Check your connection, then try again.',
                          icon: Icons.error_outline,
                          actionLabel: 'Try again',
                          onAction: () => _load(more: true),
                        )
                      else if (_cursor != null)
                        _loading
                            ? const Center(child: CircularProgressIndicator())
                            : TextButton(
                                onPressed: () => _load(more: true),
                                child: const Text('Show more'),
                              ),
                    ],
                  ),
      );
}

/// M-154 partial: owner-only ticket information and "Get a new code" (credential reissue, issue 320). This screen
/// neither requests nor displays a QR credential, so nothing is cached: a reissue answers the ticket, never the code.
class EventOwnedTicketScreen extends StatefulWidget {
  const EventOwnedTicketScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.ticketId});
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String ticketId;

  @override
  State<EventOwnedTicketScreen> createState() => _EventOwnedTicketScreenState();
}

class _EventOwnedTicketScreenState extends State<EventOwnedTicketScreen> {
  final _reissue = AttemptKey();
  bool _busy = false, _reissued = false;
  Object? _error;

  Future<({OwnedTicket ticket, String owner})> _load() async {
    final ticket = await widget.repository.ticket(widget.ticketId);
    final owner = widget.repository.account.signedInAccountId;
    if (owner == null) throw _expired;
    return (ticket: ticket, owner: owner);
  }

  Future<void> _getNewCode(
      OwnedTicket ticket, String owner, VoidCallback reload) async {
    if (_busy) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Get a new code?'),
        content: const Text(
            'Your current ticket code stops working at once, including any copy or screenshot of it. Use this if someone else may have your code.'),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(context).pop(false),
              child: const Text('Keep current code')),
          FilledButton(
              key: const ValueKey('event-reissue-confirm'),
              onPressed: () => Navigator.of(context).pop(true),
              child: const Text('Get a new code')),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    if (widget.repository.account.signedInAccountId != owner) {
      setState(() => _error = _expired);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _reissued = false;
    });
    try {
      await widget.repository.reissueCredential(ticket.id, ticket.version,
          key: _reissue.forContent('${ticket.id}:${ticket.version}'));
      if (!mounted) return;
      _reissue.reset();
      setState(() {
        _busy = false;
        _reissued = true;
      });
      reload();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = error;
      });
      // A stale version or a ticket that changed: show what the ticket is now.
      if (error is ApiFailure && error.status == 409) {
        _reissue.reset();
        reload();
      }
    }
  }

  String _reissueFailure(Object error) {
    if (error is ApiFailure &&
        error.status == 409 &&
        error.code != 'ticket_not_valid') {
      return 'This ticket changed since you opened it, so it has been refreshed. Try again if you still need a new code.';
    }
    if (error is ApiFailure && error.status == 503) {
      return 'New ticket codes are not available right now. Try again later.';
    }
    return eventFailureText(error);
  }

  // Audit MB-10: the ticket code stays out of screenshots, recordings and the app switcher.
  @override
  Widget build(BuildContext context) => SecureWindowScope(child: _page(context));

  Widget _page(BuildContext context) => EventPage(
        screen: EventScreens.ticket,
        catalog: widget.catalog,
        heading: 'Ticket detail',
        scroll: false,
        child: BusinessLoader<({OwnedTicket ticket, String owner})>(
          load: _load,
          onSignIn: () => signInForEvents(context, EventScreens.ticket,
              entityId: widget.ticketId),
          builder: (context, result, reload) {
            if (widget.repository.account.signedInAccountId != result.owner) {
              return LiveStateView.failure(_expired,
                  onSignIn: () => signInForEvents(context, EventScreens.ticket,
                      entityId: widget.ticketId));
            }
            final ticket = result.ticket;
            final issued = ticket.state == OwnedTicketState.issued;
            final error = _error;
            return ListView(
              padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
              children: [
                const EventHeading('Ticket detail'),
                EventField(label: 'Event', value: ticket.title),
                EventField(label: 'Starts', value: timeLabel(ticket.startsAt)),
                EventField(label: 'Status', value: _ticketState(ticket.state)),
                const KoloInlineState(
                  title: 'QR credential unavailable',
                  message: 'The app cannot show a ticket QR code yet.',
                  icon: Icons.qr_code_2,
                ),
                if (_reissued)
                  const KoloNote(
                    title: 'New code ready',
                    message:
                        'Your earlier ticket codes no longer work. Only the new code admits you.',
                    tone: KoloNoteTone.success,
                  ),
                if (issued) ...[
                  const SizedBox(height: 12),
                  Semantics(
                    hint: 'Your current ticket code stops working',
                    child: OutlinedButton(
                      key: const ValueKey('event-reissue'),
                      onPressed: _busy
                          ? null
                          : () => _getNewCode(ticket, result.owner, reload),
                      child: Text(_busy ? 'Working…' : 'Get a new code'),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextButton(
                    key: const ValueKey('event-ticket-refund'),
                    onPressed: () => openEvents(
                        context, EventScreens.refundRequest,
                        entityId: ticket.orderId),
                    child: const Text('Request a refund'),
                  ),
                ],
                if (error != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: KoloInlineState(
                      title: 'Not done',
                      message: _reissueFailure(error),
                      icon: Icons.error_outline,
                      actionLabel: needsSignIn(error) ? 'Sign in' : null,
                      onAction: needsSignIn(error)
                          ? () => signInForEvents(context, EventScreens.ticket,
                              entityId: widget.ticketId)
                          : null,
                    ),
                  ),
              ],
            );
          },
        ),
      );
}
