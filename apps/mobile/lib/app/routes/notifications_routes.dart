import 'package:flutter/widgets.dart';

import '../../features/notifications/notification_inbox_screen.dart';
import '../../features/notifications/notification_preferences_screens.dart';
import '../../features/notifications/notification_screens.dart';
import '../../features/notifications/notification_ui.dart';
import 'route_context.dart';

/// Notifications screens (M-420 to M-425), from the approved Phase 2 Figma baseline (DEC-P2-16). While the
/// Notifications flag is closed ([NotificationsFeature]) or no gateway is configured, every Notifications number shows
/// only an unavailable notice and sends no request, and M-086 stays with the Profile settings.
Widget? notificationsRoute(RouteContext context) {
  final route = context.route;
  final repository = context.dependencies.liveNotifications;
  final catalog = context.catalog;
  // M-422 is the redesign of M-086: with the flag open, the settings entry opens the same screen.
  if (route.screen == NotificationScreens.settingsPreferences) {
    return repository == null
        ? null
        : NotificationPreferencesScreen(
            repository: repository,
            catalog: catalog,
            screen: NotificationScreens.settingsPreferences);
  }
  if (!route.isNotifications) return null;
  if (repository == null) {
    return NotificationsUnavailableScreen(route: route, catalog: catalog);
  }
  return switch (route.screen) {
    NotificationScreens.preferences =>
      NotificationPreferencesScreen(repository: repository, catalog: catalog),
    NotificationScreens.quietHours =>
      QuietHoursScreen(repository: repository, catalog: catalog),
    // Push needs device registration, which waits for owner decision NT-D1.
    NotificationScreens.enablePush ||
    NotificationScreens.pushDenied =>
      NotificationsUnavailableScreen.push(route: route, catalog: catalog),
    // M-420 and its empty and offline state M-421.
    _ => NotificationInboxScreen(
        repository: repository,
        catalog: catalog,
        events: context.dependencies.liveEvents != null),
  };
}
