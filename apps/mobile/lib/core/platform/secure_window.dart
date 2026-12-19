import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

/// Audit MB-10 (MASVS-PLATFORM): keeps sensitive screens out of screenshots, screen recordings and the app switcher.
///
/// While at least one [SecureWindowScope] is mounted the native side protects the window: Android sets
/// `FLAG_SECURE` (no screenshot, no recording, a blank app-switcher preview); iOS, which offers no screenshot block to
/// apps, covers the window before the system takes its app-switcher snapshot. A platform without the channel (tests,
/// desktop) simply does nothing.
class SecureWindow {
  SecureWindow._();

  static const channel = MethodChannel('kolovibe/secure_window');
  static int _holders = 0;

  /// How many mounted scopes currently ask for protection.
  static int get holders => _holders;

  static void acquire() {
    _holders++;
    if (_holders == 1) _send(true);
  }

  static void release() {
    if (_holders == 0) return;
    _holders--;
    if (_holders == 0) _send(false);
  }

  static Future<void> _send(bool secure) async {
    try {
      await channel.invokeMethod<void>('setSecure', {'secure': secure});
    } on MissingPluginException {
      // No native side (widget tests, unsupported platform).
    } on PlatformException {
      // The protection is best effort; the screen itself still works.
    }
  }
}

/// Protects the window for as long as [child] is mounted. Scopes nest: the window stays protected until the last
/// one is removed.
class SecureWindowScope extends StatefulWidget {
  const SecureWindowScope({super.key, required this.child});
  final Widget child;

  @override
  State<SecureWindowScope> createState() => _SecureWindowScopeState();
}

class _SecureWindowScopeState extends State<SecureWindowScope> {
  @override
  void initState() {
    super.initState();
    SecureWindow.acquire();
  }

  @override
  void dispose() {
    SecureWindow.release();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
