import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../../shared/widgets/live_state_view.dart';
import '../business/live_business_repository.dart';
import '../business/business_ui.dart';
import '../settings/live_settings_repository.dart';
import 'live_notifications_repository.dart';
import 'notification_models.dart';
import 'notification_screens.dart';
import 'notification_ui.dart';

/// M-420 Notifications inbox, with its empty and offline states (M-421). The signed-in account's own notices, newest
/// first, page by page. Opening a notice marks it read and leads to its target when the app has a screen for it.
class NotificationInboxScreen extends StatefulWidget {
  const NotificationInboxScreen({
    super.key,
    required this.repository,
    required this.catalog,
    this.events = false,
  });
  final LiveNotificationsRepository repository;
  final DesignCatalog catalog;

  /// Whether Events screens are open, so event and order notices can lead there.
  final bool events;

  @override
  State<NotificationInboxScreen> createState() =>
      _NotificationInboxScreenState();
}

class _NotificationInboxScreenState extends State<NotificationInboxScreen> {
  final List<AppNotification> _items = [];
  String? _cursor;
  int? _unread;
  Object? _error, _sendError;
  bool _loading = true, _moreFailed = false, _unreadOnly = false;
  final Set<String> _busy = {};
  bool _markingAll = false;

  /// One idempotency key per notice and action, reused when the same action is retried.
  final Map<String, String> _keys = {};
  final _readAllKey = AttemptKey();
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  String _key(String action, String id) =>
      _keys.putIfAbsent('$action:$id', LiveBusinessRepository.newKey);

  void _expire(Object error) {
    _generation++;
    setState(() {
      _items.clear();
      _cursor = null;
      _unread = null;
      _loading = false;
      _moreFailed = false;
      _sendError = null;
      _error = error;
    });
  }

  Future<void> _load({bool more = false}) async {
    final generation = more ? _generation : ++_generation;
    setState(() {
      _loading = true;
      _moreFailed = false;
      if (!more) {
        _error = null;
        _sendError = null;
        _items.clear();
        _cursor = null;
      }
    });
    try {
      final page = await widget.repository
          .inbox(cursor: more ? _cursor : null, unreadOnly: _unreadOnly);
      if (!mounted || generation != _generation) return;
      setState(() {
        _items.addAll(page.items);
        _cursor = page.nextCursor;
        _loading = false;
      });
      if (!more) _loadCount(generation);
    } catch (error) {
      if (!mounted || generation != _generation) return;
      if (needsSignIn(error)) {
        _expire(error);
        return;
      }
      setState(() {
        _loading = false;
        if (more) {
          _moreFailed = true;
        } else {
          _error = error;
        }
      });
    }
  }

  /// The unread count is a convenience: if it cannot be read the inbox still works without it.
  Future<void> _loadCount([int? generation]) async {
    final requestGeneration = generation ?? _generation;
    try {
      final count = await widget.repository.unreadCount();
      if (!mounted || requestGeneration != _generation) {
        return;
      }
      setState(() => _unread = count);
    } catch (error) {
      if (!mounted || requestGeneration != _generation) return;
      if (needsSignIn(error)) {
        _expire(error);
      } else {
        setState(() => _unread = null);
      }
    }
  }

  void _replace(AppNotification notice) {
    final index = _items.indexWhere((item) => item.id == notice.id);
    if (index >= 0) _items[index] = notice;
  }

  Future<void> _open(AppNotification notice) async {
    if (_busy.contains(notice.id)) return;
    final generation = _generation;
    final destination = destinationFor(notice.target, events: widget.events);
    if (notice.unread) {
      setState(() {
        _busy.add(notice.id);
        _sendError = null;
      });
      try {
        final readAt = await widget.repository
            .markRead(notice.id, key: _key('read', notice.id));
        if (!mounted || generation != _generation) return;
        setState(() {
          _replace(notice.read(readAt));
          if (_unread != null && _unread! > 0) _unread = _unread! - 1;
          if (_unreadOnly) _items.removeWhere((item) => item.id == notice.id);
        });
      } catch (error) {
        if (!mounted || generation != _generation) return;
        if (needsSignIn(error)) {
          _expire(error);
          return;
        }
        setState(() => _sendError = error);
      } finally {
        if (mounted) setState(() => _busy.remove(notice.id));
      }
    }
    if (!mounted || generation != _generation) return;
    var target = destination;
    if (notice.target?.type == 'privacy_request') {
      try {
        final receipts = await LiveSettingsRepository(widget.repository.account)
            .privacyRequests();
        if (!mounted || generation != _generation) return;
        final matches =
            receipts.where((receipt) => receipt.id == notice.target!.id);
        if (matches.isEmpty) {
          notify('This privacy request is no longer available.');
          return;
        }
        final receipt = matches.first;
        target = ScreenRoute(receipt.kind == 'deletion' ? 93 : 94,
            entityId: receipt.id);
      } catch (error) {
        if (!mounted || generation != _generation) return;
        if (needsSignIn(error)) {
          _expire(error);
        } else {
          setState(() => _sendError = error);
        }
        return;
      }
    }
    if (target == null) return;
    Navigator.of(context).pushNamed(target.name, arguments: target);
  }

  Future<void> _remove(AppNotification notice) async {
    if (_busy.contains(notice.id)) return;
    final generation = _generation;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        key: const ValueKey('remove-dialog'),
        title: const Text('Remove this notice?'),
        content: const Text(
            'It will no longer appear in your inbox. This does not change anything else on your account.'),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(dialog).pop(false),
              child: const Text('Keep')),
          FilledButton(
              key: const ValueKey('remove-confirm'),
              onPressed: () => Navigator.of(dialog).pop(true),
              child: const Text('Remove')),
        ],
      ),
    );
    if (confirmed != true || !mounted || generation != _generation) return;
    setState(() {
      _busy.add(notice.id);
      _sendError = null;
    });
    try {
      await widget.repository.remove(notice.id, key: _key('remove', notice.id));
      if (!mounted || generation != _generation) return;
      setState(() {
        _items.removeWhere((item) => item.id == notice.id);
        if (notice.unread && _unread != null && _unread! > 0) {
          _unread = _unread! - 1;
        }
      });
      notify('Notice removed.');
    } catch (error) {
      if (mounted && generation == _generation) {
        if (needsSignIn(error)) {
          _expire(error);
        } else {
          setState(() => _sendError = error);
        }
      }
    } finally {
      if (mounted) setState(() => _busy.remove(notice.id));
    }
  }

  Future<void> _markAll() async {
    if (_markingAll || _items.isEmpty) return;
    final generation = _generation;
    final newest = _items.first;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        key: const ValueKey('read-all-dialog'),
        title: const Text('Mark all as read?'),
        content: const Text(
            'Every notice up to the newest one shown here will be marked read. Notices that arrive later stay unread.'),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(dialog).pop(false),
              child: const Text('Cancel')),
          FilledButton(
              key: const ValueKey('read-all-confirm'),
              onPressed: () => Navigator.of(dialog).pop(true),
              child: const Text('Mark all as read')),
        ],
      ),
    );
    if (confirmed != true || !mounted || generation != _generation) return;
    setState(() {
      _markingAll = true;
      _sendError = null;
    });
    try {
      final result = await widget.repository.markAllRead(newest.createdAtText,
          key: _readAllKey.forContent(newest.createdAtText));
      _readAllKey.reset();
      if (!mounted || generation != _generation) return;
      setState(() {
        for (final item in List.of(_items)) {
          if (item.unread && !item.createdAt.isAfter(result.through)) {
            _replace(item.read(result.readAt));
          }
        }
        if (_unreadOnly) _items.removeWhere((item) => !item.unread);
      });
      notify(result.updated == 1
          ? '1 notice marked read.'
          : '${result.updated} notices marked read.');
      _loadCount();
    } catch (error) {
      if (mounted && generation == _generation) {
        if (needsSignIn(error)) {
          _expire(error);
        } else {
          setState(() => _sendError = error);
        }
      }
    } finally {
      if (mounted) setState(() => _markingAll = false);
    }
  }

  void notify(String message) => ScaffoldMessenger.of(context)
      .showSnackBar(SnackBar(content: Text(message)));

  void _setUnreadOnly(bool value) {
    if (_unreadOnly == value) return;
    _unreadOnly = value;
    _load();
  }

  void _signIn() => signInForNotifications(context, NotificationScreens.inbox);

  Widget _header() {
    final anyUnread = (_unread ?? 0) > 0 || _items.any((item) => item.unread);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const NotificationHeading('Your inbox'),
        if (_unread != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Semantics(
              liveRegion: true,
              child: Text(unreadLabel(_unread!),
                  key: const ValueKey('unread-count')),
            ),
          ),
        Wrap(spacing: 8, runSpacing: 8, children: [
          FilterChip(
            key: const ValueKey('unread-only'),
            label: const Text('Unread only'),
            selected: _unreadOnly,
            onSelected: _loading ? null : _setUnreadOnly,
          ),
          OutlinedButton(
            key: const ValueKey('mark-all-read'),
            onPressed: anyUnread && !_markingAll && _items.isNotEmpty
                ? _markAll
                : null,
            child: const Text('Mark all as read'),
          ),
        ]),
        const SizedBox(height: 12),
        if (_sendError != null)
          NotificationSendError(
              error: _sendError!, returnTo: NotificationScreens.inbox),
      ],
    );
  }

  Widget _footer() => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const SizedBox(height: 8),
          KoloListRow(
            key: const ValueKey('open-preferences'),
            title: 'Notification choices',
            subtitle: 'Choose how each kind of notice reaches you',
            onTap: () =>
                openNotifications(context, NotificationScreens.preferences),
          ),
          KoloListRow(
            key: const ValueKey('open-quiet-hours'),
            title: 'Quiet hours',
            subtitle: 'Hold back activity push notices at night',
            divider: false,
            onTap: () =>
                openNotifications(context, NotificationScreens.quietHours),
          ),
        ],
      );

  @override
  Widget build(BuildContext context) {
    final Widget body;
    if (_items.isEmpty && _loading) {
      body = const LiveStateView.loading();
    } else if (_items.isEmpty && _error != null) {
      body = ListView(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
          children: [
            const NotificationHeading('Your inbox'),
            LiveStateView.failure(_error!, onRetry: _load, onSignIn: _signIn),
          ]);
    } else {
      body = RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
          children: [
            _header(),
            if (_items.isEmpty)
              KoloInlineState(
                key: const ValueKey('inbox-empty'),
                title:
                    _unreadOnly ? 'No unread notices' : 'You are all caught up',
                message: _unreadOnly
                    ? 'Every notice in your inbox has been read.'
                    : 'New notices appear here. Security and account notices stay here even when push is off.',
                icon: Icons.notifications_none,
              ),
            for (final notice in _items)
              NotificationTile(
                key: ValueKey('notice-${notice.id}'),
                notice: notice,
                opens: destinationFor(notice.target, events: widget.events) !=
                        null ||
                    notice.target?.type == 'privacy_request',
                onTap: _busy.contains(notice.id) ||
                        (!notice.unread &&
                            destinationFor(notice.target,
                                    events: widget.events) ==
                                null &&
                            notice.target?.type != 'privacy_request')
                    ? null
                    : () => _open(notice),
                onRemove:
                    _busy.contains(notice.id) ? null : () => _remove(notice),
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
              Padding(
                padding: const EdgeInsets.only(top: 4, bottom: 8),
                child: Align(
                  child: _loading
                      ? const SizedBox(
                          width: 24,
                          height: 24,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : KoloPillButton(
                          label: 'Show more',
                          onPressed: () => _load(more: true)),
                ),
              ),
            _footer(),
          ],
        ),
      );
    }
    return NotificationPage(
      screen: NotificationScreens.inbox,
      catalog: widget.catalog,
      child: body,
    );
  }
}
