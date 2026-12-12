import 'package:flutter/widgets.dart';
import '../../features/moderation/live_moderation_repository.dart';
import '../../features/moderation/live_notice_screen.dart';
import '../../features/moderation/live_appeal_screen.dart';
import '../../features/moderation/live_report_screen.dart';
import '../../features/moderation/live_restriction_repository.dart';
import '../../features/moderation/live_standing_repository.dart';
import '../../features/moderation/live_standing_screen.dart';
import '../../features/points/live_points_screen.dart';
import '../../features/content/live_content_repository.dart';
import '../../features/system/system_ui.dart';
import 'route_context.dart';

/// Creator points, reports, appeals, notices, and account standing (M-061–M-078).
Widget? trustRoute(RouteContext context) {
  final deps = context.dependencies;
  final route = context.route;
  if (route.screen >= 61 &&
      route.screen <= 69 &&
      deps.livePoints == null) {
    return const CapabilityUnavailableScreen(
      title: 'Lone Stars',
      message: 'Non-cash recognition points are not available in this version.',
    );
  }
  if ({57, 71, 72, 73, 74, 75, 76, 77, 78}.contains(route.screen) &&
      (deps.liveAccount == null || !deps.moderationEnabled)) {
    return const CapabilityUnavailableScreen(
      title: 'Safety',
      message:
          'Reports, appeals and account standing are not available in this version.',
    );
  }
  return switch (route.screen) {
    >= 61 && <= 69 when deps.livePoints != null => LivePointsScreen(
        route: route,
        catalog: context.catalog,
        repository: deps.livePoints!,
        videoTitle: deps.liveVideos == null
            ? null
            : (id) async => (await deps.liveVideos!.detail(id)).title),
    71 ||
    72 ||
    73 ||
    74 ||
    75
        when deps.moderationEnabled &&
            deps.liveAccount != null &&
            deps.liveVideos != null &&
            route.entityId != null =>
      LiveReportScreen(
          route: route,
          catalog: context.catalog,
          videos: deps.liveVideos!,
          moderation: LiveModerationRepository(deps.liveAccount!)),
    // M-057 is the same notice reached from the studio; M-076 from the account.
    57 ||
    76
        when deps.moderationEnabled &&
            deps.liveAccount != null &&
            route.entityId != null =>
      LiveNoticeScreen(
          route: route,
          catalog: context.catalog,
          repository: LiveStandingRepository(deps.liveAccount!)),
    78
        when deps.moderationEnabled &&
            deps.liveAccount != null &&
            route.entityId != null =>
      LiveAppealScreen(
          route: route,
          catalog: context.catalog,
          standing: LiveStandingRepository(deps.liveAccount!),
          moderation: LiveModerationRepository(deps.liveAccount!)),
    77 when deps.moderationEnabled && deps.liveAccount != null =>
      LiveStandingScreen(
        catalog: context.catalog,
        repository: LiveStandingRepository(deps.liveAccount!),
        restrictions: LiveRestrictionRepository(deps.liveAccount!),
        copyrightStrikes:
            LiveModerationRepository(deps.liveAccount!).copyrightStrikes,
        titleLookup: deps.liveContent == null
            ? null
            : (ids) => ownVideoTitles(deps.liveContent!, ids)),
    _ => null,
  };
}

/// Own-library titles for [ids], read page by page (bounded) and stopping
/// once every id is found. Missing ids are simply absent.
Future<Map<String, String>> ownVideoTitles(
    LiveContentRepository content, Set<String> ids) async {
  final found = <String, String>{};
  String? cursor;
  for (var page = 0; page < 5 && found.length < ids.length; page++) {
    final result = await content.library(cursor: cursor);
    for (final video in result.items) {
      if (ids.contains(video.id)) found[video.id] = video.title;
    }
    cursor = result.nextCursor;
    if (cursor == null) break;
  }
  return found;
}
