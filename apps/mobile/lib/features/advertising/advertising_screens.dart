/// Route numbers for the Advertising team journeys, M-220 to M-243 (Phase 2 frame register). Campaign preparation,
/// text creatives, their review and the creative appeal call the Gateway; the routes whose operations the Gateway does
/// not offer (business link, image upload, pause and resume, results, sandbox invoices, and the viewer's "why this
/// ad" and sponsored-content report) show a closed-capability state and send nothing. Delivery, spend and payment
/// stay closed on the server.
class AdvertisingScreens {
  const AdvertisingScreens._();

  static const first = 220;
  static const last = 243;

  static const myAdvertisers = 220;
  static const register = 221;
  static const verification = 222;
  static const businessLink = 223;
  static const team = 224;
  static const joinTeam = 225;
  static const dashboard = 226;
  static const campaigns = 227;
  static const createCampaign = 228;
  static const campaignSchedule = 229;
  static const campaignDetail = 230;
  static const createCreative = 231;
  static const creativeImage = 232;
  static const creativeDestination = 233;
  static const creativeReview = 234;
  static const creativeAppeal = 235;
  static const campaignSubmission = 236;
  static const campaignPause = 237;
  static const campaignResults = 238;
  static const advertiserResults = 239;
  static const invoices = 240;
  static const invoiceDetail = 241;
  static const whyThisAd = 242;
  static const reportSponsored = 243;

  static bool contains(int screen) => screen >= first && screen <= last;
}

/// Mirrors the server's closed-by-default Advertising capability. No Advertising request is sent and no entry point
/// is shown unless a build explicitly sets `--dart-define=KOLOVIBE_ADVERTISING_ENABLED=true`.
class AdvertisingFeature {
  const AdvertisingFeature._();
  static const enabled =
      bool.fromEnvironment('KOLOVIBE_ADVERTISING_ENABLED');
}
