import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/app_dependencies.dart';
import 'package:kolovibe/core/network/api_client.dart';
import 'package:kolovibe/core/presentation/design_node.dart';
import 'package:kolovibe/features/ads/ad_consent.dart';
import 'package:kolovibe/features/ads/ad_privacy_choices_screen.dart';
import 'package:kolovibe/features/ads/google_test_ads_config.dart';
import 'package:kolovibe/features/ads/sponsored_ads.dart';
import 'package:kolovibe/features/ads/sponsored_slot.dart';
import 'package:kolovibe/features/discovery/discovery_catalog_screen.dart';
import 'package:kolovibe/features/discovery/live_video_repository.dart';
import 'package:kolovibe/app/screen_route.dart';
import 'package:kolovibe/features/settings/live_settings_repository.dart';
import 'package:kolovibe/features/settings/live_settings_screen.dart';
import 'fl_a_support.dart';
import 'fl_b_repositories_test.dart' show videoJson;
import 'fl_b_widgets_test.dart' show CatalogFixture, app, settle;

/// FP-GA / issue #323: Google Mobile Ads in test mode only (O6), native cards in the feed list and Explore with the
/// O4 placement rules, and no ad without consent (O5) or a signed-in 18+ account (O12).

class FakeHandle implements SponsoredAdHandle {
  bool disposed = false;
  @override
  final Widget view = const Text('Native test ad body');
  @override
  void dispose() => disposed = true;
}

class FakeAdsPlatform implements AdsPlatform {
  FakeAdsPlatform({this.googleAllows = true, this.fill = true});
  bool googleAllows, fill, privacyRequired = false;
  int consentRequests = 0, initializations = 0, privacyForms = 0;
  final loads = <String>[];
  final handles = <FakeHandle>[];
  @override
  AdPlatform platform = AdPlatform.android;

  int get googleContacts => consentRequests + initializations + loads.length;

  @override
  Future<bool> gatherConsent() async {
    consentRequests++;
    return googleAllows;
  }

  @override
  Future<bool> privacyOptionsRequired() async => privacyRequired;
  @override
  Future<void> showPrivacyOptions() async => privacyForms++;
  @override
  Future<void> initialize() async => initializations++;

  @override
  void loadNative(String unitId,
      {required void Function(SponsoredAdHandle ad) onLoaded,
      required VoidCallback onFailed}) {
    loads.add(unitId);
    if (fill) {
      final handle = FakeHandle();
      handles.add(handle);
      onLoaded(handle);
    } else {
      onFailed();
    }
  }
}

const account = 'acct-1';

/// A DOC-205 P2ConsentView as the Gateway passes it on from Identity.
Map<String, Object?> consentView(String purpose,
        {bool granted = false,
        String version = '2026-12-13',
        String status = 'pending_legal_review'}) =>
    {
      'purpose': purpose,
      'granted': granted,
      'policy_version': version,
      'version': 1,
      'recorded_at': granted ? '2026-12-14T10:00:00+00:00' : null,
      'title': purpose == AdPurpose.delivery
          ? 'Sponsored items'
          : 'Counting sponsored items',
      'status': status,
      'wording_sha256': 'b' * 64,
      'text':
          '# Server wording for $purpose\n\n**DRAFT. PENDING LEGAL REVIEW.**\n\nVersion $version.\n',
    };

/// The server side of consent: Identity's record per purpose, with failure switches.
class FakeConsentSource implements AdConsentSource {
  FakeConsentSource({bool delivery = false, bool measurement = false}) {
    granted[AdPurpose.delivery] = delivery;
    granted[AdPurpose.measurement] = measurement;
  }
  final granted = <String, bool>{};
  String version = '2026-12-13';
  bool failRead = false;
  Object? failSet;
  int reads = 0;
  final sets = <(String, bool, String)>[];

  @override
  Future<AdConsent> read() async {
    reads++;
    if (failRead) throw const ApiFailure(503, 'down');
    return AdConsent.fromJson({
      'items': [
        for (final entry in granted.entries)
          consentView(entry.key, granted: entry.value, version: version)
      ],
      'next_cursor': null,
    });
  }

  @override
  Future<ConsentPurpose> set(String purpose,
      {required bool granted, required String version}) async {
    sets.add((purpose, granted, version));
    if (failSet case final failure?) throw failure;
    if (version != this.version) {
      throw const ApiFailure(409, 'outdated', code: 'consent_version_outdated');
    }
    this.granted[purpose] = granted;
    return ConsentPurpose.fromJson(
        consentView(purpose, granted: granted, version: version));
  }
}

SponsoredAds controller(FakeAdsPlatform platform,
        {FakeConsentSource? source,
        String? Function()? accountId,
        bool enabled = true}) =>
    SponsoredAds(
        platform: platform,
        source: source ?? FakeConsentSource(),
        accountId: accountId ?? () => account,
        enabled: enabled);

Future<SponsoredAds> consented(FakeAdsPlatform platform,
    [FakeConsentSource? source]) async {
  final ads = controller(platform,
      source: source ?? FakeConsentSource(delivery: true, measurement: true));
  await ads.refresh();
  return ads;
}

List<LiveVideo> videos(int count) => [
      for (var i = 1; i <= count; i++)
        LiveVideo.fromJson({
          ...videoJson(
              '00000000-0000-4000-8000-${(0x100 + i).toRadixString(16).padLeft(12, '0')}'),
          'title': 'Video $i',
        }),
    ];

void main() {
  group('test ids only (O6)', () {
    test('the allowlist holds only Google published sample and demo ids', () {
      for (final id in GoogleTestAdIds.allowlist) {
        expect(id, startsWith('ca-app-pub-3940256099942544'));
      }
      expect(GoogleTestAdIds.nativeUnit(AdPlatform.android),
          'ca-app-pub-3940256099942544/2247696110');
      expect(GoogleTestAdIds.nativeUnit(AdPlatform.ios),
          'ca-app-pub-3940256099942544/3986624511');
    });

    test('any other unit id fails closed', () {
      for (final id in [
        'ca-app-pub-1234567890123456/1234567890',
        'ca-app-pub-3940256099942544/1033173712', // Google's interstitial demo: not an approved format
        'ca-app-pub-3940256099942544~3347511713', // an app id is not a unit
        '',
      ]) {
        expect(GoogleTestAdIds.nativeUnit(AdPlatform.android, override: id),
            isNull,
            reason: id);
      }
    });

    test('the flag is closed by default in this build', () {
      expect(GoogleTestAdsFeature.enabled, isFalse);
    });

    test(
        'Android and iOS carry only the sample app ids, no AD_ID and no tracking prompt',
        () {
      final manifest =
          File('android/app/src/main/AndroidManifest.xml').readAsStringSync();
      expect(
          manifest,
          contains(
              'android:name="com.google.android.gms.ads.APPLICATION_ID"\n            android:value="${GoogleTestAdIds.androidApp}"'));
      expect(
          manifest,
          contains(
              '<uses-permission android:name="com.google.android.gms.permission.AD_ID" tools:node="remove"/>'));
      final plist = File('ios/Runner/Info.plist').readAsStringSync();
      expect(
          plist,
          contains(
              '<key>GADApplicationIdentifier</key>\n\t<string>${GoogleTestAdIds.iosApp}</string>'));
      expect(plist, isNot(contains('NSUserTrackingUsageDescription')));
    });

    test(
        'no Dart source names a non-test id, another format or the plugin outside its adapter',
        () {
      final pattern = RegExp(r'ca-app-pub-\d{16}[~/]\d{10}');
      final forbidden = RegExp(
          r'\b(InterstitialAd|RewardedAd|RewardedInterstitialAd|AppOpenAd|BannerAd|AppTrackingTransparency)\b');
      final sources = Directory('lib')
          .listSync(recursive: true)
          .whereType<File>()
          .where((f) => f.path.endsWith('.dart'));
      for (final file in sources) {
        final text = file.readAsStringSync();
        for (final match in pattern.allMatches(text)) {
          expect(GoogleTestAdIds.allowlist, contains(match.group(0)),
              reason: file.path);
        }
        expect(forbidden.hasMatch(text), isFalse, reason: file.path);
        if (text.contains('package:google_mobile_ads/')) {
          expect(file.path.replaceAll(r'\', '/'),
              endsWith('features/ads/google_mobile_ads_platform.dart'));
        }
      }
    });
  });

  group('placement (O4)', () {
    test('first after the 4th organic item, then six organic items between',
        () {
      final after = [
        for (var n = 1; n <= 40; n++)
          if (SponsoredPlacement.slotAfter(n)) n
      ];
      expect(after, [4, 10, 16, 22, 28, 34, 40]);
    });

    test('never more than one in six over a long feed', () {
      final out = SponsoredPlacement.interleave(
          List.generate(600, (i) => 'v$i'), (i) => 'ad$i');
      final ads = out.where((s) => s.startsWith('ad')).length;
      expect(ads / out.length, lessThanOrEqualTo(1 / 6));
      expect(out.take(5).toList(), ['v0', 'v1', 'v2', 'v3', 'ad0']);
    });

    test('an offset continues the count from items shown above', () {
      final out = SponsoredPlacement.interleave(['a', 'b', 'c'], (i) => 'ad',
          offset: 3);
      expect(out, ['a', 'ad', 'b', 'c']);
    });
  });

  group('consent and flag gate (O5, O12)', () {
    test('closed flag: Google and Identity are never contacted', () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true);
      final ads = controller(platform, source: source, enabled: false);
      await ads.refresh();
      await ads.setPurpose(AdPurpose.delivery, false);
      expect(
          ads.load(SponsoredPlacement.feed, onLoaded: (_) {}, onFailed: () {}),
          isFalse);
      expect(platform.googleContacts, 0);
      expect(source.reads, 0);
      expect(source.sets, isEmpty);
    });

    test('consent is off by default and nothing reaches Google', () async {
      final platform = FakeAdsPlatform();
      final ads = controller(platform);
      await ads.refresh();
      expect(ads.consent.delivery, isFalse);
      expect(ads.consent.measurement, isFalse);
      expect(ads.canLoadAds, isFalse);
      expect(platform.googleContacts, 0);
    });

    test('one purpose alone is not enough', () async {
      for (final source in [
        FakeConsentSource(delivery: true),
        FakeConsentSource(measurement: true),
      ]) {
        final platform = FakeAdsPlatform();
        final ads = await consented(platform, source);
        expect(ads.canLoadAds, isFalse);
        expect(platform.googleContacts, 0);
      }
    });

    test('a failed server read is no consent: no request and no measurement',
        () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true)
        ..failRead = true;
      final ads = await consented(platform, source);
      expect(ads.consent.readFailed, isTrue);
      expect(ads.canLoadAds, isFalse);
      expect(
          ads.load(SponsoredPlacement.feed, onLoaded: (_) {}, onFailed: () {}),
          isFalse);
      expect(platform.googleContacts, 0);
    });

    test('a later failed read withdraws ads already allowed', () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true);
      final ads = await consented(platform, source);
      expect(ads.canLoadAds, isTrue);
      source.failRead = true;
      await ads.refresh();
      expect(ads.canLoadAds, isFalse);
    });

    test('a purpose the server does not publish is not granted', () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true)
        ..granted.remove(AdPurpose.measurement);
      final ads = await consented(platform, source);
      expect(ads.consent.purposes.keys, [AdPurpose.delivery]);
      expect(ads.canLoadAds, isFalse);
      expect(platform.googleContacts, 0);
    });

    test('signed-out readers (unknown age) get no ads and no contact',
        () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true);
      final ads = controller(platform, source: source, accountId: () => null);
      await ads.refresh();
      expect(ads.canLoadAds, isFalse);
      expect(platform.googleContacts, 0);
      expect(source.reads, 0);
    });

    test('a consent read for another account is never used', () async {
      final platform = FakeAdsPlatform();
      var who = account;
      final ads = controller(platform,
          source: FakeConsentSource(delivery: true, measurement: true),
          accountId: () => who);
      await ads.refresh();
      expect(ads.canLoadAds, isTrue);
      who = 'acct-2';
      expect(ads.canLoadAds, isFalse);
    });

    test(
        'both purposes: UMP first, then one initialisation, then test-unit loads',
        () async {
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      await ads.refresh();
      expect(platform.consentRequests, 2);
      expect(platform.initializations, 1);
      expect(ads.canLoadAds, isTrue);
      expect(
          ads.load(SponsoredPlacement.explore,
              onLoaded: (_) {}, onFailed: () {}),
          isTrue);
      expect(platform.loads, [GoogleTestAdIds.androidNative]);
    });

    test('Google UMP saying no stops initialisation and loads', () async {
      final platform = FakeAdsPlatform(googleAllows: false);
      final ads = await consented(platform);
      expect(platform.initializations, 0);
      expect(ads.canLoadAds, isFalse);
    });

    test('unapproved placements never load', () async {
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      for (final placement in ['profile', 'comments', 'settings', 'player']) {
        expect(ads.load(placement, onLoaded: (_) {}, onFailed: () {}), isFalse);
      }
      expect(platform.loads, isEmpty);
    });

    test(
        'changes go to the server with the published version; its answer is the state',
        () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true);
      final ads = await consented(platform, source);
      await ads.setPurpose(AdPurpose.delivery, false);
      expect(source.sets.single, (AdPurpose.delivery, false, '2026-12-13'));
      expect(source.granted[AdPurpose.delivery], isFalse);
      expect(ads.canLoadAds, isFalse);
      await ads.setPurpose(AdPurpose.delivery, true);
      expect(ads.canLoadAds, isTrue);
      await ads.signedOut();
      expect(ads.canLoadAds, isFalse);
      expect(ads.consent.purposes, isEmpty);
    });

    test('no ad is requested while a change is on its way to the server',
        () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true);
      final ads = await consented(platform, source);
      final change = ads.setPurpose(AdPurpose.measurement, false);
      expect(ads.canLoadAds, isFalse);
      await change;
      expect(ads.canLoadAds, isFalse);
    });

    test('a failed save re-reads the server and changes nothing locally',
        () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true)
        ..failSet = const ApiFailure(503, 'down');
      final ads = await consented(platform, source);
      final reads = source.reads;
      await expectLater(ads.setPurpose(AdPurpose.delivery, false),
          throwsA(isA<ApiFailure>()));
      expect(source.reads, reads + 1);
      expect(ads.consent.delivery, isTrue, reason: 'the server still grants');
    });

    test('a failed save with a failed re-read leaves no consent', () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true);
      final ads = await consented(platform, source);
      source
        ..failSet = const ApiFailure(503, 'down')
        ..failRead = true;
      await expectLater(
          ads.setPurpose(AdPurpose.delivery, true), throwsA(isA<ApiFailure>()));
      expect(ads.canLoadAds, isFalse);
      expect(ads.consent.readFailed, isTrue);
    });

    test('an outdated wording is refused and the new wording is read',
        () async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource();
      final ads = await consented(platform, source);
      source.version = '2027-01-01';
      Object? failure;
      try {
        await ads.setPurpose(AdPurpose.delivery, true);
      } on Object catch (e) {
        failure = e;
      }
      expect(isOutdatedConsent(failure!), isTrue);
      expect(source.granted[AdPurpose.delivery], isFalse);
      expect(ads.consent.purposes[AdPurpose.delivery]?.policyVersion,
          '2027-01-01');
    });

    test(
        'the live dependencies build no ad controller while the flag is closed',
        () {
      final closed = AppDependencies.live('https://api.example.test/api/v1',
          adsPlatform: FakeAdsPlatform(), adConsentSource: FakeConsentSource());
      expect(closed.sponsoredAds, isNull);
      final open = AppDependencies.live('https://api.example.test/api/v1',
          googleTestAdsEnabled: true,
          adsPlatform: FakeAdsPlatform(),
          adConsentSource: FakeConsentSource());
      expect(open.sponsoredAds, isNotNull);
    });

    test('no source file keeps consent on the phone any more', () {
      final text = File('lib/features/ads/ad_consent.dart').readAsStringSync();
      expect(text, isNot(contains('_storage.write')));
      expect(text, isNot(contains('.write(')));
    });
  });

  group('consent repository (DOC-205 /me/consents)', () {
    Map<String, Object?> list(List<Map<String, Object?>> items) =>
        {'items': items, 'next_cursor': null};

    test('reads GET /me/consents with the session and keeps the ad purposes',
        () async {
      final fixture = AccountFixture(
          handler: (r) async => jsonResponse(list([
                consentView(AdPurpose.delivery, granted: true),
                consentView(AdPurpose.measurement),
                {...consentView('marketing_email'), 'title': 'Other'},
              ])));
      final consent = await LiveAdConsentRepository(fixture.account).read();
      final request = fixture.requests.last;
      expect(request.method, 'GET');
      expect(request.url.path, '/api/v1/me/consents');
      expect(request.headers['Authorization'], 'Bearer access');
      expect(consent.delivery, isTrue);
      expect(consent.measurement, isFalse);
      expect(consent.purposes.keys,
          unorderedEquals([AdPurpose.delivery, AdPurpose.measurement]));
      final view = consent.purposes[AdPurpose.delivery]!;
      expect(view.policyVersion, '2026-12-13');
      expect(view.revision, 1);
      expect(view.pendingLegalReview, isTrue);
      expect(view.text, contains('Server wording for ads_delivery'));
    });

    test(
        'PUT sends only granted and the shown version, with an idempotency key',
        () async {
      final fixture = AccountFixture(
          handler: (r) async =>
              jsonResponse(consentView(AdPurpose.measurement, granted: true)));
      final view = await LiveAdConsentRepository(fixture.account,
              newKey: () => 'consent-key-0001')
          .set(AdPurpose.measurement, granted: true, version: '2026-12-13');
      final request = fixture.requests.last;
      expect(request.method, 'PUT');
      expect(request.url.path, '/api/v1/me/consents/ads_measurement');
      expect(
          jsonDecode(request.body), {'granted': true, 'version': '2026-12-13'});
      expect(request.headers['Idempotency-Key'], 'consent-key-0001');
      expect(view.granted, isTrue);
    });

    test('an answer for another purpose is refused', () async {
      final fixture = AccountFixture(
          handler: (r) async =>
              jsonResponse(consentView(AdPurpose.delivery, granted: true)));
      await expectLater(
          LiveAdConsentRepository(fixture.account)
              .set(AdPurpose.measurement, granted: true, version: '2026-12-13'),
          throwsFormatException);
    });

    test('purposes outside advertising are never written from here', () async {
      final fixture = AccountFixture();
      await expectLater(
          LiveAdConsentRepository(fixture.account)
              .set('marketing_email', granted: true, version: '2026-12-13'),
          throwsFormatException);
      expect(fixture.requests, isEmpty);
    });

    test('malformed answers fail instead of granting', () {
      final good = consentView(AdPurpose.delivery, granted: true);
      for (final bad in <Object?>[
        null,
        [],
        {...good, 'extra': 1},
        {...good, 'granted': 'true'},
        {...good, 'version': 0},
        {...good, 'status': 'final'},
        {...good, 'wording_sha256': 'x'},
        {...good, 'text': ''},
        {...good, 'recorded_at': '2026-12-14T10:00:00'},
        {...good, 'purpose': 'everything'},
      ]) {
        expect(() => ConsentPurpose.fromJson(bad), throwsFormatException,
            reason: '$bad');
      }
      expect(
          () => AdConsent.fromJson({
                'items': [good, good],
                'next_cursor': null
              }),
          throwsFormatException,
          reason: 'duplicate purpose');
      expect(
          () => AdConsent.fromJson({
                'items': [good],
                'next_cursor': 'more'
              }),
          throwsFormatException);
    });

    test('a 409 consent_version_outdated is recognised', () async {
      final fixture = AccountFixture(
          handler: (r) async => jsonResponse({
                'detail': 'A newer consent wording must be shown',
                'code': 'consent_version_outdated'
              }, 409));
      Object? failure;
      try {
        await LiveAdConsentRepository(fixture.account)
            .set(AdPurpose.delivery, granted: true, version: '2026-12-01');
      } on Object catch (e) {
        failure = e;
      }
      expect(isOutdatedConsent(failure!), isTrue);
    });
  });

  group('sponsored slot', () {
    testWidgets('collapses to nothing without consent', (tester) async {
      final platform = FakeAdsPlatform();
      final ads = controller(platform);
      await ads.refresh();
      await tester.pumpWidget(app(Scaffold(
          body: Column(children: [
        SponsoredSlot(ads: ads, placement: SponsoredPlacement.feed)
      ]))));
      expect(find.byKey(const ValueKey('sponsored-slot')), findsNothing);
      expect(tester.getSize(find.byType(SponsoredSlot)), Size.zero);
      expect(platform.loads, isEmpty);
    });

    testWidgets('no fill collapses with no gap', (tester) async {
      final platform = FakeAdsPlatform(fill: false);
      final ads = await consented(platform);
      await tester.pumpWidget(app(Scaffold(
          body: Column(children: [
        SponsoredSlot(ads: ads, placement: SponsoredPlacement.feed)
      ]))));
      expect(platform.loads, hasLength(1));
      expect(tester.getSize(find.byType(SponsoredSlot)), Size.zero);
    });

    testWidgets(
        'a loaded ad is labelled Sponsored for sight and screen readers',
        (tester) async {
      final handle = tester.ensureSemantics();
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      await tester.pumpWidget(app(Scaffold(
          body: Column(children: [
        SponsoredSlot(ads: ads, placement: SponsoredPlacement.feed)
      ]))));
      expect(find.text('SPONSORED · TEST AD'), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('^Sponsored\\. Google test ad\\.')),
          findsOneWidget);
      handle.dispose();
    });

    testWidgets('withdrawing consent removes a shown card and frees the ad',
        (tester) async {
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      await tester.pumpWidget(app(Scaffold(
          body: Column(children: [
        SponsoredSlot(ads: ads, placement: SponsoredPlacement.feed)
      ]))));
      expect(find.byKey(const ValueKey('sponsored-slot')), findsOneWidget);
      await ads.setPurpose(AdPurpose.measurement, false);
      await tester.pump();
      expect(find.byKey(const ValueKey('sponsored-slot')), findsNothing);
      expect(platform.handles.single.disposed, isTrue);
    });
  });

  group('feed and Explore', () {
    late DesignCatalog catalog;
    setUpAll(() async => catalog = await DesignCatalog.load());

    Future<void> pumpCatalog(
        WidgetTester tester, int screen, SponsoredAds? ads, int count) async {
      tester.view.physicalSize = const Size(1200, 6000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final fixture =
          CatalogFixture((q) async => LiveVideoPage(videos(count), null));
      await tester.pumpWidget(app(DiscoveryCatalogScreen(
          screen: screen, repository: fixture, catalog: catalog, ads: ads)));
      await settle(tester);
    }

    double top(WidgetTester tester, Finder finder) =>
        tester.getTopLeft(finder).dy;

    testWidgets('feed list: cards after the 4th and 10th organic items',
        (tester) async {
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      await pumpCatalog(tester, 20, ads, 12);
      final first = find.byKey(const ValueKey('sponsored-feed-0'));
      final second = find.byKey(const ValueKey('sponsored-feed-1'));
      expect(first, findsOneWidget);
      expect(second, findsOneWidget);
      expect(find.byKey(const ValueKey('sponsored-feed-2')), findsNothing);
      expect(
          top(tester, first), greaterThan(top(tester, find.text('Video 4'))));
      expect(top(tester, first), lessThan(top(tester, find.text('Video 5'))));
      expect(
          top(tester, second), greaterThan(top(tester, find.text('Video 10'))));
      expect(top(tester, second), lessThan(top(tester, find.text('Video 11'))));
      expect(find.text('SPONSORED · TEST AD'), findsNWidgets(2));
      expect(platform.loads, everyElement(GoogleTestAdIds.androidNative));
    });

    testWidgets('fewer than four organic items: no sponsored card',
        (tester) async {
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      await pumpCatalog(tester, 20, ads, 4);
      expect(find.byKey(const ValueKey('sponsored-feed-0')), findsOneWidget,
          reason: 'the slot after the 4th item exists');
      await pumpCatalog(tester, 20, ads, 3);
      expect(find.byType(SponsoredSlot), findsNothing);
    });

    testWidgets('Explore: one card after the 4th organic original',
        (tester) async {
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      await pumpCatalog(tester, 19, ads, 6);
      final slot = find.byKey(const ValueKey('sponsored-explore-0'));
      expect(slot, findsOneWidget);
      expect(top(tester, slot), greaterThan(top(tester, find.text('Video 4'))));
      expect(top(tester, slot), lessThan(top(tester, find.text('Video 5'))));
      expect(find.text('SPONSORED · TEST AD'), findsOneWidget);
    });

    testWidgets(
        'without consent the feed shows no sponsored item and asks nothing',
        (tester) async {
      final platform = FakeAdsPlatform();
      final ads = controller(platform);
      await pumpCatalog(tester, 20, ads, 12);
      expect(find.text('SPONSORED · TEST AD'), findsNothing);
      expect(platform.googleContacts, 0);
    });

    testWidgets('closed flag: no slot anywhere', (tester) async {
      await pumpCatalog(tester, 20, null, 12);
      expect(find.text('SPONSORED · TEST AD'), findsNothing);
      await pumpCatalog(tester, 22, null, 12);
      expect(find.byType(SponsoredSlot), findsNothing,
          reason: 'search results are not an approved placement');
    });
  });

  group('ad privacy choices (M-461)', () {
    setUp(() {
      final view =
          TestWidgetsFlutterBinding.instance.platformDispatcher.views.first;
      view.physicalSize = const Size(1200, 5000);
      view.devicePixelRatio = 1;
    });
    tearDown(() => TestWidgetsFlutterBinding
        .instance.platformDispatcher.views.first
        .reset());

    SwitchListTile tile(WidgetTester tester, String key) =>
        tester.widget<SwitchListTile>(find.byKey(ValueKey(key)));

    testWidgets(
        'shows the server state, wording and version; saves per purpose',
        (tester) async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource();
      final ads = controller(platform, source: source);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      expect(tile(tester, 'ads-delivery-switch').value, isFalse);
      expect(tile(tester, 'ads-measurement-switch').value, isFalse);
      expect(find.text('Sponsored items'), findsOneWidget);
      expect(find.text('Counting sponsored items'), findsOneWidget);
      expect(find.text('Wording version 2026-12-13'), findsNWidgets(2));
      expect(find.text('Server wording for ads_delivery'), findsOneWidget);
      expect(
          find.byKey(const ValueKey('legal-pending-review')), findsNWidgets(2));
      expect(
          find.byKey(const ValueKey('google-privacy-options')), findsNothing);
      await tester.tap(find.byKey(const ValueKey('ads-delivery-switch')));
      await settle(tester);
      expect(source.sets.single, (AdPurpose.delivery, true, '2026-12-13'));
      expect(tile(tester, 'ads-delivery-switch').value, isTrue);
      expect(platform.googleContacts, 0,
          reason: 'one purpose is not consent to ads');
      await tester
          .ensureVisible(find.byKey(const ValueKey('ads-measurement-switch')));
      await tester.tap(find.byKey(const ValueKey('ads-measurement-switch')));
      await settle(tester);
      expect(source.granted[AdPurpose.measurement], isTrue);
      expect(ads.canLoadAds, isTrue);
      expect(platform.consentRequests, greaterThan(0));
    });

    testWidgets('approved wording carries no draft note', (tester) async {
      final ads = controller(FakeAdsPlatform(), source: _ApprovedSource());
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      expect(find.byKey(const ValueKey('legal-pending-review')), findsNothing);
    });

    testWidgets('a failed read shows no switch, says ads stay off and retries',
        (tester) async {
      final platform = FakeAdsPlatform();
      final source = FakeConsentSource(delivery: true, measurement: true)
        ..failRead = true;
      final ads = controller(platform, source: source);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      expect(
          find.byKey(const ValueKey('ad-consent-unavailable')), findsOneWidget);
      expect(find.byType(SwitchListTile), findsNothing);
      expect(platform.googleContacts, 0);
      source.failRead = false;
      await tester.tap(find.text('Try again'));
      await settle(tester);
      expect(
          find.byKey(const ValueKey('ad-consent-unavailable')), findsNothing);
      expect(tile(tester, 'ads-delivery-switch').value, isTrue);
    });

    testWidgets('a failed save keeps the server state and says nothing changed',
        (tester) async {
      final source = FakeConsentSource()
        ..failSet = const ApiFailure(503, 'down');
      final ads = controller(FakeAdsPlatform(), source: source);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      await tester.tap(find.byKey(const ValueKey('ads-delivery-switch')));
      await settle(tester);
      expect(tile(tester, 'ads-delivery-switch').value, isFalse);
      expect(find.byKey(const ValueKey('ad-consent-error')), findsOneWidget);
      expect(find.text('Your choice could not be saved. Nothing was changed.'),
          findsOneWidget);
    });

    testWidgets('a changed wording is shown again before the person chooses',
        (tester) async {
      final source = FakeConsentSource();
      final ads = controller(FakeAdsPlatform(), source: source);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      source.version = '2027-01-01';
      await tester.tap(find.byKey(const ValueKey('ads-delivery-switch')));
      await settle(tester);
      expect(
          find.text(
              'The wording changed. Read the current version below and choose again.'),
          findsOneWidget);
      expect(find.text('Wording version 2027-01-01'), findsNWidgets(2));
      expect(tile(tester, 'ads-delivery-switch').value, isFalse);
    });

    testWidgets('an unpublished purpose has no switch and ads stay off',
        (tester) async {
      final source = FakeConsentSource(delivery: true)
        ..granted.remove(AdPurpose.measurement);
      final ads = controller(FakeAdsPlatform(), source: source);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      expect(
          find.byKey(const ValueKey('ads-measurement-switch')), findsNothing);
      expect(
          find.byKey(const ValueKey('ad-consent-unpublished')), findsOneWidget);
      expect(ads.canLoadAds, isFalse);
    });

    testWidgets('Google privacy options appear only when UMP requires them',
        (tester) async {
      final platform = FakeAdsPlatform()..privacyRequired = true;
      final ads = await consented(platform);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      final row = find.byKey(const ValueKey('google-privacy-options'));
      await tester.ensureVisible(row);
      await tester.tap(row);
      await settle(tester);
      expect(platform.privacyForms, 1);
    });
  });

  group('navigation', () {
    late DesignCatalog catalog;
    setUpAll(() async => catalog = await DesignCatalog.load());

    Future<void> pumpPrivacy(WidgetTester tester, SponsoredAds? ads) async {
      final fixture = AccountFixture(
          handler: (r) async => jsonResponse({'detail': 'down'}, 503));
      await tester.pumpWidget(MaterialApp(
          home: LiveSettingsScreen(
              route: const ScreenRoute(84),
              catalog: catalog,
              repository: LiveSettingsRepository(fixture.account),
              account: fixture.account,
              ads: ads)));
      await settle(tester);
    }

    testWidgets('Privacy opens Ad privacy choices when test ads are built in',
        (tester) async {
      final platform = FakeAdsPlatform();
      await pumpPrivacy(tester, controller(platform));
      final row = find.byKey(const ValueKey('ad-privacy-choices'));
      await tester.ensureVisible(row);
      await tester.tap(row);
      await settle(tester);
      expect(find.byType(AdPrivacyChoicesScreen), findsOneWidget);
      expect(find.text('Sponsored items'), findsOneWidget,
          reason: 'the title Identity publishes');
      await tester.pageBack();
      await settle(tester);
      expect(find.byType(AdPrivacyChoicesScreen), findsNothing);
      expect(platform.googleContacts, 0);
    });

    testWidgets('closed flag: Privacy has no ad entry', (tester) async {
      await pumpPrivacy(tester, null);
      expect(find.text('Delete account request'), findsOneWidget);
      expect(find.byKey(const ValueKey('ad-privacy-choices')), findsNothing);
    });
  });
}

class _ApprovedSource extends FakeConsentSource {
  @override
  Future<AdConsent> read() async => AdConsent.fromJson({
        'items': [
          for (final purpose in AdPurpose.all)
            consentView(purpose, status: 'approved')
        ],
        'next_cursor': null,
      });
}
