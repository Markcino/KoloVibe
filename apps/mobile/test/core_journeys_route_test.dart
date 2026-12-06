import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/app_dependencies.dart';
import 'package:kolovibe/app/app_session.dart';
import 'package:kolovibe/app/routes/creator_routes.dart';
import 'package:kolovibe/app/routes/account_routes.dart';
import 'package:kolovibe/app/routes/route_context.dart';
import 'package:kolovibe/app/routes/trust_routes.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/account/live_account_screen.dart';
import 'package:kolovibe/features/account/live_account_flow.dart';
import 'package:kolovibe/features/creators/live_become_creator_screen.dart';
import 'package:kolovibe/features/moderation/live_report_screen.dart';
import 'package:kolovibe/features/points/live_points_screen.dart';
import 'package:kolovibe/features/system/system_ui.dart';

import 'fl_a_support.dart';
import 'support/audit_harness.dart' show settleAsync;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late DesignCatalog catalog;
  setUpAll(() async => catalog = await DesignCatalog.load());

  RouteContext context(
    int screen,
    AppDependencies dependencies, {
    String? entityId,
  }) => RouteContext(
    route: ScreenRoute(screen, entityId: entityId),
    catalog: catalog,
    dependencies: dependencies,
    session: AppSession(),
  );

  group('closed-by-default core capabilities', () {
    test('gateway configuration alone does not construct points access', () {
      final closed = AppDependencies.live(
        'https://api.example.test/api/v1',
        creatorOnboardingEnabled: false,
        pointsEnabled: false,
        moderationEnabled: false,
      );
      expect(closed.livePoints, isNull);
      expect(closed.pointsEnabled, isFalse);
      expect(closed.creatorOnboardingEnabled, isFalse);
      expect(closed.moderationEnabled, isFalse);
    });

    test(
      'creator onboarding routes remain protected while its flag is closed',
      () {
        final closed = AppDependencies.live(
          'https://api.example.test/api/v1',
          creatorOnboardingEnabled: false,
        );
        expect(
          creatorRoute(context(36, closed)),
          isA<CapabilityUnavailableScreen>(),
        );
        expect(
          creatorRoute(context(37, closed)),
          isA<CapabilityUnavailableScreen>(),
        );
        for (final upload in [41, 42, 43, 44]) {
          expect(
            creatorRoute(context(upload, closed)),
            isA<CapabilityUnavailableScreen>(),
            reason: 'M-$upload',
          );
        }
        final open = AppDependencies.live(
          'https://api.example.test/api/v1',
          creatorOnboardingEnabled: true,
        );
        expect(creatorRoute(context(36, open)), isA<LiveBecomeCreatorScreen>());
      },
    );

    test('points, reports and appeals each need their existing flag', () {
      final closed = AppDependencies.live(
        'https://api.example.test/api/v1',
        pointsEnabled: false,
        moderationEnabled: false,
      );
      expect(
        trustRoute(context(61, closed)),
        isA<CapabilityUnavailableScreen>(),
      );
      expect(
        trustRoute(
          context(71, closed, entityId: '00000000-0000-4000-8000-000000000071'),
        ),
        isA<CapabilityUnavailableScreen>(),
      );

      final points = AppDependencies.live(
        'https://api.example.test/api/v1',
        pointsEnabled: true,
      );
      expect(trustRoute(context(61, points)), isA<LivePointsScreen>());
      final moderation = AppDependencies.live(
        'https://api.example.test/api/v1',
        moderationEnabled: true,
      );
      expect(
        trustRoute(
          context(
            71,
            moderation,
            entityId: '00000000-0000-4000-8000-000000000071',
          ),
        ),
        isA<LiveReportScreen>(),
      );
    });

    test('sign-in return routes are allowlisted to enabled capabilities', () {
      final closed = AppDependencies.live(
        'https://api.example.test/api/v1',
        pointsEnabled: false,
      );
      final denied = accountRoute(
        RouteContext(
          route: const ScreenRoute(4, returnTo: 61),
          catalog: catalog,
          dependencies: closed,
          session: AppSession(),
        ),
      ) as LiveAccountFlowScreen;
      expect(denied.returnTo, isNull);

      final open = AppDependencies.live(
        'https://api.example.test/api/v1',
        pointsEnabled: true,
      );
      final allowed = accountRoute(
        RouteContext(
          route: const ScreenRoute(4, returnTo: 61),
          catalog: catalog,
          dependencies: open,
          session: AppSession(),
        ),
      ) as LiveAccountFlowScreen;
      expect(allowed.returnTo, 61);
      expect(allowed.allowFlaggedReturn, isTrue);
    });
  });

  group('profile navigation', () {
    Widget host(Widget screen) => MaterialApp(
      home: screen,
      onGenerateRoute: (settings) => MaterialPageRoute<void>(
        builder: (_) => Scaffold(body: Text('Destination ${settings.name}')),
      ),
    );

    testWidgets(
      'viewer onboarding link appears only when enabled and opens M-036',
      (tester) async {
        final viewer = AccountFixture(roles: const ['user']).account;
        await tester.pumpWidget(
          host(LiveAccountScreen(repository: viewer, catalog: catalog)),
        );
        await settleAsync(tester);
        expect(find.text('Become a creator'), findsNothing);

        await tester.pumpWidget(
          host(
            LiveAccountScreen(
              repository: viewer,
              catalog: catalog,
              creatorOnboarding: true,
            ),
          ),
        );
        await settleAsync(tester);
        expect(find.text('Become a creator'), findsOneWidget);
        await tester.tap(find.text('Become a creator'));
        await settleAsync(tester);
        expect(find.text('Destination /mobile/M-036'), findsOneWidget);
      },
    );

    testWidgets('points and moderation entries remain hidden unless enabled', (
      tester,
    ) async {
      final creator = AccountFixture().account;
      await tester.pumpWidget(
        host(LiveAccountScreen(repository: creator, catalog: catalog)),
      );
      await settleAsync(tester);
      expect(find.text('Lone Stars'), findsNothing);
      expect(find.text('Account status'), findsNothing);

      await tester.pumpWidget(
        host(
          LiveAccountScreen(
            repository: creator,
            catalog: catalog,
            points: true,
            moderation: true,
          ),
        ),
      );
      await settleAsync(tester);
      expect(find.text('Lone Stars'), findsOneWidget);
      expect(find.text('Account status'), findsOneWidget);
    });
  });
}
