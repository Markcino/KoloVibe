import '../business/business_json.dart';

export '../business/business_models.dart' show ResultPage;

/// Notification answers (DOC-205 P2Notification, P2NotificationTarget, P2Preferences), parsed strictly with the
/// shared shape-checking helpers: a missing or unexpected key, a wrong type or an out-of-range value is a
/// [FormatException], which the screens show as an ordinary failure, never as partial data.

/// The template keys of the approved FP-NT registry (DOC-205 P2Notification.key).
const notificationKeys = {
  'NT-MOD-OUTCOME',
  'NT-CR-MEASURE',
  'NT-PV-REQUEST',
  'NT-SEC',
  'NT-CR-UPLOAD',
  'NT-EN-FOLLOW',
  'NT-CM',
  'NT-BZ',
  'NT-EV',
  'NT-FN',
  'NT-AD',
  'NT-MKT',
};

const _targetTypes = {
  'video',
  'creator',
  'creator_measure',
  'comment',
  'report',
  'appeal',
  'business_inquiry',
  'business_review',
  'business_verification',
  'event',
  'order',
  'ticket',
  'payment',
  'refund',
  'payout',
  'statement',
  'campaign',
  'account_security',
  'privacy_request',
};

const _contextKeys = {
  'video_id',
  'business_id',
  'advertiser_id',
  'organizer_id',
  'event_id',
  'creative_id',
};

final _clock = RegExp(r'^([01][0-9]|2[0-3]):[0-5][0-9]$');

/// What a notice points at. The app opens it under the target's own authorization (NT-R-009): the destination
/// screen reads the target through its own API, so the server still decides what may be shown.
class NotificationTarget {
  const NotificationTarget(this.type, this.id, this.context);
  final String type;
  final String id;
  final Map<String, String> context;

  static NotificationTarget fromJson(Object? value) {
    final data = exact(value, 'notification target', {'type', 'id', 'context'});
    final type = data['type'];
    if (type is! String || !_targetTypes.contains(type)) {
      throw const FormatException('Invalid notification target');
    }
    final context = data['context'];
    if (context is! Map<String, dynamic> ||
        !_contextKeys.containsAll(context.keys)) {
      throw const FormatException('Invalid notification target');
    }
    return NotificationTarget(
      type,
      ident(data['id'], 'notification target'),
      Map.unmodifiable({
        for (final entry in context.entries)
          entry.key: ident(entry.value, 'notification target'),
      }),
    );
  }
}

/// One notice in the signed-in account's own inbox. The title is generic template text; nothing private is in it.
class AppNotification {
  const AppNotification(this.id, this.key, this.createdAt, this.createdAtText,
      this.readAt, this.title, this.target);
  final String id;
  final String key;
  final DateTime createdAt;

  /// The creation time exactly as the service sent it, so "mark all as read" names the same instant back.
  final String createdAtText;
  final DateTime? readAt;
  final String title;
  final NotificationTarget? target;

  bool get unread => readAt == null;

  AppNotification read(DateTime when) =>
      AppNotification(id, key, createdAt, createdAtText, when, title, target);

  static AppNotification fromJson(Object? value) {
    final data = exact(value, 'notification',
        {'id', 'key', 'created_at', 'read_at', 'title', 'target'});
    final key = data['key'];
    if (key is! String || !notificationKeys.contains(key)) {
      throw const FormatException('Invalid notification');
    }
    return AppNotification(
      ident(data['id'], 'notification'),
      key,
      moment(data['created_at'], 'notification'),
      data['created_at'] as String,
      momentOrNull(data['read_at'], 'notification'),
      text(data['title'], 'notification', max: 160),
      data['target'] == null
          ? null
          : NotificationTarget.fromJson(data['target']),
    );
  }
}

/// The answer to "mark all as read".
class ReadAllResult {
  const ReadAllResult(this.through, this.readAt, this.updated);
  final DateTime through;
  final DateTime readAt;
  final int updated;

  static ReadAllResult fromJson(Object? value) {
    final data = exact(
        value, 'read all', {'through_created_at', 'read_at', 'updated_count'});
    return ReadAllResult(
        moment(data['through_created_at'], 'read all'),
        moment(data['read_at'], 'read all'),
        whole(data['updated_count'], 'read all'));
  }
}

enum NotificationCategory {
  security,
  accountSafety,
  activity,
  transactional,
  marketing
}

enum NotificationChannel { inbox, push, email }

const _categoryCodes = {
  'security': NotificationCategory.security,
  'account_safety': NotificationCategory.accountSafety,
  'activity': NotificationCategory.activity,
  'transactional': NotificationCategory.transactional,
  'marketing': NotificationCategory.marketing,
};

String categoryCode(NotificationCategory category) =>
    _categoryCodes.entries.firstWhere((e) => e.value == category).key;

String channelCode(NotificationChannel channel) => channel.name;

/// Channels the contract fixes on (DOC-205 P2Preferences): security notices always reach the inbox and email, and
/// account-and-safety notices always reach the inbox (NT-R-004). The service refuses turning them off.
bool isMandatory(NotificationCategory category, NotificationChannel channel) =>
    switch ((category, channel)) {
      (NotificationCategory.security, NotificationChannel.inbox) ||
      (NotificationCategory.security, NotificationChannel.email) ||
      (NotificationCategory.accountSafety, NotificationChannel.inbox) =>
        true,
      _ => false,
    };

/// The channels chosen for one category.
class CategoryChoice {
  const CategoryChoice(this.category,
      {required this.inbox, required this.push, required this.email});
  final NotificationCategory category;
  final bool inbox, push, email;

  bool channel(NotificationChannel channel) => switch (channel) {
        NotificationChannel.inbox => inbox,
        NotificationChannel.push => push,
        NotificationChannel.email => email,
      };

  CategoryChoice withChannel(NotificationChannel channel, bool value) =>
      CategoryChoice(category,
          inbox: channel == NotificationChannel.inbox ? value : inbox,
          push: channel == NotificationChannel.push ? value : push,
          email: channel == NotificationChannel.email ? value : email);

  Map<String, Object> toJson() => {
        'category': categoryCode(category),
        'push': push,
        'email': email,
        'inbox': inbox,
      };

  static CategoryChoice fromJson(Object? value) {
    final data =
        exact(value, 'preferences', {'category', 'push', 'email', 'inbox'});
    return CategoryChoice(
        choice(data['category'], 'preferences', _categoryCodes),
        inbox: flag(data['inbox'], 'preferences'),
        push: flag(data['push'], 'preferences'),
        email: flag(data['email'], 'preferences'));
  }
}

/// Quiet hours: a local window, in an IANA time zone, when activity push notices are held back (NT-R-010).
class QuietHours {
  const QuietHours.off()
      : enabled = false,
        timezone = null,
        start = null,
        end = null;
  const QuietHours.on(
      {required String this.timezone,
      required String this.start,
      required String this.end})
      : enabled = true;
  const QuietHours._(this.enabled, this.timezone, this.start, this.end);
  final bool enabled;
  final String? timezone, start, end;

  static bool validClock(String value) => _clock.hasMatch(value);

  Map<String, Object> toJson() => enabled
      ? {'enabled': true, 'timezone': timezone!, 'start': start!, 'end': end!}
      : {'enabled': false};

  static QuietHours fromJson(Object? value) {
    final data = exact(value, 'quiet hours', {'enabled'},
        optional: {'timezone', 'start', 'end'});
    final enabled = flag(data['enabled'], 'quiet hours');
    final timezone =
        textOrNull(data['timezone'], 'quiet hours', min: 1, max: 64);
    final start = textOrNull(data['start'], 'quiet hours', min: 5, max: 5);
    final end = textOrNull(data['end'], 'quiet hours', min: 5, max: 5);
    for (final time in [start, end]) {
      if (time != null && !validClock(time)) {
        throw const FormatException('Invalid quiet hours');
      }
    }
    if (enabled && (timezone == null || start == null || end == null)) {
      throw const FormatException('Invalid quiet hours');
    }
    return QuietHours._(enabled, timezone, start, end);
  }
}

/// The account's notification choices, changed only at the version that was read.
class NotificationPreferences {
  const NotificationPreferences(this.categories, this.quietHours, this.version);
  final List<CategoryChoice> categories;
  final QuietHours quietHours;
  final int version;

  CategoryChoice? operator [](NotificationCategory category) {
    for (final row in categories) {
      if (row.category == category) return row;
    }
    return null;
  }

  NotificationPreferences withChoice(CategoryChoice choice) =>
      NotificationPreferences([
        for (final row in categories)
          row.category == choice.category ? choice : row,
      ], quietHours, version);

  static NotificationPreferences fromJson(Object? value) {
    final data =
        exact(value, 'preferences', {'categories', 'quiet_hours', 'version'});
    final categories = listOf(
        data['categories'], 'preferences', CategoryChoice.fromJson,
        max: 20);
    if (categories.map((c) => c.category).toSet().length != categories.length) {
      throw const FormatException('Invalid preferences');
    }
    return NotificationPreferences(
        categories,
        QuietHours.fromJson(data['quiet_hours']),
        whole(data['version'], 'preferences', min: 1));
  }
}
