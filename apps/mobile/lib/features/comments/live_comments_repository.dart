import '../../core/network/api_client.dart';
import '../account/live_account_repository.dart';
import '../account/profile_photo_links.dart';
import '../business/business_json.dart';
import '../business/business_models.dart' show ResultPage;
import 'comment_models.dart';

/// FP-CM comments over the one authenticated client (Gateway capability `comments`). Engagement owns comments and
/// decides who may see or change what; Moderation owns reports and appeals. Anonymous reads are off (CM-D2 (a)), so
/// every call needs a session.
///
/// Every write sends an idempotency key; the screens keep one key per attempt and reuse it on retry, so a retried post
/// never creates a duplicate (CM-R-005). Request bodies are built from named parameters only.
class LiveCommentsRepository {
  LiveCommentsRepository(this.account)
      : photos = ProfilePhotoLinks(
            (path, {query}) => account.authenticatedRequest(path, query: query));
  final LiveAccountRepository account;

  /// Short links to comment authors' approved photos (D-10), kept in memory only.
  final ProfilePhotoLinks photos;

  static const pageSize = 20;
  static const maxLength = 500;

  static String _id(String value) {
    if (!isApiId(value)) throw ArgumentError('Invalid identifier');
    return value;
  }

  static Map<String, String> _page(String? cursor, {int limit = pageSize}) {
    final params = {'limit': '$limit'};
    if (cursor != null) {
      if (cursor.isEmpty || cursor.length > 512) {
        throw const FormatException('Invalid cursor');
      }
      params['cursor'] = cursor;
    }
    return params;
  }

  /// Plain text of 1 to [maxLength] characters after trimming; the service normalizes and checks it again.
  static String _text(String value) {
    final trimmed = value.trim();
    if (trimmed.isEmpty || trimmed.length > maxLength) {
      throw const FormatException('Invalid comment text');
    }
    return trimmed;
  }

  Future<CommentList> list(String videoId,
          {String? cursor, bool top = false}) async =>
      CommentList.fromJson(await account.authenticatedRequest(
          '/videos/${_id(videoId)}/comments',
          query: {..._page(cursor), 'order': top ? 'top' : 'newest'},
          maxBytes: 262144));

  Future<ResultPage<VideoComment>> replies(String commentId,
          {String? cursor}) async =>
      VideoComment.page(await account.authenticatedRequest(
          '/comments/${_id(commentId)}/replies',
          query: _page(cursor),
          maxBytes: 262144));

  /// Posts a comment. A word-list match comes back `held`: only its author and the creator see it.
  Future<VideoComment> post(String videoId, String body,
          {required String key}) async =>
      VideoComment.fromJson(await account.authenticatedRequest(
          '/videos/${_id(videoId)}/comments',
          method: 'POST',
          body: {'text': _text(body)},
          idempotencyKey: key));

  Future<VideoComment> reply(String commentId, String body,
          {required String key}) async =>
      VideoComment.fromJson(await account.authenticatedRequest(
          '/comments/${_id(commentId)}/replies',
          method: 'POST',
          body: {'text': _text(body)},
          idempotencyKey: key));

  /// Edits the person's own comment at the version they read; the service refuses after the edit window.
  Future<VideoComment> edit(VideoComment comment, String body,
          {required String key}) async =>
      VideoComment.fromJson(await account.authenticatedRequest(
          '/comments/${_id(comment.id)}',
          method: 'PATCH',
          body: {'text': _text(body), 'version': comment.version},
          idempotencyKey: key));

  Future<void> delete(String commentId, {required String key}) async {
    await account.authenticatedRequest('/comments/${_id(commentId)}',
        method: 'DELETE', idempotencyKey: key);
  }

  /// Reports a comment for one of the five moderation reasons. One open report per person per comment.
  Future<void> report(String commentId, String reason,
      {String details = '', required String key}) async {
    if (!const {'spam', 'harassment', 'copyright', 'harmful', 'other'}
            .contains(reason) ||
        details.length > 2000) {
      throw const FormatException('Invalid report');
    }
    final id = _id(commentId);
    final data = exact(
        await account.authenticatedRequest('/comments/$id/reports',
            method: 'POST',
            body: {
              'reason': reason,
              if (details.trim().isNotEmpty) 'details': details.trim()
            },
            idempotencyKey: key),
        'report',
        {'id', 'target', 'status', 'created_at'});
    final target = exact(data['target'], 'report', {'type', 'id'});
    if (target['type'] != 'comment' || target['id'] != id) {
      throw const FormatException('Invalid report');
    }
  }

  /// Appeals a platform removal once (CM-R-014). Creator removals cannot be appealed (CM-D3 (a)).
  Future<void> appeal(VideoComment comment, String reason,
      {required String key}) async {
    final decision = comment.decisionId;
    final trimmed = reason.trim();
    if (!comment.appealAllowed ||
        decision == null ||
        trimmed.length < 10 ||
        reason.length > 2000) {
      throw const FormatException('Invalid appeal');
    }
    final data = exact(
        await account.authenticatedRequest('/comments/${_id(comment.id)}/appeals',
            method: 'POST',
            body: {'decision_id': decision, 'reason': reason},
            idempotencyKey: key),
        'appeal',
        {'id', 'target', 'decision_id', 'status', 'created_at'});
    if (data['decision_id'] != decision) {
      throw const FormatException('Invalid appeal');
    }
  }

  // ---- the video's creator -----------------------------------------------------------------------------------------

  /// The video's settings. Only its creator can read them; anyone else gets 404, which is how the sheet learns
  /// whether to offer the creator's controls. The server still checks every creator action.
  Future<CommentSettings> settings(String videoId) async =>
      CommentSettings.fromJson(await account.authenticatedRequest(
          '/creators/me/videos/${_id(videoId)}/comment-settings'));

  Future<CommentSettings> saveSettings(String videoId,
          {required bool enabled,
          required List<String> wordList,
          required int version,
          required String key}) async =>
      CommentSettings.fromJson(await account.authenticatedRequest(
          '/creators/me/videos/${_id(videoId)}/comment-settings',
          method: 'PUT',
          body: {
            'enabled': enabled,
            'word_list': _wordList(wordList),
            'version': version
          },
          idempotencyKey: key));

  /// Pins one top-level comment, or unpins with null. Returns the settings' new version.
  Future<int> pin(String videoId, String? commentId,
      {required int version, required String key}) async {
    final data = exact(
        await account.authenticatedRequest(
            '/creators/me/videos/${_id(videoId)}/pinned-comment',
            method: 'PUT',
            body: {
              'comment_id': commentId == null ? null : _id(commentId),
              'version': version
            },
            idempotencyKey: key),
        'pin',
        {'comment_id', 'version'});
    if (identOrNull(data['comment_id'], 'pin') != commentId) {
      throw const FormatException('Invalid pin');
    }
    return whole(data['version'], 'pin', min: 1);
  }

  /// Removes any comment on the creator's own video. Not a platform decision, so it cannot be appealed.
  Future<void> creatorRemove(String videoId, String commentId,
      {required String key}) async {
    await account.authenticatedRequest(
        '/creators/me/videos/${_id(videoId)}/comments/${_id(commentId)}',
        method: 'DELETE',
        idempotencyKey: key);
  }

  Future<ResultPage<VideoComment>> held(String videoId,
          {String? cursor}) async =>
      VideoComment.page(await account.authenticatedRequest(
          '/creators/me/videos/${_id(videoId)}/held-comments',
          query: _page(cursor),
          maxBytes: 262144));

  Future<VideoComment> release(String videoId, VideoComment comment,
          {required String key}) async =>
      VideoComment.fromJson(await account.authenticatedRequest(
          '/creators/me/videos/${_id(videoId)}/held-comments/${_id(comment.id)}/release',
          method: 'POST',
          body: {'version': comment.version},
          idempotencyKey: key));

  Future<CommentDefaults> defaults() async => CommentDefaults.fromJson(
      await account.authenticatedRequest('/creators/me/comment-settings'));

  Future<CommentDefaults> saveDefaults(
          {required bool open,
          required List<String> wordList,
          required int version,
          required String key}) async =>
      CommentDefaults.fromJson(await account.authenticatedRequest(
          '/creators/me/comment-settings',
          method: 'PUT',
          body: {
            'default_mode': open ? 'open' : 'disabled',
            'word_list': _wordList(wordList),
            'version': version
          },
          idempotencyKey: key));

  static List<String> _wordList(List<String> words) {
    final cleaned = [
      for (final word in words)
        if (word.trim().isNotEmpty) word.trim()
    ];
    if (cleaned.length > 100 || cleaned.any((word) => word.length > 80)) {
      throw const FormatException('Invalid word list');
    }
    return cleaned;
  }

  // ---- the account's block list ------------------------------------------------------------------------------------

  Future<ResultPage<BlockedAccount>> blocks({String? cursor}) async =>
      BlockedAccount.page(await account.authenticatedRequest('/me/blocks',
          query: _page(cursor, limit: 50)));

  /// Blocks the author named by their public id; neither then sees the other's comments (CM-R-015).
  Future<BlockedAccount> block(String publicAccountId,
          {required String key}) async =>
      BlockedAccount.fromJson(await account.authenticatedRequest('/me/blocks',
          method: 'POST',
          body: {'account_id': _id(publicAccountId)},
          idempotencyKey: key));

  Future<void> unblock(String publicAccountId, {required String key}) async {
    await account.authenticatedRequest('/me/blocks/${_id(publicAccountId)}',
        method: 'DELETE', idempotencyKey: key);
  }
}
