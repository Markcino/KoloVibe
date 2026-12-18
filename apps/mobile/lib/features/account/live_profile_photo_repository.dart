import 'dart:async';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;

import '../../core/network/api_client.dart';
import 'live_account_repository.dart';

/// D-10 (DEC-P2-28): the person's own profile photo.
///
/// The flow is the shared image pipeline: an upload intent for purpose
/// `avatar_profile`, a create-only upload to the signed URL with the exact
/// signed headers, Content's own check of the stored object, then submission
/// to Identity, where the photo waits for a moderator. The server decides
/// every permission; the app only shapes requests and checks answers.
const profilePhotoTypes = {'image/jpeg', 'image/png', 'image/webp'};

/// The provisional `avatar_profile` input limit (PHASE-02_Provisional_Policy
/// `max_input_bytes`), checked early for a clear message; Content's own policy
/// is authoritative and may be lower.
const profilePhotoMaxBytes = 5242880;

final _code = RegExp(r'^[a-z][a-z0-9_]{0,63}$');

class ProfilePhotoView {
  const ProfilePhotoView(this.id, this.state, this.submittedAt,
      {this.reasonCode});
  final String id, state;
  final DateTime submittedAt;
  final String? reasonCode;

  static ProfilePhotoView? parse(Object? data, Set<String> states) {
    if (data == null) return null;
    if (data is! Map<String, dynamic>) throw const FormatException('photo');
    final keys = {'id', 'state', 'derivative_id', 'submitted_at'};
    final reason = data['reason_code'];
    final at = data['submitted_at'] is String
        ? DateTime.tryParse(data['submitted_at'] as String)
        : null;
    if (!data.keys.toSet().containsAll(keys) ||
        data.keys.toSet().difference({...keys, 'reason_code'}).isNotEmpty ||
        !isApiId(data['id']) ||
        !isApiId(data['derivative_id']) ||
        !states.contains(data['state']) ||
        at == null ||
        (data.containsKey('reason_code') &&
            (data['state'] != 'rejected' ||
                reason is! String ||
                !_code.hasMatch(reason)))) {
      throw const FormatException('photo');
    }
    return ProfilePhotoView(data['id'] as String, data['state'] as String, at,
        reasonCode: reason as String?);
  }
}

/// The approved photo, and the newest one pending review or last rejected.
class ProfilePhotoState {
  const ProfilePhotoState(this.photo, this.review);
  final ProfilePhotoView? photo, review;

  bool get pending => review?.state == 'pending';

  factory ProfilePhotoState.fromJson(Map<String, dynamic> data) {
    if (data.keys.toSet().difference({'photo', 'review'}).isNotEmpty ||
        !data.containsKey('photo') ||
        !data.containsKey('review')) {
      throw const FormatException('photo state');
    }
    return ProfilePhotoState(
        ProfilePhotoView.parse(data['photo'], {'approved'}),
        ProfilePhotoView.parse(data['review'], {'pending', 'rejected'}));
  }
}

class LiveProfilePhotoRepository {
  LiveProfilePhotoRepository(this.account,
      {this.uploadClient, this.pollInterval = const Duration(seconds: 2)});

  final LiveAccountRepository account;
  final http.Client? uploadClient;
  final Duration pollInterval;

  Future<ProfilePhotoState> current() async => ProfilePhotoState.fromJson(
      await account.authenticatedRequest('/me/profile-photo'));

  Future<ProfilePhotoState> remove() async =>
      ProfilePhotoState.fromJson(await account
          .authenticatedRequest('/me/profile-photo', method: 'DELETE'));

  /// Uploads [bytes] as a new photo and submits it for review.
  Future<ProfilePhotoState> replace(
      String accountId, Uint8List bytes, String contentType) async {
    if (!isApiId(accountId) ||
        !profilePhotoTypes.contains(contentType) ||
        bytes.isEmpty ||
        bytes.length > profilePhotoMaxBytes) {
      throw const FormatException(
          'Choose a JPEG, PNG or WebP photo under 5 MB.');
    }
    final handoff = await account.authenticatedRequest('/me/image-assets',
        method: 'POST',
        idempotencyKey: _key(),
        body: {
          'purpose': 'avatar_profile',
          'subject_id': accountId,
          'content_type': contentType,
          'size_bytes': bytes.length,
          'sha256': sha256.convert(bytes).toString(),
        });
    final assetId = _upload(handoff, bytes.length, contentType);
    await _put(assetId.$2, assetId.$3, bytes);
    await _ready(assetId.$1);
    return ProfilePhotoState.fromJson(await account.authenticatedRequest(
        '/me/profile-photo',
        method: 'PUT',
        body: {'asset_id': assetId.$1}));
  }

  (String, Uri, Map<String, String>) _upload(
      Map<String, dynamic> data, int size, String type) {
    final url = data['upload_url'] is String
        ? Uri.tryParse(data['upload_url'] as String)
        : null;
    final headers = data['upload_headers'];
    final expires = data['expires_at'] is String
        ? DateTime.tryParse(data['expires_at'] as String)
        : null;
    if (data.keys.toSet().difference({
          'asset_id',
          'upload_url',
          'expires_at',
          'upload_headers'
        }).isNotEmpty ||
        !isApiId(data['asset_id']) ||
        url == null ||
        url.scheme != 'https' ||
        expires == null ||
        expires.isBefore(DateTime.now()) ||
        headers is! Map ||
        headers.length != 3 ||
        headers['Content-Type'] != type ||
        headers['Content-Length'] != '$size' ||
        headers['If-None-Match'] != '*') {
      throw const ApiFailure(503, 'Photo uploads are unavailable right now.');
    }
    return (
      data['asset_id'] as String,
      url,
      headers.map((key, value) => MapEntry('$key', '$value'))
    );
  }

  Future<void> _put(
      Uri url, Map<String, String> headers, Uint8List bytes) async {
    final client = uploadClient ?? http.Client();
    try {
      final request = http.Request('PUT', url)
        ..followRedirects = false
        ..headers.addAll(headers)
        ..bodyBytes = bytes;
      final response =
          await client.send(request).timeout(const Duration(minutes: 2));
      await response.stream.drain<void>();
      if (response.statusCode != 200 && response.statusCode != 201) {
        throw const ApiFailure(503, 'The photo did not upload. Try again.');
      }
    } on TimeoutException {
      throw const ApiFailure(0, 'The photo did not upload. Try again.',
          offline: true);
    } on http.ClientException {
      throw const ApiFailure(0, 'The photo did not upload. Try again.',
          offline: true);
    } finally {
      if (uploadClient == null) client.close();
    }
  }

  /// Asks Content to check the stored object, then waits until the image is
  /// ready (about a minute at most).
  Future<void> _ready(String assetId) async {
    for (var attempt = 0; attempt < 30; attempt++) {
      final view = await account.authenticatedRequest(
          attempt == 0
              ? '/me/image-assets/$assetId/complete'
              : '/me/image-assets/$assetId',
          method: attempt == 0 ? 'POST' : 'GET');
      if (view['id'] != assetId) {
        throw const ApiFailure(503, 'Photo uploads are unavailable right now.');
      }
      switch (view['state']) {
        case 'ready':
          return;
        case 'rejected':
          throw const ApiFailure(400,
              'That photo could not be used. Choose another JPEG, PNG or WebP photo.',
              code: 'image_rejected');
        case 'deleted':
          throw const ApiFailure(409, 'That photo was removed. Try again.');
      }
      await Future<void>.delayed(pollInterval);
    }
    throw const ApiFailure(
        503, 'The photo is still being checked. Try again in a moment.');
  }

  static String _key() {
    final random = Random.secure();
    const alphabet =
        'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-';
    return List.generate(32, (_) => alphabet[random.nextInt(alphabet.length)])
        .join();
  }
}
