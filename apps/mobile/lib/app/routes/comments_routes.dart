import 'package:flutter/widgets.dart';

import '../../core/network/api_client.dart';
import '../../features/comments/comment_manage_screens.dart';
import '../../features/comments/comment_screens.dart';
import '../../features/comments/comment_thread_screen.dart';
import '../../features/comments/comment_ui.dart';
import 'route_context.dart';

/// Comment screens (M-400 to M-408), from the approved Phase 2 Figma baseline (DEC-P2-16) and FP-CM section 10.
/// While the comments flag is closed ([CommentsFeature]) or no gateway is configured, every comment number shows only
/// an unavailable notice and sends no request. A number that needs a video or comment and has none, or has one that is
/// not an id, shows the same notice.
Widget? commentsRoute(RouteContext context) {
  final route = context.route;
  if (!route.isComments) return null;
  final repository = context.dependencies.liveComments;
  final catalog = context.catalog;
  if (repository == null) {
    return CommentsUnavailableScreen(route: route, catalog: catalog);
  }
  if (route.screen == CommentScreens.blocked) {
    return BlockedAccountsScreen(repository: repository, catalog: catalog);
  }
  final id = route.entityId;
  if (!isApiId(id)) {
    return CommentsUnavailableScreen(
        route: route,
        catalog: catalog,
        message: 'Open comments from a video to continue.');
  }
  return switch (route.screen) {
    CommentScreens.replies => CommentThreadScreen.replies(
        repository: repository, catalog: catalog, parentId: id!),
    CommentScreens.report => ReportCommentScreen(
        repository: repository, catalog: catalog, commentId: id!),
    CommentScreens.settings => CommentSettingsScreen(
        repository: repository, catalog: catalog, videoId: id!),
    CommentScreens.held => HeldCommentsScreen(
        repository: repository, catalog: catalog, videoId: id!),
    // M-400 and its states M-402 (posting), M-403 (edit) and M-405 (off or empty) open the video's sheet.
    _ => CommentThreadScreen.video(
        repository: repository,
        catalog: catalog,
        videoId: id!,
        screen: route.screen),
  };
}
