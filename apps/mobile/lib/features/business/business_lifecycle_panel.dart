import 'package:flutter/material.dart';

import '../../shared/widgets/kolo_components.dart';
import '../account/live_account_repository.dart' show StepUpProof;
import '../system/system_ui.dart';
import 'business_models.dart';
import 'business_ui.dart';
import 'live_business_repository.dart';

/// DEC-P2-27 O9 on the Manage business screen: ownership transfer and closure.
///
/// The service decides who may do what. This panel only shows the actions that fit the caller's role and the state
/// the service reports, asks for the password where the service needs a step-up proof, and shows the service's
/// answer. A staff member who is not named in a transfer is told nothing about it.
class BusinessLifecyclePanel extends StatefulWidget {
  const BusinessLifecyclePanel(
      {super.key,
      required this.repository,
      required this.business,
      this.onChanged});
  final LiveBusinessRepository repository;
  final MyBusiness business;

  /// Called after a change that alters the business itself (closed or reopened), so the screen can reload.
  final VoidCallback? onChanged;

  @override
  State<BusinessLifecyclePanel> createState() => _BusinessLifecyclePanelState();
}

class _BusinessLifecyclePanelState extends State<BusinessLifecyclePanel> {
  OwnershipTransfer? _transfer;
  ClosureStatus? _closure;
  List<Member> _staff = const [];
  bool _loaded = false;
  bool _busy = false;
  Object? _error;

  String get _id => widget.business.id;
  bool get _owner => widget.business.isOwner;
  LiveBusinessRepository get _repo => widget.repository;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final transfer = await _repo.transfer(_id);
      ClosureStatus? closure;
      var staff = const <Member>[];
      if (_owner) {
        closure = await _repo.closure(_id);
        if (!closure.closed) {
          staff = (await _repo.team(_id))
              .members
              .where((m) => m.role == BusinessRole.staff && !m.isYou)
              .toList();
        }
      }
      if (!mounted) return;
      setState(() {
        _transfer = transfer;
        _closure = closure;
        _staff = staff;
        _loaded = true;
        _error = null;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _loaded = true;
          _error = error;
        });
      }
    }
  }

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<StepUpProof?> _proof(String purpose,
      {required String title,
      required String message,
      required String confirmLabel}) async {
    final password = await askPasswordForStepUp(context,
        title: title, message: message, confirmLabel: confirmLabel);
    if (password == null || !mounted) return null;
    return _repo.confirmForBusiness(_id, purpose, password);
  }

  Future<void> _offer() async {
    final member = await showDialog<Member>(
      context: context,
      builder: (dialog) => SimpleDialog(
        key: const ValueKey('transfer-choose'),
        title: const Text('Transfer ownership to'),
        children: [
          for (final m in _staff)
            SimpleDialogOption(
              key: ValueKey('transfer-to-${m.id}'),
              onPressed: () => Navigator.of(dialog).pop(m),
              child: Text(m.label.isEmpty ? 'Staff member' : m.label),
            ),
        ],
      ),
    );
    if (member == null || !mounted) return;
    final name = member.label.isEmpty ? 'this staff member' : member.label;
    await _run(() async {
      final proof = await _proof('business.ownership_transfer',
          title: 'Offer ownership to $name?',
          message:
              'If they accept, either of you can still cancel for a few days. After that they become the owner and you stay on as staff. Enter your password to confirm it is you.',
          confirmLabel: 'Offer ownership');
      if (proof == null) return;
      await _repo.offerTransfer(_id, member.id,
          proof: proof, key: LiveBusinessRepository.newKey());
      if (mounted) notifySuccess(context, 'Ownership offered to $name.');
    });
  }

  Future<void> _accept() => _run(() async {
        final proof = await _proof('business.ownership_transfer',
            title: 'Accept ownership?',
            message:
                'You become the owner when the waiting period ends, unless either of you cancels first. Enter your password to confirm it is you.',
            confirmLabel: 'Accept');
        if (proof == null) return;
        await _repo.acceptTransfer(_id,
            proof: proof, key: LiveBusinessRepository.newKey());
        if (mounted) notifySuccess(context, 'You accepted the offer.');
      });

  Future<void> _cancel() async {
    final incoming = _transfer?.outgoing == false;
    final ok = await confirmDestructive(context,
        title: incoming && _transfer?.state == TransferState.offered
            ? 'Decline this offer?'
            : 'Cancel this transfer?',
        message: 'Ownership stays as it is now.',
        confirmLabel: incoming && _transfer?.state == TransferState.offered
            ? 'Decline'
            : 'Cancel transfer');
    if (!ok || !mounted) return;
    await _run(() async {
      await _repo.cancelTransfer(_id, key: LiveBusinessRepository.newKey());
      if (mounted) notifySuccess(context, 'The transfer was cancelled.');
    });
  }

  Future<void> _close() => _run(() async {
        final proof = await _proof('business.close',
            title: 'Close ${widget.business.name}?',
            message:
                'It disappears from search at once, conversations become read-only and any ownership transfer stops. You can reopen it for a limited time. Enter your password to confirm it is you.',
            confirmLabel: 'Close business');
        if (proof == null) return;
        await _repo.closeBusiness(_id,
            proof: proof, key: LiveBusinessRepository.newKey());
        if (mounted) notifySuccess(context, 'The business is closed.');
        widget.onChanged?.call();
      });

  Future<void> _reopen() => _run(() async {
        final proof = await _proof('business.close',
            title: 'Reopen ${widget.business.name}?',
            message:
                'It returns as it was before you closed it. It shows in search again only if it still qualifies. Enter your password to confirm it is you.',
            confirmLabel: 'Reopen');
        if (proof == null) return;
        await _repo.reopenBusiness(_id,
            proof: proof, key: LiveBusinessRepository.newKey());
        if (mounted) notifySuccess(context, 'The business is open again.');
        widget.onChanged?.call();
      });

  List<Widget> _transferRows(OwnershipTransfer t) {
    final pending = t.state == TransferState.offered;
    final String title;
    final String message;
    if (t.outgoing) {
      title = pending ? 'Ownership offered' : 'Ownership transfer accepted';
      message = pending
          ? 'Waiting for them to accept, until ${dateLabel(t.offerExpiresAt)}.'
          : 'They become the owner on ${dateLabel(t.effectiveAt!)} unless either of you cancels.';
    } else {
      title = pending
          ? 'You have been offered ownership'
          : 'You accepted ownership';
      message = pending
          ? 'Accept by ${dateLabel(t.offerExpiresAt)}, or decline.'
          : 'You become the owner on ${dateLabel(t.effectiveAt!)} unless either of you cancels.';
    }
    return [
      KoloNote(
          key: const ValueKey('transfer-note'),
          title: title,
          message: message,
          icon: Icons.swap_horiz),
      if (!t.outgoing && pending)
        KoloListRow(
            key: const ValueKey('transfer-accept'),
            title: 'Accept ownership',
            icon: Icons.check,
            onTap: _busy ? null : _accept),
      KoloListRow(
          key: const ValueKey('transfer-cancel'),
          title: !t.outgoing && pending ? 'Decline' : 'Cancel transfer',
          icon: Icons.close,
          destructive: true,
          onTap: _busy ? null : _cancel),
    ];
  }

  @override
  Widget build(BuildContext context) {
    if (!_loaded) return const SizedBox.shrink();
    final transfer = _transfer;
    final closure = _closure;
    final rows = <Widget>[
      if (transfer != null) ..._transferRows(transfer),
      if (_owner && closure != null && closure.closed) ...[
        KoloNote(
            key: const ValueKey('closure-note'),
            title: 'This business is closed',
            message: closure.reopenAllowed && closure.reopenUntil != null
                ? 'You can reopen it until ${dateLabel(closure.reopenUntil!)}.'
                : 'The time to reopen it has passed.',
            icon: Icons.storefront_outlined),
        if (closure.reopenAllowed)
          KoloListRow(
              key: const ValueKey('business-reopen'),
              title: 'Reopen business',
              icon: Icons.refresh,
              onTap: _busy ? null : _reopen),
      ],
      if (_owner && closure != null && !closure.closed) ...[
        if (transfer == null && _staff.isNotEmpty)
          KoloListRow(
              key: const ValueKey('transfer-offer'),
              title: 'Transfer ownership',
              subtitle: 'Hand the business to a staff member',
              icon: Icons.swap_horiz,
              onTap: _busy ? null : _offer),
        KoloListRow(
            key: const ValueKey('business-close'),
            title: 'Close business',
            subtitle: 'Hide it and stop new conversations',
            icon: Icons.storefront_outlined,
            destructive: true,
            onTap: _busy ? null : _close),
      ],
    ];
    if (rows.isEmpty && _error == null) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 16),
        const KoloSectionHeading(title: 'Ownership and closure'),
        const SizedBox(height: 8),
        if (_error != null)
          KoloNote(
              key: const ValueKey('lifecycle-error'),
              title: 'Not done',
              message: failureText(_error!),
              icon: Icons.error_outline,
              tone: KoloNoteTone.alert),
        ...rows,
      ],
    );
  }
}
