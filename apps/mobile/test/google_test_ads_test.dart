import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/app/app_dependencies.dart';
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
const both = AdConsent(delivery: true, measurement: true);

SponsoredAds controller(FakeAdsPlatform platform,
        {MemoryAdConsentStore? store,
        String? Function()? accountId,
        bool enabled = true}) =>
    SponsoredAds(
        platform: platform,
        store: store ?? MemoryAdConsentStore(),
        accountId: accountId ?? () => account,
        enabled: enabled);

Future<SponsoredAds> consented(FakeAdsPlatform platform) async {
  final store = MemoryAdConsentStore()..values[account] = both;
  final ads = controller(platform, store: store);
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

    test('Android and iOS carry only the sample app ids, no AD_ID and no tracking prompt',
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

    test('no Dart source names a non-test id, another format or the plugin outside its adapter',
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
    test('first after the 4th organic item, then six organic items between', () {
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
    test('closed flag: Google is never contacted and nothing loads', () async {
      final platform = FakeAdsPlatform();
      final store = MemoryAdConsentStore()..values[account] = both;
      final ads = controller(platform, store: store, enabled: false);
      await ads.refresh();
      await ads.setConsent(both);
      expect(ads.load(SponsoredPlacement.feed,
          onLoaded: (_) {}, onFailed: () {}), isFalse);
      expect(platform.googleContacts, 0);
      expect(store.values[account], both, reason: 'unchanged by a closed build');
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
      final platform = FakeAdsPlatform();
      final ads = controller(platform);
      await ads.setConsent(const AdConsent(delivery: true));
      await ads.setConsent(const AdConsent(measurement: true));
      expect(ads.canLoadAds, isFalse);
      expect(platform.googleContacts, 0);
    });

    test('signed-out readers (unknown age) get no ads and no Google contact',
        () async {
      final platform = FakeAdsPlatform();
      final store = MemoryAdConsentStore()..values[account] = both;
      final ads = controller(platform, store: store, accountId: () => null);
      await ads.refresh();
      expect(ads.canLoadAds, isFalse);
      expect(platform.googleContacts, 0);
    });

    test('both purposes: UMP first, then one initialisation, then test-unit loads',
        () async {
      final platform = FakeAdsPlatform();
      final ads = await consented(platform);
      await ads.refresh();
      expect(platform.consentRequests, 2);
      expect(platform.initializations, 1);
      expect(ads.canLoadAds, isTrue);
      expect(ads.load(SponsoredPlacement.explore,
          onLoaded: (_) {}, onFailed: () {}), isTrue);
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
        expect(
            ads.load(placement, onLoaded: (_) {}, onFailed: () {}), isFalse);
      }
      expect(platform.loads, isEmpty);
    });

    test('withdrawal stops requests at once; sign-out forgets every choice',
        () async {
      final platform = FakeAdsPlatform();
      final store = MemoryAdConsentStore()..values[account] = both;
      final ads = controller(platform, store: store);
      await ads.refresh();
      await ads.setConsent(const AdConsent(delivery: true));
      expect(ads.canLoadAds, isFalse);
      await ads.setConsent(both);
      expect(ads.canLoadAds, isTrue);
      await ads.signedOut();
      expect(store.values, isEmpty);
      expect(ads.canLoadAds, isFalse);
    });

    test('the live dependencies build no ad controller while the flag is closed',
        () {
      final closed = AppDependencies.live('https://api.example.test/api/v1',
          adsPlatform: FakeAdsPlatform(),
          adConsentStore: MemoryAdConsentStore());
      expect(closed.sponsoredAds, isNull);
      final open = AppDependencies.live('https://api.example.test/api/v1',
          googleTestAdsEnabled: true,
          adsPlatform: FakeAdsPlatform(),
          adConsentStore: MemoryAdConsentStore());
      expect(open.sponsoredAds, isNotNull);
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

    testWidgets('a loaded ad is labelled Sponsored for sight and screen readers',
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
      await ads.setConsent(const AdConsent(delivery: true));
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
      expect(top(tester, first), greaterThan(top(tester, find.text('Video 4'))));
      expect(top(tester, first), lessThan(top(tester, find.text('Video 5'))));
      expect(top(tester, second), greaterThan(top(tester, find.text('Video 10'))));
      expect(top(tester, second), lessThan(top(tester, find.text('Video 11'))));
      expect(find.text('SPONSORED · TEST AD'), findsNWidgets(2));
      expect(platform.loads,
          everyElement(GoogleTestAdIds.androidNative));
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

    testWidgets('without consent the feed shows no sponsored item and asks nothing',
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
    testWidgets('both switches start off and save per purpose', (tester) async {
      final platform = FakeAdsPlatform();
      final store = MemoryAdConsentStore();
      final ads = controller(platform, store: store);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      SwitchListTile tile(String key) =>
          tester.widget<SwitchListTile>(find.byKey(ValueKey(key)));
      expect(tile('ads-delivery-switch').value, isFalse);
      expect(tile('ads-measurement-switch').value, isFalse);
      expect(find.byKey(const ValueKey('google-privacy-options')), findsNothing);
      await tester.tap(find.byKey(const ValueKey('ads-delivery-switch')));
      await settle(tester);
      expect(store.values[account], const AdConsent(delivery: true));
      expect(platform.googleContacts, 0, reason: 'one purpose is not consent to ads');
      await tester.tap(find.byKey(const ValueKey('ads-measurement-switch')));
      await settle(tester);
      expect(store.values[account]?.allowsAds, isTrue);
      expect(platform.consentRequests, greaterThan(0));
    });

    testWidgets('Google privacy options appear only when UMP requires them',
        (tester) async {
      final platform = FakeAdsPlatform()..privacyRequired = true;
      final ads = await consented(platform);
      await tester.pumpWidget(app(AdPrivacyChoicesScreen(ads: ads)));
      await settle(tester);
      await tester.tap(find.byKey(const ValueKey('google-privacy-options')));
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
      expect(find.text('Show sponsored items'), findsOneWidget);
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
