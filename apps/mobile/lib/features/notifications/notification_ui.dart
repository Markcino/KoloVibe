import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_page.dart';
import '../business/business_ui.dart';
import '../events/event_screens.dart';
import '../events/event_ui.dart' show timeLabel;
import 'notification_models.dart';

/// The shared frame of every Notifications screen, as drawn in the approved frames (M-420 to M-425): an app bar with
/// Back and the screen title, a large heading, and the primary navigation. It reuses the Business frame rather than
/// keeping another copy.
class NotificationPage extends StatelessWidget {
  const NotificationPage({
    super.key,
    required this.screen,
    required this.catalog,
    required this.child,
    this.heading,
    this.title = 'Notifications',
  });
  final int screen;
  final DesignCatalog catalog;
  final String title;

  /// Shown above [child] in a scrolling body. Null when [child] scrolls itself and shows its own heading.
  final String? heading;
  final Widget child;

  @override
  Widget build(BuildContext context) => BusinessPage(
        screen: screen,
        catalog: catalog,
        title: title,
        scroll: heading != null,
        child: heading == null
            ? child
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [NotificationHeading(heading!), child],
              ),
      );
}

class NotificationHeading extends StatelessWidget {
  const NotificationHeading(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 16),
        child: KoloHeadline(text),
      );
}

void openNotifications(BuildContext context, int screen, {int? returnTo}) {
  final route = ScreenRoute(screen, returnTo: returnTo);
  Navigator.of(context).pushNamed(route.name, arguments: route);
}

/// Opens the one sign-in screen (M-004); afterwards the person returns to [returnTo].
void signInForNotifications(BuildContext context, int returnTo) =>
    openNotifications(context, 4, returnTo: returnTo);

// ---- wording ------------------------------------------------------------------------------------------------------

String categoryLabel(NotificationCategory category) => switch (category) {
      NotificationCategory.security => 'Security',
      NotificationCategory.accountSafety => 'Account and safety',
      NotificationCategory.activity => 'Activity',
      NotificationCategory.transactional => 'Orders and earnings',
      NotificationCategory.marketing => 'News from KoloVibe',
    };

/// What each category covers, from the FP-NT template registry.
String categoryDescription(NotificationCategory category) => switch (category) {
      NotificationCategory.security => 'Security changes on your account.',
      NotificationCategory.accountSafety =>
        'Moderation decisions, your creator account and your privacy requests.',
      NotificationCategory.activity =>
        'New followers, comments, your videos and your businesses.',
      NotificationCategory.transactional =>
        'Events and tickets, earnings and campaigns.',
      NotificationCategory.marketing => 'KoloVibe does not send these.',
    };

String channelLabel(NotificationChannel channel) => switch (channel) {
      NotificationChannel.inbox => 'Inbox',
      NotificationChannel.push => 'Push',
      NotificationChannel.email => 'Email',
    };

/// The category a template key belongs to, from the FP-NT template registry; for the label on a notice only.
NotificationCategory categoryOfKey(String key) => switch (key) {
      'NT-SEC' => NotificationCategory.security,
      'NT-MOD-OUTCOME' ||
      'NT-CR-MEASURE' ||
      'NT-PV-REQUEST' =>
        NotificationCategory.accountSafety,
      'NT-EV' || 'NT-FN' || 'NT-AD' => NotificationCategory.transactional,
      'NT-MKT' => NotificationCategory.marketing,
      _ => NotificationCategory.activity,
    };

String unreadLabel(int count) => switch (count) {
      0 => 'No unread notices',
      1 => '1 unread notice',
      _ => '$count unread notices',
    };

/// What a refused or failed Notifications request says, in words a person can act on. Notification reason codes get
/// their own sentence; everything else uses the shared wording, which never shows raw service text for server errors.
String notificationFailureText(Object error) {
  if (error is ApiFailure) {
    switch (error.code) {
      case 'mandatory_channel':
        return 'Required security and account notices cannot be turned off.';
      case 'marketing_unavailable':
        return 'KoloVibe does not send marketing notifications.';
      case 'invalid_quiet_hours':
        return 'Check the time zone and times. The start and end must be different.';
      case 'invalid_preferences':
        return 'Check your choices and try again.';
      case 'version_conflict':
        return 'Your choices were changed somewhere else. The latest choices are shown; make your change again.';
      case 'idempotency_conflict':
        return 'This was already sent with different details. Go back and try again.';
    }
  }
  return failureText(error);
}

/// Where a notice leads in the app, or null when there is no screen for it yet. The destination screen reads the
/// target through its own API, so the server still decides what may be shown (NT-R-009). [events] is false while
/// the Events flag is closed.
ScreenRoute? destinationFor(NotificationTarget? target,
    {required bool events}) {
  if (target == null) return null;
  return switch (target.type) {
    'video' => ScreenRoute(25, entityId: target.id),
    'creator' => ScreenRoute(26, entityId: target.id),
    'event' when events =>
      ScreenRoute(EventScreens.detail, entityId: target.id),
    'order' when events => ScreenRoute(EventScreens.order, entityId: target.id),
    'account_security' => const ScreenRoute(85),
    _ => null,
  };
}

// ---- shared pieces ------------------------------------------------------------------------------------------------

/// One notice in the inbox: title, category and time, and whether it is new. One accessible button, plus a labelled
/// Remove control.
class NotificationTile extends StatelessWidget {
  const NotificationTile({
    super.key,
    required this.notice,
    required this.opens,
    required this.onTap,
    required this.onRemove,
  });
  final AppNotification notice;

  /// Whether tapping leads to another screen.
  final bool opens;
  final VoidCallback? onTap;
  final VoidCallback? onRemove;

  @override
  Widget build(BuildContext context) {
    final category = categoryLabel(categoryOfKey(notice.key));
    final title = notice.title.isEmpty ? 'Notice' : notice.title;
    final actionable = notice.unread || opens;
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Material(
        color: notice.unread ? Colors.white : KoloVibeColors.lavender,
        shape: RoundedRectangleBorder(
            side: const BorderSide(color: KoloVibeColors.line),
            borderRadius: BorderRadius.circular(KoloVibeRadii.tile)),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Semantics(
                button: actionable,
                enabled: actionable ? onTap != null : null,
                onTap: onTap,
                hint: notice.unread
                    ? (opens ? 'Mark read and open' : 'Mark read')
                    : (opens ? 'Open' : null),
                label: [
                  if (notice.unread) 'Unread',
                  title,
                  category,
                  timeLabel(notice.createdAt),
                ].join('. '),
                excludeSemantics: true,
                child: InkWell(
                  borderRadius: BorderRadius.circular(KoloVibeRadii.tile),
                  onTap: onTap,
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(16, 14, 4, 14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (notice.unread) ...[
                          const KoloBadge('New', filled: true),
                          const SizedBox(height: 6),
                        ],
                        Text(title,
                            style: KoloVibeText.body(15,
                                weight: notice.unread
                                    ? FontWeight.w700
                                    : FontWeight.w500,
                                color: KoloVibeColors.navy)),
                        const SizedBox(height: 4),
                        Text('$category · ${timeLabel(notice.createdAt)}',
                            style: KoloVibeText.body(13)),
                        if (opens) ...[
                          const SizedBox(height: 4),
                          Text('Open',
                              style: KoloVibeText.body(13,
                                  weight: FontWeight.w600,
                                  color: KoloVibeColors.red)),
                        ] else if (notice.unread) ...[
                          const SizedBox(height: 4),
                          Text('Mark as read',
                              style: KoloVibeText.body(13,
                                  weight: FontWeight.w600,
                                  color: KoloVibeColors.red)),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
            ),
            IconButton(
              key: ValueKey('remove-${notice.id}'),
              tooltip: 'Remove notice',
              constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
              icon:
                  const Icon(Icons.delete_outline, color: KoloVibeColors.navy),
              onPressed: onRemove,
            ),
          ],
        ),
      ),
    );
  }
}

/// A send failure shown in place, with Sign in when the session has ended.
class NotificationSendError extends StatelessWidget {
  const NotificationSendError(
      {super.key, required this.error, required this.returnTo});
  final Object error;
  final int returnTo;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: KoloInlineState(
          title: 'Not done',
          message: notificationFailureText(error),
          icon: Icons.error_outline,
          actionLabel: needsSignIn(error) ? 'Sign in' : null,
          onAction: needsSignIn(error)
              ? () => signInForNotifications(context, returnTo)
              : null,
        ),
      );
}

/// Shown for every Notifications route while the flag is closed, and for the push screens that wait for NT-D1.
class NotificationsUnavailableScreen extends StatelessWidget {
  const NotificationsUnavailableScreen({
    super.key,
    required this.route,
    required this.catalog,
    this.title = 'Notifications are not available',
    this.message = 'The notification inbox is not available in this version.',
  });
  final ScreenRoute route;
  final DesignCatalog catalog;
  final String title, message;

  /// M-423 and M-424: push on this phone needs device registration, which is not in this version.
  const NotificationsUnavailableScreen.push(
      {super.key, required this.route, required this.catalog})
      : title = 'Push notifications are not set up',
        message =
            'This version of the app does not register this phone for push notifications. Your inbox and email notices still work.';

  @override
  Widget build(BuildContext context) => NotificationPage(
        screen: route.screen,
        catalog: catalog,
        heading: 'Notifications',
        child: KoloNote(title: title, message: message),
      );
}
