import '../business/business_json.dart';
import '../business/business_models.dart' show ResultPage;

/// The answers of the FP-CM comment routes, parsed strictly: a missing or extra key, a wrong type or an inconsistent
/// state is a [FormatException]. Shapes follow the Gateway checks in services/gateway/service/comments.py.

enum CommentState { published, held, removed, deleted }

enum RemovalSource { author, creator, platform }

class CommentAuthor {
  const CommentAuthor(this.publicAccountId, this.displayName, [this.photoId]);

  /// A random public id, never the internal account id.
  final String publicAccountId;
  final String displayName;

  /// D-10: the approved profile photo's id as of the author's latest comment, or null. It is not a link: the app asks
  /// for a short one each time it shows the photo (ProfilePhotoLinks).
  final String? photoId;

  static CommentAuthor fromJson(Object? value) {
    final data = exact(value, 'comment author',
        {'public_account_id', 'display_name', 'avatar_asset_id'});
    return CommentAuthor(
        ident(data['public_account_id'], 'comment author'),
        text(data['display_name'], 'comment author', min: 1, max: 120),
        identOrNull(data['avatar_asset_id'], 'comment author'));
  }
}

class VideoComment {
  const VideoComment({
    required this.id,
    required this.videoId,
    required this.parentId,
    required this.text,
    required this.state,
    required this.version,
    required this.createdAt,
    required this.author,
    required this.removalSource,
    required this.decisionId,
    required this.appealAllowed,
    required this.pinned,
    required this.replyCount,
    required this.own,
  });
  final String id, videoId;
  final String? parentId;

  /// Null when the comment is removed or deleted: the placeholder shows no text and no author.
  final String? text;
  final CommentState state;
  final int version;
  final DateTime createdAt;
  final CommentAuthor? author;
  final RemovalSource? removalSource;
  final String? decisionId;
  final bool appealAllowed, pinned;
  final int replyCount;

  /// The reader wrote this comment. Only a hint for which actions to offer: the service checks every change.
  final bool own;

  VideoComment copyWith({bool? pinned}) => VideoComment(
        id: id,
        videoId: videoId,
        parentId: parentId,
        text: text,
        state: state,
        version: version,
        createdAt: createdAt,
        author: author,
        removalSource: removalSource,
        decisionId: decisionId,
        appealAllowed: appealAllowed,
        pinned: pinned ?? this.pinned,
        replyCount: replyCount,
        own: own,
      );

  bool get gone => state == CommentState.removed || state == CommentState.deleted;

  static const keys = {
    'id',
    'video_id',
    'parent_id',
    'text',
    'state',
    'version',
    'created_at',
    'author',
    'removal_source',
    'decision_id',
    'appeal_allowed',
    'pinned',
    'visible_reply_count',
    'own',
  };

  static VideoComment fromJson(Object? value) {
    const what = 'comment';
    final data = exact(value, what, keys);
    final state = choice(data['state'], what, {
      'published': CommentState.published,
      'held': CommentState.held,
      'removed': CommentState.removed,
      'deleted': CommentState.deleted,
    });
    final source = data['removal_source'] == null
        ? null
        : choice(data['removal_source'], what, {
            'author': RemovalSource.author,
            'creator': RemovalSource.creator,
            'platform': RemovalSource.platform,
          });
    final gone = state == CommentState.removed || state == CommentState.deleted;
    final body = textOrNull(data['text'], what, min: 1, max: 500);
    final author =
        data['author'] == null ? null : CommentAuthor.fromJson(data['author']);
    final pinned = flag(data['pinned'], what);
    final appeal = flag(data['appeal_allowed'], what);
    final decision = identOrNull(data['decision_id'], what);
    if (gone ? (body != null || author != null || pinned) : (body == null || author == null)) {
      throw const FormatException('Invalid comment');
    }
    final own = flag(data['own'], what);
    if (appeal && (source != RemovalSource.platform || decision == null || !own)) {
      throw const FormatException('Invalid comment');
    }
    return VideoComment(
      id: ident(data['id'], what),
      videoId: ident(data['video_id'], what),
      parentId: identOrNull(data['parent_id'], what),
      text: body,
      state: state,
      version: whole(data['version'], what, min: 1),
      createdAt: moment(data['created_at'], what),
      author: author,
      removalSource: source,
      decisionId: decision,
      appealAllowed: appeal,
      pinned: pinned,
      replyCount: whole(data['visible_reply_count'], what),
      own: own,
    );
  }

  static ResultPage<VideoComment> page(Object? value) {
    final data = exact(value, 'comments', {'items', 'next_cursor'});
    final items = listOf(data['items'], 'comments', fromJson, max: 50);
    return ResultPage(items, cursor(data['next_cursor'], 'comments'));
  }
}

/// The top-level list of a video, which also says whether the creator turned comments off (CM-R-009).
class CommentList {
  const CommentList(this.items, this.nextCursor, this.commentsOff);
  final List<VideoComment> items;
  final String? nextCursor;
  final bool commentsOff;

  static CommentList fromJson(Object? value) {
    final data =
        exact(value, 'comments', {'items', 'next_cursor', 'comments_off'});
    final off = flag(data['comments_off'], 'comments');
    final page =
        VideoComment.page({'items': data['items'], 'next_cursor': data['next_cursor']});
    if (off && page.items.isNotEmpty) {
      throw const FormatException('Invalid comments');
    }
    return CommentList(page.items, page.nextCursor, off);
  }
}

List<String> _words(Object? value, String what) =>
    listOf(value, what, (word) => text(word, what, min: 1, max: 80), max: 100);

/// One video's comment settings, as only its creator can read them.
class CommentSettings {
  const CommentSettings(
      this.enabled, this.pinnedCommentId, this.wordList, this.version);
  final bool enabled;
  final String? pinnedCommentId;
  final List<String> wordList;
  final int version;

  static CommentSettings fromJson(Object? value) {
    final data = exact(value, 'comment settings',
        {'enabled', 'pinned_comment_id', 'word_list', 'version'});
    return CommentSettings(
        flag(data['enabled'], 'comment settings'),
        identOrNull(data['pinned_comment_id'], 'comment settings'),
        _words(data['word_list'], 'comment settings'),
        whole(data['version'], 'comment settings', min: 1));
  }
}

/// The creator's defaults for new videos.
class CommentDefaults {
  const CommentDefaults(this.open, this.wordList, this.version);
  final bool open;
  final List<String> wordList;
  final int version;

  static CommentDefaults fromJson(Object? value) {
    final data = exact(
        value, 'comment defaults', {'default_mode', 'word_list', 'version'});
    return CommentDefaults(
        choice(data['default_mode'], 'comment defaults',
            {'open': true, 'disabled': false}),
        _words(data['word_list'], 'comment defaults'),
        whole(data['version'], 'comment defaults', min: 1));
  }
}

class BlockedAccount {
  const BlockedAccount(this.accountId, this.displayName, this.createdAt);
  final String accountId, displayName;
  final DateTime createdAt;

  static BlockedAccount fromJson(Object? value) {
    final data = exact(
        value, 'blocked account', {'account_id', 'display_name', 'created_at'});
    return BlockedAccount(
        ident(data['account_id'], 'blocked account'),
        text(data['display_name'], 'blocked account', min: 1, max: 120),
        moment(data['created_at'], 'blocked account'));
  }

  static ResultPage<BlockedAccount> page(Object? value) {
    final data = exact(value, 'blocked accounts', {'items', 'next_cursor'});
    return ResultPage(
        listOf(data['items'], 'blocked accounts', fromJson, max: 100),
        cursor(data['next_cursor'], 'blocked accounts'));
  }
}
