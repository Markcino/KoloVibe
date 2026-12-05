import 'package:flutter/widgets.dart';

import '../../features/advertising/advertising_screens.dart';
import '../../features/advertising/advertising_team_screens.dart';
import '../../features/advertising/advertising_ui.dart';
import 'route_context.dart';

/// Advertiser-team screens whose Gateway operations are ready. The client flag and repository both fail closed before
/// this builder can issue a request.
Widget? advertisingRoute(RouteContext context) {
  final route = context.route;
  if (!route.isAdvertising) return null;
  final repository = context.dependencies.liveAdvertising;
  final catalog = context.catalog;
  final id = route.entityId;
  if (repository == null) {
    return AdvertisingUnavailableScreen(
        screen: route.screen, catalog: catalog);
  }
  final campaign = AdvertisingCampaignTarget.decode(id);
  return switch (route.screen) {
    AdvertisingScreens.myAdvertisers => AdvertisingMyAdvertisersScreen(
        repository: repository, catalog: catalog),
    AdvertisingScreens.register =>
      AdvertisingRegisterScreen(repository: repository, catalog: catalog),
    AdvertisingScreens.joinTeam =>
      AdvertisingJoinTeamScreen(repository: repository, catalog: catalog),
    AdvertisingScreens.dashboard when id != null => AdvertisingDashboardScreen(
        repository: repository, catalog: catalog, advertiserId: id),
    AdvertisingScreens.verification when id != null =>
      AdvertisingVerificationScreen(
          repository: repository, catalog: catalog, advertiserId: id),
    AdvertisingScreens.team when id != null => AdvertisingTeamScreen(
        repository: repository, catalog: catalog, advertiserId: id),
    AdvertisingScreens.campaigns when id != null =>
      AdvertisingCampaignsScreen(
          repository: repository, catalog: catalog, advertiserId: id),
    AdvertisingScreens.campaignDetail when campaign != null =>
      AdvertisingCampaignDetailScreen(
          repository: repository, catalog: catalog, target: campaign),
    _ => AdvertisingMyAdvertisersScreen(
        repository: repository, catalog: catalog),
  };
}
