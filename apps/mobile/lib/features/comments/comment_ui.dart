import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../account/profile_photo_links.dart';
import '../business/business_page.dart';
import '../business/business_ui.dart';
import '../events/event_ui.dart' show timeLabel;
import 'comment_models.dart';

/// The shared frame of every comment screen (M-400 to M-408): Back, the screen title, and the primary navigation. It
/// reuses the Business frame rather than keeping another copy.
class CommentPage extends StatelessWidget {
  const CommentPage({
    super.key,
    required this.screen,
    required this.catalog,
    required this.child,
    this.title = 'Comments',
    this.scroll = true,
  });
  final int screen;
  final DesignCatalog catalog;
  final String title;
  final bool scroll;
  final Widget child;

  @override
  Widget build(BuildContext context) => BusinessPage(
      screen: screen,
      catalog: catalog,
      title: title,
      scroll: scroll,
      child: child);
}

void openComments(BuildContext context, ScreenRoute route) =>
    Navigator.of(context).pushNamed(route.name, arguments: route);

/// Opens the one sign-in screen (M-004); afterwards the person returns to [returnTo].
void signInForComments(BuildContext context, int returnTo, String? entityId) =>
    openComments(context,
        ScreenRoute(4, returnTo: returnTo, returnEntityId: entityId));

/// What a refused or failed comment request says, in words a person can act on. Comment reason codes get their own
/// sentence; everything else uses the shared wording, which never shows raw service text for server errors.
String commentFailureText(Object error) {
  if (error is ApiFailure) {
    switch (error.code) {
      case 'verified_email_required':
        return 'Verify your email address in your profile settings to comment.';
      case 'posting_restricted':
        return 'Your account cannot post comments right now. Check your account standing for details.';
      case 'comments_off':
        return 'The creator has turned comments off for this video.';
      case 'comments_not_configured':
        return 'Comments are not available yet. Please try again later.';
      case 'rate_limited':
        return 'You are commenting too quickly. Wait a moment, then try again.';
      case 'video_flood_limited':
        return 'This video is getting a lot of comments right now. Try again in a few minutes.';
      case 'invalid_text':
        return 'A comment needs 1 to 500 characters of text.';
      case 'invalid_word_list':
        return 'Each held word can be up to 80 characters, with at most 100 words.';
      case 'edit_window_closed':
        return 'The time to edit this comment has passed. You can still delete it.';
      case 'comment_not_editable':
        return 'This comment can no longer be edited.';
      case 'comment_not_pinnable':
        return 'Only a published top-level comment can be pinned.';
      case 'comment_not_held':
        return 'This comment is no longer waiting for review.';
      case 'version_conflict':
        return 'This was changed somewhere else. The latest version is shown; make your change again.';
      case 'cannot_block_self':
        return 'You cannot block your own account.';
      case 'creator_required':
        return 'Only creators have default comment settings.';
      case 'already_reported':
        return 'You have already reported this comment.';
      case 'cannot_report_own':
        return 'You cannot report your own comment.';
      case 'already_appealed':
        return 'You have already appealed this decision.';
      case 'idempotency_conflict':
        return 'This was already sent with different details. Go back and try again.';
    }
  }
  return failureText(error);
}

/// The note shown where a comment is no longer there. A creator removal is not a platform decision.
String goneLabel(VideoComment comment) => switch (comment.removalSource) {
      RemovalSource.creator => 'Removed by the creator',
      RemovalSource.platform => 'Removed by KoloVibe for breaking the rules',
      _ => 'Deleted comment',
    };

/// One comment. The text is always shown as plain text (CM-R-003): nothing in it is ever rendered as markup or a
/// link. [onMore] opens the comment's actions; [onReplies] opens its replies.
class CommentTile extends StatelessWidget {
  const CommentTile({
    super.key,
    required this.comment,
    this.onMore,
    this.onReplies,
    this.pending = false,
    this.photos,
  });
  final VideoComment comment;
  final bool pending;

  /// Where the author's approved photo is asked for; without it the author's initial is shown.
  final ProfilePhotoLinks? photos;
  final VoidCallback? onMore, onReplies;

  @override
  Widget build(BuildContext context) {
    final gone = comment.gone, own = comment.own;
    final name = gone ? goneLabel(comment) : comment.author!.displayName;
    final status = [
      if (comment.pinned) 'Pinned',
      if (comment.state == CommentState.held)
        own ? 'Waiting for the creator’s review' : 'Held for your review',
      if (pending) 'Posting',
      timeLabel(comment.createdAt),
    ].join(' · ');
    return Padding(
      key: ValueKey('comment-${comment.id}'),
      padding: const EdgeInsets.only(bottom: 12),
      child: Container(
        padding: const EdgeInsets.fromLTRB(14, 12, 4, 12),
        decoration: BoxDecoration(
            color: gone ? KoloVibeColors.lavender : Colors.white,
            border: Border.all(color: KoloVibeColors.line),
            borderRadius: BorderRadius.circular(KoloVibeRadii.tile)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (!gone) ...[
            ProfilePhotoAvatar(
                name: name, photoId: comment.author?.photoId, links: photos, size: 36),
            const SizedBox(width: 10),
          ],
          Expanded(
            child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(own && !gone ? '$name (you)' : name,
                      style: KoloVibeText.body(14,
                          weight: FontWeight.w700,
                          color: KoloVibeColors.navy)),
                  if (!gone) ...[
                    const SizedBox(height: 4),
                    // Text only: markup and links stay literal characters.
                    Text(comment.text!,
                        style: KoloVibeText.body(14,
                            height: 1.4, color: KoloVibeColors.navy)),
                  ],
                  const SizedBox(height: 4),
                  Text(status, style: KoloVibeText.body(12)),
                  if (comment.appealAllowed && own)
                    Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Text('You can appeal this decision.',
                          style: KoloVibeText.body(12,
                              weight: FontWeight.w600,
                              color: KoloVibeColors.red)),
                    ),
                  if (onReplies != null)
                    TextButton(
                      key: ValueKey('replies-${comment.id}'),
                      style: TextButton.styleFrom(
                          padding: EdgeInsets.zero,
                          minimumSize: const Size(48, 40),
                          alignment: Alignment.centerLeft),
                      onPressed: onReplies,
                      child: Text(switch (comment.replyCount) {
                        0 => 'Reply',
                        1 => 'View 1 reply',
                        final n => 'View $n replies',
                      }),
                    ),
                ]),
          ),
          if (onMore != null)
            IconButton(
              key: ValueKey('more-${comment.id}'),
              tooltip: 'Comment options',
              constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
              icon: const Icon(Icons.more_vert, color: KoloVibeColors.navy),
              onPressed: onMore,
            ),
        ]),
      ),
    );
  }
}

/// The comment composer: a bounded plain-text field and Send. It keeps what the person typed when sending fails, so
/// the same text is sent again with the same key (M-402).
class CommentComposer extends StatelessWidget {
  const CommentComposer({
    super.key,
    required this.controller,
    required this.onSend,
    required this.busy,
    this.label = 'Add a comment',
  });
  final TextEditingController controller;
  final VoidCallback? onSend;
  final bool busy;
  final String label;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
        child: Row(children: [
          Expanded(
            child: TextField(
              key: const ValueKey('comment-field'),
              controller: controller,
              enabled: !busy,
              maxLength: 500,
              minLines: 1,
              maxLines: 4,
              textInputAction: TextInputAction.newline,
              decoration: InputDecoration(labelText: label, counterText: ''),
            ),
          ),
          IconButton(
            key: const ValueKey('comment-send'),
            tooltip: 'Send comment',
            constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
            icon: busy
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.send, color: KoloVibeColors.red),
            onPressed: busy ? null : onSend,
          ),
        ]),
      );
}

/// Shown for every comment route while the flag is closed or the route names nothing usable.
class CommentsUnavailableScreen extends StatelessWidget {
  const CommentsUnavailableScreen({
    super.key,
    required this.route,
    required this.catalog,
    this.message = 'Comments are not available in this version.',
  });
  final ScreenRoute route;
  final DesignCatalog catalog;
  final String message;

  @override
  Widget build(BuildContext context) => CommentPage(
        screen: route.screen,
        catalog: catalog,
        child: KoloNote(
            title: 'Comments are not available', message: message),
      );
}

/// A failed action shown in place, with Sign in when the session has ended.
class CommentActionError extends StatelessWidget {
  const CommentActionError(
      {super.key,
      required this.error,
      required this.returnTo,
      this.entityId,
      this.onRetry});
  final Object error;
  final int returnTo;
  final String? entityId;
  final VoidCallback? onRetry;
  @override
  Widget build(BuildContext context) {
    final failure = error;
    final signIn = needsSignIn(failure);
    final offline = failure is ApiFailure && failure.kind == FailureKind.offline;
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: KoloInlineState(
        key: const ValueKey('comment-error'),
        title: 'Not sent',
        message: commentFailureText(error),
        icon: offline
            ? Icons.wifi_off
            : Icons.error_outline,
        actionLabel: signIn ? 'Sign in' : (onRetry == null ? null : 'Try again'),
        onAction: signIn
            ? () => signInForComments(context, returnTo, entityId)
            : onRetry,
      ),
    );
  }
}
