import 'package:flutter/widgets.dart';

import 'route_context.dart';
import '../../features/account/live_account_flow.dart';
import '../../features/comments/comment_screens.dart';
import '../../features/notifications/notification_screens.dart';
import '../../features/events/event_screens.dart';
import '../../features/advertising/advertising_screens.dart';
import '../../features/settings/live_information_screen.dart';

/// Welcome, sign-up, sign-in, verification, and recovery (M-001–M-016).
Widget? accountRoute(RouteContext context) {
  final account = context.dependencies.liveAccount;
  if (account == null) return null;
  final id = context.route.screen;
  if (id <= 16 && accountFormScreens.contains(id)) {
    final destination = context.route.returnTo;
    final allowed = destination != null &&
        (NotificationScreens.contains(destination) ||
            destination == NotificationScreens.settingsPreferences ||
            EventScreens.contains(destination) &&
                context.dependencies.liveEvents != null ||
            AdvertisingScreens.contains(destination) &&
                context.dependencies.liveAdvertising != null ||
            CommentScreens.contains(destination) &&
                context.dependencies.liveComments != null ||
            destination == 36 &&
                context.dependencies.creatorOnboardingEnabled ||
            destination == 37 &&
                context.dependencies.creatorOnboardingEnabled ||
            destination >= 61 &&
                destination <= 69 &&
                context.dependencies.livePoints != null ||
            destination >= 71 &&
                destination <= 78 &&
                context.dependencies.moderationEnabled ||
            destination >= 79 && destination <= 94);
    return LiveAccountFlowScreen(
      screen: id,
      account: account,
      catalog: context.catalog,
      returnTo: allowed ? destination : null,
      returnEntityId:
          allowed ? context.route.returnEntityId ?? context.route.entityId : null,
      allowFlaggedReturn: allowed,
    );
  }
  if (id == 14) {
    return LiveInformationScreen(
      screen: id,
      catalog: context.catalog,
      account: account,
      device: context.dependencies.device,
    );
  }
  return null;
}
