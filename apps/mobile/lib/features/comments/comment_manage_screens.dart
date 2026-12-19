import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../../shared/widgets/live_state_view.dart';
import '../business/business_ui.dart' show AttemptKey;
import '../business/live_business_repository.dart';
import '../events/event_ui.dart' show timeLabel;
import '../moderation/report_controller.dart' show reportReasons;
import 'comment_models.dart';
import 'comment_screens.dart';
import 'comment_ui.dart';
import 'live_comments_repository.dart';

/// M-404: report one comment for a reason. Reports are private, one open report per person and comment, and a report
/// does not remove the comment by itself.
class ReportCommentScreen extends StatefulWidget {
  const ReportCommentScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.commentId});
  final LiveCommentsRepository repository;
  final DesignCatalog catalog;
  final String commentId;

  @override
  State<ReportCommentScreen> createState() => _ReportCommentScreenState();
}

class _ReportCommentScreenState extends State<ReportCommentScreen> {
  final _details = TextEditingController();
  final _key = AttemptKey();
  int? _reason;
  bool _busy = false, _sent = false;
  Object? _error;

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final reason = _reason;
    if (reason == null || _busy) return;
    final code = reportReasons[reason].code;
    final details = _details.text.trim();
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.repository.report(widget.commentId, code,
          details: details, key: _key.forContent('$code\n$details'));
      if (mounted) setState(() => _sent = true);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => CommentPage(
        screen: CommentScreens.report,
        catalog: widget.catalog,
        title: 'Report comment',
        child: _sent
            ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const KoloNote(
                  key: ValueKey('report-sent'),
                  title: 'Report sent',
                  message:
                      'Thank you. A reviewer will check this comment. Reporting is private, and you can follow it in My reports.',
                  tone: KoloNoteTone.success,
                ),
                FilledButton(
                    onPressed: () => Navigator.of(context).maybePop(),
                    child: const Text('Done')),
              ])
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const KoloHeadline('Why are you reporting this comment?',
                    size: 22),
                const SizedBox(height: 12),
                if (_error case final error?)
                  CommentActionError(
                      error: error,
                      returnTo: CommentScreens.report,
                      entityId: widget.commentId),
                RadioGroup<int>(
                  groupValue: _reason,
                  onChanged: (value) {
                    if (!_busy) setState(() => _reason = value);
                  },
                  child: Column(children: [
                    for (var i = 0; i < reportReasons.length; i++)
                      RadioListTile<int>(
                        key: ValueKey('reason-$i'),
                        value: i,
                        title: Text(reportReasons[i].label),
                      ),
                  ]),
                ),
                TextField(
                  key: const ValueKey('report-details'),
                  controller: _details,
                  enabled: !_busy,
                  maxLength: 2000,
                  minLines: 2,
                  maxLines: 5,
                  decoration: const InputDecoration(
                      labelText: 'Anything else reviewers should know (optional)'),
                ),
                const SizedBox(height: 8),
                Text(
                    'Reporting is private. Submitting a report does not automatically remove this comment.',
                    style: KoloVibeText.body(12)),
                const SizedBox(height: 16),
                FilledButton(
                  key: const ValueKey('report-submit'),
                  onPressed: _reason == null || _busy ? null : _submit,
                  child: Text(_busy ? 'Sending…' : 'Send report'),
                ),
              ]),
      );
}

/// Splits a typed list of words: one per line or comma.
List<String> parseWords(String value) => [
      for (final part in value.split(RegExp(r'[\n,]')))
        if (part.trim().isNotEmpty) part.trim()
    ];

/// M-406: the creator's comment settings for one video (on or off, held words, pinned comment) and their defaults
/// for new videos. Each save names the version it read; a stale version is refused and the latest is shown.
class CommentSettingsScreen extends StatefulWidget {
  const CommentSettingsScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.videoId});
  final LiveCommentsRepository repository;
  final DesignCatalog catalog;
  final String videoId;

  @override
  State<CommentSettingsScreen> createState() => _CommentSettingsScreenState();
}

class _CommentSettingsScreenState extends State<CommentSettingsScreen> {
  CommentSettings? _settings;
  CommentDefaults? _defaults;
  Object? _error, _saveError;
  bool _loading = true, _busy = false;
  bool _enabled = true, _defaultOpen = true;
  final _words = TextEditingController();
  final _defaultWords = TextEditingController();
  final _videoKey = AttemptKey(), _defaultsKey = AttemptKey();

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _words.dispose();
    _defaultWords.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final settings = await widget.repository.settings(widget.videoId);
      CommentDefaults? defaults;
      try {
        defaults = await widget.repository.defaults();
      } catch (_) {
        defaults = null; // the video's settings still work without the defaults
      }
      if (!mounted) return;
      setState(() {
        _show(settings);
        _showDefaults(defaults);
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error;
          _loading = false;
        });
      }
    }
  }

  void _show(CommentSettings settings) {
    _settings = settings;
    _enabled = settings.enabled;
    _words.text = settings.wordList.join('\n');
  }

  void _showDefaults(CommentDefaults? defaults) {
    _defaults = defaults;
    if (defaults != null) {
      _defaultOpen = defaults.open;
      _defaultWords.text = defaults.wordList.join('\n');
    }
  }

  Future<void> _save(Future<void> Function() run) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _saveError = null;
    });
    try {
      await run();
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('Saved.')));
      }
    } catch (error) {
      if (mounted) setState(() => _saveError = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _saveVideo() => _save(() async {
        final current = _settings!;
        final words = parseWords(_words.text);
        final saved = await widget.repository.saveSettings(widget.videoId,
            enabled: _enabled,
            wordList: words,
            version: current.version,
            key: _videoKey.forContent('${current.version}:$_enabled:$words'));
        _videoKey.reset();
        if (mounted) setState(() => _show(saved));
      });

  Future<void> _unpin() => _save(() async {
        final current = _settings!;
        final version = await widget.repository.pin(widget.videoId, null,
            version: current.version,
            key: _videoKey.forContent('${current.version}:unpin'));
        _videoKey.reset();
        if (mounted) {
          setState(() => _settings = CommentSettings(
              current.enabled, null, current.wordList, version));
        }
      });

  Future<void> _saveDefaults() => _save(() async {
        final current = _defaults!;
        final words = parseWords(_defaultWords.text);
        final saved = await widget.repository.saveDefaults(
            open: _defaultOpen,
            wordList: words,
            version: current.version,
            key: _defaultsKey
                .forContent('${current.version}:$_defaultOpen:$words'));
        _defaultsKey.reset();
        if (mounted) setState(() => _showDefaults(saved));
      });

  void _openHeld() {
    final route = ScreenRoute(CommentScreens.held, entityId: widget.videoId);
    Navigator.of(context).pushNamed(route.name, arguments: route);
  }

  @override
  Widget build(BuildContext context) {
    final Widget child;
    if (_loading) {
      child = const LiveStateView.loading();
    } else if (_error case final error?) {
      child = LiveStateView.failure(error,
          onRetry: _load,
          onSignIn: () => signInForComments(
              context, CommentScreens.settings, widget.videoId));
    } else {
      final settings = _settings!;
      child = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const KoloHeadline('Comments on this video', size: 22),
        const SizedBox(height: 8),
        if (_saveError case final error?)
          CommentActionError(
              error: error,
              returnTo: CommentScreens.settings,
              entityId: widget.videoId),
        SwitchListTile(
          key: const ValueKey('comments-enabled'),
          contentPadding: EdgeInsets.zero,
          title: const Text('Allow comments'),
          subtitle: const Text(
              'When off, existing comments are kept but hidden from everyone, and nobody can post.'),
          value: _enabled,
          onChanged: _busy ? null : (value) => setState(() => _enabled = value),
        ),
        TextField(
          key: const ValueKey('held-words'),
          controller: _words,
          enabled: !_busy,
          minLines: 2,
          maxLines: 6,
          decoration: const InputDecoration(
              labelText: 'Hold comments containing these words',
              helperText:
                  'One word or phrase per line. Matching comments wait for your review.'),
        ),
        const SizedBox(height: 12),
        FilledButton(
            key: const ValueKey('save-video'),
            onPressed: _busy ? null : _saveVideo,
            child: const Text('Save')),
        const SizedBox(height: 16),
        KoloListRow(
            title: 'Held comments',
            subtitle: 'Review comments that matched your words',
            onTap: _openHeld),
        if (settings.pinnedCommentId != null)
          KoloListRow(
              key: const ValueKey('unpin'),
              title: 'Unpin the pinned comment',
              icon: Icons.push_pin_outlined,
              onTap: _busy ? null : _unpin),
        const SizedBox(height: 24),
        const KoloHeadline('Defaults for new videos', size: 22),
        const SizedBox(height: 8),
        if (_defaults == null)
          const KoloNote(
              title: 'Defaults are not available',
              message: 'Your defaults for new videos could not be loaded.')
        else ...[
          SwitchListTile(
            key: const ValueKey('default-open'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Allow comments on new videos'),
            value: _defaultOpen,
            onChanged:
                _busy ? null : (value) => setState(() => _defaultOpen = value),
          ),
          TextField(
            key: const ValueKey('default-words'),
            controller: _defaultWords,
            enabled: !_busy,
            minLines: 2,
            maxLines: 6,
            decoration: const InputDecoration(
                labelText: 'Held words for new videos',
                helperText: 'One word or phrase per line.'),
          ),
          const SizedBox(height: 12),
          OutlinedButton(
              key: const ValueKey('save-defaults'),
              onPressed: _busy ? null : _saveDefaults,
              child: const Text('Save defaults')),
        ],
      ]);
    }
    return CommentPage(
        screen: CommentScreens.settings,
        catalog: widget.catalog,
        title: 'Comment settings',
        child: child);
  }
}

/// M-407: comments on one video held by the creator's word list. The creator releases each (it is published) or
/// removes it. Only a word-list hold can be released.
class HeldCommentsScreen extends StatefulWidget {
  const HeldCommentsScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.videoId});
  final LiveCommentsRepository repository;
  final DesignCatalog catalog;
  final String videoId;

  @override
  State<HeldCommentsScreen> createState() => _HeldCommentsScreenState();
}

class _HeldCommentsScreenState extends State<HeldCommentsScreen> {
  final List<VideoComment> _items = [];
  final Map<String, String> _keys = {};
  final Set<String> _busy = {};
  String? _cursor;
  Object? _error, _actionError;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool more = false}) async {
    setState(() {
      _loading = true;
      if (!more) {
        _error = null;
        _items.clear();
        _cursor = null;
      }
    });
    try {
      final page = await widget.repository
          .held(widget.videoId, cursor: more ? _cursor : null);
      if (!mounted) return;
      setState(() {
        _items.addAll(page.items);
        _cursor = page.nextCursor;
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error;
          _loading = false;
        });
      }
    }
  }

  Future<void> _decide(VideoComment comment, bool release) async {
    if (_busy.contains(comment.id)) return;
    final action = release ? 'release' : 'remove';
    setState(() {
      _busy.add(comment.id);
      _actionError = null;
    });
    try {
      final key =
          _keys.putIfAbsent('$action:${comment.id}', LiveBusinessRepository.newKey);
      if (release) {
        await widget.repository.release(widget.videoId, comment, key: key);
      } else {
        await widget.repository
            .creatorRemove(widget.videoId, comment.id, key: key);
      }
      if (!mounted) return;
      setState(() => _items.removeWhere((item) => item.id == comment.id));
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content:
              Text(release ? 'Comment published.' : 'Comment removed.')));
    } catch (error) {
      if (!mounted) return;
      setState(() => _actionError = error);
    } finally {
      if (mounted) setState(() => _busy.remove(comment.id));
    }
  }

  @override
  Widget build(BuildContext context) {
    final Widget child;
    if (_error case final error?) {
      child = LiveStateView.failure(error,
          onRetry: _load,
          onSignIn: () =>
              signInForComments(context, CommentScreens.held, widget.videoId));
    } else {
      child = ListView(padding: const EdgeInsets.fromLTRB(20, 8, 20, 24), children: [
        const KoloHeadline('Held for your review', size: 22),
        const SizedBox(height: 8),
        Text(
            'These comments matched a word you chose. Only you and each comment\u2019s author can see them.',
            style: KoloVibeText.body(13)),
        const SizedBox(height: 12),
        if (_actionError case final error?)
          CommentActionError(
              error: error,
              returnTo: CommentScreens.held,
              entityId: widget.videoId),
        if (!_loading && _items.isEmpty)
          const KoloNote(
              key: ValueKey('held-empty'),
              title: 'Nothing to review',
              message: 'No comments are waiting for your review.'),
        for (final item in _items) ...[
          CommentTile(comment: item, photos: widget.repository.photos),
          Row(children: [
            Expanded(
              child: FilledButton(
                key: ValueKey('release-${item.id}'),
                onPressed:
                    _busy.contains(item.id) ? null : () => _decide(item, true),
                child: const Text('Publish'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: OutlinedButton(
                key: ValueKey('remove-${item.id}'),
                onPressed:
                    _busy.contains(item.id) ? null : () => _decide(item, false),
                child: const Text('Remove'),
              ),
            ),
          ]),
          const SizedBox(height: 16),
        ],
        if (_loading)
          const Padding(
              padding: EdgeInsets.all(16),
              child: Center(child: CircularProgressIndicator()))
        else if (_cursor != null)
          OutlinedButton(
              onPressed: () => _load(more: true),
              child: const Text('Show more')),
      ]);
    }
    return CommentPage(
        screen: CommentScreens.held,
        catalog: widget.catalog,
        title: 'Held comments',
        scroll: false,
        child: child);
  }
}

/// M-408: the accounts this person blocked from comments, newest first, each with Unblock.
class BlockedAccountsScreen extends StatefulWidget {
  const BlockedAccountsScreen(
      {super.key, required this.repository, required this.catalog});
  final LiveCommentsRepository repository;
  final DesignCatalog catalog;

  @override
  State<BlockedAccountsScreen> createState() => _BlockedAccountsScreenState();
}

class _BlockedAccountsScreenState extends State<BlockedAccountsScreen> {
  final List<BlockedAccount> _items = [];
  final Map<String, String> _keys = {};
  final Set<String> _busy = {};
  String? _cursor;
  Object? _error, _actionError;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load({bool more = false}) async {
    setState(() {
      _loading = true;
      if (!more) {
        _error = null;
        _items.clear();
        _cursor = null;
      }
    });
    try {
      final page =
          await widget.repository.blocks(cursor: more ? _cursor : null);
      if (!mounted) return;
      setState(() {
        _items.addAll(page.items);
        _cursor = page.nextCursor;
        _loading = false;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error;
          _loading = false;
        });
      }
    }
  }

  Future<void> _unblock(BlockedAccount account) async {
    if (_busy.contains(account.accountId)) return;
    setState(() {
      _busy.add(account.accountId);
      _actionError = null;
    });
    try {
      await widget.repository.unblock(account.accountId,
          key: _keys.putIfAbsent(
              account.accountId, LiveBusinessRepository.newKey));
      if (!mounted) return;
      setState(() =>
          _items.removeWhere((item) => item.accountId == account.accountId));
      ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('${account.displayName} is unblocked.')));
    } catch (error) {
      if (mounted) setState(() => _actionError = error);
    } finally {
      if (mounted) setState(() => _busy.remove(account.accountId));
    }
  }

  @override
  Widget build(BuildContext context) {
    final Widget child;
    if (_error case final error?) {
      child = LiveStateView.failure(error,
          onRetry: _load,
          onSignIn: () =>
              signInForComments(context, CommentScreens.blocked, null));
    } else {
      child = ListView(padding: const EdgeInsets.fromLTRB(20, 8, 20, 24), children: [
        const KoloHeadline('Blocked accounts', size: 22),
        const SizedBox(height: 8),
        Text(
            'You and the accounts here do not see each other\u2019s comments or replies.',
            style: KoloVibeText.body(13)),
        const SizedBox(height: 12),
        if (_actionError case final error?)
          CommentActionError(error: error, returnTo: CommentScreens.blocked),
        if (!_loading && _items.isEmpty)
          const KoloNote(
              key: ValueKey('blocked-empty'),
              title: 'No blocked accounts',
              message:
                  'To block someone, open the options on one of their comments.'),
        for (final item in _items)
          Container(
            key: ValueKey('blocked-${item.accountId}'),
            decoration: const BoxDecoration(
                border: Border(bottom: BorderSide(color: KoloVibeColors.line))),
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Row(children: [
              KoloAvatar(name: item.displayName, size: 36),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(item.displayName,
                          style: KoloVibeText.body(15,
                              weight: FontWeight.w600,
                              color: KoloVibeColors.navy)),
                      Text('Blocked ${timeLabel(item.createdAt)}',
                          style: KoloVibeText.body(12)),
                    ]),
              ),
              TextButton(
                key: ValueKey('unblock-${item.accountId}'),
                onPressed: _busy.contains(item.accountId)
                    ? null
                    : () => _unblock(item),
                child: const Text('Unblock'),
              ),
            ]),
          ),
        if (_loading)
          const Padding(
              padding: EdgeInsets.all(16),
              child: Center(child: CircularProgressIndicator()))
        else if (_cursor != null)
          OutlinedButton(
              onPressed: () => _load(more: true),
              child: const Text('Show more')),
      ]);
    }
    return CommentPage(
        screen: CommentScreens.blocked,
        catalog: widget.catalog,
        title: 'Blocked accounts',
        scroll: false,
        child: child);
  }
}
