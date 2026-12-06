/// Route numbers for the implemented Advertising team journeys. These are a fail-closed subset of M-220 to M-243;
/// campaign delivery, live payment, provider behaviour and image creatives remain unavailable.
class AdvertisingScreens {
  const AdvertisingScreens._();

  static const first = 220;
  static const last = 230;

  static const myAdvertisers = 220;
  static const register = 221;
  static const verification = 222;
  static const team = 224;
  static const joinTeam = 225;
  static const dashboard = 226;
  static const campaigns = 227;
  static const campaignDetail = 230;

  static bool contains(int screen) => {
        myAdvertisers,
        register,
        verification,
        team,
        joinTeam,
        dashboard,
        campaigns,
        campaignDetail,
      }.contains(screen);
}

/// Mirrors the server's closed-by-default Advertising capability. No Advertising request is sent and no entry point
/// is shown unless a build explicitly sets `--dart-define=KOLOVIBE_ADVERTISING_ENABLED=true`.
class AdvertisingFeature {
  const AdvertisingFeature._();
  static const enabled =
      bool.fromEnvironment('KOLOVIBE_ADVERTISING_ENABLED');
}
