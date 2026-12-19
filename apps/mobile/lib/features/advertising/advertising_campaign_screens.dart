import 'package:flutter/material.dart';

import '../../core/network/api_client.dart';
import '../../core/presentation/design_node.dart';
import '../../shared/widgets/kolo_components.dart';
import '../account/live_account_repository.dart' show StepUpProof;
import '../business/business_ui.dart';
import '../organizations/organization_models.dart';
import '../organizations/organization_ui.dart';
import '../system/system_ui.dart' show notifySuccess;
import 'advertising_models.dart';
import 'advertising_screens.dart';
import 'advertising_ui.dart';
import 'live_advertising_repository.dart';

/// The advertiser (for the caller's role) and one of its campaigns, read in that order.
typedef AdvertisingCampaignContext = ({
  OrganizationAccount advertiser,
  AdvertisingCampaign campaign,
});

Future<AdvertisingCampaignContext> loadAdvertisingCampaign(
    LiveAdvertisingRepository repository,
    AdvertisingCampaignTarget target) async {
  final advertiser = await repository.advertiser(target.advertiserId);
  final campaign =
      await repository.campaign(target.advertiserId, target.campaignId);
  return (advertiser: advertiser, campaign: campaign);
}

bool advertisingCanManage(OrganizationAccount advertiser) =>
    advertiser.role == OrganizationRole.owner ||
    advertiser.role == OrganizationRole.manager;

/// States in which the service accepts the owner's budget change (campaign_budget_change).
const advertisingBudgetStates = {
  'draft',
  'approved',
  'scheduled',
  'active',
  'paused',
};

/// States in which a campaign may still gain or change creatives (the service's CREATIVE_OPEN).
const advertisingCreativeStates = {
  'draft',
  'in_review',
  'approved',
  'scheduled',
  'active',
  'paused',
};

/// The campaign fields of DOC-205 P2Campaign. The service decides the placements, currencies, bounds, lead time and
/// longest flight; the form checks only the shape, so it holds no policy value.
class AdvertisingCampaignForm extends StatefulWidget {
  const AdvertisingCampaignForm({
    super.key,
    required this.submitLabel,
    required this.busyLabel,
    required this.onSubmit,
    required this.returnTo,
    this.initial,
  });
  final String submitLabel, busyLabel;
  final AdvertisingCampaign? initial;
  final Future<void> Function(AdvertisingCampaignDraft draft) onSubmit;
  final int returnTo;

  @override
  State<AdvertisingCampaignForm> createState() =>
      _AdvertisingCampaignFormState();
}

class _AdvertisingCampaignFormState extends State<AdvertisingCampaignForm> {
  late final _name = TextEditingController(text: widget.initial?.name);
  late final _placement =
      TextEditingController(text: widget.initial?.placementId);
  late final _amount =
      TextEditingController(text: widget.initial?.budget.amount);
  late final _currency =
      TextEditingController(text: widget.initial?.budget.currency);
  late DateTime? _starts = widget.initial?.startsAt;
  late DateTime? _ends = widget.initial?.endsAt;
  bool _busy = false;
  Object? _error;
  String? _problem;

  @override
  void dispose() {
    _name.dispose();
    _placement.dispose();
    _amount.dispose();
    _currency.dispose();
    super.dispose();
  }

  Future<DateTime?> _pick(DateTime? current, DateTime suggested) async {
    final now = DateTime.now();
    final initial = (current ?? suggested).toLocal();
    final first = DateTime(now.year, now.month, now.day);
    final day = await showDatePicker(
      context: context,
      initialDate: initial.isBefore(first) ? first : initial,
      firstDate: first,
      lastDate: first.add(const Duration(days: 3660)),
    );
    if (day == null || !mounted) return null;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(initial),
    );
    if (time == null) return null;
    return DateTime(day.year, day.month, day.day, time.hour, time.minute);
  }

  Future<void> _pickStart() async {
    final tomorrow = DateTime.now().add(const Duration(days: 1));
    final value = await _pick(_starts,
        DateTime(tomorrow.year, tomorrow.month, tomorrow.day, 9));
    if (value != null && mounted) {
      setState(() {
        _starts = value;
        _problem = null;
      });
    }
  }

  Future<void> _pickEnd() async {
    final base = _starts ?? DateTime.now();
    final value = await _pick(_ends, base.add(const Duration(days: 1)));
    if (value != null && mounted) {
      setState(() {
        _ends = value;
        _problem = null;
      });
    }
  }

  AdvertisingCampaignDraft? _draft() {
    final name = _name.text.trim();
    if (name.isEmpty) return _refuse('Enter the campaign name.');
    if (_starts == null || _ends == null) {
      return _refuse('Choose when the campaign starts and ends.');
    }
    if (!_starts!.isBefore(_ends!)) {
      return _refuse('The campaign must end after it starts.');
    }
    final placement = _placement.text.trim().toLowerCase();
    if (!isApiId(placement)) {
      return _refuse('Enter the placement code KoloVibe gave you.');
    }
    final AdvertisingMoney budget;
    try {
      budget = advertisingMoneyFromInput(_amount.text, _currency.text);
    } on FormatException {
      return _refuse(
          'Enter the budget as a number such as 150.00 and a three-letter currency code.');
    }
    return AdvertisingCampaignDraft(
      name: name,
      startsAt: _starts!,
      endsAt: _ends!,
      placementId: placement,
      budget: budget,
    );
  }

  AdvertisingCampaignDraft? _refuse(String problem) {
    setState(() => _problem = problem);
    return null;
  }

  Future<void> _submit() async {
    if (_busy) return;
    final draft = _draft();
    if (draft == null) return;
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    try {
      await widget.onSubmit(draft);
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
            label: 'Campaign name',
            controller: _name,
            maxLength: 160,
            readOnly: _busy,
          ),
          KoloListRow(
            key: const ValueKey('campaign-starts'),
            title: 'Starts',
            subtitle:
                _starts == null ? 'Choose a start' : advertisingTime(_starts!),
            icon: Icons.event_outlined,
            onTap: _busy ? null : _pickStart,
          ),
          KoloListRow(
            key: const ValueKey('campaign-ends'),
            title: 'Ends',
            subtitle: _ends == null ? 'Choose an end' : advertisingTime(_ends!),
            icon: Icons.event_outlined,
            onTap: _busy ? null : _pickEnd,
          ),
          const SizedBox(height: 16),
          KoloTextField(
            label: 'Placement code',
            controller: _placement,
            maxLength: 36,
            readOnly: _busy,
            helper:
                'The code of the approved placement, as KoloVibe gave it to your team.',
          ),
          KoloTextField(
            label: 'Budget limit',
            controller: _amount,
            maxLength: 27,
            readOnly: _busy,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            helper: 'A limit for the campaign. Nothing is charged or reserved.',
          ),
          KoloTextField(
            label: 'Currency',
            controller: _currency,
            maxLength: 3,
            readOnly: _busy,
            helper: 'The three-letter ISO 4217 code of the campaign currency.',
          ),
          if (_problem != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: KoloInlineState(
                title: 'Check the campaign',
                message: _problem!,
                icon: Icons.edit_outlined,
              ),
            ),
          if (_error != null)
            AdvertisingSendError(error: _error!, returnTo: widget.returnTo),
          const SizedBox(height: 12),
          FilledButton(
            key: const ValueKey('campaign-save'),
            onPressed: _busy ? null : _submit,
            child: Text(_busy ? widget.busyLabel : widget.submitLabel),
          ),
        ],
      );
}

/// M-228: a new draft campaign. Nothing is scheduled, delivered or charged.
class AdvertisingCreateCampaignScreen extends StatelessWidget {
  const AdvertisingCreateCampaignScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.advertiserId,
  });
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final String advertiserId;

  @override
  Widget build(BuildContext context) {
    final attempt = AttemptKey();
    return AdvertisingPage(
      screen: AdvertisingScreens.createCampaign,
      catalog: catalog,
      heading: 'Create a campaign',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const KoloNote(
            title: 'A draft for review',
            message:
                'This saves a draft. Add a creative, then submit both for KoloVibe review. Approval does not start delivery and nothing is charged.',
            icon: Icons.drafts_outlined,
          ),
          const SizedBox(height: 16),
          AdvertisingCampaignForm(
            submitLabel: 'Save draft campaign',
            busyLabel: 'Saving…',
            returnTo: AdvertisingScreens.createCampaign,
            onSubmit: (draft) async {
              final campaign = await repository.createCampaign(
                advertiserId,
                draft,
                key: attempt.forContent(draft.fingerprint),
              );
              attempt.reset();
              if (!context.mounted) return;
              notifySuccess(context, 'Draft campaign saved.');
              replaceAdvertising(context, AdvertisingScreens.campaignDetail,
                  entityId: AdvertisingCampaignTarget(advertiserId, campaign.id)
                      .encoded);
            },
          ),
        ],
      ),
    );
  }
}

/// M-229: edit a draft's schedule and budget, or (owner only) change the budget limit of a campaign past draft.
class AdvertisingCampaignScheduleScreen extends StatelessWidget {
  const AdvertisingCampaignScheduleScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final AdvertisingCampaignTarget target;

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.campaignSchedule,
        catalog: catalog,
        heading: 'Schedule and budget',
        child: BusinessLoader<AdvertisingCampaignContext>(
          load: () => loadAdvertisingCampaign(repository, target),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.campaignSchedule,
              entityId: target.encoded),
          builder: (context, loaded, reload) {
            final campaign = loaded.campaign;
            final advertiser = loaded.advertiser;
            if (campaign.state == 'draft' && advertisingCanManage(advertiser)) {
              final attempt = AttemptKey();
              return AdvertisingCampaignForm(
                initial: campaign,
                submitLabel: 'Save changes',
                busyLabel: 'Saving…',
                returnTo: AdvertisingScreens.campaignSchedule,
                onSubmit: (draft) async {
                  await repository.updateCampaign(target.advertiserId,
                      target.campaignId, campaign.version, draft,
                      key: attempt.forContent(
                          '${campaign.version}\n${draft.fingerprint}'));
                  attempt.reset();
                  if (!context.mounted) return;
                  notifySuccess(context, 'Campaign saved.');
                  replaceAdvertising(
                      context, AdvertisingScreens.campaignDetail,
                      entityId: target.encoded);
                },
              );
            }
            if (advertiser.role == OrganizationRole.owner &&
                advertisingBudgetStates.contains(campaign.state)) {
              return AdvertisingBudgetChange(
                  repository: repository, target: target, campaign: campaign);
            }
            return KoloInlineState(
              key: const ValueKey('campaign-schedule-locked'),
              title: 'This campaign cannot be changed here',
              message: advertiser.role == OrganizationRole.owner
                  ? 'A ${advertisingStatusLabel(campaign.state)} campaign keeps its schedule and budget.'
                  : 'Only a draft can be edited, and only the owner changes the budget after that.',
              icon: Icons.lock_outline,
            );
          },
        ),
      );
}

/// The owner's change of the configured budget limit. A raise asks for the password first (Decision G).
class AdvertisingBudgetChange extends StatefulWidget {
  const AdvertisingBudgetChange({
    super.key,
    required this.repository,
    required this.target,
    required this.campaign,
  });
  final LiveAdvertisingRepository repository;
  final AdvertisingCampaignTarget target;
  final AdvertisingCampaign campaign;

  @override
  State<AdvertisingBudgetChange> createState() =>
      _AdvertisingBudgetChangeState();
}

class _AdvertisingBudgetChangeState extends State<AdvertisingBudgetChange> {
  late final _amount =
      TextEditingController(text: widget.campaign.budget.amount);
  bool _busy = false;
  Object? _error;
  String? _problem;

  @override
  void dispose() {
    _amount.dispose();
    super.dispose();
  }

  Future<StepUpProof?> _confirm() async {
    final password = await askPasswordForStepUp(
      context,
      title: 'Raise the budget limit?',
      message:
          'A higher limit needs your password. Nothing is charged or reserved; delivery stays closed.',
      confirmLabel: 'Raise limit',
    );
    if (password == null || !mounted) return null;
    return widget.repository
        .confirmBudgetRaise(widget.target.campaignId, password);
  }

  Future<void> _submit() async {
    if (_busy) return;
    final AdvertisingMoney budget;
    try {
      budget = advertisingMoneyFromInput(
          _amount.text, widget.campaign.budget.currency);
    } on FormatException {
      setState(() => _problem = 'Enter the budget as a number such as 150.00.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _problem = null;
    });
    try {
      final raise = compareAdvertisingAmounts(
              budget.amount, widget.campaign.budget.amount) >
          0;
      var proof = raise ? await _confirm() : null;
      if (raise && proof == null) return;
      Future<void> send() => widget.repository.changeBudget(
            widget.target.advertiserId,
            widget.target.campaignId,
            widget.campaign.version,
            budget,
            key: LiveAdvertisingRepository.newKey(),
            proof: proof,
          );
      try {
        await send();
      } on ApiFailure catch (failure) {
        // The service decides whether a proof is needed; if it asks and none was sent, confirm and send once more.
        if (failure.code != 'step_up_required' || proof != null) rethrow;
        proof = await _confirm();
        if (proof == null) return;
        await send();
      }
      if (!mounted) return;
      notifySuccess(context, 'Budget limit changed.');
      replaceAdvertising(context, AdvertisingScreens.campaignDetail,
          entityId: widget.target.encoded);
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
          OrganizationField(label: 'Campaign', value: widget.campaign.name),
          OrganizationField(
              label: 'Schedule',
              value:
                  '${advertisingTime(widget.campaign.startsAt)} to ${advertisingTime(widget.campaign.endsAt)}'),
          OrganizationField(
              label: 'Current limit', value: widget.campaign.budget.label),
          KoloTextField(
            label: 'New budget limit (${widget.campaign.budget.currency})',
            controller: _amount,
            maxLength: 27,
            readOnly: _busy,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            errorText: _problem,
            helper: 'Raising the limit asks for your password.',
          ),
          if (_error != null)
            AdvertisingSendError(
                error: _error!, returnTo: AdvertisingScreens.campaignSchedule),
          const SizedBox(height: 12),
          FilledButton(
            key: const ValueKey('campaign-budget-save'),
            onPressed: _busy ? null : _submit,
            child: Text(_busy ? 'Saving…' : 'Change budget limit'),
          ),
        ],
      );
}

/// M-236: send a draft campaign to KoloVibe review.
class AdvertisingCampaignSubmissionScreen extends StatefulWidget {
  const AdvertisingCampaignSubmissionScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveAdvertisingRepository repository;
  final DesignCatalog catalog;
  final AdvertisingCampaignTarget target;

  @override
  State<AdvertisingCampaignSubmissionScreen> createState() =>
      _AdvertisingCampaignSubmissionScreenState();
}

class _AdvertisingCampaignSubmissionScreenState
    extends State<AdvertisingCampaignSubmissionScreen> {
  final _attempt = AttemptKey();
  bool _busy = false;
  Object? _error;

  Future<void> _submit(AdvertisingCampaign campaign) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.repository.submitCampaign(widget.target.advertiserId,
          widget.target.campaignId, campaign.version,
          key: _attempt.forContent('${campaign.id}:${campaign.version}'));
      _attempt.reset();
      if (!mounted) return;
      notifySuccess(context, 'Campaign sent for review.');
      replaceAdvertising(context, AdvertisingScreens.campaignDetail,
          entityId: widget.target.encoded);
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AdvertisingPage(
        screen: AdvertisingScreens.campaignSubmission,
        catalog: widget.catalog,
        heading: 'Submit for review',
        child: BusinessLoader<AdvertisingCampaignContext>(
          load: () => loadAdvertisingCampaign(widget.repository, widget.target),
          onSignIn: () => signInForAdvertising(
              context, AdvertisingScreens.campaignSubmission,
              entityId: widget.target.encoded),
          builder: (context, loaded, reload) {
            final campaign = loaded.campaign;
            final ready = campaign.state == 'draft' &&
                advertisingCanManage(loaded.advertiser);
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                OrganizationField(label: 'Campaign', value: campaign.name),
                OrganizationField(
                    label: 'Schedule',
                    value:
                        '${advertisingTime(campaign.startsAt)} to ${advertisingTime(campaign.endsAt)}'),
                OrganizationField(
                    label: 'Budget limit', value: campaign.budget.label),
                OrganizationField(
                    label: 'Creatives', value: '${campaign.creativeIds.length}'),
                const KoloNote(
                  title: 'What review means',
                  message:
                      'KoloVibe reviewers check the campaign and its submitted creative. An approved campaign stays approved: delivery is closed and nothing is charged.',
                  icon: Icons.fact_check_outlined,
                ),
                const SizedBox(height: 16),
                if (!ready)
                  KoloInlineState(
                    key: const ValueKey('campaign-submit-unavailable'),
                    title: campaign.state == 'draft'
                        ? 'Only an owner or manager can submit'
                        : 'Already ${advertisingStatusLabel(campaign.state)}',
                    message: campaign.state == 'draft'
                        ? 'Ask an owner or manager of this advertiser to submit the campaign.'
                        : 'Only a draft campaign can be sent for review.',
                    icon: Icons.lock_outline,
                  ),
                if (ready && campaign.creativeIds.isEmpty)
                  const KoloInlineState(
                    title: 'Add a creative first',
                    message:
                        'A campaign needs a creative version submitted for review before the campaign itself.',
                    icon: Icons.post_add_outlined,
                  ),
                if (_error != null)
                  AdvertisingSendError(
                      error: _error!,
                      returnTo: AdvertisingScreens.campaignSubmission),
                if (ready) ...[
                  const SizedBox(height: 12),
                  FilledButton(
                    key: const ValueKey('campaign-submit'),
                    onPressed: _busy ? null : () => _submit(campaign),
                    child: Text(_busy ? 'Submitting…' : 'Submit for review'),
                  ),
                ],
              ],
            );
          },
        ),
      );
}
