import 'package:flutter/material.dart';
import 'app/kolovibe_app.dart';
import 'app/startup_config.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  const gateway = String.fromEnvironment('KOLOVIBE_API_URL');
  runApp(KoloVibeApp(dependencies: startupDependencies(gateway)));
}
