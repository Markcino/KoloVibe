import 'package:flutter/material.dart';

import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_ui.dart';
import '../organizations/organization_models.dart';
import '../organizations/organization_ui.dart';
import 'advertising_campaign_screens.dart';
import 'advertising_models.dart';
import 'advertising_screens.dart';
import 'advertising_ui.dart';
import 'live_advertising_repository.dart';

String _advertisingTime(DateTime when) {
  final local = when.toLocal();
  String two(int value) => value.toString().padLeft(2, '0');
  return '${dateLabel(local)}, ${two(local.hour)}:${two(local.minute)}';
}

class AdvertisingMyAdvertisersScreen extends StatelessWidget {
  const AdvertisingMyAdvertisersScreen(
      {super.key, required this.repository, required this.catalog});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.myAdvertisers,
        catalog: catalog,
        heading: 'My advertisers',
        scroll: false,
        child: BusinessPagedList<OrganizationAccount>(
          fetch: (cursor) => repository.advertisers(cursor: cursor),
          onSignIn: () =>
              signInForAdvertising(context, AdvertisingScreens.myAdvertisers),
          header: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const AdvertisingHeading('My advertisers'),
              Wrap(spacing: 8, runSpacing: 8, children: [
                KoloPillButton(
                  label: 'Register an advertiser',
                  onPressed: () =>
                      openAdvertising(context, AdvertisingScreens.register),
                ),
                KoloPillButton(
                  label: 'Join a team',
                  onPressed: () =>
                      openAdvertising(context, AdvertisingScreens.joinTeam),
                ),
              ]),
              const SizedBox(height: 16),
            ],
          ),
          empty: const KoloInlineState(
            title: 'No advertisers yet',
            message:
                'Register an invited advertiser account, or join an existing team.',
            icon: Icons.campaign_outlined,
          ),
          itemBuilder: (context, advertiser) => KoloListRow(
            title: advertiser.displayName,
            subtitle:
                '${organizationRoleLabel(advertiser.role)} · ${organizationStateLabel(advertiser.state)}',
            onTap: () => openAdvertising(
              context,
              AdvertisingScreens.dashboard,
              entityId: advertiser.id,
            ),
          ),
        ),
      );
}

class AdvertisingRegisterScreen extends StatefulWidget {
  const AdvertisingRegisterScreen(
      {super.key, required this.repository, required this.catalog});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  @override
  State<AdvertisingRegisterScreen> createState() =>
      _AdvertisingRegisterScreenState();
}

class _AdvertisingRegisterScreenState
    extends State<AdvertisingRegisterScreen> {
  final _name = TextEditingController();
  final _description = TextEditingController();
  final _attempt = AttemptKey();
  bool _busy = false;
  Object? _error;
  String? _problem;

  @override
  void dispose() {
    _name.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    final name = _name.text.trim();
    final description = _description.text.trim();
    if (name.isEmpty) {
      setState(() => _problem = 'Enter the advertiser name.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    try {
      final advertiser = await widget.repository.register(
        displayName: name,
        description: description,
        key: _attempt.forContent('$name\n$description'),
      );
      _attempt.reset();
      if (!mounted) return;
      replaceAdvertising(context, AdvertisingScreens.dashboard,
          entityId: advertiser.id);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.register,
        catalog: widget.catalog,
        heading: 'Register an advertiser',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const KoloNote(
              title: 'Registration is by invitation',
              message:
                  'KoloVibe refuses registration unless an administrator has granted your account advertiser registration.',
              icon: Icons.mail_outline,
            ),
            const SizedBox(height: 16),
            KoloTextField(
              label: 'Advertiser name',
              controller: _name,
              maxLength: 160,
              readOnly: _busy,
              errorText: _problem,
              onChanged: (_) => setState(() => _problem = null),
            ),
            KoloTextField(
              label: 'Description',
              controller: _description,
              maxLength: 3000,
              maxLines: 5,
              readOnly: _busy,
              helper: 'Optional.',
              onChanged: (_) => setState(() {}),
            ),
            if (_error != null)
              AdvertisingSendError(
                  error: _error!, returnTo: AdvertisingScreens.register),
            FilledButton(
              onPressed: _busy ? null : _submit,
              child: Text(_busy ? 'Registering…' : 'Register advertiser'),
            ),
          ],
        ),
      );
}

class AdvertisingJoinTeamScreen extends StatefulWidget {
  const AdvertisingJoinTeamScreen(
      {super.key, required this.repository, required this.catalog});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  @override
  State<AdvertisingJoinTeamScreen> createState() =>
      _AdvertisingJoinTeamScreenState();
}

class _AdvertisingJoinTeamScreenState
    extends State<AdvertisingJoinTeamScreen> {
  final _code = TextEditingController();
  final _attempt = AttemptKey();
  bool _busy = false;
  Object? _error;
  String? _problem;
  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    if (_code.text.trim().isEmpty) {
      setState(() => _problem = 'Enter the invitation code.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    try {
      await widget.repository.redeemInvitation(
        _code.text,
        key: _attempt.forContent(_code.text.trim()),
      );
      _attempt.reset();
      if (!mounted) return;
      replaceAdvertising(context, AdvertisingScreens.myAdvertisers);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.joinTeam,
        catalog: widget.catalog,
        heading: 'Join an advertiser team',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            KoloTextField(
              label: 'Invitation code',
              controller: _code,
              maxLength: 256,
              readOnly: _busy,
              errorText: _problem,
              onChanged: (_) => setState(() => _problem = null),
              onSubmitted: (_) => _submit(),
            ),
            if (_error != null)
              AdvertisingSendError(
                  error: _error!, returnTo: AdvertisingScreens.joinTeam),
            FilledButton(
              onPressed: _busy || _code.text.trim().isEmpty ? null : _submit,
              child: Text(_busy ? 'Joining…' : 'Join advertiser team'),
            ),
          ],
        ),
      );
}

class AdvertisingDashboardScreen extends StatelessWidget {
  const AdvertisingDashboardScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.advertiserId});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final String advertiserId;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.dashboard,
        catalog: catalog,
        heading: 'Advertiser',
        child: BusinessLoader<OrganizationAccount>(
          load: () => repository.advertiser(advertiserId),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.dashboard,
              entityId: advertiserId),
          builder: (context, advertiser, reload) {
            final canManage =
                advertiser.role == OrganizationRole.owner ||
                    advertiser.role == OrganizationRole.manager;
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                KoloHeadline(advertiser.displayName, size: 24),
              const SizedBox(height: 8),
              Wrap(spacing: 8, runSpacing: 8, children: [
                KoloBadge(organizationRoleLabel(advertiser.role)),
                KoloBadge(organizationStateLabel(advertiser.state)),
                KoloBadge(
                    verificationStateLabel(advertiser.verificationState)),
              ]),
              const SizedBox(height: 16),
              KoloListRow(
                title: 'Campaigns',
                subtitle: 'Draft and review information; delivery stays closed',
                onTap: () => openAdvertising(
                  context,
                  AdvertisingScreens.campaigns,
                  entityId: advertiserId,
                ),
              ),
                if (canManage)
                  KoloListRow(
                    title: 'Create a campaign',
                    subtitle: 'A draft for KoloVibe review',
                    onTap: () => openAdvertising(
                      context,
                      AdvertisingScreens.createCampaign,
                      entityId: advertiserId,
                    ),
                  ),
                KoloListRow(
                  title: 'Results',
                  subtitle: 'Closed while ad delivery is closed',
                  onTap: () => openAdvertising(
                    context,
                    AdvertisingScreens.advertiserResults,
                    entityId: advertiserId,
                  ),
                ),
                KoloListRow(
                  title: 'Sandbox invoices',
                  subtitle: 'Advertiser charging is disabled',
                  onTap: () => openAdvertising(
                    context,
                    AdvertisingScreens.invoices,
                    entityId: advertiserId,
                  ),
                ),
                if (advertiser.role == OrganizationRole.owner)
                  KoloListRow(
                    title: 'Link a business',
                    subtitle: 'Not available yet',
                    onTap: () => openAdvertising(
                      context,
                      AdvertisingScreens.businessLink,
                      entityId: advertiserId,
                    ),
                  ),
                if (canManage) ...[
                  KoloListRow(
                    title: 'Team',
                    onTap: () => openAdvertising(
                      context,
                      AdvertisingScreens.team,
                      entityId: advertiserId,
                    ),
                  ),
                  KoloListRow(
                    title: 'Verification',
                    divider: false,
                    onTap: () => openAdvertising(
                      context,
                      AdvertisingScreens.verification,
                      entityId: advertiserId,
                    ),
                  ),
                ],
              ],
            );
          },
        ),
      );
}

class AdvertisingVerificationScreen extends StatelessWidget {
  const AdvertisingVerificationScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.advertiserId});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final String advertiserId;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.verification,
        catalog: catalog,
        heading: 'Advertiser verification',
        child: BusinessLoader<OrganizationVerification>(
          load: () => repository.verification(advertiserId),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.verification,
              entityId: advertiserId),
          errorBuilder: (context, error) => error is ApiFailure &&
                  error.code == 'verification_not_found'
              ? const KoloInlineState(
                  title: 'Not submitted',
                  message:
                      'No advertiser verification case has been submitted. Evidence submission stays unavailable in this app version.',
                  icon: Icons.verified_outlined,
                )
              : null,
          builder: (context, verification, reload) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              OrganizationField(
                  label: 'Status',
                  value: verificationStateLabel(verification.state)),
              OrganizationField(
                  label: 'Submitted',
                  value: _advertisingTime(verification.submittedAt)),
              if (verification.reasonCode != null)
                OrganizationField(
                    label: 'Service reason',
                    value: verification.reasonCode!.replaceAll('_', ' ')),
            ],
          ),
        ),
      );
}

class AdvertisingTeamScreen extends StatelessWidget {
  const AdvertisingTeamScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.advertiserId});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final String advertiserId;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.team,
        catalog: catalog,
        heading: 'Advertiser team',
        scroll: false,
        child: BusinessPagedList<OrganizationMember>(
          fetch: (cursor) => repository.members(advertiserId, cursor: cursor),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.team,
              entityId: advertiserId),
          header: const AdvertisingHeading('Advertiser team'),
          empty: const KoloInlineState(
            title: 'No team members',
            message: 'Active advertiser members appear here.',
            icon: Icons.groups_outlined,
          ),
          itemBuilder: (context, member) => KoloListRow(
            title: organizationRoleLabel(member.role),
            subtitle: 'Joined ${dateLabel(member.joinedAt)}',
          ),
        ),
      );
}

class AdvertisingCampaignsScreen extends StatelessWidget {
  const AdvertisingCampaignsScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.advertiserId});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final String advertiserId;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.campaigns,
        catalog: catalog,
        heading: 'Campaigns',
        scroll: false,
        child: BusinessPagedList<AdvertisingCampaign>(
          fetch: (cursor) => repository.campaigns(advertiserId, cursor: cursor),
          onSignIn: () => signInForAdvertising(
          context, AdvertisingScreens.campaigns,
          entityId: advertiserId),
          header: const Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AdvertisingHeading('Campaigns'),
              KoloNote(
                title: 'Delivery remains closed',
                message:
                    'This version prepares campaigns and sends them to review. It does not schedule, deliver, charge for or activate advertising.',
                icon: Icons.lock_outline,
              ),
              SizedBox(height: 16),
            ],
          ),
          empty: const KoloInlineState(
            title: 'No campaigns yet',
            message: 'Campaigns owned by this advertiser appear here.',
            icon: Icons.view_list_outlined,
          ),
          itemBuilder: (context, campaign) => KoloListRow(
            title: campaign.name,
            subtitle:
                '${advertisingStatusLabel(campaign.state)} · ${campaign.budget.label}',
            onTap: () => openAdvertising(
              context,
              AdvertisingScreens.campaignDetail,
              entityId: AdvertisingCampaignTarget(advertiserId, campaign.id)
                  .encoded,
            ),
          ),
        ),
      );
}

class AdvertisingCampaignDetailScreen extends StatelessWidget {
  const AdvertisingCampaignDetailScreen(
      {super.key,
      required this.repository,
      required this.catalog,
      required this.target});
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final AdvertisingCampaignTarget target;

  List<Widget> _actions(BuildContext context, AdvertisingCampaignContext loaded) {
    final campaign = loaded.campaign;
    final manage = advertisingCanManage(loaded.advertiser);
    final owner = loaded.advertiser.role == OrganizationRole.owner;
    void open(int screen, [String? entity]) =>
        openAdvertising(context, screen, entityId: entity ?? target.encoded);
    return [
      if (campaign.state == 'draft' && manage) ...[
        KoloListRow(
          title: 'Edit schedule and budget',
          onTap: () => open(AdvertisingScreens.campaignSchedule),
        ),
        KoloListRow(
          title: 'Submit for review',
          onTap: () => open(AdvertisingScreens.campaignSubmission),
        ),
      ] else if (owner && advertisingBudgetStates.contains(campaign.state))
        KoloListRow(
          title: 'Change budget limit',
          onTap: () => open(AdvertisingScreens.campaignSchedule),
        ),
      if (manage && advertisingCreativeStates.contains(campaign.state))
        KoloListRow(
          title: 'Add a text creative',
          onTap: () => open(AdvertisingScreens.createCreative),
        ),
      for (var index = 0; index < campaign.creativeIds.length; index++)
        KoloListRow(
          title: 'Creative ${index + 1}',
          subtitle: 'Review state and versions',
          onTap: () => open(
              AdvertisingScreens.creativeReview,
              AdvertisingCreativeTarget(target.advertiserId, target.campaignId,
                      campaign.creativeIds[index])
                  .encoded),
        ),
      if (const {'scheduled', 'active', 'paused'}.contains(campaign.state))
        KoloListRow(
          title: 'Pause or resume',
          onTap: () => open(AdvertisingScreens.campaignPause),
        ),
      KoloListRow(
        title: 'Results',
        subtitle: 'Closed while ad delivery is closed',
        divider: false,
        onTap: () => open(AdvertisingScreens.campaignResults),
      ),
    ];
  }

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.campaignDetail,
        catalog: catalog,
        heading: 'Campaign detail',
        child: BusinessLoader<AdvertisingCampaignContext>(
          load: () => loadAdvertisingCampaign(repository, target),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.campaignDetail,
              entityId: target.encoded),
          builder: (context, loaded, reload) {
            final campaign = loaded.campaign;
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                OrganizationField(label: 'Name', value: campaign.name),
                OrganizationField(
                    label: 'State',
                    value: advertisingStatusLabel(campaign.state)),
                OrganizationField(
                    label: 'Review',
                    value: advertisingStatusLabel(campaign.reviewState)),
                OrganizationField(
                    label: 'Starts', value: _advertisingTime(campaign.startsAt)),
                OrganizationField(
                    label: 'Ends', value: _advertisingTime(campaign.endsAt)),
                OrganizationField(
                    label: 'Budget', value: campaign.budget.label),
                OrganizationField(
                    label: 'Creatives',
                    value: '${campaign.creativeIds.length}'),
                const KoloNote(
                  title: 'No delivery or payment in this version',
                  message:
                      'This is a campaign preparation record. KoloVibe does not activate ads or collect a payment from this screen.',
                  icon: Icons.lock_outline,
                ),
                const SizedBox(height: 12),
                ..._actions(context, loaded),
              ],
            );
          },
        ),
      );
}
