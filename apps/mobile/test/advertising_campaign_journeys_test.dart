import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/core/platform/secure_window.dart';
import 'package:kolovibe/core/security/secure_storage_options.dart';
import 'package:kolovibe/features/advertising/advertising_campaign_screens.dart';
import 'package:kolovibe/features/advertising/advertising_closed_screens.dart';
import 'package:kolovibe/features/advertising/advertising_creative_screens.dart';
import 'package:kolovibe/features/advertising/advertising_models.dart';
import 'package:kolovibe/features/advertising/advertising_screens.dart';
import 'package:kolovibe/features/advertising/advertising_team_screens.dart';
import 'package:kolovibe/features/advertising/advertising_ui.dart';
import 'package:kolovibe/features/advertising/live_advertising_repository.dart';
import 'package:kolovibe/shared/widgets/kolo_components.dart';

import 'support/audit_harness.dart' show AuditViewport, settleAsync;
import 'support/business_harness.dart';
import 'support/business_screen_harness.dart';

const advertiserId = '00000000-0000-4000-8000-0000000003a1';
const campaignId = '00000000-0000-4000-8000-0000000003b1';
const creativeId = '00000000-0000-4000-8000-0000000003c1';
const versionId = '00000000-0000-4000-8000-0000000003d1';
const oldVersionId = '00000000-0000-4000-8000-0000000003d0';
const placementId = '00000000-0000-4000-8000-0000000003e1';
const businessTarget = '00000000-0000-4000-8000-0000000003f1';

const campaignPath = '/advertisers/$advertiserId/campaigns/$campaignId';
const creativePath = '$campaignPath/creatives/$creativeId';

const campaignTarget = AdvertisingCampaignTarget(advertiserId, campaignId);
const creativeTarget =
    AdvertisingCreativeTarget(advertiserId, campaignId, creativeId);

// A proof-shaped value made at run time, never a literal secret.
final stepUpToken = List.filled(40, 'k').join();

Map<String, dynamic> advertiserJson({String role = 'owner'}) => {
      'id': advertiserId,
      'state': 'verified',
      'version': 1,
      'display_name': 'River Shop',
      'membership_role': role,
      'verification_state': 'approved',
    };

Map<String, dynamic> campaignJson(
        {String state = 'draft',
        List<String> creatives = const [creativeId],
        int version = 3}) =>
    {
      'id': campaignId,
      'state': state,
      'version': version,
      'name': 'December launch',
      'starts_at': '2099-12-10T10:00:00+00:00',
      'ends_at': '2099-12-20T10:00:00+00:00',
      'placement_id': placementId,
      'budget': {'amount': '125.00', 'currency': 'USD'},
      'review_state': state == 'draft' ? 'not_submitted' : 'approved',
      'creative_ids': creatives,
    };

Map<String, dynamic> creativeJson(
        {String id = creativeId,
        String state = 'draft',
        String? review,
        String? reason,
        int version = 1,
        String headline = 'Fresh fish daily'}) =>
    {
      'id': id,
      'state': state,
      'version': version,
      'headline': headline,
      'destination': {'kind': 'business_listing', 'ref': businessTarget},
      'review_state': review ?? (state == 'draft' ? 'not_submitted' : state),
      if (reason != null) 'reason_code': reason,
    };

Reply ok(Map<String, dynamic> body, [int status = 200]) =>
    (status: status, body: body);

Reply refused(int status, String code) =>
    (status: status, body: {'detail': 'Refused', 'code': code});

class AdBed {
  AdBed(Reply Function(Recorded) answer)
      : harness = BusinessHarness(answer: answer) {
    repository = LiveAdvertisingRepository(harness.account);
    bed = ScreenBed(harness);
  }
  final BusinessHarness harness;
  late final LiveAdvertisingRepository repository;
  late final ScreenBed bed;

  List<Recorded> sent(String method) =>
      harness.requests.where((r) => r.method == method).toList();
}

/// The standard Advertising service: an owner of a verified advertiser with one draft campaign and one creative
/// whose latest version is [latest] (older versions are superseded).
Reply Function(Recorded) service({
  String role = 'owner',
  Map<String, dynamic>? campaign,
  Map<String, dynamic>? latest,
  Reply Function(Recorded)? commands,
}) {
  final current = latest ?? creativeJson();
  return (request) {
    final custom = commands?.call(request);
    if (custom != null && custom.status != 0) return custom;
    return switch ((request.method, request.path)) {
      ('GET', '/advertisers/$advertiserId') => ok(advertiserJson(role: role)),
      ('GET', campaignPath) => ok(campaign ?? campaignJson()),
      ('GET', creativePath) => ok(current),
      ('GET', '$creativePath/versions') => ok({
          'items': [
            creativeJson(
                id: oldVersionId,
                state: 'superseded',
                review: 'not_submitted',
                headline: 'Old headline'),
            {...current, 'id': versionId},
          ],
          'next_cursor': null,
        }),
      _ => failure(404),
    };
  };
}

const none = (status: 0, body: <String, dynamic>{});

Future<void> pickMoment(WidgetTester tester, String key) async {
  await tester.ensureVisible(find.byKey(ValueKey(key)));
  await tester.tap(find.byKey(ValueKey(key)));
  await tester.pumpAndSettle();
  await tester.tap(find.text('OK'));
  await tester.pumpAndSettle();
  await tester.tap(find.text('OK'));
  await tester.pumpAndSettle();
}

Future<void> enter(WidgetTester tester, String label, String value) async {
  final field = find.descendant(
      of: find.widgetWithText(KoloTextField, label),
      matching: find.byType(TextFormField));
  await tester.ensureVisible(field);
  await tester.enterText(field, value);
  await tester.pump();
}

Future<void> press(WidgetTester tester, String key) async {
  await tester.ensureVisible(find.byKey(ValueKey(key)));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(ValueKey(key)));
  await settleAsync(tester);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('Advertising route registry', () {
    test('every frame M-220 to M-243 is a registered Advertising route', () {
      for (var screen = 220; screen <= 243; screen++) {
        final route = ScreenRoute(screen);
        expect(route.valid && route.isAdvertising, isTrue, reason: 'M-$screen');
      }
      expect(const ScreenRoute(244).isAdvertising, isFalse);
      expect(const ScreenRoute(219).isAdvertising, isFalse);
    });

    test('targets round-trip and refuse malformed entities', () {
      expect(AdvertisingCreativeTarget.decode(creativeTarget.encoded)!.creativeId,
          creativeId);
      const version = AdvertisingVersionTarget(creativeTarget, versionId);
      expect(AdvertisingVersionTarget.decode(version.encoded)!.versionId,
          versionId);
      expect(AdvertisingCreativeTarget.decode(campaignTarget.encoded), isNull);
      expect(AdvertisingVersionTarget.decode('$advertiserId/x/y/z'), isNull);
    });

    test('closed routes are exactly those without a Gateway operation', () {
      expect(
          AdvertisingClosedScreens.reasons.keys.toSet(),
          {223, 232, 237, 238, 239, 240, 241, 242, 243});
    });
  });

  group('Advertising repository commands', () {
    test('creates a draft campaign with UTC times and an idempotency key',
        () async {
      final flow = AdBed((_) => ok(campaignJson(), 202));
      await flow.repository.createCampaign(
        advertiserId,
        AdvertisingCampaignDraft(
          name: ' December launch ',
          startsAt: DateTime.utc(2099, 12, 10, 10),
          endsAt: DateTime.utc(2099, 12, 20, 10),
          placementId: placementId,
          budget: advertisingMoneyFromInput('125.00', 'usd'),
        ),
        key: LiveAdvertisingRepository.newKey(),
      );
      final request = flow.harness.last;
      expect(request.method, 'POST');
      expect(request.path, '/advertisers/$advertiserId/campaigns');
      expectKey(request);
      expect(request.body, {
        'name': 'December launch',
        'starts_at': '2099-12-10T10:00:00.000Z',
        'ends_at': '2099-12-20T10:00:00.000Z',
        'placement_id': placementId,
        'budget': {'amount': '125.00', 'currency': 'USD'},
      });
    });

    test('a budget raise carries the step-up proof for that campaign only',
        () async {
      final flow = AdBed((request) => request.path == '/me/step-up'
          ? ok({
              'step_up_token': stepUpToken,
              'purpose': LiveAdvertisingRepository.budgetRaisePurpose,
              'expires_at': DateTime.now()
                  .toUtc()
                  .add(const Duration(minutes: 5))
                  .toIso8601String(),
            })
          : ok(campaignJson(state: 'approved'), 202));
      final password = List.filled(12, 'p').join();
      final proof = await flow.repository.confirmBudgetRaise(campaignId, password);
      expect(flow.harness.last.body, {
        'current_password': password,
        'purpose': 'p2_post_advertisers_id_campaigns_campaign_budget',
        'resource_id': campaignId,
      });
      await flow.repository.changeBudget(advertiserId, campaignId, 3,
          advertisingMoneyFromInput('200.00', 'USD'),
          key: LiveAdvertisingRepository.newKey(), proof: proof);
      expect(flow.harness.last.path, '$campaignPath/budget');
      expect(flow.harness.last.headers['X-Step-Up-Token'], stepUpToken);
      expect(flow.harness.last.body, {
        'version': 3,
        'budget': {'amount': '200.00', 'currency': 'USD'},
      });
    });

    test('refuses invalid content before anything is sent', () async {
      final flow = AdBed((_) => ok(creativeJson(), 202));
      await expectLater(
          flow.repository.createCreative(
              advertiserId,
              campaignId,
              const AdvertisingCreativeContent(
                  headline: '<b>Sale</b>',
                  body: '',
                  destination:
                      AdvertisingDestination('business_listing', businessTarget)),
              key: LiveAdvertisingRepository.newKey()),
          throwsFormatException);
      await expectLater(
          flow.repository.createCreative(
              advertiserId,
              campaignId,
              const AdvertisingCreativeContent(
                  headline: 'Sale',
                  body: '',
                  destination: AdvertisingDestination(
                      'external_https', 'http://shop.example')),
              key: LiveAdvertisingRepository.newKey()),
          throwsFormatException);
      expect(flow.harness.requests, isEmpty);
    });

    test('creative views are parsed strictly', () {
      expect(AdvertisingCreative.fromJson(creativeJson()).headline,
          'Fresh fish daily');
      expect(() => AdvertisingCreative.fromJson({...creativeJson(), 'spend': 1}),
          throwsFormatException);
      expect(
          () => AdvertisingCreative.fromJson(
              {...creativeJson(), 'state': 'live'}),
          throwsFormatException);
    });

    test('budget amounts compare exactly', () {
      expect(compareAdvertisingAmounts('125.00', '125'), 0);
      expect(compareAdvertisingAmounts('125.01', '125.00'), greaterThan(0));
      expect(compareAdvertisingAmounts('99.999', '100'), lessThan(0));
      expect(compareAdvertisingAmounts('1000000000000000000', '999999999999999999'),
          greaterThan(0));
    });
  });

  group('Campaign screens', () {
    testWidgets('M-228 checks the form, then saves a draft and opens it',
        (tester) async {
      final flow = AdBed(service(
          commands: (request) => request.method == 'POST'
              ? ok(campaignJson(), 202)
              : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreateCampaignScreen(
              repository: flow.repository,
              catalog: catalog,
              advertiserId: advertiserId));
      await press(tester, 'campaign-save');
      expect(find.text('Enter the campaign name.'), findsOneWidget);
      expect(flow.harness.requests, isEmpty);

      await enter(tester, 'Campaign name', 'December launch');
      await pickMoment(tester, 'campaign-starts');
      await pickMoment(tester, 'campaign-ends');
      await enter(tester, 'Placement code', placementId);
      await enter(tester, 'Budget limit', '125.00');
      await enter(tester, 'Currency', 'usd');
      await press(tester, 'campaign-save');

      final post = flow.sent('POST').single;
      expect(post.path, '/advertisers/$advertiserId/campaigns');
      expectKey(post);
      final body = post.body as Map<String, dynamic>;
      expect(body['budget'], {'amount': '125.00', 'currency': 'USD'});
      expect(
          DateTime.parse(body['starts_at'] as String)
              .isBefore(DateTime.parse(body['ends_at'] as String)),
          isTrue);
      expect(flow.bed.last, 'M-230:${campaignTarget.encoded}');
    });

    testWidgets('M-228 shows the service refusal in words', (tester) async {
      final flow = AdBed(service(
          commands: (request) => request.method == 'POST'
              ? refused(409, 'placement_not_approved')
              : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreateCampaignScreen(
              repository: flow.repository,
              catalog: catalog,
              advertiserId: advertiserId));
      await enter(tester, 'Campaign name', 'December launch');
      await pickMoment(tester, 'campaign-starts');
      await pickMoment(tester, 'campaign-ends');
      await enter(tester, 'Placement code', placementId);
      await enter(tester, 'Budget limit', '125.00');
      await enter(tester, 'Currency', 'USD');
      await press(tester, 'campaign-save');
      expect(find.text('That placement is not approved for campaigns.'),
          findsOneWidget);
      expect(flow.bed.pushed, isEmpty);
    });

    testWidgets('M-229 edits a draft at its current version', (tester) async {
      final flow = AdBed(service(
          commands: (request) => request.method == 'PATCH'
              ? ok(campaignJson(version: 4))
              : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignScheduleScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      await enter(tester, 'Campaign name', 'January launch');
      await press(tester, 'campaign-save');
      final patch = flow.sent('PATCH').single;
      expect(patch.path, campaignPath);
      expect((patch.body as Map)['version'], 3);
      expect((patch.body as Map)['name'], 'January launch');
      expect(flow.bed.last, 'M-230:${campaignTarget.encoded}');
    });

    testWidgets('M-229 asks for the password before a budget raise',
        (tester) async {
      final flow = AdBed(service(
          campaign: campaignJson(state: 'approved'),
          commands: (request) => switch (request.path) {
                '/me/step-up' => ok({
                    'step_up_token': stepUpToken,
                    'purpose': LiveAdvertisingRepository.budgetRaisePurpose,
                    'expires_at': DateTime.now()
                        .toUtc()
                        .add(const Duration(minutes: 5))
                        .toIso8601String(),
                  }),
                '$campaignPath/budget' =>
                  ok(campaignJson(state: 'approved', version: 4), 202),
                _ => none,
              }));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignScheduleScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      await enter(tester, 'New budget limit (USD)', '300.00');
      await press(tester, 'campaign-budget-save');
      expect(find.byKey(const ValueKey('step-up-dialog')), findsOneWidget);
      expect(SecureWindow.holders, greaterThan(0));
      await tester.enterText(find.byKey(const ValueKey('step-up-password')),
          List.filled(12, 'p').join());
      await tester.tap(find.byKey(const ValueKey('step-up-confirm')));
      await settleAsync(tester);
      final budget =
          flow.harness.requests.singleWhere((r) => r.path.endsWith('/budget'));
      expect(budget.headers['X-Step-Up-Token'], stepUpToken);
      expect((budget.body as Map)['budget'],
          {'amount': '300.00', 'currency': 'USD'});
      expect(flow.bed.last, 'M-230:${campaignTarget.encoded}');
    });

    testWidgets('M-229 lowers a budget without a password', (tester) async {
      final flow = AdBed(service(
          campaign: campaignJson(state: 'approved'),
          commands: (request) => request.path == '$campaignPath/budget'
              ? ok(campaignJson(state: 'approved', version: 4), 202)
              : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignScheduleScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      await enter(tester, 'New budget limit (USD)', '100.00');
      await press(tester, 'campaign-budget-save');
      expect(find.byKey(const ValueKey('step-up-dialog')), findsNothing);
      expect(flow.harness.last.headers.containsKey('X-Step-Up-Token'), isFalse);
      expect(flow.harness.last.path, '$campaignPath/budget');
    });

    testWidgets('M-229 is locked for an analyst', (tester) async {
      final flow = AdBed(service(role: 'analyst'));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignScheduleScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      expect(find.byKey(const ValueKey('campaign-schedule-locked')),
          findsOneWidget);
      expect(find.byKey(const ValueKey('campaign-save')), findsNothing);
    });

    testWidgets('M-236 submits a draft and explains a missing creative',
        (tester) async {
      var answer = refused(409, 'creative_required');
      final flow = AdBed(service(
          role: 'manager',
          commands: (request) =>
              request.path == '$campaignPath/submit' ? answer : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignSubmissionScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      await press(tester, 'campaign-submit');
      expect(
          find.text(
              'Submit a creative for review before submitting the campaign.'),
          findsOneWidget);
      answer = ok(campaignJson(state: 'in_review'), 202);
      await press(tester, 'campaign-submit');
      final submits = flow.harness.requests
          .where((r) => r.path == '$campaignPath/submit')
          .toList();
      expect(submits, hasLength(2));
      expect(submits.last.body, {'version': 3});
      // The same content retried keeps its idempotency key.
      expect(submits.first.headers['Idempotency-Key'],
          submits.last.headers['Idempotency-Key']);
      expect(flow.bed.last, 'M-230:${campaignTarget.encoded}');
    });

    testWidgets('M-236 refuses a campaign past draft', (tester) async {
      final flow = AdBed(service(campaign: campaignJson(state: 'approved')));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignSubmissionScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      expect(find.byKey(const ValueKey('campaign-submit-unavailable')),
          findsOneWidget);
      expect(find.byKey(const ValueKey('campaign-submit')), findsNothing);
    });

    testWidgets('M-230 offers the draft actions and opens each route',
        (tester) async {
      final flow = AdBed(service());
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignDetailScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      await flow.bed.tap(tester, 'Add a text creative');
      expect(flow.bed.last, 'M-231:${campaignTarget.encoded}');
      await flow.bed.back(tester);
      await flow.bed.tap(tester, 'Creative 1');
      expect(flow.bed.last, 'M-234:${creativeTarget.encoded}');
      await flow.bed.back(tester);
      await flow.bed.tap(tester, 'Submit for review');
      expect(flow.bed.last, 'M-236:${campaignTarget.encoded}');
      expect(find.text('Pause or resume'), findsNothing);
    });

    testWidgets('M-230 shows an analyst no commands', (tester) async {
      final flow = AdBed(service(role: 'analyst'));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignDetailScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      expect(find.text('Edit schedule and budget'), findsNothing);
      expect(find.text('Add a text creative'), findsNothing);
      expect(find.text('Submit for review'), findsNothing);
      expect(find.text('Creative 1'), findsOneWidget);
    });

    testWidgets('M-226 opens campaign creation and the closed billing route',
        (tester) async {
      final flow = AdBed(service());
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingDashboardScreen(
              repository: flow.repository,
              catalog: catalog,
              advertiserId: advertiserId));
      await flow.bed.tap(tester, 'Create a campaign');
      expect(flow.bed.last, 'M-228:$advertiserId');
      await flow.bed.back(tester);
      await flow.bed.tap(tester, 'Sandbox invoices');
      expect(flow.bed.last, 'M-240:$advertiserId');
    });

    testWidgets('a permission refusal shows the access-denied state',
        (tester) async {
      final flow = AdBed((_) => failure(403));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCampaignSubmissionScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      expect(find.byKey(const ValueKey('campaign-submit')), findsNothing);
      expect(find.text('December launch'), findsNothing);
    });
  });

  group('Creative screens', () {
    final sources = AdvertisingDestinationSources(
        businesses: () async =>
            const [AdvertisingDestinationChoice(businessTarget, 'Fish Market')]);

    testWidgets('M-231 picks a business destination and saves a draft',
        (tester) async {
      final flow = AdBed(service(
          commands: (request) => request.method == 'POST'
              ? ok(creativeJson(), 202)
              : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreateCreativeScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget,
              sources: sources));
      await enter(tester, 'Headline', 'Fresh fish daily');
      await press(tester, 'creative-save');
      expect(find.text('Choose where the ad leads.'), findsOneWidget);
      await press(tester, 'creative-destination-choose');
      await tester.tap(find.text('Fish Market'));
      await settleAsync(tester);
      await press(tester, 'creative-save');
      final post = flow.sent('POST').single;
      expect(post.path, '$campaignPath/creatives');
      expect(post.body, {
        'headline': 'Fresh fish daily',
        'destination': {'kind': 'business_listing', 'ref': businessTarget},
      });
      expect(flow.bed.last, 'M-234:${creativeTarget.encoded}');
    });

    testWidgets('M-231 reports that outside links are closed', (tester) async {
      final flow = AdBed(service(
          commands: (request) => request.method == 'POST'
              ? refused(409, 'external_destination_disabled')
              : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreateCreativeScreen(
              repository: flow.repository,
              catalog: catalog,
              target: campaignTarget));
      // With no workspace source, only the outside link kind is offered.
      expect(find.text('Business listing'), findsNothing);
      await enter(tester, 'Headline', 'Fresh fish daily');
      await enter(tester, 'Https address', 'https://shop.example.org/fish');
      await press(tester, 'creative-save');
      expect(
          find.text(
              'Links outside KoloVibe are not enabled for ads. Choose a business listing or an event.'),
          findsOneWidget);
    });

    testWidgets('M-233 writes a new version from the current content',
        (tester) async {
      final flow = AdBed(service(
          latest: creativeJson(state: 'rejected', reason: 'misleading_claim'),
          commands: (request) => request.method == 'POST'
              ? ok({...creativeJson(), 'id': versionId}, 202)
              : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeDestinationScreen(
              repository: flow.repository,
              catalog: catalog,
              target: creativeTarget,
              sources: sources));
      expect(find.text('Current destination'), findsOneWidget);
      await enter(tester, 'Headline', 'Fresh fish every morning');
      await press(tester, 'creative-save');
      final post = flow.sent('POST').single;
      expect(post.path, '$creativePath/versions');
      expect((post.body as Map)['headline'], 'Fresh fish every morning');
      expect((post.body as Map)['destination'],
          {'kind': 'business_listing', 'ref': businessTarget});
      expect(flow.bed.last, 'M-234:${creativeTarget.encoded}');
    });

    testWidgets('M-233 waits while a version is in review', (tester) async {
      final flow = AdBed(
          service(latest: creativeJson(state: 'submitted', review: 'submitted')));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeDestinationScreen(
              repository: flow.repository,
              catalog: catalog,
              target: creativeTarget));
      expect(find.byKey(const ValueKey('creative-in-review')), findsOneWidget);
      expect(find.byKey(const ValueKey('creative-save')), findsNothing);
    });

    testWidgets('M-234 submits the latest draft version', (tester) async {
      final flow = AdBed(service(
          commands: (request) =>
              request.path == '$creativePath/versions/$versionId/submit'
                  ? ok(creativeJson(
                          id: versionId, state: 'submitted', version: 2),
                      202)
                  : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeReviewScreen(
              repository: flow.repository,
              catalog: catalog,
              target: creativeTarget));
      expect(find.text('Old headline · review not submitted'), findsOneWidget);
      await press(tester, 'creative-submit');
      final submit = flow.sent('POST').single;
      expect(submit.path, '$creativePath/versions/$versionId/submit');
      expect(submit.body, {'version': 1});
    });

    testWidgets('M-234 offers the owner an appeal of a rejection',
        (tester) async {
      final flow = AdBed(service(
          latest: creativeJson(state: 'rejected', reason: 'misleading_claim')));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeReviewScreen(
              repository: flow.repository,
              catalog: catalog,
              target: creativeTarget));
      expect(find.byKey(const ValueKey('creative-submit')), findsNothing);
      expect(find.text('misleading claim'), findsOneWidget);
      await flow.bed.tap(tester, 'Appeal this decision');
      expect(flow.bed.last,
          'M-235:${const AdvertisingVersionTarget(creativeTarget, versionId).encoded}');
    });

    testWidgets('M-234 gives a manager no appeal', (tester) async {
      final flow = AdBed(service(
          role: 'manager',
          latest: creativeJson(state: 'rejected', reason: 'misleading_claim')));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeReviewScreen(
              repository: flow.repository,
              catalog: catalog,
              target: creativeTarget));
      expect(find.text('Appeal this decision'), findsNothing);
      expect(find.text('Write a new version'), findsOneWidget);
    });

    testWidgets('M-235 files the owner appeal with the decision reason',
        (tester) async {
      final flow = AdBed(service(
          latest: creativeJson(state: 'rejected', reason: 'misleading_claim'),
          commands: (request) =>
              request.path == '$creativePath/versions/$versionId/appeal'
                  ? ok(creativeJson(id: versionId, state: 'appealed', version: 2),
                      202)
                  : none));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeAppealScreen(
              repository: flow.repository,
              catalog: catalog,
              target: const AdvertisingVersionTarget(creativeTarget, versionId)));
      await press(tester, 'creative-appeal');
      expect(find.byKey(const ValueKey('M-106')), findsOneWidget);
      await tester.tap(find.text('File appeal').last);
      await settleAsync(tester);
      final appeal = flow.sent('POST').single;
      expect(appeal.body, {'version': 1, 'reason_code': 'misleading_claim'});
      expectKey(appeal);
      expect(flow.bed.last, 'M-234:${creativeTarget.encoded}');
    });

    testWidgets('M-235 refuses a version that is not rejected', (tester) async {
      final flow = AdBed(service(latest: creativeJson(state: 'approved')));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeAppealScreen(
              repository: flow.repository,
              catalog: catalog,
              target: const AdvertisingVersionTarget(creativeTarget, versionId)));
      expect(find.byKey(const ValueKey('creative-appeal-unavailable')),
          findsOneWidget);
      expect(find.byKey(const ValueKey('creative-appeal')), findsNothing);
    });

    testWidgets('M-234 sign-in keeps the creative route', (tester) async {
      final flow = AdBed((_) => failure(401));
      await flow.bed.pump(
          tester,
          (catalog) => AdvertisingCreativeReviewScreen(
              repository: flow.repository,
              catalog: catalog,
              target: creativeTarget));
      await flow.bed.tap(tester, 'Sign in');
      expect(flow.bed.pushed.last.returnTo, AdvertisingScreens.creativeReview);
      expect(flow.bed.pushed.last.returnEntityId, creativeTarget.encoded);
    });
  });

  group('Advertising layout at small size and large text', () {
    final screens = <String, Widget Function(LiveAdvertisingRepository, DesignCatalog)>{
      'M-228': (r, c) => AdvertisingCreateCampaignScreen(
          repository: r, catalog: c, advertiserId: advertiserId),
      'M-229': (r, c) => AdvertisingCampaignScheduleScreen(
          repository: r, catalog: c, target: campaignTarget),
      'M-230': (r, c) => AdvertisingCampaignDetailScreen(
          repository: r, catalog: c, target: campaignTarget),
      'M-231': (r, c) => AdvertisingCreateCreativeScreen(
          repository: r, catalog: c, target: campaignTarget),
      'M-234': (r, c) => AdvertisingCreativeReviewScreen(
          repository: r, catalog: c, target: creativeTarget),
      'M-236': (r, c) => AdvertisingCampaignSubmissionScreen(
          repository: r, catalog: c, target: campaignTarget),
    };
    for (final entry in screens.entries) {
      testWidgets('${entry.key} fits 375x667 at 2.0x text', (tester) async {
        final flow = AdBed(service());
        await flow.bed.pump(
            tester, (catalog) => entry.value(flow.repository, catalog),
            viewport: AuditViewport.small, textScale: 2);
        expect(tester.takeException(), isNull);
      });
    }
  });

  group('Closed Advertising routes', () {
    for (final screen in AdvertisingClosedScreens.reasons.keys) {
      testWidgets('M-$screen shows its closed state and sends nothing',
          (tester) async {
        final flow = AdBed((_) => ok(advertiserJson()));
        await flow.bed.pump(tester,
            (catalog) => AdvertisingClosedScreens.build(screen, catalog));
        expect(find.byKey(const ValueKey('advertising-closed')), findsOneWidget);
        expect(find.text(AdvertisingClosedScreens.reasons[screen]!.$2),
            findsOneWidget);
        expect(find.byType(FilledButton), findsNothing);
        expect(find.byType(KoloPillButton), findsNothing);
        expect(flow.harness.requests, isEmpty);
      });
    }
  });

  group('Platform hardening (audit MB-09, MB-10)', () {
    test('secure storage pins this-device keychain and explicit Android options',
        () {
      expect(kolovibeIosStorageOptions.toMap()['accessibility'],
          'first_unlock_this_device');
      expect(kolovibeIosStorageOptions.toMap()['synchronizable'], 'false');
      final android = kolovibeAndroidStorageOptions.toMap();
      expect(android['migrateWithBackup'], 'false');
      expect(android['resetOnError'], 'true');
      expect(android['storageCipherAlgorithm'], 'AES_GCM_NoPadding');
      expect(kolovibeSecureStorage.iOptions, same(kolovibeIosStorageOptions));
      expect(kolovibeSecureStorage.aOptions, same(kolovibeAndroidStorageOptions));
    });

    testWidgets('secure scopes protect the window until the last one leaves',
        (tester) async {
      final calls = <Object?>[];
      tester.binding.defaultBinaryMessenger
          .setMockMethodCallHandler(SecureWindow.channel, (call) async {
        calls.add('${call.method}:${(call.arguments as Map)['secure']}');
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger
          .setMockMethodCallHandler(SecureWindow.channel, null));
      Widget app(int scopes) => MaterialApp(
            home: Column(children: [
              for (var index = 0; index < scopes; index++)
                const SecureWindowScope(child: SizedBox()),
            ]),
          );
      await tester.pumpWidget(app(2));
      await tester.pumpWidget(app(1));
      await tester.pumpWidget(app(0));
      expect(calls, ['setSecure:true', 'setSecure:false']);
    });

    testWidgets('a password field protects the window; a plain field does not',
        (tester) async {
      final calls = <Object?>[];
      tester.binding.defaultBinaryMessenger
          .setMockMethodCallHandler(SecureWindow.channel, (call) async {
        calls.add((call.arguments as Map)['secure']);
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger
          .setMockMethodCallHandler(SecureWindow.channel, null));
      final controller = TextEditingController();
      addTearDown(controller.dispose);
      await tester.pumpWidget(MaterialApp(
          home: Material(
              child: KoloTextField(label: 'Name', controller: controller))));
      expect(calls, isEmpty);
      await tester.pumpWidget(MaterialApp(
          home: Material(
              child: KoloTextField(
                  label: 'Password', controller: controller, secret: true))));
      expect(calls, [true]);
      await tester.pumpWidget(const MaterialApp(home: SizedBox()));
      expect(calls, [true, false]);
    });
  });

  test('method channel name is stable for the native side', () {
    expect(SecureWindow.channel, isA<MethodChannel>());
    expect(SecureWindow.channel.name, 'kolovibe/secure_window');
  });
}
