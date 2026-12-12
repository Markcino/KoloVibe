import '../../core/network/api_client.dart';
import '../account/live_account_repository.dart';
import '../business/business_json.dart';
import 'notification_models.dart';

/// The signed-in account's own notification inbox and preferences (DOC-205; Gateway capability `notifications`),
/// over the one authenticated client. Identity owns all of it and decides who may do what.
///
/// Every call needs a session ([LiveAccountRepository.authenticatedRequest]). Every write sends an idempotency key;
/// the screens keep one key per attempt and reuse it on retry. Request bodies are built from named parameters only.
/// Push device registration is in [PushRegistration] (push_registration.dart).
class LiveNotificationsRepository {
  LiveNotificationsRepository(this.account);
  final LiveAccountRepository account;

  static const pageSize = 20;

  static String _id(String value) {
    if (!isApiId(value)) throw ArgumentError('Invalid identifier');
    return value;
  }

  /// The newest notices first. [unreadOnly] shows only notices not yet read.
  Future<ResultPage<AppNotification>> inbox(
      {String? cursor, bool unreadOnly = false}) async {
    final params = {'limit': '$pageSize'};
    if (cursor != null) {
      if (cursor.isEmpty || cursor.length > 512) {
        throw const FormatException('Invalid cursor');
      }
      params['cursor'] = cursor;
    }
    if (unreadOnly) params['unread_only'] = 'true';
    return ResultPage.parse(
        await account.authenticatedRequest('/me/notifications', query: params),
        'notifications',
        AppNotification.fromJson);
  }

  Future<int> unreadCount() async {
    final data = exact(
        await account.authenticatedRequest('/me/notifications/unread-count'),
        'unread count',
        {'unread_count'});
    return whole(data['unread_count'], 'unread count');
  }

  /// Marks one notice read and returns when it was read. Reading a notice twice is harmless.
  Future<DateTime> markRead(String notificationId,
      {required String key}) async {
    final id = _id(notificationId);
    final data = exact(
        await account.authenticatedRequest('/me/notifications/$id/read',
            method: 'POST', idempotencyKey: key),
        'read',
        {'notification_id', 'read_at'});
    if (ident(data['notification_id'], 'read') != id) {
      throw const FormatException('Invalid read');
    }
    return moment(data['read_at'], 'read');
  }

  /// Marks every notice up to and including [throughCreatedAt] read. Notices that arrive later stay unread.
  Future<ReadAllResult> markAllRead(String throughCreatedAt,
      {required String key}) async {
    moment(throughCreatedAt, 'read all');
    return ReadAllResult.fromJson(await account.authenticatedRequest(
        '/me/notifications/read-all',
        method: 'POST',
        body: {'through_created_at': throughCreatedAt},
        idempotencyKey: key));
  }

  /// Removes one notice from the inbox.
  Future<void> remove(String notificationId, {required String key}) async {
    await account.authenticatedRequest(
        '/me/notifications/${_id(notificationId)}',
        method: 'DELETE',
        idempotencyKey: key);
  }

  Future<NotificationPreferences> preferences() async =>
      NotificationPreferences.fromJson(
          await account.authenticatedRequest('/me/notification-preferences'));

  /// Saves the category choices at the version that was read; with [quietHours] it saves those too. The service
  /// refuses a stale version (`version_conflict`) and a required channel turned off (`mandatory_channel`).
  Future<NotificationPreferences> save(NotificationPreferences value,
          {QuietHours? quietHours, required String key}) async =>
      NotificationPreferences.fromJson(
          await account.authenticatedRequest('/me/notification-preferences',
              method: 'PUT',
              body: {
                'categories': [
                  for (final row in value.categories) row.toJson()
                ],
                if (quietHours != null) 'quiet_hours': quietHours.toJson(),
                'version': value.version,
              },
              idempotencyKey: key));
}
