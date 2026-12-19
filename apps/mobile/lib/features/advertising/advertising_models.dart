import '../business/business_json.dart';

class AdvertisingMoney {
  const AdvertisingMoney(this.amount, this.currency);
  final String amount;
  final String currency;

  static AdvertisingMoney fromJson(Object? value) {
    final data = exact(value, 'advertising money', {'amount', 'currency'});
    final amount =
        text(data['amount'], 'advertising money', min: 1, max: 40);
    if (!RegExp(r'^(0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?$')
        .hasMatch(amount)) {
      throw const FormatException('Invalid advertising money');
    }
    final currency =
        text(data['currency'], 'advertising money', min: 3, max: 3);
    if (!RegExp(r'^[A-Z]{3}$').hasMatch(currency)) {
      throw const FormatException('Invalid advertising currency');
    }
    return AdvertisingMoney(amount, currency);
  }

  String get label => '$currency $amount';
}

class AdvertisingCampaign {
  const AdvertisingCampaign(
      this.id,
      this.state,
      this.version,
      this.name,
      this.startsAt,
      this.endsAt,
      this.placementId,
      this.budget,
      this.reviewState,
      this.creativeIds);
  final String id;
  final String state;
  final int version;
  final String name;
  final DateTime startsAt;
  final DateTime endsAt;
  final String placementId;
  final AdvertisingMoney budget;
  final String reviewState;
  final List<String> creativeIds;

  static const states = {
    'draft',
    'in_review',
    'changes_requested',
    'approved',
    'scheduled',
    'active',
    'paused',
    'suspended',
    'completed',
    'rejected',
    'cancelled',
  };
  static const reviews = {
    'not_submitted',
    'draft',
    'submitted',
    'claimed',
    'changes_requested',
    'approved',
    'rejected',
  };

  static AdvertisingCampaign fromJson(Object? value) {
    final data = exact(value, 'advertising campaign', {
      'id',
      'state',
      'version',
      'name',
      'starts_at',
      'ends_at',
      'placement_id',
      'budget',
      'review_state',
      'creative_ids',
    });
    final state = text(data['state'], 'advertising campaign', max: 24);
    final review =
        text(data['review_state'], 'advertising campaign', max: 24);
    if (!states.contains(state) || !reviews.contains(review)) {
      throw const FormatException('Invalid campaign state');
    }
    final starts = moment(data['starts_at'], 'advertising campaign');
    final ends = moment(data['ends_at'], 'advertising campaign');
    if (!starts.isBefore(ends)) {
      throw const FormatException('Invalid campaign schedule');
    }
    return AdvertisingCampaign(
      ident(data['id'], 'advertising campaign'),
      state,
      whole(data['version'], 'advertising campaign', min: 1),
      text(data['name'], 'advertising campaign', min: 1, max: 160),
      starts,
      ends,
      ident(data['placement_id'], 'advertising campaign'),
      AdvertisingMoney.fromJson(data['budget']),
      review,
      listOf(data['creative_ids'], 'advertising campaign',
          (entry) => ident(entry, 'advertising creative'),
          max: 100),
    );
  }
}

/// Compares two DOC-205 P2Money amounts of the same currency exactly (no floating point). Returns a negative number,
/// zero or a positive number as [a] is below, equal to or above [b]. Both must already match the money pattern.
int compareAdvertisingAmounts(String a, String b) {
  List<String> split(String value) {
    final parts = value.split('.');
    return [parts[0], parts.length > 1 ? parts[1] : ''];
  }

  final left = split(a), right = split(b);
  final whole = BigInt.parse(left[0]).compareTo(BigInt.parse(right[0]));
  if (whole != 0) return whole;
  final width = left[1].length > right[1].length
      ? left[1].length
      : right[1].length;
  return left[1].padRight(width, '0').compareTo(right[1].padRight(width, '0'));
}

/// The client-side shape check for a budget before it is sent. The service still decides the currency, the bounds
/// and the decimals the currency allows (DR-AD-21); nothing here is a policy value.
AdvertisingMoney advertisingMoneyFromInput(String amount, String currency) =>
    AdvertisingMoney.fromJson({
      'amount': amount.trim(),
      'currency': currency.trim().toUpperCase(),
    });

/// The editable fields of a campaign (DOC-205 P2Campaign). The client sends requests, never a state.
class AdvertisingCampaignDraft {
  const AdvertisingCampaignDraft({
    required this.name,
    required this.startsAt,
    required this.endsAt,
    required this.placementId,
    required this.budget,
  });
  final String name;
  final DateTime startsAt;
  final DateTime endsAt;
  final String placementId;
  final AdvertisingMoney budget;

  Map<String, Object?> toJson() => {
        'name': name,
        'starts_at': startsAt.toUtc().toIso8601String(),
        'ends_at': endsAt.toUtc().toIso8601String(),
        'placement_id': placementId,
        'budget': {'amount': budget.amount, 'currency': budget.currency},
      };

  String get fingerprint => [
        name,
        startsAt.toUtc().toIso8601String(),
        endsAt.toUtc().toIso8601String(),
        placementId,
        budget.label,
      ].join('\n');
}

/// Where a creative leads (DOC-205 P2Creative.destination; DR-AD-27). In-app destinations name an object by id;
/// `external_https` is refused by the service while its reviewed flag is closed.
class AdvertisingDestination {
  const AdvertisingDestination(this.kind, this.ref);
  final String kind;
  final String ref;

  static const businessListing = 'business_listing';
  static const event = 'event';
  static const externalHttps = 'external_https';
  static const kinds = {businessListing, event, externalHttps};

  static AdvertisingDestination fromJson(Object? value) {
    final data = exact(value, 'creative destination', {'kind', 'ref'});
    final kind = text(data['kind'], 'creative destination', max: 24);
    if (!kinds.contains(kind)) {
      throw const FormatException('Invalid creative destination');
    }
    return AdvertisingDestination(
        kind, text(data['ref'], 'creative destination', min: 1, max: 2048));
  }

  Map<String, Object?> toJson() => {'kind': kind, 'ref': ref};
}

/// The content of one creative version the team writes (DOC-205 P2Creative, text-only native card; DR-AD-26).
/// `asset_id` is never sent: images wait for the Content-owned image pipeline (M-232 stays closed).
class AdvertisingCreativeContent {
  const AdvertisingCreativeContent({
    required this.headline,
    required this.body,
    required this.destination,
  });
  final String headline;
  final String body;
  final AdvertisingDestination destination;

  Map<String, Object?> toJson() => {
        'headline': headline,
        if (body.isNotEmpty) 'body': body,
        'destination': destination.toJson(),
      };

  String get fingerprint =>
      [headline, body, destination.kind, destination.ref].join('\n');
}

/// DOC-205 P2CreativeView. For the creative-level reads `id` is the creative's id; in a version list it is the
/// version's id. The service sends no reviewer identity.
class AdvertisingCreative {
  const AdvertisingCreative(this.id, this.state, this.version, this.headline,
      this.body, this.destination, this.reviewState, this.reasonCode);
  final String id;
  final String state;
  final int version;
  final String headline;
  final String? body;
  final AdvertisingDestination destination;
  final String reviewState;
  final String? reasonCode;

  static const states = {
    'draft',
    'submitted',
    'approved',
    'changes_requested',
    'rejected',
    'appealed',
    'suspended',
    'superseded',
  };
  static const reviews = {
    'not_submitted',
    'claimed',
    ...states,
  };

  static AdvertisingCreative fromJson(Object? value) {
    final data = exact(
      value,
      'advertising creative',
      {'id', 'state', 'version', 'headline', 'destination', 'review_state'},
      optional: {'body', 'reason_code', 'asset_id'},
    );
    final state = text(data['state'], 'advertising creative', max: 24);
    final review =
        text(data['review_state'], 'advertising creative', max: 24);
    if (!states.contains(state) || !reviews.contains(review)) {
      throw const FormatException('Invalid creative state');
    }
    final reason = textOrNull(data['reason_code'], 'advertising creative',
        min: 1, max: 80);
    if (reason != null && !RegExp(r'^[a-z][a-z0-9_]*$').hasMatch(reason)) {
      throw const FormatException('Invalid creative reason');
    }
    identOrNull(data['asset_id'], 'advertising creative');
    return AdvertisingCreative(
      ident(data['id'], 'advertising creative'),
      state,
      whole(data['version'], 'advertising creative', min: 1),
      text(data['headline'], 'advertising creative', min: 1, max: 120),
      textOrNull(data['body'], 'advertising creative', max: 500),
      AdvertisingDestination.fromJson(data['destination']),
      review,
      reason,
    );
  }

  /// Whether this version view and the creative's latest view describe the same version (the creative read carries
  /// the creative's id, not the version's).
  bool sameContentAs(AdvertisingCreative other) =>
      state == other.state &&
      version == other.version &&
      headline == other.headline &&
      (body ?? '') == (other.body ?? '') &&
      destination.kind == other.destination.kind &&
      destination.ref == other.destination.ref &&
      reviewState == other.reviewState &&
      reasonCode == other.reasonCode;
}
