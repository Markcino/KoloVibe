import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/network/api_client.dart';
import '../../shared/widgets/kolo_components.dart';
import '../../shared/widgets/kolo_media.dart' show posterProvider;

/// D-10 owner choice A: what other people write carries their approved photo's id, and the app asks the Gateway for a
/// short signed link each time it shows it (`GET /profile-photos/{id}`). The account service checks on every ask that
/// the photo is still approved and its account active, so a photo that is taken down stops showing at the next ask.
///
/// A link is kept in memory only, and never past its `expires_in` (less a margin). A 404 means the photo will not be
/// shown again under that id (an approved photo never becomes approved again once replaced or removed), so it is
/// remembered for the session; an outage is not, and the next ask tries again.
class ProfilePhotoLinks {
  ProfilePhotoLinks(this._request, {DateTime Function()? clock})
      : _clock = clock ?? DateTime.now;

  final Future<Map<String, dynamic>> Function(String path,
      {Map<String, String>? query}) _request;
  final DateTime Function() _clock;
  final _links = <String, (Uri, DateTime)>{};
  final _gone = <String>{};
  final _asking = <String, Future<Uri?>>{};

  static const sizes = {'small', 'medium'};
  static const margin = Duration(seconds: 30);

  Future<Uri?> link(String photoId, {String size = 'small'}) {
    if (!isApiId(photoId) || !sizes.contains(size)) {
      throw ArgumentError('Invalid profile photo request');
    }
    final key = '$photoId/$size';
    if (_gone.contains(photoId)) return Future.value(null);
    final kept = _links[key];
    if (kept != null && _clock().isBefore(kept.$2)) {
      return Future.value(kept.$1);
    }
    _links.remove(key);
    // The callback must not return the removed future: whenComplete would wait on itself.
    return _asking[key] ??= _ask(photoId, size, key).whenComplete(() {
      _asking.remove(key);
    });
  }

  Future<Uri?> _ask(String photoId, String size, String key) async {
    try {
      final data =
          await _request('/profile-photos/$photoId', query: {'size': size});
      final url = data['url'], expires = data['expires_in'];
      final uri = url is String ? Uri.tryParse(url) : null;
      if (data.length != 2 ||
          uri == null ||
          uri.scheme != 'https' ||
          uri.host.isEmpty ||
          expires is! int ||
          expires < 1 ||
          expires > 3600) {
        return null;
      }
      final until = _clock().add(Duration(seconds: expires) - margin);
      if (until.isAfter(_clock())) _links[key] = (uri, until);
      return uri;
    } on ApiFailure catch (failure) {
      if (failure.status == 404) _gone.add(photoId);
      return null;
    } on FormatException {
      return null;
    }
  }
}

/// An avatar that shows the person's approved photo when there is one, and their initial otherwise (while loading,
/// with no photo, when the photo was taken down, or when the image fails).
class ProfilePhotoAvatar extends StatefulWidget {
  const ProfilePhotoAvatar(
      {super.key,
      required this.name,
      required this.photoId,
      required this.links,
      this.size = 36});

  final String name;
  final String? photoId;
  final ProfilePhotoLinks? links;
  final double size;

  @override
  State<ProfilePhotoAvatar> createState() => _ProfilePhotoAvatarState();
}

class _ProfilePhotoAvatarState extends State<ProfilePhotoAvatar> {
  Future<Uri?>? _link;

  @override
  void initState() {
    super.initState();
    _ask();
  }

  @override
  void didUpdateWidget(ProfilePhotoAvatar old) {
    super.didUpdateWidget(old);
    if (old.photoId != widget.photoId || old.links != widget.links) _ask();
  }

  void _ask() {
    final id = widget.photoId, links = widget.links;
    _link = id == null || links == null ? null : links.link(id);
  }

  @override
  Widget build(BuildContext context) {
    final initials = KoloAvatar(name: widget.name, size: widget.size);
    if (_link == null) return initials;
    return FutureBuilder<Uri?>(
      future: _link,
      builder: (context, snapshot) {
        final url = snapshot.data;
        if (url == null) return initials;
        return Semantics(
          label: widget.name,
          excludeSemantics: true,
          child: ClipOval(
            child: Image(
              key: const ValueKey('profile-photo-image'),
              image: posterProvider(url),
              width: widget.size,
              height: widget.size,
              fit: BoxFit.cover,
              excludeFromSemantics: true,
              errorBuilder: (_, __, ___) => initials,
              loadingBuilder: (_, child, progress) =>
                  progress == null ? child : initials,
            ),
          ),
        );
      },
    );
  }
}
