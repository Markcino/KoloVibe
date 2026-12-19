import 'package:flutter/foundation.dart' show kReleaseMode;

import 'app_dependencies.dart';

/// Audit MB-11: the services a build talks to. A development build without `KOLOVIBE_API_URL` runs with the
/// unavailable adapters, so the app can be opened with no gateway. A release build without it fails at start instead
/// of shipping an app in which nearly every screen says "not connected".
AppDependencies startupDependencies(String gateway,
    {bool release = kReleaseMode}) {
  final value = gateway.trim();
  if (value.isEmpty) {
    if (release) {
      throw StateError(
          'KOLOVIBE_API_URL is required for a release build (--dart-define=KOLOVIBE_API_URL=...).');
    }
    return const AppDependencies.unavailable();
  }
  return AppDependencies.live(value);
}
