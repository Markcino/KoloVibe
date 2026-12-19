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
      case 'advertiser_suspended':
        return 'This advertiser is suspended, so it cannot be changed.';
      case 'advertiser_closed':
        return 'This advertiser is closed, so it cannot be changed.';
      case 'draft_limit':
        return 'This advertiser has reached its limit of draft campaigns.';
      case 'budget_out_of_bounds':
        return 'That budget is outside the range KoloVibe allows for this currency.';
      case 'schedule_invalid':
        return 'Check the dates: the campaign must start in the future, end after it starts and fit the allowed length and notice.';
      case 'placement_not_approved':
        return 'That placement is not approved for campaigns.';
      case 'stale_version':
        return 'This changed since you opened it. Go back, reload and try again.';
      case 'state_conflict':
        return 'That is not possible in the current state. Reload to see the latest state.';
      case 'creative_required':
        return 'Submit a creative for review before submitting the campaign.';
      case 'creative_limit':
        return 'This campaign has reached its creative limit.';
      case 'version_in_review':
        return 'A version of this creative is in review. Wait for the decision first.';
      case 'version_limit':
        return 'This creative has reached its version limit.';
      case 'external_destination_disabled':
        return 'Links outside KoloVibe are not enabled for ads. Choose a business listing or an event.';
      case 'unsafe_destination':
        return 'That link is not accepted. Use a plain https address of the advertiser\'s own site.';
      case 'field_not_supported':
        return 'Images are not accepted for creatives yet.';
      case 'already_appealed':
        return 'This version has already been appealed.';
      case 'newer_version_exists':
        return 'A newer version exists. Only the latest version can be appealed.';
      case 'currency_change_not_allowed':
        return 'The campaign currency cannot change.';
      case 'budget_unchanged':
        return 'That is the current budget. Nothing was changed.';
      case 'step_up_password':
        return 'That password is not correct. Nothing was changed.';
      case 'step_up_required':
        return 'Confirm your password to raise the budget.';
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

List<String>? _ids(String? value, int count) {
  final parts = value?.split('/');
  if (parts == null || parts.length != count || !parts.every(isApiId)) {
    return null;
  }
  return parts;
}

/// One creative of one campaign, carried by a route as `advertiser/campaign/creative`.
class AdvertisingCreativeTarget {
  const AdvertisingCreativeTarget(
      this.advertiserId, this.campaignId, this.creativeId);
  final String advertiserId;
  final String campaignId;
  final String creativeId;
  String get encoded => '$advertiserId/$campaignId/$creativeId';
  AdvertisingCampaignTarget get campaign =>
      AdvertisingCampaignTarget(advertiserId, campaignId);

  static AdvertisingCreativeTarget? decode(String? value) {
    final parts = _ids(value, 3);
    return parts == null
        ? null
        : AdvertisingCreativeTarget(parts[0], parts[1], parts[2]);
  }
}

/// One version of one creative, carried by a route as `advertiser/campaign/creative/version`.
class AdvertisingVersionTarget {
  const AdvertisingVersionTarget(this.creative, this.versionId);
  final AdvertisingCreativeTarget creative;
  final String versionId;
  String get encoded => '${creative.encoded}/$versionId';

  static AdvertisingVersionTarget? decode(String? value) {
    final parts = _ids(value, 4);
    return parts == null
        ? null
        : AdvertisingVersionTarget(
            AdvertisingCreativeTarget(parts[0], parts[1], parts[2]),
            parts[3]);
  }
}

String advertisingStatusLabel(String value) => value.replaceAll('_', ' ');

String advertisingTime(DateTime when) {
  final local = when.toLocal();
  String two(int value) => value.toString().padLeft(2, '0');
  return '${dateLabel(local)}, ${two(local.hour)}:${two(local.minute)}';
}

/// A route whose operation the Gateway does not offer in this version. It sends nothing and offers no action, so
/// nothing on it can look like a working control.
class AdvertisingClosedCapability extends StatelessWidget {
  const AdvertisingClosedCapability({
    super.key,
    required this.screen,
    required this.catalog,
    required this.heading,
    required this.title,
    required this.message,
    this.icon = Icons.lock_outline,
  });
  final int screen;
  final DesignCatalog catalog;
  final String heading, title, message;
  final IconData icon;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: screen,
        catalog: catalog,
        heading: heading,
        child: KoloNote(
          key: const ValueKey('advertising-closed'),
          title: title,
          message: message,
          icon: icon,
        ),
      );
}
