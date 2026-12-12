import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import 'notification_screens.dart';
import 'notification_ui.dart';
import 'push_registration.dart';

/// M-423 Enable notifications and M-424 Notification permission denied (FP-NT NT-R-005, DEC-P2-27 O10).
///
/// The system prompt is shown only from M-423, after the person chooses to turn push on. When the phone has refused,
/// M-424 explains how to allow it in the phone's settings; the app never asks again on its own.
class PushSetupScreen extends StatefulWidget {
  const PushSetupScreen({
    super.key,
    required this.push,
    required this.catalog,
    this.screen = NotificationScreens.enablePush,
  });
  final PushRegistration push;
  final DesignCatalog catalog;
  final int screen;

  @override
  State<PushSetupScreen> createState() => _PushSetupScreenState();
}

enum _Stage { loading, off, on, denied, failed }

class _PushSetupScreenState extends State<PushSetupScreen> {
  _Stage stage = _Stage.loading;
  bool busy = false;

  bool get deniedScreen => widget.screen == NotificationScreens.pushDenied;

  @override
  void initState() {
    super.initState();
    check();
  }

  Future<void> check() async {
    setState(() => stage = _Stage.loading);
    try {
      final permission = await widget.push.status();
      final next = switch (permission) {
        PushPermission.granted =>
          await widget.push.sync() ? _Stage.on : _Stage.failed,
        PushPermission.denied => _Stage.denied,
        PushPermission.notDetermined => _Stage.off,
      };
      if (mounted) setState(() => stage = next);
    } catch (_) {
      if (mounted) setState(() => stage = _Stage.failed);
    }
  }

  Future<void> enable() async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final permission = await widget.push.enable();
      if (!mounted) return;
      if (permission == PushPermission.denied && !deniedScreen) {
        const route = ScreenRoute(NotificationScreens.pushDenied);
        await Navigator.of(context)
            .pushReplacementNamed(route.name, arguments: route);
        return;
      }
      setState(() => stage = switch (permission) {
            PushPermission.granted =>
              widget.push.deviceId == null ? _Stage.failed : _Stage.on,
            PushPermission.denied => _Stage.denied,
            PushPermission.notDetermined => _Stage.off,
          });
    } catch (_) {
      if (mounted) setState(() => stage = _Stage.failed);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> openSettings() async {
    final opened = await widget.push.device.openAppSettings();
    if (!opened && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
          content: Text(
              'Open your phone’s Settings, find KoloVibe, and allow notifications.')));
    }
  }

  Widget action(String label, VoidCallback? onPressed, {Key? key}) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: FilledButton(key: key, onPressed: onPressed, child: Text(label)),
      );

  List<Widget> body() => switch (stage) {
        _Stage.loading => const [
            Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: CircularProgressIndicator())),
          ],
        _Stage.on => const [
            KoloNote(
                key: ValueKey('push-on'),
                title: 'Push is on for this phone',
                message:
                    'Notices you allow in your notification choices can now reach this phone. Signing out stops them.',
                tone: KoloNoteTone.success),
          ],
        _Stage.off => [
            Text(
                'Get a notice on this phone when something needs you, like a reply, an order update or a sign-in from a new device. You choose which kinds in your notification choices.',
                style: KoloVibeText.body(14, height: 1.5)),
            action('Turn on notifications', busy ? null : enable,
                key: const ValueKey('enable-push')),
          ],
        _Stage.denied => [
            const KoloNote(
                key: ValueKey('push-denied'),
                title: 'Notifications are off for KoloVibe',
                message:
                    'Your phone is blocking KoloVibe notifications. To get them, allow notifications for KoloVibe in your phone’s settings, then come back. Your inbox still shows every notice.',
                tone: KoloNoteTone.alert),
            action('Open phone settings', openSettings,
                key: const ValueKey('open-settings')),
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: OutlinedButton(
                  key: const ValueKey('check-again'),
                  onPressed: check,
                  child: const Text('I’ve allowed them')),
            ),
          ],
        _Stage.failed => [
            const KoloNote(
                key: ValueKey('push-failed'),
                title: 'This phone couldn’t be set up for push',
                message:
                    'Check your connection and try again. Your inbox and email notices still work.',
                tone: KoloNoteTone.alert),
            action('Try again', check, key: const ValueKey('retry-push')),
          ],
      };

  @override
  Widget build(BuildContext context) => NotificationPage(
        screen: widget.screen,
        catalog: widget.catalog,
        heading:
            deniedScreen ? 'Notifications are blocked' : 'Push notifications',
        child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch, children: body()),
      );
}
