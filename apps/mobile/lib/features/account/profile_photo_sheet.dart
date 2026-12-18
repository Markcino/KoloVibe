import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../../core/network/api_client.dart';
import '../../core/theme/kolovibe_theme.dart';
import 'live_profile_photo_repository.dart';

typedef PhotoPicker = Future<XFile?> Function();

/// The image type from the file's own first bytes, never from its name.
String? sniffImageType(Uint8List bytes) {
  bool at(int offset, List<int> expected) =>
      bytes.length >= offset + expected.length &&
      List.generate(expected.length, (i) => bytes[offset + i]).join(',') ==
          expected.join(',');
  if (at(0, [0xFF, 0xD8, 0xFF])) return 'image/jpeg';
  if (at(0, [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])) {
    return 'image/png';
  }
  if (at(0, [0x52, 0x49, 0x46, 0x46]) && at(8, [0x57, 0x45, 0x42, 0x50])) {
    return 'image/webp';
  }
  return null;
}

const _reasons = {
  'spam': 'it looked like spam',
  'harassment': 'it was harassing or abusive',
  'copyright': 'it may belong to someone else',
  'harmful': 'it could cause harm',
  'other': 'it broke the community rules',
};

/// D-10 profile photo (M-013 and M-080 "Change photo"): choose, upload and
/// submit a photo for review, see its review state, or remove it.
class ProfilePhotoSheet extends StatefulWidget {
  const ProfilePhotoSheet(
      {super.key,
      required this.repository,
      required this.accountId,
      this.pick});

  final LiveProfilePhotoRepository repository;
  final String accountId;
  final PhotoPicker? pick;

  @override
  State<ProfilePhotoSheet> createState() => _ProfilePhotoSheetState();
}

class _ProfilePhotoSheetState extends State<ProfilePhotoSheet> {
  ProfilePhotoState? state;
  bool busy = true;
  String? message;

  @override
  void initState() {
    super.initState();
    _run(widget.repository.current);
  }

  Future<void> _run(Future<ProfilePhotoState> Function() work) async {
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final value = await work();
      if (mounted) setState(() => state = value);
    } catch (failure) {
      if (mounted) setState(() => message = _explain(failure));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String _explain(Object failure) {
    if (failure is FormatException) return failure.message;
    if (failure is! ApiFailure) {
      return 'Profile photos are unavailable right now. Try again later.';
    }
    if (failure.code == 'image_rejected') return failure.message;
    return switch (failure.kind) {
      FailureKind.offline => 'You appear to be offline. Try again.',
      FailureKind.expired => 'Sign in again to change your photo.',
      FailureKind.forbidden ||
      FailureKind.notFound =>
        'Verify your email before adding a profile photo.',
      FailureKind.conflict =>
        'That photo can no longer be used. Choose it again.',
      FailureKind.rateLimited =>
        'Too many attempts. Wait a moment and try again.',
      FailureKind.invalid => 'Choose a JPEG, PNG or WebP photo under 5 MB.',
      FailureKind.unavailable =>
        'Profile photos are not available yet. Try again later.',
    };
  }

  Future<void> _choose() async {
    final file = await (widget.pick ??
        () => ImagePicker().pickImage(source: ImageSource.gallery))();
    if (file == null) return;
    final bytes = await file.readAsBytes();
    final type = sniffImageType(bytes);
    if (type == null) {
      setState(() => message = 'Choose a JPEG, PNG or WebP photo under 5 MB.');
      return;
    }
    await _run(() => widget.repository.replace(widget.accountId, bytes, type));
  }

  String get _status {
    final current = state;
    if (current == null) return '';
    final review = current.review;
    if (review?.state == 'pending') {
      return 'Your new photo is waiting for review. Until a moderator approves '
          'it, people see ${current.photo == null ? 'your initial' : 'your current photo'}.';
    }
    if (review?.state == 'rejected') {
      final why =
          _reasons[review!.reasonCode] ?? 'it broke the community rules';
      return 'Your last photo was not approved because $why. You can choose another.';
    }
    if (current.photo != null) {
      return 'Your profile photo is approved and visible.';
    }
    return 'You have no profile photo. People see your initial.';
  }

  @override
  Widget build(BuildContext context) {
    final current = state;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Semantics(
              header: true,
              child: Text('Profile photo',
                  style: KoloVibeText.body(18, weight: FontWeight.w700)),
            ),
            const SizedBox(height: 8),
            Text(
                'A moderator reviews every new photo before others can see it.',
                style: KoloVibeText.body(13, color: KoloVibeColors.muted)),
            const SizedBox(height: 12),
            if (busy)
              const Center(
                  child: Padding(
                padding: EdgeInsets.all(12),
                child: CircularProgressIndicator(
                    semanticsLabel: 'Working on your photo'),
              ))
            else if (current != null)
              Text(_status, style: KoloVibeText.body(14)),
            if (message != null) ...[
              const SizedBox(height: 8),
              Semantics(
                liveRegion: true,
                child: Text(message!,
                    style: KoloVibeText.body(13, color: KoloVibeColors.red)),
              ),
            ],
            const SizedBox(height: 16),
            FilledButton(
              onPressed: busy || current?.pending == true ? null : _choose,
              child: Text(current?.photo == null && current?.review == null
                  ? 'Choose a photo'
                  : 'Choose a new photo'),
            ),
            if (current != null &&
                (current.photo != null || current.pending)) ...[
              const SizedBox(height: 8),
              TextButton(
                onPressed: busy ? null : () => _run(widget.repository.remove),
                child: const Text('Remove photo'),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
