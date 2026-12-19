import 'package:flutter/widgets.dart';

import '../../features/advertising/advertising_campaign_screens.dart';
import '../../features/advertising/advertising_closed_screens.dart';
import '../../features/advertising/advertising_creative_screens.dart';
import '../../features/advertising/advertising_screens.dart';
import '../../features/advertising/advertising_team_screens.dart';
import '../../features/advertising/advertising_ui.dart';
import '../../features/business/live_business_repository.dart';
import '../../features/events/live_events_repository.dart';
import 'route_context.dart';

/// Advertiser-team screens. The client flag and repository both fail closed before this builder can issue a request;
/// routes whose Gateway operation is not offered show their closed state and send nothing.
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
  if (AdvertisingClosedScreens.contains(route.screen)) {
    return AdvertisingClosedScreens.build(route.screen, catalog);
  }
  final campaign = AdvertisingCampaignTarget.decode(id);
  final creative = AdvertisingCreativeTarget.decode(id);
  final version = AdvertisingVersionTarget.decode(id);
  final sources = advertisingDestinationSources(
      context.dependencies.liveBusiness, context.dependencies.liveEvents);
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
    AdvertisingScreens.createCampaign when id != null =>
      AdvertisingCreateCampaignScreen(
          repository: repository, catalog: catalog, advertiserId: id),
    AdvertisingScreens.campaignSchedule when campaign != null =>
      AdvertisingCampaignScheduleScreen(
          repository: repository, catalog: catalog, target: campaign),
    AdvertisingScreens.campaignDetail when campaign != null =>
      AdvertisingCampaignDetailScreen(
          repository: repository, catalog: catalog, target: campaign),
    AdvertisingScreens.campaignSubmission when campaign != null =>
      AdvertisingCampaignSubmissionScreen(
          repository: repository, catalog: catalog, target: campaign),
    AdvertisingScreens.createCreative when campaign != null =>
      AdvertisingCreateCreativeScreen(
          repository: repository,
          catalog: catalog,
          target: campaign,
          sources: sources),
    AdvertisingScreens.creativeDestination when creative != null =>
      AdvertisingCreativeDestinationScreen(
          repository: repository,
          catalog: catalog,
          target: creative,
          sources: sources),
    AdvertisingScreens.creativeReview when creative != null =>
      AdvertisingCreativeReviewScreen(
          repository: repository, catalog: catalog, target: creative),
    AdvertisingScreens.creativeAppeal when version != null =>
      AdvertisingCreativeAppealScreen(
          repository: repository, catalog: catalog, target: version),
    _ => AdvertisingMyAdvertisersScreen(
        repository: repository, catalog: catalog),
  };
}

/// In-app creative destinations from the person's own workspaces: their businesses, and the events of the organizers
/// they belong to (first page of each, so the picker stays bounded). A closed workspace offers nothing.
AdvertisingDestinationSources advertisingDestinationSources(
    LiveBusinessRepository? business, LiveEventsRepository? events) {
  return AdvertisingDestinationSources(
    businesses: business == null
        ? null
        : () async => [
              for (final item in (await business.myBusinesses()).items)
                AdvertisingDestinationChoice(item.id, item.name),
            ],
    events: events == null
        ? null
        : () async {
            final choices = <AdvertisingDestinationChoice>[];
            for (final organizer in (await events.organizers()).items) {
              for (final event
                  in (await events.organizerEvents(organizer.id)).items) {
                choices.add(AdvertisingDestinationChoice(
                    event.id, '${event.title} · ${organizer.displayName}'));
              }
            }
            return choices;
          },
  );
}
