import 'dart:convert';

import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../../shared/widgets/live_state_view.dart';
import '../business/business_ui.dart';
import 'live_notifications_repository.dart';
import 'notification_models.dart';
import 'notification_screens.dart';
import 'notification_ui.dart';

/// Loads the preferences once, shows the shared loading and failure states, and reloads after a version conflict.
abstract class _PreferencesState<T extends StatefulWidget> extends State<T> {
  LiveNotificationsRepository get repository;
  int get screen;

  NotificationPreferences? preferences;
  Object? loadError, sendError;
  bool loading = true, busy = false;
  final attempt = AttemptKey();

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    setState(() {
      loading = true;
      loadError = null;
    });
    try {
      final value = await repository.preferences();
      if (!mounted) return;
      setState(() {
        preferences = value;
        loading = false;
      });
      loaded(value);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        loadError = error;
        loading = false;
      });
    }
  }

  /// Called after every successful load or save.
  void loaded(NotificationPreferences value) {}

  /// Saves [value] (and [quietHours] when given) with one key per attempt, reused on retry of the same content. A
  /// version conflict reloads the latest choices.
  Future<bool> send(NotificationPreferences value,
      {QuietHours? quietHours, required String saved}) async {
    if (busy) return false;
    final fingerprint = jsonEncode({
      'categories': [for (final row in value.categories) row.toJson()],
      if (quietHours != null) 'quiet_hours': quietHours.toJson(),
      'version': value.version,
    });
    setState(() {
      busy = true;
      sendError = null;
    });
    try {
      final result = await repository.save(value,
          quietHours: quietHours, key: attempt.forContent(fingerprint));
      attempt.reset();
      if (!mounted) return false;
      setState(() => preferences = result);
      loaded(result);
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(saved)));
      return true;
    } catch (error) {
      if (!mounted) return false;
      if (needsSignIn(error)) {
        setState(() {
          preferences = null;
          sendError = null;
          loadError = error;
        });
        return false;
      }
      setState(() => sendError = error);
      if (error is ApiFailure && error.code == 'version_conflict') {
        attempt.reset();
        await load();
      }
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void signIn() => signInForNotifications(context, screen);

  /// The loading and failure states, or null once the preferences are here.
  Widget? state() {
    if (loading) return const LiveStateView.loading();
    if (loadError != null) {
      return LiveStateView.failure(loadError!, onRetry: load, onSignIn: signIn);
    }
    return null;
  }
}

// ---- M-422 Notification preferences (the redesign of M-086) -------------------------------------------------------

class NotificationPreferencesScreen extends StatefulWidget {
  const NotificationPreferencesScreen({
    super.key,
    required this.repository,
    required this.catalog,
    this.screen = NotificationScreens.preferences,
    this.pushAvailable = false,
  });
  final LiveNotificationsRepository repository;
  final DesignCatalog catalog;

  /// Whether this build can register the phone for push (M-423).
  final bool pushAvailable;

  /// M-422, or M-086 when opened from the Profile settings.
  final int screen;

  @override
  State<NotificationPreferencesScreen> createState() =>
      _NotificationPreferencesScreenState();
}

class _NotificationPreferencesScreenState
    extends _PreferencesState<NotificationPreferencesScreen> {
  @override
  LiveNotificationsRepository get repository => widget.repository;
  @override
  int get screen => widget.screen;

  Future<void> _change(
      CategoryChoice row, NotificationChannel channel, bool value) async {
    final current = preferences;
    if (current == null) return;
    await send(current.withChoice(row.withChannel(channel, value)),
        saved: 'Notification choices saved.');
  }

  Widget _category(CategoryChoice row) {
    final label = categoryLabel(row.category);
    if (row.category == NotificationCategory.marketing) {
      return Padding(
        padding: const EdgeInsets.only(top: 8, bottom: 8),
        child: KoloNote(
          title: label,
          message:
              'KoloVibe does not send marketing notifications, so there is nothing to turn on here.',
        ),
      );
    }
    return Column(
      key: ValueKey('category-${categoryCode(row.category)}'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 16),
        Semantics(
          header: true,
          child: Text(label,
              style: KoloVibeText.heading(20, color: KoloVibeColors.navy)),
        ),
        const SizedBox(height: 4),
        Text(categoryDescription(row.category),
            style: KoloVibeText.body(13, height: 1.4)),
        const SizedBox(height: 8),
        for (final channel in NotificationChannel.values)
          _switch(row, channel, label),
      ],
    );
  }

  Widget _switch(
      CategoryChoice row, NotificationChannel channel, String label) {
    final required = isMandatory(row.category, channel);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Material(
        color: Colors.white,
        child: SwitchListTile(
          key: ValueKey(
              'switch-${categoryCode(row.category)}-${channelCode(channel)}'),
          title: Text('$label · ${channelLabel(channel)}'),
          subtitle: required ? const Text('Required') : null,
          value: required || row.channel(channel),
          onChanged:
              required || busy ? null : (value) => _change(row, channel, value),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final current = preferences;
    return NotificationPage(
      screen: widget.screen,
      catalog: widget.catalog,
      title: 'Notification preferences',
      heading: 'Notification choices',
      child: state() ??
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                  'Your inbox stays available. Required security and account notices cannot be turned off.',
                  style: KoloVibeText.body(14, height: 1.4)),
              const SizedBox(height: 12),
              if (widget.pushAvailable)
                KoloListRow(
                  key: const ValueKey('open-push-setup'),
                  title: 'Push on this phone',
                  subtitle: 'Turn on or check push notifications here',
                  divider: false,
                  onTap: () {
                    const route = ScreenRoute(NotificationScreens.enablePush);
                    Navigator.of(context)
                        .pushNamed(route.name, arguments: route);
                  },
                )
              else
                const KoloNote(
                  title: 'Push on this phone',
                  message:
                      'This version of the app does not register this phone for push notifications, so push notices do not reach it yet. Your push choices are still saved to your account.',
                ),
              if (sendError != null)
                NotificationSendError(
                    error: sendError!, returnTo: widget.screen),
              for (final category in NotificationCategory.values)
                if (current![category] case final row?) _category(row),
              const SizedBox(height: 8),
              KoloListRow(
                key: const ValueKey('open-quiet-hours'),
                title: 'Quiet hours',
                subtitle: current!.quietHours.enabled
                    ? 'On, ${current.quietHours.start} to ${current.quietHours.end}'
                    : 'Off',
                divider: false,
                onTap: () async {
                  const route = ScreenRoute(NotificationScreens.quietHours);
                  await Navigator.of(context)
                      .pushNamed(route.name, arguments: route);
                  // Quiet hours are saved at a new version: read it again so the next change is not refused.
                  if (mounted) await load();
                },
              ),
            ],
          ),
    );
  }
}

// ---- M-425 Quiet hours --------------------------------------------------------------------------------------------

class QuietHoursScreen extends StatefulWidget {
  const QuietHoursScreen(
      {super.key, required this.repository, required this.catalog});
  final LiveNotificationsRepository repository;
  final DesignCatalog catalog;

  @override
  State<QuietHoursScreen> createState() => _QuietHoursScreenState();
}

class _QuietHoursScreenState extends _PreferencesState<QuietHoursScreen> {
  @override
  LiveNotificationsRepository get repository => widget.repository;
  @override
  int get screen => NotificationScreens.quietHours;

  final _form = GlobalKey<FormState>();
  final timezone = TextEditingController(),
      start = TextEditingController(),
      end = TextEditingController();
  bool enabled = false;

  static final _zone =
      RegExp(r'^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){0,2}$');

  @override
  void dispose() {
    for (final controller in [timezone, start, end]) {
      controller.dispose();
    }
    super.dispose();
  }

  @override
  void loaded(NotificationPreferences value) {
    final quiet = value.quietHours;
    setState(() {
      enabled = quiet.enabled;
      if (quiet.timezone != null) timezone.text = quiet.timezone!;
      if (quiet.start != null) start.text = quiet.start!;
      if (quiet.end != null) end.text = quiet.end!;
    });
  }

  String? _zoneError(String? value) {
    final text = value?.trim() ?? '';
    if (!enabled) return null;
    if (text.isEmpty) return 'Enter a time zone.';
    if (text.length > 64 || !_zone.hasMatch(text)) {
      return 'Enter a time zone name such as Africa/Monrovia.';
    }
    return null;
  }

  String? _timeError(String? value) {
    if (!enabled) return null;
    final text = value?.trim() ?? '';
    if (!QuietHours.validClock(text)) {
      return 'Enter a 24-hour time such as 22:00.';
    }
    return null;
  }

  Future<void> _save() async {
    final current = preferences;
    if (current == null || busy) return;
    if (!_form.currentState!.validate()) return;
    final quiet = enabled
        ? QuietHours.on(
            timezone: timezone.text.trim(),
            start: start.text.trim(),
            end: end.text.trim())
        : const QuietHours.off();
    if (quiet.enabled && quiet.start == quiet.end) {
      setState(() => sendError = const FormatException('Same start and end'));
      return;
    }
    await send(current, quietHours: quiet, saved: 'Quiet hours saved.');
  }

  String _sendText(Object error) => error is FormatException
      ? 'The start and end must be different times.'
      : notificationFailureText(error);

  @override
  Widget build(BuildContext context) => NotificationPage(
        screen: NotificationScreens.quietHours,
        catalog: widget.catalog,
        heading: 'Quiet hours',
        child: state() ??
            Form(
              key: _form,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Material(
                    color: Colors.white,
                    child: SwitchListTile(
                      key: const ValueKey('quiet-hours-switch'),
                      title: const Text('Quiet hours'),
                      value: enabled,
                      onChanged: busy
                          ? null
                          : (value) => setState(() {
                                enabled = value;
                                sendError = null;
                              }),
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text(
                      'During quiet hours, activity push notices are held back. Security, account and order notices are not.',
                      style: KoloVibeText.body(14, height: 1.4)),
                  const SizedBox(height: 16),
                  KoloTextField(
                    key: const ValueKey('quiet-timezone'),
                    label: 'Time zone',
                    controller: timezone,
                    hint: 'For example, Africa/Monrovia',
                    maxLength: 64,
                    readOnly: !enabled,
                    validator: _zoneError,
                  ),
                  KoloTextField(
                    key: const ValueKey('quiet-start'),
                    label: 'Starts (24-hour time)',
                    controller: start,
                    hint: '22:00',
                    maxLength: 5,
                    keyboardType: TextInputType.datetime,
                    readOnly: !enabled,
                    validator: _timeError,
                  ),
                  KoloTextField(
                    key: const ValueKey('quiet-end'),
                    label: 'Ends (24-hour time)',
                    controller: end,
                    hint: '07:00',
                    maxLength: 5,
                    keyboardType: TextInputType.datetime,
                    readOnly: !enabled,
                    validator: _timeError,
                  ),
                  if (sendError != null)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: KoloInlineState(
                        title: 'Not saved',
                        message: _sendText(sendError!),
                        icon: Icons.error_outline,
                        actionLabel: needsSignIn(sendError!) ? 'Sign in' : null,
                        onAction: needsSignIn(sendError!) ? signIn : null,
                      ),
                    ),
                  FilledButton(
                    key: const ValueKey('quiet-save'),
                    onPressed: busy ? null : _save,
                    child: Text(busy ? 'Saving' : 'Save quiet hours'),
                  ),
                ],
              ),
            ),
      );
}
