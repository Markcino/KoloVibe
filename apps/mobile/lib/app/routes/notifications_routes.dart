import 'package:flutter/widgets.dart';

import '../../features/notifications/notification_inbox_screen.dart';
import '../../features/notifications/notification_preferences_screens.dart';
import '../../features/notifications/notification_screens.dart';
import '../../features/notifications/notification_ui.dart';
import '../../features/notifications/push_screens.dart';
import 'route_context.dart';

/// Notifications screens (M-420 to M-425), from the approved Phase 2 Figma baseline (DEC-P2-16). While the
/// Notifications flag is closed ([NotificationsFeature]) or no gateway is configured, every Notifications number shows
/// only an unavailable notice and sends no request, and M-086 stays with the Profile settings.
Widget? notificationsRoute(RouteContext context) {
  final route = context.route;
  final repository = context.dependencies.liveNotifications;
  final push = context.dependencies.push;
  final catalog = context.catalog;
  // M-422 is the redesign of M-086: with the flag open, the settings entry opens the same screen.
  if (route.screen == NotificationScreens.settingsPreferences) {
    return repository == null
        ? null
        : NotificationPreferencesScreen(
            repository: repository,
            catalog: catalog,
            screen: NotificationScreens.settingsPreferences,
            pushAvailable: push != null);
  }
  if (!route.isNotifications) return null;
  if (repository == null) {
    return NotificationsUnavailableScreen(route: route, catalog: catalog);
  }
  return switch (route.screen) {
    NotificationScreens.preferences => NotificationPreferencesScreen(
        repository: repository, catalog: catalog, pushAvailable: push != null),
    NotificationScreens.quietHours =>
      QuietHoursScreen(repository: repository, catalog: catalog),
    // Push (O10) needs a build with the Firebase values; without them these screens only explain.
    NotificationScreens.enablePush ||
    NotificationScreens.pushDenied =>
      push == null
          ? NotificationsUnavailableScreen.push(route: route, catalog: catalog)
          : PushSetupScreen(push: push, catalog: catalog, screen: route.screen),
    // M-420 and its empty and offline state M-421.
    _ => NotificationInboxScreen(
        repository: repository,
        catalog: catalog,
        events: context.dependencies.liveEvents != null),
  };
}
