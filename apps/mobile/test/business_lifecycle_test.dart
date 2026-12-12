// DEC-P2-27 O9 on M-128: ownership transfer and closure, with the password step-up the service requires.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kolovibe/features/business/business_owner_screens.dart';

import 'support/audit_harness.dart' show settleAsync;
import 'support/business_harness.dart';
import 'support/business_screen_harness.dart';

const biz = 'ff74369a-051e-4b9d-ba3f-3f419b1f493f';
const staffMember = '3bee5959-a32f-4af1-8d01-f7b030972d6e';
final stepUpToken = 'p' * 48;
final typed = 'x' * 12;

Reply stepUp(String purpose) => (
      status: 200,
      body: {
        'step_up_token': stepUpToken,
        'purpose': purpose,
        'expires_at': DateTime.now()
            .toUtc()
            .add(const Duration(minutes: 5))
            .toIso8601String()
      }
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<BusinessHarness> open(
      WidgetTester tester, Reply Function(Recorded) answer) async {
    final harness = BusinessHarness(signedIn: true, answer: answer);
    final bed = ScreenBed(harness);
    await bed.pump(
        tester,
        (c) => BusinessManageScreen(
            repository: harness.repository, catalog: c, businessId: biz));
    await settleAsync(tester);
    return harness;
  }

  Future<void> tapKey(WidgetTester tester, String key) async {
    await tester.ensureVisible(find.byKey(ValueKey(key)));
    await tester.tap(find.byKey(ValueKey(key)));
    await tester.pumpAndSettle();
  }

  Future<void> confirmPassword(WidgetTester tester) async {
    await tester.enterText(
        find.byKey(const ValueKey('step-up-password')), typed);
    await tester.tap(find.byKey(const ValueKey('step-up-confirm')));
    await settleAsync(tester);
  }

  Iterable<Recorded> posts(BusinessHarness h) =>
      h.requests.where((r) => r.method == 'POST' && r.path != '/me/step-up');

  group('owner', () {
    Reply Function(Recorded) owner(
            {String transfer = 'transfer_get_none',
            String closure = 'closure_get_open'}) =>
        (r) => switch ((r.method, r.path)) {
              ('GET', '/me/businesses/$biz/transfer') => fx(transfer),
              ('GET', '/me/businesses/$biz/closure') => fx(closure),
              ('GET', '/me/businesses/$biz/members') => fx('member_list'),
              ('GET', '/me/businesses/$biz/listing') => fx('listing_status'),
              ('POST', '/me/step-up') =>
                stepUp((r.body! as Map)['purpose'] as String),
              ('POST', '/me/businesses/$biz/transfer') => fx('transfer_offer'),
              ('POST', '/me/businesses/$biz/closure') => fx('business_close'),
              ('POST', '/me/businesses/$biz/closure/reopen') =>
                fx('business_reopen'),
              _ => fx('get_mine_owner'),
            };

    testWidgets('an open business offers transfer and closure', (tester) async {
      await open(tester, owner());
      expect(find.text('Ownership and closure'), findsOneWidget);
      expect(find.byKey(const ValueKey('transfer-offer')), findsOneWidget);
      expect(find.byKey(const ValueKey('business-close')), findsOneWidget);
      expect(find.byKey(const ValueKey('business-reopen')), findsNothing);
    });

    testWidgets(
        'offering ownership asks for the password, then sends only the chosen member',
        (tester) async {
      final harness = await open(tester, owner());
      await tapKey(tester, 'transfer-offer');
      await tester.tap(find.byKey(const ValueKey('transfer-to-$staffMember')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('step-up-dialog')), findsOneWidget);
      await confirmPassword(tester);
      final step = harness.requests.singleWhere((r) => r.path == '/me/step-up');
      expect(step.body, {
        'current_password': typed,
        'purpose': 'business.ownership_transfer',
        'resource_id': biz
      });
      final offer = posts(harness).single;
      expect(offer.path, '/me/businesses/$biz/transfer');
      expect(offer.body, {'member_id': staffMember});
      expect(offer.headers['X-Step-Up-Token'], stepUpToken);
      expectKey(offer);
    });

    testWidgets('cancelling the password sends nothing', (tester) async {
      final harness = await open(tester, owner());
      await tapKey(tester, 'business-close');
      await tester.tap(find.text('Cancel'));
      await settleAsync(tester);
      expect(harness.requests.where((r) => r.method == 'POST'), isEmpty);
    });

    testWidgets('closing uses the business.close proof', (tester) async {
      final harness = await open(tester, owner());
      await tapKey(tester, 'business-close');
      await confirmPassword(tester);
      final close = posts(harness).single;
      expect(close.path, '/me/businesses/$biz/closure');
      expect(close.headers['X-Step-Up-Token'], stepUpToken);
      expect(harness.requests.singleWhere((r) => r.path == '/me/step-up').body,
          containsPair('purpose', 'business.close'));
    });

    testWidgets('a closed business can be reopened inside the window',
        (tester) async {
      final harness = await open(tester, owner(closure: 'closure_get_closed'));
      expect(find.text('This business is closed'), findsOneWidget);
      expect(find.byKey(const ValueKey('business-close')), findsNothing);
      expect(find.byKey(const ValueKey('transfer-offer')), findsNothing);
      await tapKey(tester, 'business-reopen');
      await confirmPassword(tester);
      expect(posts(harness).single.path, '/me/businesses/$biz/closure/reopen');
    });

    testWidgets('a refusal is shown in words and nothing else happens',
        (tester) async {
      await open(
          tester,
          (r) => r.method == 'POST' && r.path == '/me/businesses/$biz/closure'
              ? (status: 409, body: {'detail': 'x', 'code': 'business_closed'})
              : owner()(r));
      await tapKey(tester, 'business-close');
      await confirmPassword(tester);
      expect(find.byKey(const ValueKey('lifecycle-error')), findsOneWidget);
      expect(find.text('This business is closed, so it cannot be changed.'),
          findsOneWidget);
    });
  });

  group('staff', () {
    Reply Function(Recorded) staff(
            {String transfer = 'transfer_get_offered'}) =>
        (r) => switch ((r.method, r.path)) {
              ('GET', '/me/businesses/$biz/transfer') => fx(transfer),
              ('POST', '/me/step-up') =>
                stepUp((r.body! as Map)['purpose'] as String),
              ('POST', '/me/businesses/$biz/transfer/accept') =>
                fx('transfer_accept'),
              ('POST', '/me/businesses/$biz/transfer/cancel') =>
                fx('transfer_cancel'),
              _ => fx('get_mine_staff'),
            };

    testWidgets(
        'the named recipient can accept with a password, and never reads owner data',
        (tester) async {
      final harness = await open(tester, staff());
      expect(find.text('You have been offered ownership'), findsOneWidget);
      expect(find.byKey(const ValueKey('business-close')), findsNothing);
      await tapKey(tester, 'transfer-accept');
      await confirmPassword(tester);
      final accept = posts(harness).single;
      expect(accept.path, '/me/businesses/$biz/transfer/accept');
      expect(accept.headers['X-Step-Up-Token'], stepUpToken);
      expectKey(accept);
      expect(
          harness.requests.where((r) =>
              r.path.endsWith('/closure') || r.path.endsWith('/members')),
          isEmpty);
    });

    testWidgets('declining needs no password', (tester) async {
      final harness = await open(tester, staff());
      await tapKey(tester, 'transfer-cancel');
      await tester.tap(find.text('Decline').last);
      await settleAsync(tester);
      expect(posts(harness).single.path, '/me/businesses/$biz/transfer/cancel');
      expect(harness.requests.where((r) => r.path == '/me/step-up'), isEmpty);
    });

    testWidgets('staff with no transfer see no ownership section',
        (tester) async {
      await open(tester, staff(transfer: 'transfer_get_none'));
      expect(find.text('Ownership and closure'), findsNothing);
    });
  });
}
