import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../../app/screen_route.dart';
import '../../core/network/api_client.dart';
import '../../core/platform/device_bridge.dart';
import '../../core/presentation/design_node.dart';
import '../../core/theme/kolovibe_theme.dart';
import '../../shared/widgets/kolo_components.dart';
import '../business/business_ui.dart';
import '../organizations/organization_models.dart';
import 'event_organizer_models.dart';
import 'event_organizer_screens.dart';
import 'event_screens.dart';
import 'event_ui.dart';
import 'live_events_repository.dart';

/// Check-in from the approved Phase 2 Figma baseline (DEC-P2-16): assign check-in staff (M-173), scan a ticket
/// (M-174), the scan result (M-175) and the check-in summary (M-176). Check-in is online only (EV-R-077): every scan is
/// one Gateway call and the Events service decides who may scan which event and whether a ticket admits. Nothing here
/// shows or keeps a buyer's identity or a scanned credential.

// ---- M-173 assign check-in staff -------------------------------------------------------------------------------------

enum _Assignment { assigned, removed }

class EventCheckinStaffScreen extends StatefulWidget {
  const EventCheckinStaffScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.target,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final ManagedEventTarget target;

  @override
  State<EventCheckinStaffScreen> createState() =>
      _EventCheckinStaffScreenState();
}

class _EventCheckinStaffScreenState extends State<EventCheckinStaffScreen> {
  final _attempt = AttemptKey();
  final _done = <String, _Assignment>{};
  String? _busy;
  Object? _error;

  Future<void> _change(OrganizationMember member, bool assign) async {
    if (_busy != null) return;
    setState(() {
      _busy = member.accountId;
      _error = null;
    });
    final t = widget.target;
    try {
      final key =
          _attempt.forContent('${assign ? 'assign' : 'remove'}:${member.accountId}');
      if (assign) {
        await widget.repository
            .assignCheckinStaff(t.organizerId, t.eventId, member.accountId, key: key);
      } else {
        await widget.repository
            .removeCheckinStaff(t.organizerId, t.eventId, member.accountId, key: key);
      }
      _attempt.reset();
      if (mounted) {
        setState(() => _done[member.accountId] =
            assign ? _Assignment.assigned : _Assignment.removed);
      }
    } catch (error) {
      _attempt.reset();
      // The service's answer is the truth: "already assigned" means assigned, and "not found" on a removal means there
      // was no active assignment to end.
      final code = error is ApiFailure ? error.code : null;
      if (mounted) {
        setState(() {
          if (assign && code == 'already_assigned') {
            _done[member.accountId] = _Assignment.assigned;
          } else if (!assign &&
              error is ApiFailure &&
              error.kind == FailureKind.notFound) {
            _done[member.accountId] = _Assignment.removed;
          } else {
            _error = error;
          }
        });
      }
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.checkinStaff,
        catalog: widget.catalog,
        heading: 'Check-in staff',
        child: BusinessLoader<List<OrganizationMember>>(
          load: () => widget.repository.checkinMembers(widget.target.organizerId),
          onSignIn: () => signInForEvents(context, EventScreens.checkinStaff,
              entityId: widget.target.encoded),
          builder: (context, members, reload) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const KoloNote(
                title: 'Who can scan',
                message:
                    'Owners and managers can always scan. A check-in member can scan this event only while assigned to it, and removing an assignment stops their next scan.',
                icon: Icons.qr_code_scanner,
              ),
              const SizedBox(height: 16),
              if (members.isEmpty)
                const KoloInlineState(
                  title: 'No check-in members',
                  message:
                      'Invite someone to the team with the check-in role, then assign them here.',
                  icon: Icons.groups_outlined,
                )
              else
                for (final (index, member) in members.indexed)
                  _StaffRow(
                    number: index + 1,
                    member: member,
                    state: _done[member.accountId],
                    busy: _busy == member.accountId,
                    enabled: _busy == null,
                    onAssign: () => _change(member, true),
                    onRemove: () => _change(member, false),
                  ),
              if (_error != null)
                EventSendError(
                    error: _error!,
                    returnTo: EventScreens.checkinStaff,
                    entityId: widget.target.encoded),
            ],
          ),
        ),
      );
}

class _StaffRow extends StatelessWidget {
  const _StaffRow({
    required this.number,
    required this.member,
    required this.state,
    required this.busy,
    required this.enabled,
    required this.onAssign,
    required this.onRemove,
  });
  final int number;
  final OrganizationMember member;
  final _Assignment? state;
  final bool busy, enabled;
  final VoidCallback onAssign, onRemove;

  @override
  Widget build(BuildContext context) {
    final status = switch (state) {
      _Assignment.assigned => 'Assigned to this event',
      _Assignment.removed => 'Not assigned to this event',
      null => 'Joined ${dateLabel(member.joinedAt)}',
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Check-in member $number',
              style: KoloVibeText.body(15,
                  weight: FontWeight.w700, color: KoloVibeColors.navy)),
          const SizedBox(height: 2),
          Text(busy ? 'Working…' : status, style: KoloVibeText.body(13)),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              if (state != _Assignment.assigned)
                KoloPillButton(
                  key: ValueKey('checkin-assign-${member.accountId}'),
                  label: 'Assign',
                  semanticLabel: 'Assign check-in member $number',
                  onPressed: enabled ? onAssign : null,
                ),
              if (state != _Assignment.removed)
                KoloPillButton(
                  key: ValueKey('checkin-remove-${member.accountId}'),
                  label: 'Remove',
                  semanticLabel: 'Remove check-in member $number',
                  selected: true,
                  onPressed: enabled ? onRemove : null,
                ),
            ],
          ),
        ],
      ),
    );
  }
}

// ---- M-174 scan a ticket ---------------------------------------------------------------------------------------------

/// Builds the camera view. [onCode] receives each QR text the camera reads. Tests replace the camera with a stand-in.
typedef TicketScannerBuilder = Widget Function(
    BuildContext context, ValueChanged<String> onCode);

Widget cameraTicketScanner(BuildContext context, ValueChanged<String> onCode,
        {required DeviceBridge device}) =>
    CameraTicketScanner(onCode: onCode, device: device);

/// The device camera, reading QR codes only. Permission is asked by the plugin when the view opens; a refusal shows
/// a way to the app settings.
class CameraTicketScanner extends StatefulWidget {
  const CameraTicketScanner(
      {super.key, required this.onCode, required this.device});
  final ValueChanged<String> onCode;
  final DeviceBridge device;
  @override
  State<CameraTicketScanner> createState() => _CameraTicketScannerState();
}

class _CameraTicketScannerState extends State<CameraTicketScanner> {
  final _controller =
      MobileScannerController(formats: const [BarcodeFormat.qrCode]);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ClipRRect(
        borderRadius: BorderRadius.circular(KoloVibeRadii.tile),
        child: AspectRatio(
          aspectRatio: 1,
          child: Semantics(
            label: 'Camera view. Point it at the ticket QR code.',
            child: MobileScanner(
              controller: _controller,
              onDetect: (capture) {
                for (final code in capture.barcodes) {
                  final value = code.rawValue;
                  if (value != null && value.isNotEmpty) {
                    widget.onCode(value);
                    return;
                  }
                }
              },
              errorBuilder: (context, error) => Container(
                color: Colors.white,
                padding: const EdgeInsets.all(12),
                alignment: Alignment.center,
                child: KoloInlineState(
                  title: error.errorCode ==
                          MobileScannerErrorCode.permissionDenied
                      ? 'Camera access is off'
                      : 'The camera is not available',
                  message: error.errorCode ==
                          MobileScannerErrorCode.permissionDenied
                      ? 'Allow KoloVibe to use the camera in Settings to scan tickets.'
                      : 'Close other apps that use the camera, then try again.',
                  icon: Icons.no_photography_outlined,
                  actionLabel: error.errorCode ==
                          MobileScannerErrorCode.permissionDenied
                      ? 'Open settings'
                      : null,
                  onAction: () => widget.device.openAppSettings(),
                ),
              ),
            ),
          ),
        ),
      );
}

class EventScanTicketScreen extends StatefulWidget {
  const EventScanTicketScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.eventId,
    required this.scanner,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String eventId;
  final TicketScannerBuilder scanner;

  @override
  State<EventScanTicketScreen> createState() => _EventScanTicketScreenState();
}

class _EventScanTicketScreenState extends State<EventScanTicketScreen> {
  final _gate = TextEditingController();
  final _attempt = AttemptKey();
  bool _busy = false;
  bool _showing = false;
  Object? _error;
  String? _gateProblem;
  String? _recent;
  DateTime? _quietUntil;

  @override
  void dispose() {
    _gate.dispose();
    super.dispose();
  }

  Future<void> _scanned(String credential) async {
    if (_busy || _showing) return;
    // The camera reads the same code many times a second: after a result, the same code is ignored for a moment.
    final quiet = _quietUntil;
    if (credential == _recent &&
        quiet != null &&
        DateTime.now().isBefore(quiet)) {
      return;
    }
    final gate = _gate.text.trim();
    if (gate.isNotEmpty && !checkinGate.hasMatch(gate)) {
      setState(() => _gateProblem =
          'Use lowercase letters, numbers and underscores, starting with a letter.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _gateProblem = null;
    });
    try {
      final result = await widget.repository.checkin(
        widget.eventId,
        credential,
        gate: gate.isEmpty ? null : gate,
        // One key per scanned code and gate: a retry after a lost answer is the same scan, never a second one.
        key: _attempt.forContent('$gate\n$credential'),
      );
      _attempt.reset();
      if (!mounted) return;
      setState(() {
        _busy = false;
        _showing = true;
      });
      await Navigator.of(context).push(MaterialPageRoute<void>(
        settings: RouteSettings(
            name: const ScreenRoute(EventScreens.checkinResult).name),
        builder: (_) => EventCheckinResultScreen(
            catalog: widget.catalog, eventId: widget.eventId, result: result),
      ));
      if (!mounted) return;
      setState(() {
        _showing = false;
        _recent = credential;
        _quietUntil = DateTime.now().add(const Duration(seconds: 3));
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = error;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.scanTicket,
        catalog: widget.catalog,
        heading: 'Scan ticket',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const KoloNote(
              title: 'Online check-in',
              message:
                  'Each scan is checked by KoloVibe while you are connected. A ticket admits once; later scans show when it was first admitted.',
              icon: Icons.wifi,
            ),
            const SizedBox(height: 16),
            if (!_showing) widget.scanner(context, _scanned),
            const SizedBox(height: 12),
            if (_busy)
              const Padding(
                padding: EdgeInsets.only(bottom: 12),
                child: LinearProgressIndicator(),
              ),
            KoloTextField(
              key: const ValueKey('checkin-gate'),
              label: 'Gate',
              controller: _gate,
              maxLength: 80,
              readOnly: _busy,
              helper: 'Optional, for example north_gate.',
              errorText: _gateProblem,
              onChanged: (_) => setState(() => _gateProblem = null),
            ),
            if (_error != null)
              EventSendError(
                  error: _error!,
                  returnTo: EventScreens.scanTicket,
                  entityId: widget.eventId),
            KoloListRow(
              key: const ValueKey('checkin-open-summary'),
              title: 'Check-in summary',
              icon: Icons.insights_outlined,
              divider: false,
              onTap: () => openEvents(context, EventScreens.checkinSummary,
                  entityId: widget.eventId),
            ),
          ],
        ),
      );
}

// ---- M-175 check-in result -------------------------------------------------------------------------------------------

({String title, String message, bool admit}) checkinOutcomeText(
        CheckinResult result) =>
    switch (result.outcome) {
      CheckinOutcome.admitted => (
          title: 'Admit',
          message: 'This ticket is valid and is now checked in.',
          admit: true,
        ),
      CheckinOutcome.alreadyAdmitted => (
          title: 'Already checked in',
          message: 'This ticket was admitted before. Do not admit it again.',
          admit: false,
        ),
      CheckinOutcome.invalid => (
          title: 'Not a valid ticket',
          message:
              'The code is not recognised or has been replaced by a newer one. Ask the attendee to open their ticket again.',
          admit: false,
        ),
      CheckinOutcome.wrongEvent => (
          title: 'Ticket for another event',
          message: 'This ticket is not for this event.',
          admit: false,
        ),
      CheckinOutcome.revoked => (
          title: 'Ticket revoked',
          message: 'This ticket has been revoked and cannot admit.',
          admit: false,
        ),
      CheckinOutcome.refunded => (
          title: 'Ticket refunded',
          message: 'This ticket has been refunded, or a refund is in progress.',
          admit: false,
        ),
      CheckinOutcome.notOpen => (
          title: 'Check-in is not open',
          message:
              'Check-in is outside its time window, or the event cannot admit right now.',
          admit: false,
        ),
    };

class EventCheckinResultScreen extends StatelessWidget {
  const EventCheckinResultScreen({
    super.key,
    required this.catalog,
    required this.eventId,
    required this.result,
  });
  final DesignCatalog catalog;
  final String eventId;
  final CheckinResult result;

  @override
  Widget build(BuildContext context) {
    final text = checkinOutcomeText(result);
    return EventPage(
      screen: EventScreens.checkinResult,
      catalog: catalog,
      heading: 'Check-in result',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          KoloNote(
            key: const ValueKey('checkin-outcome'),
            title: text.title,
            message: text.message,
            icon: text.admit ? Icons.check_circle_outline : Icons.block,
            tone: text.admit ? KoloNoteTone.success : KoloNoteTone.alert,
          ),
          const SizedBox(height: 16),
          if (result.ticketTypeName != null)
            EventField(label: 'Ticket type', value: result.ticketTypeName!),
          if (result.admittedAt != null)
            EventField(
                label: result.outcome == CheckinOutcome.admitted
                    ? 'Admitted'
                    : 'First admitted',
                value: timeLabel(result.admittedAt!)),
          if (result.gate != null) EventField(label: 'Gate', value: result.gate!),
          const SizedBox(height: 8),
          FilledButton(
            key: const ValueKey('checkin-scan-next'),
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Scan next ticket'),
          ),
        ],
      ),
    );
  }
}

// ---- M-176 check-in summary ------------------------------------------------------------------------------------------

class EventCheckinSummaryScreen extends StatefulWidget {
  const EventCheckinSummaryScreen({
    super.key,
    required this.repository,
    required this.catalog,
    required this.eventId,
  });
  final LiveEventsRepository repository;
  final DesignCatalog catalog;
  final String eventId;
  @override
  State<EventCheckinSummaryScreen> createState() =>
      _EventCheckinSummaryScreenState();
}

class _EventCheckinSummaryScreenState extends State<EventCheckinSummaryScreen> {
  int _generation = 0;

  @override
  Widget build(BuildContext context) => EventPage(
        screen: EventScreens.checkinSummary,
        catalog: widget.catalog,
        heading: 'Check-in summary',
        child: BusinessLoader<CheckinSummary>(
          key: ValueKey(_generation),
          load: () => widget.repository.checkinSummary(widget.eventId),
          onSignIn: () => signInForEvents(context, EventScreens.checkinSummary,
              entityId: widget.eventId),
          builder: (context, summary, reload) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              EventField(label: 'Checked in', value: '${summary.admitted}'),
              EventField(
                  label: 'Not yet checked in', value: '${summary.issued}'),
              EventField(label: 'Revoked', value: '${summary.revoked}'),
              EventField(label: 'Refunded', value: '${summary.refunded}'),
              EventField(
                  label: 'Refused scans', value: '${summary.scansRefused}'),
              EventField(label: 'Updated', value: timeLabel(summary.asOf)),
              const KoloNote(
                title: 'Counts only',
                message: 'No attendee is named here.',
                icon: Icons.lock_outline,
              ),
              const SizedBox(height: 12),
              FilledButton(
                key: const ValueKey('checkin-summary-refresh'),
                onPressed: () => setState(() => _generation++),
                child: const Text('Refresh'),
              ),
            ],
          ),
        ),
      );
}
