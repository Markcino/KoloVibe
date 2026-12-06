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
