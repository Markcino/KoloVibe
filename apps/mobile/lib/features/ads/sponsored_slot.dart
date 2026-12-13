import 'package:flutter/material.dart';

import '../../core/theme/kolovibe_theme.dart';
import 'sponsored_ads.dart';

/// A native sponsored card between organic items (M-463). It takes no space until an ad has loaded, and
/// collapses again on no fill, on failure, or when consent is withdrawn (DR-AD-35: no gap, no placeholder).
class SponsoredSlot extends StatefulWidget {
  const SponsoredSlot({super.key, required this.ads, required this.placement});
  final SponsoredAds? ads;
  final String placement;

  /// Height of Google's small native template inside the card (template guidance: 90 to 200).
  static const adHeight = 120.0;

  static const semanticsLabel = 'Sponsored. Google test ad.';

  @override
  State<SponsoredSlot> createState() => _SponsoredSlotState();
}

class _SponsoredSlotState extends State<SponsoredSlot> {
  SponsoredAdHandle? ad;
  bool requested = false;

  @override
  void initState() {
    super.initState();
    widget.ads?.addListener(_changed);
    _request();
  }

  @override
  void didUpdateWidget(SponsoredSlot old) {
    super.didUpdateWidget(old);
    if (old.ads != widget.ads) {
      old.ads?.removeListener(_changed);
      widget.ads?.addListener(_changed);
      _drop();
      _request();
    }
  }

  void _changed() {
    final ads = widget.ads;
    if (ads == null || !ads.canLoadAds) {
      // Withdrawal is effective at once: shown cards go and no new request is made.
      if (ad != null || requested) setState(_drop);
      return;
    }
    _request();
  }

  void _drop() {
    ad?.dispose();
    ad = null;
    requested = false;
  }

  void _request() {
    final ads = widget.ads;
    if (ads == null || requested) return;
    requested = ads.load(widget.placement, onLoaded: (loaded) {
      final current = widget.ads;
      if (!mounted || current == null || !current.canLoadAds) {
        loaded.dispose();
        return;
      }
      setState(() => ad = loaded);
    }, onFailed: () {
      // No fill or an error: stay collapsed, and do not retry in a loop (GA-R-017).
    });
  }

  @override
  void dispose() {
    widget.ads?.removeListener(_changed);
    ad?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final loaded = ad;
    if (loaded == null) return const SizedBox.shrink();
    return Padding(
      key: const ValueKey('sponsored-slot'),
      padding: const EdgeInsets.only(bottom: 12),
      child: Semantics(
        container: true,
        label: SponsoredSlot.semanticsLabel,
        child: DecoratedBox(
          decoration: BoxDecoration(
              color: Colors.white,
              border: Border.all(color: KoloVibeColors.line),
              borderRadius: BorderRadius.circular(KoloVibeRadii.tile)),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ExcludeSemantics(
                    child: Text('SPONSORED · TEST AD',
                        style: KoloVibeText.body(11,
                            weight: FontWeight.w600,
                            color: KoloVibeColors.muted,
                            letterSpacing: 0.4)),
                  ),
                  const SizedBox(height: 8),
                  SizedBox(
                      height: SponsoredSlot.adHeight,
                      width: double.infinity,
                      child: loaded.view),
                ]),
          ),
        ),
      ),
    );
  }
}
