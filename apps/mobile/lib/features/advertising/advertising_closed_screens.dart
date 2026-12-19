import 'package:flutter/material.dart';

import '../../core/presentation/design_node.dart';
import 'advertising_screens.dart';
import 'advertising_ui.dart';

/// The Advertising routes whose DOC-205 operations are planned but not offered by the Gateway in this version, with
/// the reason each stays closed. None sends a request or shows an action. When the service and the Gateway route an
/// operation, its screen moves out of this table and calls it.
class AdvertisingClosedScreens {
  const AdvertisingClosedScreens._();

  static const reasons = <int, (String heading, String title, String message)>{
    AdvertisingScreens.businessLink: (
      'Link a business',
      'Business linking is not available yet',
      'Linking an advertiser to a KoloVibe business needs a confirmed check with the Business service, which is not offered in this version. Creatives can still lead to a business listing.',
    ),
    AdvertisingScreens.creativeImage: (
      'Creative image',
      'Image creatives are not available yet',
      'Creatives are text-only native cards in this version. Images wait for the shared KoloVibe image pipeline, so no image is uploaded from here.',
    ),
    AdvertisingScreens.campaignPause: (
      'Pause or resume',
      'Pausing and resuming are not available',
      'Ad delivery is closed, so no campaign runs and there is nothing to pause or resume. An approved campaign stays approved.',
    ),
    AdvertisingScreens.campaignResults: (
      'Campaign results',
      'Results are not available',
      'Ad delivery is closed, so a campaign has no impressions, clicks or spend to report. No results are estimated or invented.',
    ),
    AdvertisingScreens.advertiserResults: (
      'Advertiser results',
      'Results are not available',
      'Ad delivery is closed, so this advertiser has no impressions, clicks or spend to report. No results are estimated or invented.',
    ),
    AdvertisingScreens.invoices: (
      'Sandbox invoices',
      'Invoices are closed',
      'Advertiser charging is disabled. KoloVibe issues no invoice, takes no payment and holds no card. Sandbox invoices will appear here only after charging is approved and opened on the server.',
    ),
    AdvertisingScreens.invoiceDetail: (
      'Invoice detail',
      'Invoices are closed',
      'Advertiser charging is disabled, so there is no invoice to show and nothing to pay.',
    ),
    AdvertisingScreens.whyThisAd: (
      'Why this ad',
      'Not available',
      'KoloVibe does not show its own sponsored items in this version, so there is no ad to explain.',
    ),
    AdvertisingScreens.reportSponsored: (
      'Report sponsored content',
      'Not available',
      'KoloVibe does not show its own sponsored items in this version, so there is nothing to report here.',
    ),
  };

  static bool contains(int screen) => reasons.containsKey(screen);

  static Widget build(int screen, DesignCatalog catalog) {
    final reason = reasons[screen]!;
    return AdvertisingClosedCapability(
      screen: screen,
      catalog: catalog,
      heading: reason.$1,
      title: reason.$2,
      message: reason.$3,
      icon: screen == AdvertisingScreens.invoices ||
              screen == AdvertisingScreens.invoiceDetail
          ? Icons.receipt_long_outlined
          : Icons.lock_outline,
    );
  }
}
