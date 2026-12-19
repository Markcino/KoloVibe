import 'package:flutter/material.dart';

import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_ui.dart';
import '../organizations/organization_models.dart';
import '../organizations/organization_ui.dart';
import '../system/system_ui.dart' show confirmDestructive, notifySuccess;
import 'advertising_campaign_screens.dart' show advertisingCanManage;
import 'advertising_models.dart';
import 'advertising_screens.dart';
import 'advertising_ui.dart';
import 'live_advertising_repository.dart';

/// One in-app object a creative may lead to, as the person's own Business or Events workspace lists it.
class AdvertisingDestinationChoice {
  const AdvertisingDestinationChoice(this.id, this.label);
  final String id;
  final String label;
}

typedef AdvertisingDestinationLoader = Future<List<AdvertisingDestinationChoice>>
    Function();

/// Where the creative form finds in-app destinations. A kind whose loader is null (its workspace is closed in this
/// build) is not offered. Advertising cannot yet confirm the object belongs to the advertiser, so reviewers check it.
class AdvertisingDestinationSources {
  const AdvertisingDestinationSources({this.businesses, this.events});
  final AdvertisingDestinationLoader? businesses;
  final AdvertisingDestinationLoader? events;
  static const none = AdvertisingDestinationSources();
}

String advertisingDestinationLabel(String kind) => switch (kind) {
      AdvertisingDestination.businessListing => 'Business listing',
      AdvertisingDestination.event => 'Event',
      _ => 'Outside link',
    };

/// The text-only native card (DR-AD-26) and its typed destination (DR-AD-27). The "Sponsored" label and the
/// advertiser's name are added by the service at delivery, never by the creative.
class AdvertisingCreativeForm extends StatefulWidget {
  const AdvertisingCreativeForm({
    super.key,
    required this.sources,
    required this.submitLabel,
    required this.busyLabel,
    required this.onSubmit,
    required this.returnTo,
    this.initial,
  });
  final AdvertisingDestinationSources sources;
  final String submitLabel, busyLabel;
  final AdvertisingCreative? initial;
  final Future<void> Function(AdvertisingCreativeContent content) onSubmit;
  final int returnTo;

  @override
  State<AdvertisingCreativeForm> createState() =>
      _AdvertisingCreativeFormState();
}

class _AdvertisingCreativeFormState extends State<AdvertisingCreativeForm> {
  late final _headline =
      TextEditingController(text: widget.initial?.headline);
  late final _body = TextEditingController(text: widget.initial?.body);
  late final _link = TextEditingController(
      text: widget.initial?.destination.kind ==
              AdvertisingDestination.externalHttps
          ? widget.initial!.destination.ref
          : null);
  late String _kind = widget.initial?.destination.kind ?? _kinds.first;
  late String? _ref = widget.initial?.destination.kind ==
          AdvertisingDestination.externalHttps
      ? null
      : widget.initial?.destination.ref;
  String? _refLabel;
  bool _busy = false;
  Object? _error;
  String? _problem;

  List<String> get _kinds => [
        if (widget.sources.businesses != null)
          AdvertisingDestination.businessListing,
        if (widget.sources.events != null) AdvertisingDestination.event,
        // Always offered: the service answers whether outside links are open (they are closed in this version).
        AdvertisingDestination.externalHttps,
      ];

  @override
  void initState() {
    super.initState();
    if (!_kinds.contains(_kind)) _kind = _kinds.first;
    if (_ref != null) _refLabel = 'Current destination';
  }

  @override
  void dispose() {
    _headline.dispose();
    _body.dispose();
    _link.dispose();
    super.dispose();
  }

  Future<void> _choose() async {
    final loader = _kind == AdvertisingDestination.businessListing
        ? widget.sources.businesses
        : widget.sources.events;
    if (loader == null) return;
    final choice = await showDialog<AdvertisingDestinationChoice>(
      context: context,
      builder: (dialog) => _DestinationDialog(
          title: 'Choose ${advertisingDestinationLabel(_kind).toLowerCase()}',
          load: loader),
    );
    if (choice != null && mounted) {
      setState(() {
        _ref = choice.id;
        _refLabel = choice.label;
        _problem = null;
      });
    }
  }

  Future<void> _submit() async {
    if (_busy) return;
    final headline = _headline.text.trim();
    if (headline.isEmpty) {
      setState(() => _problem = 'Enter the headline.');
      return;
    }
    final external = _kind == AdvertisingDestination.externalHttps;
    final ref = external ? _link.text.trim() : _ref;
    if (ref == null || ref.isEmpty) {
      setState(() => _problem = external
          ? 'Enter the https address.'
          : 'Choose where the ad leads.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    try {
      await widget.onSubmit(AdvertisingCreativeContent(
        headline: headline,
        body: _body.text.trim(),
        destination: AdvertisingDestination(_kind, ref),
      ));
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          KoloTextField(
            label: 'Headline',
            controller: _headline,
            maxLength: 120,
            readOnly: _busy,
          ),
          KoloTextField(
            label: 'Body',
            controller: _body,
            maxLength: 500,
            maxLines: 4,
            readOnly: _busy,
            helper: 'Optional. Plain text only.',
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text('Leads to',
                style: Theme.of(context).textTheme.labelLarge),
          ),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final kind in _kinds)
              KoloPillButton(
                label: advertisingDestinationLabel(kind),
                selected: kind == _kind,
                onPressed: _busy
                    ? null
                    : () => setState(() {
                          if (kind != _kind) {
                            _kind = kind;
                            _ref = null;
                            _refLabel = null;
                          }
                        }),
              ),
          ]),
          const SizedBox(height: 12),
          if (_kind == AdvertisingDestination.externalHttps)
            KoloTextField(
              label: 'Https address',
              controller: _link,
              maxLength: 2048,
              readOnly: _busy,
              keyboardType: TextInputType.url,
              helper:
                  'Outside links need KoloVibe approval and are closed in this version; the service will say so.',
            )
          else
            KoloListRow(
              key: const ValueKey('creative-destination-choose'),
              title: _refLabel ??
                  'Choose ${advertisingDestinationLabel(_kind).toLowerCase()}',
              subtitle: _ref == null ? null : 'Tap to change',
              onTap: _busy ? null : _choose,
            ),
          const SizedBox(height: 12),
          const KoloNote(
            title: 'Text only for now',
            message:
                'Image creatives are not available yet. KoloVibe adds the "Sponsored" label and your advertiser name.',
            icon: Icons.text_fields,
          ),
          if (_problem != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: KoloInlineState(
                title: 'Check the creative',
                message: _problem!,
                icon: Icons.edit_outlined,
              ),
            ),
          if (_error != null)
            AdvertisingSendError(error: _error!, returnTo: widget.returnTo),
          const SizedBox(height: 12),
          FilledButton(
            key: const ValueKey('creative-save'),
            onPressed: _busy ? null : _submit,
            child: Text(_busy ? widget.busyLabel : widget.submitLabel),
          ),
        ],
      );
}

class _DestinationDialog extends StatelessWidget {
  const _DestinationDialog({required this.title, required this.load});
  final String title;
  final AdvertisingDestinationLoader load;

  @override
  Widget build(BuildContext context) => AlertDialog(
        key: const ValueKey('creative-destination-dialog'),
        title: Text(title),
        content: SizedBox(
          width: double.maxFinite,
          child: BusinessLoader<List<AdvertisingDestinationChoice>>(
            inline: true,
            load: load,
            builder: (context, choices, reload) => choices.isEmpty
                ? const KoloInlineState(
                    title: 'Nothing to choose',
                    message:
                        'You have no business or event in your own workspaces to link to.',
                    icon: Icons.inbox_outlined,
                  )
                : ListView(
                    shrinkWrap: true,
                    children: [
                      for (final choice in choices)
                        KoloListRow(
                          title: choice.label,
                          onTap: () => Navigator.of(context).pop(choice),
                        ),
                    ],
                  ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Cancel'),
          ),
        ],
      );
}

/// M-231: a new creative for a campaign; its first version is a draft.
class AdvertisingCreateCreativeScreen extends StatelessWidget {
  const AdvertisingCreateCreativeScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
    this.sources = AdvertisingDestinationSources.none,
  });
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final AdvertisingCampaignTarget target;
  final AdvertisingDestinationSources sources;

  @override
  Widget build(BuildContext context) {
    final attempt = AttemptKey();
    return AdvertisingPage(
      screen: AdvertisingScreens.createCreative,
      catalog: catalog,
      heading: 'Create a creative',
      child: AdvertisingCreativeForm(
        sources: sources,
        submitLabel: 'Save draft creative',
        busyLabel: 'Saving…',
        returnTo: AdvertisingScreens.createCreative,
        onSubmit: (content) async {
          final creative = await repository.createCreative(
              target.advertiserId, target.campaignId, content,
              key: attempt.forContent(content.fingerprint));
          attempt.reset();
          if (!context.mounted) return;
          notifySuccess(context, 'Draft creative saved.');
          replaceAdvertising(context, AdvertisingScreens.creativeReview,
              entityId: AdvertisingCreativeTarget(
                      target.advertiserId, target.campaignId, creative.id)
                  .encoded);
        },
      ),
    );
  }
}

/// M-233: change a creative's content or destination by writing a new draft version.
class AdvertisingCreativeDestinationScreen extends StatelessWidget {
  const AdvertisingCreativeDestinationScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
    this.sources = AdvertisingDestinationSources.none,
  });
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final AdvertisingCreativeTarget target;
  final AdvertisingDestinationSources sources;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.creativeDestination,
        catalog: catalog,
        heading: 'Creative destination',
        child: BusinessLoader<AdvertisingCreative>(
          load: () => repository.creative(
              target.advertiserId, target.campaignId, target.creativeId),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.creativeDestination,
              entityId: target.encoded),
          builder: (context, creative, reload) {
            if (creative.state == 'submitted') {
              return const KoloInlineState(
                key: ValueKey('creative-in-review'),
                title: 'In review',
                message:
                    'This creative has a version in review. Wait for the decision before writing a new version.',
                icon: Icons.hourglass_top_outlined,
              );
            }
            final attempt = AttemptKey();
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const KoloNote(
                  title: 'A change is a new version',
                  message:
                      'Saving writes a new draft version. What was reviewed is never edited; submit the new version for review.',
                  icon: Icons.history_edu_outlined,
                ),
                const SizedBox(height: 16),
                AdvertisingCreativeForm(
                  initial: creative,
                  sources: sources,
                  submitLabel: 'Save new version',
                  busyLabel: 'Saving…',
                  returnTo: AdvertisingScreens.creativeDestination,
                  onSubmit: (content) async {
                    await repository.createCreativeVersion(target.advertiserId,
                        target.campaignId, target.creativeId, content,
                        key: attempt.forContent(content.fingerprint));
                    attempt.reset();
                    if (!context.mounted) return;
                    notifySuccess(context, 'New version saved.');
                    replaceAdvertising(
                        context, AdvertisingScreens.creativeReview,
                        entityId: target.encoded);
                  },
                ),
              ],
            );
          },
        ),
      );
}

typedef AdvertisingCreativeContext = ({
  OrganizationAccount advertiser,
  AdvertisingCreative latest,
  List<AdvertisingCreative> versions,
});

Future<AdvertisingCreativeContext> loadAdvertisingCreative(
    LiveAdvertisingRepository repository,
    AdvertisingCreativeTarget target) async {
  final advertiser = await repository.advertiser(target.advertiserId);
  final latest = await repository.creative(
      target.advertiserId, target.campaignId, target.creativeId);
  final versions = await repository.allCreativeVersions(
      target.advertiserId, target.campaignId, target.creativeId);
  return (advertiser: advertiser, latest: latest, versions: versions);
}

/// The version row that is the creative's latest version, or null when it cannot be told apart (then no command is
/// offered: the app never guesses which version it acts on).
AdvertisingCreative? latestVersionOf(AdvertisingCreativeContext loaded) {
  final matches = loaded.versions
      .where((version) => version.sameContentAs(loaded.latest))
      .toList();
  return matches.length == 1 ? matches.single : null;
}

/// M-234: the creative's latest version, its review state and its history, with the commands the state allows.
class AdvertisingCreativeReviewScreen extends StatefulWidget {
  const AdvertisingCreativeReviewScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final AdvertisingCreativeTarget target;

  @override
  State<AdvertisingCreativeReviewScreen> createState() =>
      _AdvertisingCreativeReviewScreenState();
}

class _AdvertisingCreativeReviewScreenState
    extends State<AdvertisingCreativeReviewScreen> {
  final _attempt = AttemptKey();
  Key _loader = UniqueKey();
  bool _busy = false;
  Object? _error;

  AdvertisingCreativeTarget get _target => widget.target;

  Future<void> _submit(AdvertisingCreative version) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.repository.submitCreativeVersion(_target.advertiserId,
          _target.campaignId, _target.creativeId, version.id, version.version,
          key: _attempt.forContent('${version.id}:${version.version}'));
      _attempt.reset();
      if (!mounted) return;
      notifySuccess(context, 'Creative sent for review.');
      setState(() => _loader = UniqueKey());
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  List<Widget> _commands(
      AdvertisingCreativeContext loaded, AdvertisingCreative? version) {
    final manage = advertisingCanManage(loaded.advertiser);
    final state = loaded.latest.state;
    return [
      if (manage && version != null && state == 'draft')
        FilledButton(
          key: const ValueKey('creative-submit'),
          onPressed: _busy ? null : () => _submit(version),
          child: Text(_busy ? 'Submitting…' : 'Submit for review'),
        ),
      if (manage && state != 'submitted' && state != 'suspended')
        KoloListRow(
          title: 'Write a new version',
          subtitle: 'Change the text or where the ad leads',
          onTap: () => openAdvertising(
              context, AdvertisingScreens.creativeDestination,
              entityId: _target.encoded),
        ),
      if (loaded.advertiser.role == OrganizationRole.owner &&
          version != null &&
          state == 'rejected' &&
          version.reasonCode != null)
        KoloListRow(
          title: 'Appeal this decision',
          subtitle: 'One appeal per rejected version',
          onTap: () => openAdvertising(
              context, AdvertisingScreens.creativeAppeal,
              entityId:
                  AdvertisingVersionTarget(_target, version.id).encoded),
        ),
      KoloListRow(
        title: 'Back to the campaign',
        divider: false,
        onTap: () => openAdvertising(
            context, AdvertisingScreens.campaignDetail,
            entityId: _target.campaign.encoded),
      ),
    ];
  }

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.creativeReview,
        catalog: widget.catalog,
        heading: 'Creative review',
        child: BusinessLoader<AdvertisingCreativeContext>(
          key: _loader,
          load: () => loadAdvertisingCreative(widget.repository, _target),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.creativeReview,
              entityId: _target.encoded),
          builder: (context, loaded, reload) {
            final latest = loaded.latest;
            final version = latestVersionOf(loaded);
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                OrganizationField(label: 'Headline', value: latest.headline),
                if (latest.body != null)
                  OrganizationField(label: 'Body', value: latest.body!),
                OrganizationField(
                    label: 'Leads to',
                    value: advertisingDestinationLabel(latest.destination.kind)),
                OrganizationField(
                    label: 'State', value: advertisingStatusLabel(latest.state)),
                OrganizationField(
                    label: 'Review',
                    value: advertisingStatusLabel(latest.reviewState)),
                if (latest.reasonCode != null)
                  OrganizationField(
                      label: 'Reviewer reason',
                      value: advertisingStatusLabel(latest.reasonCode!)),
                if (_error != null)
                  AdvertisingSendError(
                      error: _error!,
                      returnTo: AdvertisingScreens.creativeReview),
                ..._commands(loaded, version),
                const SizedBox(height: 16),
                Text('Versions',
                    style: Theme.of(context).textTheme.titleMedium),
                for (final row in loaded.versions)
                  KoloListRow(
                    title: advertisingStatusLabel(row.state),
                    subtitle:
                        '${row.headline} · review ${advertisingStatusLabel(row.reviewState)}',
                  ),
              ],
            );
          },
        ),
      );
}

/// M-235: the owner's one appeal of a rejected latest version, decided by an independent administrator.
class AdvertisingCreativeAppealScreen extends StatefulWidget {
  const AdvertisingCreativeAppealScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final AdvertisingVersionTarget target;

  @override
  State<AdvertisingCreativeAppealScreen> createState() =>
      _AdvertisingCreativeAppealScreenState();
}

class _AdvertisingCreativeAppealScreenState
    extends State<AdvertisingCreativeAppealScreen> {
  final _attempt = AttemptKey();
  bool _busy = false;
  Object? _error;

  AdvertisingCreativeTarget get _creative => widget.target.creative;

  Future<void> _appeal(AdvertisingCreative version) async {
    if (_busy) return;
    final confirmed = await confirmDestructive(
      context,
      title: 'Appeal this decision?',
      message:
          'An administrator who did not make the decision reviews it again. Each rejected version can be appealed once.',
      confirmLabel: 'File appeal',
    );
    if (!confirmed || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.repository.appealCreativeVersion(
          _creative.advertiserId,
          _creative.campaignId,
          _creative.creativeId,
          version.id,
          version.version,
          version.reasonCode!,
          key: _attempt.forContent('${version.id}:${version.version}'));
      _attempt.reset();
      if (!mounted) return;
      notifySuccess(context, 'Appeal filed.');
      replaceAdvertising(context, AdvertisingScreens.creativeReview,
          entityId: _creative.encoded);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.creativeAppeal,
        catalog: widget.catalog,
        heading: 'Creative appeal',
        child: BusinessLoader<AdvertisingCreativeContext>(
          load: () => loadAdvertisingCreative(widget.repository, _creative),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.creativeAppeal,
              entityId: widget.target.encoded),
          builder: (context, loaded, reload) {
            final matches = loaded.versions.where((row) =>
                row.id.toLowerCase() == widget.target.versionId.toLowerCase());
            if (matches.isEmpty) {
              return const KoloInlineState(
                title: 'Version not found',
                message: 'This creative version is no longer available.',
                icon: Icons.search_off,
              );
            }
            final version = matches.first;
            final latest = latestVersionOf(loaded);
            final owner = loaded.advertiser.role == OrganizationRole.owner;
            final eligible = owner &&
                version.state == 'rejected' &&
                version.reasonCode != null &&
                latest?.id == version.id;
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                OrganizationField(label: 'Headline', value: version.headline),
                OrganizationField(
                    label: 'State', value: advertisingStatusLabel(version.state)),
                if (version.reasonCode != null)
                  OrganizationField(
                      label: 'Reviewer reason',
                      value: advertisingStatusLabel(version.reasonCode!)),
                if (!eligible)
                  KoloInlineState(
                    key: const ValueKey('creative-appeal-unavailable'),
                    title: owner
                        ? 'This version cannot be appealed'
                        : 'Only the owner can appeal',
                    message: owner
                        ? 'Only the latest version, once rejected, can be appealed, and only once.'
                        : 'Ask the advertiser owner to file the appeal.',
                    icon: Icons.lock_outline,
                  ),
                if (_error != null)
                  AdvertisingSendError(
                      error: _error!,
                      returnTo: AdvertisingScreens.creativeAppeal),
                if (eligible) ...[
                  const SizedBox(height: 12),
                  FilledButton(
                    key: const ValueKey('creative-appeal'),
                    onPressed: _busy ? null : () => _appeal(version),
                    child: Text(_busy ? 'Filing…' : 'File appeal'),
                  ),
                ],
              ],
            );
          },
        ),
      );
}
