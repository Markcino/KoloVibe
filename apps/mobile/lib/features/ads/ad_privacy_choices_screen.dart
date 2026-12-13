import 'package:flutter/material.dart';

import '../../shared/widgets/kolo_components.dart';
import 'ad_consent.dart';
import 'sponsored_ads.dart';

/// "Ad privacy choices" (M-461): KoloVibe's two advertising purposes, both off until the person turns them on
/// (O5), and Google's privacy options form when UMP requires it (GA-R-002).
class AdPrivacyChoicesScreen extends StatefulWidget {
  const AdPrivacyChoicesScreen({super.key, required this.ads});
  final SponsoredAds ads;

  @override
  State<AdPrivacyChoicesScreen> createState() => _AdPrivacyChoicesState();
}

class _AdPrivacyChoicesState extends State<AdPrivacyChoicesScreen> {
  bool busy = false;

  @override
  void initState() {
    super.initState();
    widget.ads.addListener(_changed);
    widget.ads.refresh();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    widget.ads.removeListener(_changed);
    super.dispose();
  }

  Future<void> _save(AdConsent value) async {
    setState(() => busy = true);
    try {
      await widget.ads.setConsent(value);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final consent = widget.ads.consent;
    return Scaffold(
      appBar: AppBar(title: const Text('Ad privacy choices')),
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(24), children: [
          const KoloHeadline('Sponsored items, only if you agree.', size: 26),
          const SizedBox(height: 12),
          Text(
              'Both choices are off unless you turn them on. Without both, you see no sponsored items. '
              'Ads are Google test ads, chosen from the screen you are on, never from your activity or an advertising ID.',
              style: Theme.of(context).textTheme.bodyMedium),
          const SizedBox(height: 12),
          SwitchListTile(
            key: const ValueKey('ads-delivery-switch'),
            title: const Text('Show sponsored items'),
            subtitle: const Text('Sponsored cards in the video feed and Explore.'),
            value: consent.delivery,
            onChanged: busy
                ? null
                : (v) => _save(consent.copyWith(delivery: v)),
          ),
          SwitchListTile(
            key: const ValueKey('ads-measurement-switch'),
            title: const Text('Ad measurement'),
            subtitle: const Text(
                'Lets the ad network count when a sponsored card is seen or opened.'),
            value: consent.measurement,
            onChanged: busy
                ? null
                : (v) => _save(consent.copyWith(measurement: v)),
          ),
          if (widget.ads.privacyOptionsRequired)
            KoloListRow(
                key: const ValueKey('google-privacy-options'),
                title: 'Google privacy options',
                subtitle: 'Review the choices Google asks for in your region',
                onTap: busy ? null : widget.ads.showPrivacyOptions),
        ]),
      ),
    );
  }
}
