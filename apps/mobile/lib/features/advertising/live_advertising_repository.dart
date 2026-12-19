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

  // ---- campaign preparation (team side; DOC-205 campaign; delivery, spend and payment stay closed) -------------

  static String _campaignPath(String advertiserId, String campaignId) =>
      '/advertisers/${_id(advertiserId)}/campaigns/${_id(campaignId)}';

  static String _creativePath(
          String advertiserId, String campaignId, String creativeId) =>
      '${_campaignPath(advertiserId, campaignId)}/creatives/${_id(creativeId)}';

  static AdvertisingCampaignDraft _checked(AdvertisingCampaignDraft draft) {
    final name = draft.name.trim();
    if (name.isEmpty ||
        name.length > 160 ||
        _control.hasMatch(name) ||
        name.contains('\n') ||
        !isApiId(draft.placementId) ||
        !draft.startsAt.isBefore(draft.endsAt)) {
      throw const FormatException('Invalid campaign');
    }
    return AdvertisingCampaignDraft(
      name: name,
      startsAt: draft.startsAt,
      endsAt: draft.endsAt,
      placementId: draft.placementId,
      budget: draft.budget,
    );
  }

  static AdvertisingCampaign _sameCampaign(
      Map<String, dynamic> body, String? campaignId) {
    final result = AdvertisingCampaign.fromJson(body);
    if (campaignId != null &&
        result.id.toLowerCase() != campaignId.toLowerCase()) {
      throw const FormatException('Invalid advertising campaign');
    }
    return result;
  }

  /// M-228: a new draft campaign for a verified advertiser (owner or manager).
  Future<AdvertisingCampaign> createCampaign(
      String advertiserId, AdvertisingCampaignDraft draft,
      {required String key}) async {
    final checked = _checked(draft);
    return _sameCampaign(
      await account.authenticatedRequest(
        '/advertisers/${_id(advertiserId)}/campaigns',
        method: 'POST',
        body: checked.toJson(),
        idempotencyKey: key,
      ),
      null,
    );
  }

  /// M-229: edit a draft campaign at its current version (owner or manager).
  Future<AdvertisingCampaign> updateCampaign(String advertiserId,
      String campaignId, int version, AdvertisingCampaignDraft draft,
      {required String key}) async {
    final checked = _checked(draft);
    return _sameCampaign(
      await account.authenticatedRequest(
        _campaignPath(advertiserId, campaignId),
        method: 'PATCH',
        body: {'version': version, ...checked.toJson()},
        idempotencyKey: key,
      ),
      campaignId,
    );
  }

  /// M-229: the owner's change of the configured budget limit outside a draft. It charges, reserves and publishes
  /// nothing; a raise needs a step-up proof for this campaign (DOC-205 x-operation-policy.step_up).
  Future<AdvertisingCampaign> changeBudget(String advertiserId,
      String campaignId, int version, AdvertisingMoney budget,
      {required String key, StepUpProof? proof}) async {
    if (proof != null && proof.purpose != budgetRaisePurpose) {
      throw ArgumentError('Wrong security check');
    }
    return _sameCampaign(
      await account.authenticatedRequest(
        '${_campaignPath(advertiserId, campaignId)}/budget',
        method: 'POST',
        body: {
          'version': version,
          'budget': {'amount': budget.amount, 'currency': budget.currency},
        },
        idempotencyKey: key,
        stepUpToken: proof?.take(),
      ),
      campaignId,
    );
  }

  static const budgetRaisePurpose =
      'p2_post_advertisers_id_campaigns_campaign_budget';

  /// Decision G: the password confirmation a budget raise needs, for this campaign only.
  Future<StepUpProof> confirmBudgetRaise(String campaignId, String password) =>
      account.stepUp(password, budgetRaisePurpose,
          resourceId: _id(campaignId));

  /// M-236: send a draft campaign to review at its current version.
  Future<AdvertisingCampaign> submitCampaign(
          String advertiserId, String campaignId, int version,
          {required String key}) async =>
      _sameCampaign(
        await account.authenticatedRequest(
          '${_campaignPath(advertiserId, campaignId)}/submit',
          method: 'POST',
          body: {'version': version},
          idempotencyKey: key,
        ),
        campaignId,
      );

  // ---- creatives (text-only native cards; images stay closed) --------------------------------------------------

  static AdvertisingCreativeContent _content(
      AdvertisingCreativeContent content) {
    final headline = content.headline.trim();
    final body = content.body.trim();
    final destination = content.destination;
    if (headline.isEmpty ||
        headline.length > 120 ||
        headline.contains('\n') ||
        _control.hasMatch(headline) ||
        body.length > 500 ||
        _control.hasMatch(body.replaceAll('\n', '')) ||
        '$headline$body'.contains(RegExp('[<>]')) ||
        !AdvertisingDestination.kinds.contains(destination.kind)) {
      throw const FormatException('Invalid creative');
    }
    final ref = destination.ref.trim();
    if (destination.kind == AdvertisingDestination.externalHttps) {
      final uri = Uri.tryParse(ref);
      if (ref.isEmpty ||
          ref.length > 2048 ||
          uri == null ||
          uri.scheme != 'https' ||
          uri.host.isEmpty ||
          uri.userInfo.isNotEmpty) {
        throw const FormatException('Invalid creative destination');
      }
    } else if (!isApiId(ref)) {
      throw const FormatException('Invalid creative destination');
    }
    return AdvertisingCreativeContent(
      headline: headline,
      body: body,
      destination: AdvertisingDestination(destination.kind, ref),
    );
  }

  Future<AdvertisingCreative> creative(
      String advertiserId, String campaignId, String creativeId) async {
    final result = AdvertisingCreative.fromJson(await account
        .authenticatedRequest(
            _creativePath(advertiserId, campaignId, creativeId)));
    if (result.id.toLowerCase() != creativeId.toLowerCase()) {
      throw const FormatException('Invalid advertising creative');
    }
    return result;
  }

  Future<ResultPage<AdvertisingCreative>> creativeVersions(
          String advertiserId, String campaignId, String creativeId,
          {String? cursor}) async =>
      _readPage(
        '${_creativePath(advertiserId, campaignId, creativeId)}/versions',
        'creative versions',
        AdvertisingCreative.fromJson,
        cursor: cursor,
      );

  /// Every version of one creative, page by page, up to [maxPages] pages (the service bounds versions per creative).
  Future<List<AdvertisingCreative>> allCreativeVersions(
      String advertiserId, String campaignId, String creativeId,
      {int maxPages = 10}) async {
    final all = <AdvertisingCreative>[];
    String? next;
    for (var index = 0; index < maxPages; index++) {
      final page = await creativeVersions(advertiserId, campaignId, creativeId,
          cursor: next);
      all.addAll(page.items);
      next = page.nextCursor;
      if (next == null) return all;
    }
    throw const FormatException('Too many creative versions');
  }

  /// M-231: a new creative whose first version is a draft. The answer carries the creative's id.
  Future<AdvertisingCreative> createCreative(String advertiserId,
      String campaignId, AdvertisingCreativeContent content,
      {required String key}) async {
    final checked = _content(content);
    return AdvertisingCreative.fromJson(
      await account.authenticatedRequest(
        '${_campaignPath(advertiserId, campaignId)}/creatives',
        method: 'POST',
        body: checked.toJson(),
        idempotencyKey: key,
      ),
    );
  }

  /// M-233: a new draft version (a version is written once; a change is a new version).
  Future<AdvertisingCreative> createCreativeVersion(String advertiserId,
      String campaignId, String creativeId, AdvertisingCreativeContent content,
      {required String key}) async {
    final checked = _content(content);
    return AdvertisingCreative.fromJson(
      await account.authenticatedRequest(
        '${_creativePath(advertiserId, campaignId, creativeId)}/versions',
        method: 'POST',
        body: checked.toJson(),
        idempotencyKey: key,
      ),
    );
  }

  Future<AdvertisingCreative> _versionCommand(
      String advertiserId,
      String campaignId,
      String creativeId,
      String versionId,
      String action,
      Map<String, Object?> body,
      String key) async {
    final result = AdvertisingCreative.fromJson(
      await account.authenticatedRequest(
        '${_creativePath(advertiserId, campaignId, creativeId)}/versions/${_id(versionId)}/$action',
        method: 'POST',
        body: body,
        idempotencyKey: key,
      ),
    );
    if (result.id.toLowerCase() != versionId.toLowerCase()) {
      throw const FormatException('Invalid creative version');
    }
    return result;
  }

  /// M-234: send the latest draft version to review.
  Future<AdvertisingCreative> submitCreativeVersion(String advertiserId,
          String campaignId, String creativeId, String versionId, int version,
          {required String key}) =>
      _versionCommand(advertiserId, campaignId, creativeId, versionId,
          'submit', {'version': version}, key);

  /// M-235: the owner's one appeal of a rejected latest version. The reason is the review decision being contested,
  /// so the code always comes from the reviewed vocabulary the service checks.
  Future<AdvertisingCreative> appealCreativeVersion(
      String advertiserId,
      String campaignId,
      String creativeId,
      String versionId,
      int version,
      String reasonCode,
      {required String key}) {
    if (!RegExp(r'^[a-z][a-z0-9_]{0,79}$').hasMatch(reasonCode)) {
      throw const FormatException('Invalid appeal reason');
    }
    return _versionCommand(advertiserId, campaignId, creativeId, versionId,
        'appeal', {'version': version, 'reason_code': reasonCode}, key);
  }
}
