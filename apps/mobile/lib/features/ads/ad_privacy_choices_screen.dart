import 'package:flutter/material.dart';

import '../../core/network/api_client.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../legal/legal_screens.dart';
import 'ad_consent.dart';
import 'sponsored_ads.dart';

/// "Ad privacy choices" (M-461): KoloVibe's two advertising purposes as Identity records them (DEC-P2-27 O5), both
/// off until the person turns them on, and Google's privacy options form when UMP requires it (GA-R-002).
///
/// Each switch shows the server's current state and the exact wording Identity publishes for that purpose, with its
/// version; the app adds no consent wording of its own. A change is saved by the server before the switch moves.
class AdPrivacyChoicesScreen extends StatefulWidget {
  const AdPrivacyChoicesScreen({super.key, required this.ads});
  final SponsoredAds ads;

  @override
  State<AdPrivacyChoicesScreen> createState() => _AdPrivacyChoicesState();
}

class _AdPrivacyChoicesState extends State<AdPrivacyChoicesScreen> {
  bool busy = false, loading = true;
  String? error;

  @override
  void initState() {
    super.initState();
    widget.ads.addListener(_changed);
    _load();
  }

  Future<void> _load() async {
    setState(() {
      loading = true;
      error = null;
    });
    await widget.ads.refresh();
    if (mounted) setState(() => loading = false);
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    widget.ads.removeListener(_changed);
    super.dispose();
  }

  static String _message(Object failure) {
    if (isOutdatedConsent(failure)) {
      return 'The wording changed. Read the current version below and choose again.';
    }
    if (failure is ApiFailure) {
      return switch (failure.kind) {
        FailureKind.offline => 'You are offline. Nothing was changed.',
        FailureKind.rateLimited =>
          'Too many changes for now. Try again later. Nothing was changed.',
        FailureKind.expired => 'Sign in again to change this choice.',
        _ => 'Your choice could not be saved. Nothing was changed.',
      };
    }
    return 'Your choice could not be saved. Nothing was changed.';
  }

  Future<void> _save(String purpose, bool granted) async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await widget.ads.setPurpose(purpose, granted);
    } on Object catch (failure) {
      if (mounted) setState(() => error = _message(failure));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget _purpose(ConsentPurpose view, String key) => Padding(
        padding: const EdgeInsets.only(bottom: 16),
        child: Material(
          color: Colors.white,
          shape: RoundedRectangleBorder(
              side: const BorderSide(color: KoloVibeColors.line),
              borderRadius: BorderRadius.circular(KoloVibeRadii.tile)),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
            child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  SwitchListTile(
                    key: ValueKey(key),
                    contentPadding: EdgeInsets.zero,
                    title: Text(view.title),
                    subtitle: Text('Wording version ${view.policyVersion}'),
                    value: view.granted,
                    onChanged: busy ? null : (v) => _save(view.purpose, v),
                  ),
                  if (view.pendingLegalReview) ...[
                    const SizedBox(height: 8),
                    const LegalReviewNote(),
                  ],
                  const SizedBox(height: 12),
                  LegalText(view.text, key: ValueKey('$key-text')),
                ]),
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final ads = widget.ads;
    final consent = ads.consent;
    final failed = !loading && (consent.readFailed || !ads.loaded);
    final delivery = consent.purposes[AdPurpose.delivery];
    final measurement = consent.purposes[AdPurpose.measurement];
    return Scaffold(
      appBar: AppBar(title: const Text('Ad privacy choices')),
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(24), children: [
          const KoloHeadline('Sponsored items, only if you agree.', size: 26),
          const SizedBox(height: 12),
          Text(
              'Both choices are off unless you turn them on. Without both, you see no sponsored items. '
              'Ads are Google test ads, chosen from the screen you are on, never from your activity or an advertising ID. '
              'Your choices are kept with your KoloVibe account.',
              style: Theme.of(context).textTheme.bodyMedium),
          const SizedBox(height: 16),
          if (loading && !ads.loaded)
            const Center(
                key: ValueKey('ad-consent-loading'),
                child: Padding(
                    padding: EdgeInsets.all(24),
                    child: CircularProgressIndicator()))
          else if (failed)
            KoloInlineState(
                key: const ValueKey('ad-consent-unavailable'),
                icon: Icons.cloud_off_outlined,
                title: 'Your ad choices could not be loaded',
                message:
                    'Sponsored items stay off until they can be read from your account.',
                actionLabel: 'Try again',
                onAction: busy ? null : _load)
          else ...[
            if (error case final message?)
              Padding(
                padding: const EdgeInsets.only(bottom: 16),
                child: KoloInlineState(
                    key: const ValueKey('ad-consent-error'),
                    icon: Icons.error_outline,
                    title: 'Not saved',
                    message: message),
              ),
            if (delivery != null) _purpose(delivery, 'ads-delivery-switch'),
            if (measurement != null)
              _purpose(measurement, 'ads-measurement-switch'),
            if (delivery == null || measurement == null)
              Padding(
                key: const ValueKey('ad-consent-unpublished'),
                padding: const EdgeInsets.only(bottom: 16),
                child: Text(
                    'Some choices are not offered yet, so sponsored items stay off.',
                    style: KoloVibeText.body(13, color: KoloVibeColors.muted)),
              ),
          ],
          if (ads.privacyOptionsRequired)
            KoloListRow(
                key: const ValueKey('google-privacy-options'),
                title: 'Google privacy options',
                subtitle: 'Review the choices Google asks for in your region',
                onTap: busy ? null : ads.showPrivacyOptions),
        ]),
      ),
    );
  }
}
