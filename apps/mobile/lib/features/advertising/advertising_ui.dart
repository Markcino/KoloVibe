import 'package:flutter/material.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_page.dart';
import '../business/business_ui.dart';

class AdvertisingPage extends StatelessWidget {
  const AdvertisingPage({
    super.key,
    required this.screen,
    required this.catalog,
    required this.heading,
    required this.child,
    this.scroll = true,
  });
  final int screen;
  final DesignCatalog catalog;
  final String heading;
  final Widget child;
  final bool scroll;

  @override
  Widget build(BuildContext context) => BusinessPage(
        screen: screen,
        catalog: catalog,
        title: 'Advertising',
        scroll: scroll,
        child: scroll
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AdvertisingHeading(heading),
                  child,
                ],
              )
            : child,
      );
}

class AdvertisingHeading extends StatelessWidget {
  const AdvertisingHeading(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 16),
        child: KoloHeadline(text),
      );
}

void openAdvertising(BuildContext context, int screen,
    {String? entityId, int? returnTo, String? returnEntityId}) {
  final route = ScreenRoute(screen,
      entityId: entityId,
      returnTo: returnTo,
      returnEntityId: returnEntityId);
  Navigator.of(context).pushNamed(route.name, arguments: route);
}

void replaceAdvertising(BuildContext context, int screen, {String? entityId}) {
  final route = ScreenRoute(screen, entityId: entityId);
  Navigator.of(context).pushReplacementNamed(route.name, arguments: route);
}

void signInForAdvertising(BuildContext context, int returnTo,
        {String? entityId}) =>
    openAdvertising(context, 4,
        returnTo: returnTo, returnEntityId: entityId);

String advertisingFailureText(Object error) {
  if (error is ApiFailure) {
    switch (error.code) {
      case 'registration_grant_required':
        return 'Your account has not been granted advertiser registration.';
      case 'advertiser_not_verified':
        return 'Verify this advertiser before preparing campaigns.';
      case 'reviewer_conflict':
        return 'A reviewer cannot also be a member of that advertiser.';
      case 'invitation_unavailable':
        return 'That invitation is not available. Ask for a new one.';
      case 'already_member':
        return 'This account already belongs to that advertiser.';
      case 'team_limit':
        return 'That advertiser has reached its team limit.';
      case 'advertiser_limit':
        return 'This account has reached its open advertiser limit.';
    }
  }
  return failureText(error);
}

class AdvertisingSendError extends StatelessWidget {
  const AdvertisingSendError(
      {super.key, required this.error, required this.returnTo});
  final Object error;
  final int returnTo;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: KoloInlineState(
          title: 'Not done',
          message: advertisingFailureText(error),
          icon: Icons.error_outline,
          actionLabel: needsSignIn(error) ? 'Sign in' : null,
          onAction: needsSignIn(error)
              ? () => signInForAdvertising(context, returnTo)
              : null,
        ),
      );
}

class AdvertisingUnavailableScreen extends StatelessWidget {
  const AdvertisingUnavailableScreen(
      {super.key, required this.screen, required this.catalog});
  final int screen;
  final DesignCatalog catalog;
  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: screen,
        catalog: catalog,
        heading: 'Advertising',
        child: const KoloNote(
          title: 'Advertising is not available',
          message:
              'Advertiser workspaces and campaign management are closed in this version.',
          icon: Icons.campaign_outlined,
        ),
      );
}

class AdvertisingCampaignTarget {
  const AdvertisingCampaignTarget(this.advertiserId, this.campaignId);
  final String advertiserId;
  final String campaignId;
  String get encoded => '$advertiserId/$campaignId';

  static AdvertisingCampaignTarget? decode(String? value) {
    final parts = value?.split('/');
    if (parts == null || parts.length != 2 || !parts.every(isApiId)) {
      return null;
    }
    return AdvertisingCampaignTarget(parts[0], parts[1]);
  }
}

String advertisingStatusLabel(String value) => value.replaceAll('_', ' ');
