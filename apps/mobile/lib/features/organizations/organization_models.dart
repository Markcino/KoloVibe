import '../business/business_json.dart';

enum OrganizationState {
  pendingVerification,
  verified,
  restricted,
  suspended,
  closed,
}

enum OrganizationRole { owner, manager, checkin, analyst }

enum VerificationState {
  notSubmitted,
  submitted,
  claimed,
  informationRequested,
  approved,
  rejected,
}

const _organizationStates = {
  'pending_verification': OrganizationState.pendingVerification,
  'verified': OrganizationState.verified,
  'restricted': OrganizationState.restricted,
  'suspended': OrganizationState.suspended,
  'closed': OrganizationState.closed,
};

const _verificationStates = {
  'not_submitted': VerificationState.notSubmitted,
  'submitted': VerificationState.submitted,
  'claimed': VerificationState.claimed,
  'information_requested': VerificationState.informationRequested,
  'approved': VerificationState.approved,
  'rejected': VerificationState.rejected,
};

/// One organizer or advertiser membership projection returned by its owning service.
class OrganizationAccount {
  const OrganizationAccount(this.id, this.state, this.version, this.displayName,
      this.description, this.role, this.verificationState);

  final String id;
  final OrganizationState state;
  final int version;
  final String displayName;
  final String? description;
  final OrganizationRole role;
  final VerificationState verificationState;

  static OrganizationAccount fromJson(
    Object? value, {
    required String what,
    required bool withDescription,
    required Set<String> roles,
  }) {
    final keys = {
      'id',
      'state',
      'version',
      'display_name',
      'membership_role',
      'verification_state',
      if (withDescription) 'description',
    };
    final data = exact(value, what, keys);
    final roleCode = text(data['membership_role'], what, min: 4, max: 8);
    if (!roles.contains(roleCode)) {
      throw const FormatException('Invalid organization role');
    }
    return OrganizationAccount(
      ident(data['id'], what),
      choice(data['state'], what, _organizationStates),
      whole(data['version'], what, min: 1),
      text(data['display_name'], what, min: 1, max: 160),
      withDescription
          ? text(data['description'], what, max: 3000)
          : null,
      choice(roleCode, what, {
        'owner': OrganizationRole.owner,
        'manager': OrganizationRole.manager,
        'checkin': OrganizationRole.checkin,
        'analyst': OrganizationRole.analyst,
      }),
      choice(data['verification_state'], what, _verificationStates),
    );
  }
}

class OrganizationMember {
  const OrganizationMember(
      this.id, this.accountId, this.role, this.joinedAt);
  final String id;
  final String accountId;
  final OrganizationRole role;
  final DateTime joinedAt;

  static OrganizationMember fromJson(
      Object? value, String what, Set<String> roles) {
    final data =
        exact(value, what, {'id', 'account_id', 'role', 'state', 'joined_at'});
    if (text(data['state'], what) != 'active') {
      throw const FormatException('Invalid membership state');
    }
    final role = text(data['role'], what, min: 5, max: 8);
    if (!roles.contains(role)) {
      throw const FormatException('Invalid organization role');
    }
    return OrganizationMember(
      ident(data['id'], what),
      ident(data['account_id'], what),
      choice(role, what, {
        'owner': OrganizationRole.owner,
        'manager': OrganizationRole.manager,
        'checkin': OrganizationRole.checkin,
        'analyst': OrganizationRole.analyst,
      }),
      moment(data['joined_at'], what),
    );
  }
}

class OrganizationVerification {
  const OrganizationVerification(this.id, this.organizationId, this.state,
      this.version, this.submittedAt, this.reasonCode);
  final String id;
  final String organizationId;
  final VerificationState state;
  final int version;
  final DateTime submittedAt;
  final String? reasonCode;

  static OrganizationVerification fromJson(Object? value, String what) {
    final data = exact(value, what, {
      'id',
      'organization_id',
      'state',
      'version',
      'submitted_at',
      'reason_code',
    });
    return OrganizationVerification(
      ident(data['id'], what),
      ident(data['organization_id'], what),
      choice(data['state'], what, _verificationStates),
      whole(data['version'], what, min: 1),
      moment(data['submitted_at'], what),
      textOrNull(data['reason_code'], what, max: 80),
    );
  }
}

String organizationStateLabel(OrganizationState value) => switch (value) {
      OrganizationState.pendingVerification => 'Pending verification',
      OrganizationState.verified => 'Verified',
      OrganizationState.restricted => 'Restricted',
      OrganizationState.suspended => 'Suspended',
      OrganizationState.closed => 'Closed',
    };

String organizationRoleLabel(OrganizationRole value) => switch (value) {
      OrganizationRole.owner => 'Owner',
      OrganizationRole.manager => 'Manager',
      OrganizationRole.checkin => 'Check-in',
      OrganizationRole.analyst => 'Analyst',
    };

String verificationStateLabel(VerificationState value) => switch (value) {
      VerificationState.notSubmitted => 'Not submitted',
      VerificationState.submitted => 'Submitted',
      VerificationState.claimed => 'In review',
      VerificationState.informationRequested => 'More information requested',
      VerificationState.approved => 'Approved',
      VerificationState.rejected => 'Not approved',
    };
