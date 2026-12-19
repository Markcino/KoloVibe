import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../../shared/widgets/live_state_view.dart';
import '../business/business_ui.dart' show AttemptKey, needsSignIn;
import '../business/live_business_repository.dart';
import 'comment_models.dart';
import 'comment_screens.dart';
import 'comment_ui.dart';
import 'live_comments_repository.dart';

/// M-400 the comment sheet of one video, with its posting and retry (M-402), edit (M-403) and comments-off or empty
/// (M-405) states; and M-401 the replies under one comment. Both are one list with a composer.
///
/// The list is the server's: what each person may see, which comments are their own and who may change what are all
/// decided by Engagement. The creator's controls appear only after the creator-only settings read succeeds, and the
/// server checks each of them again.
class CommentThreadScreen extends StatefulWidget {
  /// M-400: the comments of the video [videoId].
  const CommentThreadScreen.video({
    super.key,
    required this.repository,
    required this.catalog,
    required String this.videoId,
    this.screen = CommentScreens.sheet,
  })  : parentId = null,
        parent = null;

  /// M-401: the replies under the comment [parentId]. [parent] is shown above them when the sheet opened them.
  const CommentThreadScreen.replies({
    super.key,
    required this.repository,
    required this.catalog,
    required String this.parentId,
    this.parent,
  })  : videoId = null,
        screen = CommentScreens.replies;

  final LiveCommentsRepository repository;
  final DesignCatalog catalog;
  final String? videoId, parentId;
  final VideoComment? parent;
  final int screen;

  bool get isReplies => parentId != null;

  @override
  State<CommentThreadScreen> createState() => _CommentThreadScreenState();
}

class _CommentThreadScreenState extends State<CommentThreadScreen> {
  final List<VideoComment> _items = [];
  final _composer = TextEditingController();
  final _postKey = AttemptKey();
  final Map<String, String> _keys = {};
  String? _cursor;
  Object? _error, _actionError;
  bool _loading = true, _moreFailed = false, _top = false, _off = false;
  bool _posting = false;

  /// The video's settings, known only to its creator; null for everyone else.
  CommentSettings? _settings;
  final Set<String> _busy = {};
  int _generation = 0;

  String? get _entity => widget.videoId ?? widget.parentId;

  @override
  void initState() {
    super.initState();
    _load();
    if (!widget.isReplies) _probeOwner();
  }

  @override
  void dispose() {
    _composer.dispose();
    super.dispose();
  }

  String _key(String action, String id) =>
      _keys.putIfAbsent('$action:$id', LiveBusinessRepository.newKey);

  void _forgetKey(String action, String id) => _keys.remove('$action:$id');

  Future<void> _load({bool more = false}) async {
    final generation = more ? _generation : ++_generation;
    setState(() {
      _loading = true;
      _moreFailed = false;
      if (!more) {
        _error = null;
        _items.clear();
        _cursor = null;
      }
    });
    try {
      final List<VideoComment> items;
      final String? next;
      var off = false;
      if (widget.isReplies) {
        final page = await widget.repository
            .replies(widget.parentId!, cursor: more ? _cursor : null);
        items = page.items;
        next = page.nextCursor;
      } else {
        final page = await widget.repository
            .list(widget.videoId!, cursor: more ? _cursor : null, top: _top);
        items = page.items;
        next = page.nextCursor;
        off = page.commentsOff;
      }
      if (!mounted || generation != _generation) return;
      setState(() {
        final known = _items.map((item) => item.id).toSet();
        _items.addAll(items.where((item) => !known.contains(item.id)));
        _cursor = next;
        _off = off;
        _loading = false;
      });
    } catch (error) {
      if (!mounted || generation != _generation) return;
      setState(() {
        _loading = false;
        if (more && !needsSignIn(error)) {
          _moreFailed = true;
        } else {
          _error = error;
        }
      });
    }
  }

  /// Only the video's creator can read its settings; anyone else gets "not found", and sees no creator controls.
  Future<void> _probeOwner() async {
    try {
      final settings = await widget.repository.settings(widget.videoId!);
      if (mounted) setState(() => _settings = settings);
    } catch (_) {
      if (mounted) setState(() => _settings = null);
    }
  }

  void _replace(VideoComment comment) {
    final index = _items.indexWhere((item) => item.id == comment.id);
    if (index >= 0) _items[index] = comment;
  }

  /// M-402: the text stays in the composer until the service confirms it, and a retry of the same text reuses the
  /// same key, so a post that reached the service before the connection dropped is not posted twice.
  Future<void> _send() async {
    final body = _composer.text.trim();
    if (body.isEmpty || _posting) return;
    final key = _postKey.forContent(body);
    setState(() {
      _posting = true;
      _actionError = null;
    });
    try {
      final posted = widget.isReplies
          ? await widget.repository.reply(widget.parentId!, body, key: key)
          : await widget.repository.post(widget.videoId!, body, key: key);
      if (!mounted) return;
      _postKey.reset();
      _composer.clear();
      setState(() {
        if (widget.isReplies) {
          _items.add(posted);
        } else {
          final pinned = _items.isNotEmpty && _items.first.pinned ? 1 : 0;
          _items.insert(pinned, posted);
          _off = false;
        }
      });
      if (posted.state == CommentState.held) {
        notify('Your comment is waiting for the creator’s review.');
      }
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _actionError = error;
        if (error is ApiFailure && error.code == 'comments_off') _off = true;
      });
    } finally {
      if (mounted) setState(() => _posting = false);
    }
  }

  void notify(String message) => ScaffoldMessenger.of(context)
      .showSnackBar(SnackBar(content: Text(message)));

  /// Runs one action on one comment, with one key per action and comment that is reused if the same action is retried.
  Future<void> _act(String action, VideoComment comment,
      Future<void> Function(String key) run) async {
    if (_busy.contains(comment.id)) return;
    setState(() {
      _busy.add(comment.id);
      _actionError = null;
    });
    try {
      await run(_key(action, comment.id));
      _forgetKey(action, comment.id);
    } catch (error) {
      if (mounted) setState(() => _actionError = error);
    } finally {
      if (mounted) setState(() => _busy.remove(comment.id));
    }
  }

  Future<bool> _confirm(String title, String message, String action) async =>
      await showDialog<bool>(
        context: context,
        builder: (dialog) => AlertDialog(
          title: Text(title),
          content: Text(message),
          actions: [
            TextButton(
                onPressed: () => Navigator.of(dialog).pop(false),
                child: const Text('Cancel')),
            TextButton(
                key: const ValueKey('confirm'),
                onPressed: () => Navigator.of(dialog).pop(true),
                child: Text(action)),
          ],
        ),
      ) ??
      false;

  Future<String?> _ask(
      {required String title,
      required String label,
      required String action,
      String initial = '',
      int max = 500,
      int min = 1}) async {
    final controller = TextEditingController(text: initial);
    final result = await showDialog<String>(
      context: context,
      builder: (dialog) => StatefulBuilder(
        builder: (dialog, update) {
          final length = controller.text.trim().length;
          return AlertDialog(
            title: Text(title),
            content: TextField(
              key: const ValueKey('dialog-field'),
              controller: controller,
              autofocus: true,
              maxLength: max,
              minLines: 2,
              maxLines: 6,
              onChanged: (_) => update(() {}),
              decoration: InputDecoration(labelText: label),
            ),
            actions: [
              TextButton(
                  onPressed: () => Navigator.of(dialog).pop(),
                  child: const Text('Cancel')),
              TextButton(
                  key: const ValueKey('dialog-save'),
                  onPressed: length < min
                      ? null
                      : () => Navigator.of(dialog).pop(controller.text),
                  child: Text(action)),
            ],
          );
        },
      ),
    );
    controller.dispose();
    return result;
  }

  /// M-403: edit the person's own comment within the edit window. The service keeps the earlier text for moderators.
  Future<void> _edit(VideoComment comment) async {
    final body = await _ask(
        title: 'Edit comment',
        label: 'Comment',
        action: 'Save',
        initial: comment.text ?? '');
    if (body == null || body.trim() == comment.text) return;
    await _act('edit', comment, (key) async {
      final edited = await widget.repository.edit(comment, body, key: key);
      if (mounted) setState(() => _replace(edited));
    });
  }

  Future<void> _delete(VideoComment comment) async {
    if (!await _confirm('Delete your comment?',
        'Replies to it stay, under a deleted comment note.', 'Delete')) {
      return;
    }
    await _act('delete', comment, (key) async {
      await widget.repository.delete(comment.id, key: key);
      if (mounted) setState(() => _items.removeWhere((i) => i.id == comment.id));
      notify('Comment deleted.');
    });
  }

  Future<void> _appeal(VideoComment comment) async {
    final reason = await _ask(
        title: 'Appeal this decision',
        label: 'Why should KoloVibe look again? (at least 10 characters)',
        action: 'Send appeal',
        max: 2000,
        min: 10);
    if (reason == null) return;
    await _act('appeal', comment, (key) async {
      await widget.repository.appeal(comment, reason, key: key);
      notify('Appeal sent. Another reviewer will decide.');
    });
  }

  Future<void> _block(VideoComment comment) async {
    final author = comment.author!;
    if (!await _confirm(
        'Block ${author.displayName}?',
        'You will not see each other’s comments or replies. You can unblock from Blocked accounts.',
        'Block')) {
      return;
    }
    await _act('block', comment, (key) async {
      await widget.repository.block(author.publicAccountId, key: key);
      if (mounted) {
        setState(() => _items.removeWhere(
            (item) => item.author?.publicAccountId == author.publicAccountId));
      }
      notify('${author.displayName} is blocked.');
    });
  }

  Future<void> _creatorRemove(VideoComment comment) async {
    if (!await _confirm('Remove this comment?',
        'It is removed from your video. This is not a KoloVibe decision, so it cannot be appealed.', 'Remove')) {
      return;
    }
    await _act('remove', comment, (key) async {
      await widget.repository
          .creatorRemove(widget.videoId!, comment.id, key: key);
      if (mounted) setState(() => _items.removeWhere((i) => i.id == comment.id));
      notify('Comment removed.');
    });
  }

  Future<void> _pin(VideoComment comment) async {
    final settings = _settings;
    if (settings == null) return;
    final target = comment.pinned ? null : comment.id;
    await _act('pin', comment, (key) async {
      try {
        final version = await widget.repository
            .pin(widget.videoId!, target, version: settings.version, key: key);
        if (!mounted) return;
        setState(() {
          _settings = CommentSettings(
              settings.enabled, target, settings.wordList, version);
          for (var i = 0; i < _items.length; i++) {
            final item = _items[i];
            if (item.pinned || item.id == target) {
              _items[i] = item.copyWith(pinned: item.id == target);
            }
          }
          if (target != null) {
            final index = _items.indexWhere((i) => i.id == target);
            _items.insert(0, _items.removeAt(index));
          }
        });
      } on ApiFailure catch (failure) {
        // A stale version: read the settings again so the next try names the current one.
        if (failure.code == 'version_conflict') await _probeOwner();
        rethrow;
      }
    });
  }

  void _report(VideoComment comment) {
    final route = ScreenRoute(CommentScreens.report, entityId: comment.id);
    Navigator.of(context).pushNamed(route.name, arguments: route);
  }

  void _openReplies(VideoComment comment) {
    final route = ScreenRoute(CommentScreens.replies, entityId: comment.id);
    Navigator.of(context).push(MaterialPageRoute<void>(
      settings: RouteSettings(name: route.name, arguments: route),
      builder: (_) => CommentThreadScreen.replies(
          repository: widget.repository,
          catalog: widget.catalog,
          parentId: comment.id,
          parent: comment),
    ));
  }

  void _openSettings() {
    final route =
        ScreenRoute(CommentScreens.settings, entityId: widget.videoId);
    Navigator.of(context)
        .pushNamed(route.name, arguments: route)
        .then((_) => mounted ? _reload() : null);
  }

  void _reload() {
    _load();
    if (!widget.isReplies) _probeOwner();
  }

  Future<void> _more(VideoComment comment) async {
    final owner = _settings != null;
    final own = comment.own;
    final actions = <(String, IconData, Future<void> Function())>[
      if (own && !comment.gone) ...[
        ('Edit', Icons.edit_outlined, () => _edit(comment)),
        ('Delete', Icons.delete_outline, () => _delete(comment)),
      ],
      if (own && comment.appealAllowed)
        ('Appeal', Icons.gavel_outlined, () => _appeal(comment)),
      if (!own && !comment.gone) ...[
        ('Report', Icons.flag_outlined, () async => _report(comment)),
        ('Block ${comment.author!.displayName}', Icons.block,
            () => _block(comment)),
      ],
      if (owner && !comment.gone) ...[
        if (comment.parentId == null &&
            comment.state == CommentState.published)
          (comment.pinned ? 'Unpin' : 'Pin to top', Icons.push_pin_outlined,
              () => _pin(comment)),
        if (!own)
          ('Remove from my video', Icons.remove_circle_outline,
              () => _creatorRemove(comment)),
      ],
    ];
    if (actions.isEmpty) return;
    final chosen = await showModalBottomSheet<int>(
      context: context,
      builder: (sheet) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          for (var i = 0; i < actions.length; i++)
            ListTile(
              key: ValueKey('action-${actions[i].$1}'),
              leading: Icon(actions[i].$2),
              title: Text(actions[i].$1),
              onTap: () => Navigator.of(sheet).pop(i),
            ),
        ]),
      ),
    );
    if (chosen != null && mounted) await actions[chosen].$3();
  }

  @override
  Widget build(BuildContext context) {
    final title = widget.isReplies ? 'Replies' : 'Comments';
    return CommentPage(
      screen: widget.screen,
      catalog: widget.catalog,
      title: title,
      scroll: false,
      child: Column(children: [
        Expanded(child: _body()),
        if (_error == null && !_off) ...[
          const Divider(height: 1),
          CommentComposer(
            controller: _composer,
            busy: _posting,
            label: widget.isReplies ? 'Add a reply' : 'Add a comment',
            onSend: _send,
          ),
        ],
      ]),
    );
  }

  Widget _body() {
    if (_error case final error?) {
      return LiveStateView.failure(error,
          onRetry: _reload,
          onSignIn: () =>
              signInForComments(context, widget.screen, _entity));
    }
    final children = <Widget>[
      if (widget.parent case final parent?) ...[
        CommentTile(comment: parent, photos: widget.repository.photos),
        const Padding(
          padding: EdgeInsets.only(bottom: 12),
          child: Divider(height: 1),
        ),
      ],
      if (!widget.isReplies) _header(),
      if (_actionError case final error?)
        CommentActionError(
            error: error,
            returnTo: widget.screen,
            entityId: _entity,
            onRetry: _composer.text.trim().isNotEmpty ? _send : null),
      if (_off)
        KoloNote(
          key: const ValueKey('M-405-off'),
          title: 'Comments are off',
          message: _settings != null
              ? 'You turned comments off for this video. Existing comments are kept but hidden from everyone.'
              : 'The creator has turned comments off for this video.',
        )
      else if (!_loading && _items.isEmpty)
        KoloNote(
          key: const ValueKey('M-405-empty'),
          title: widget.isReplies ? 'No replies yet' : 'No comments yet',
          message: widget.isReplies
              ? 'Be the first to reply.'
              : 'Start the conversation. Keep it kind: comments follow the community rules.',
        ),
      for (final item in _items)
        CommentTile(
          comment: item,
          photos: widget.repository.photos,
          onMore: _busy.contains(item.id) ? null : () => _more(item),
          onReplies: widget.isReplies || item.gone && item.replyCount == 0
              ? null
              : () => _openReplies(item),
        ),
      if (_loading)
        const Padding(
            padding: EdgeInsets.all(16),
            child: Center(child: CircularProgressIndicator()))
      else if (_moreFailed)
        KoloInlineState(
            title: 'More could not be loaded',
            message: 'Check your connection, then try again.',
            icon: Icons.wifi_off,
            actionLabel: 'Try again',
            onAction: () => _load(more: true))
      else if (_cursor != null)
        OutlinedButton(
            key: const ValueKey('load-more'),
            onPressed: () => _load(more: true),
            child: const Text('Show more')),
    ];
    return RefreshIndicator(
      onRefresh: () async => _reload(),
      child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
          children: children),
    );
  }

  Widget _header() => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              ChoiceChip(
                key: const ValueKey('sort-newest'),
                label: const Text('Newest'),
                selected: !_top,
                onSelected: _off
                    ? null
                    : (_) {
                        if (!_top) return;
                        setState(() => _top = false);
                        _load();
                      },
              ),
              ChoiceChip(
                key: const ValueKey('sort-top'),
                label: const Text('Top'),
                selected: _top,
                onSelected: _off
                    ? null
                    : (_) {
                        if (_top) return;
                        setState(() => _top = true);
                        _load();
                      },
              ),
              if (_settings != null)
                TextButton.icon(
                  key: const ValueKey('open-settings'),
                  onPressed: _openSettings,
                  icon: const Icon(Icons.tune),
                  label: const Text('Comment settings'),
                ),
            ]),
      );
}
