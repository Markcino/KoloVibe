import 'dart:math';

import '../../core/network/api_client.dart';
import '../account/live_account_repository.dart';
import '../business/business_json.dart';
import '../business/business_models.dart';
import '../organizations/organization_models.dart';
import 'advertising_models.dart';

/// Advertiser team operations over the account's one authenticated gateway client. Delivery and provider operations
/// are intentionally absent.
class LiveAdvertisingRepository {
  LiveAdvertisingRepository(this.account);
  final LiveAccountRepository account;

  static const pageSize = 20;
  static const _roles = {'owner', 'manager', 'analyst'};
  static final _random = Random.secure();
  static final _control = RegExp(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]');

  static String newKey() {
    final bytes = List<int>.generate(24, (_) => _random.nextInt(256));
    return bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  }

  static String _id(String value) {
    if (!isApiId(value)) throw ArgumentError('Invalid identifier');
    return value;
  }

  static Map<String, String> _page(String? cursor) {
    if (cursor == null) return {'limit': '$pageSize'};
    if (cursor.isEmpty || cursor.length > 512) {
      throw const FormatException('Invalid cursor');
    }
    return {'limit': '$pageSize', 'cursor': cursor};
  }

  Future<ResultPage<T>> _readPage<T>(
      String path, String what, T Function(Object?) parse,
      {String? cursor}) async {
    final data = exact(
      await account.authenticatedRequest(path, query: _page(cursor)),
      what,
      {'items', 'next_cursor'},
    );
    return ResultPage(
      listOf(data['items'], what, parse, max: 100),
      cursorFromApi(data['next_cursor'], what),
    );
  }

  static String? cursorFromApi(Object? value, String what) {
    return cursor(value, what);
  }

  Future<ResultPage<OrganizationAccount>> advertisers(
          {String? cursor}) async =>
      _readPage(
        '/advertisers/mine',
        'advertisers',
        (value) => OrganizationAccount.fromJson(
          value,
          what: 'advertiser',
          withDescription: false,
          roles: _roles,
        ),
        cursor: cursor,
      );

  Future<OrganizationAccount> advertiser(String advertiserId) async {
    final result = OrganizationAccount.fromJson(
      await account
          .authenticatedRequest('/advertisers/${_id(advertiserId)}'),
      what: 'advertiser',
      withDescription: false,
      roles: _roles,
    );
    if (result.id.toLowerCase() != advertiserId.toLowerCase()) {
      throw const FormatException('Invalid advertiser');
    }
    return result;
  }

  Future<OrganizationAccount> register({
    required String displayName,
    required String description,
    required String key,
  }) async {
    final name = displayName.trim();
    final about = description.trim();
    if (name.isEmpty ||
        name.length > 160 ||
        about.length > 3000 ||
        name.contains('\n') ||
        _control.hasMatch(about.replaceAll('\n', ''))) {
      throw const FormatException('Invalid advertiser');
    }
    return OrganizationAccount.fromJson(
      await account.authenticatedRequest(
        '/advertisers',
        method: 'POST',
        body: {
          'display_name': name,
          if (about.isNotEmpty) 'description': about,
        },
        idempotencyKey: key,
      ),
      what: 'advertiser',
      withDescription: false,
      roles: _roles,
    );
  }

  Future<OrganizationMember> redeemInvitation(String code,
      {required String key}) async {
    final cleaned = code.trim();
    if (cleaned.isEmpty ||
        cleaned.length > 256 ||
        _control.hasMatch(cleaned)) {
      throw const FormatException('Invalid invitation');
    }
    return OrganizationMember.fromJson(
      await account.authenticatedRequest(
        '/advertisers/invitations/redeem',
        method: 'POST',
        body: {'code': cleaned},
        idempotencyKey: key,
      ),
      'advertiser membership',
      _roles,
    );
  }

  Future<OrganizationVerification> verification(String advertiserId) async {
    final result = OrganizationVerification.fromJson(
      await account.authenticatedRequest(
          '/advertisers/${_id(advertiserId)}/verification'),
      'advertiser verification',
    );
    if (result.organizationId.toLowerCase() != advertiserId.toLowerCase()) {
      throw const FormatException('Invalid advertiser verification');
    }
    return result;
  }

  Future<ResultPage<OrganizationMember>> members(String advertiserId,
          {String? cursor}) async =>
      _readPage(
        '/advertisers/${_id(advertiserId)}/members',
        'advertiser members',
        (value) => OrganizationMember.fromJson(
            value, 'advertiser membership', _roles),
        cursor: cursor,
      );

  Future<ResultPage<AdvertisingCampaign>> campaigns(String advertiserId,
          {String? cursor}) async =>
      _readPage(
        '/advertisers/${_id(advertiserId)}/campaigns',
        'advertising campaigns',
        AdvertisingCampaign.fromJson,
        cursor: cursor,
      );

  Future<AdvertisingCampaign> campaign(
      String advertiserId, String campaignId) async {
    final result = AdvertisingCampaign.fromJson(
      await account.authenticatedRequest(
          '/advertisers/${_id(advertiserId)}/campaigns/${_id(campaignId)}'),
    );
    if (result.id.toLowerCase() != campaignId.toLowerCase()) {
      throw const FormatException('Invalid advertising campaign');
    }
    return result;
  }
}
