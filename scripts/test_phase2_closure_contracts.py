"""Phase 2 review boundaries. Schema/desk checks never certify runtime or signatures."""
import csv
import hashlib
import io
import re
import subprocess
import unittest
from collections import Counter
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[1]
METHODS = {'get', 'post', 'put', 'patch', 'delete', 'head', 'options'}
# Owner review packs record a fixed revision. Their pinned hashes and counts are checked against the
# file as it was at that commit, so later implementation changes to the live contracts do not
# rewrite review evidence. CI checks out full history for this (fetch-depth: 0).
REVIEWED_E02_E04_E14_E17_E18_E21 = 'eea6bde'  # DEC-P2-24 corrected revision; DEC-P2-26 confirmation


def at_commit(commit, path):
    return subprocess.run(['git', '-C', str(ROOT), 'show', f'{commit}:{path}'],
                          capture_output=True, check=True).stdout


def yaml_at(commit, path):
    return yaml.load(at_commit(commit, path), Loader=yaml.CSafeLoader)


class ClosureContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = yaml.safe_load((ROOT / 'docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml').read_text())
        cls.events = yaml.safe_load((ROOT / 'packages/contracts/events/catalogue.yaml').read_text())
        cls.schemas = cls.api['components']['schemas']
        cls.registry = Registry().with_resource(
            'https://contract.invalid/api', Resource.from_contents(cls.api, default_specification=DRAFT202012))
        cls.operations = [(p, m, o) for p, item in cls.api['paths'].items()
                          for m, o in item.items() if m in METHODS]

    def test_security_requirements_name_real_schemes(self):
        declared = set(self.api['components']['securitySchemes'])
        for path, method, op in self.operations:
            for requirement in op.get('security', self.api['security']):
                with self.subTest(path=path, method=method):
                    self.assertLessEqual(set(requirement), declared)

    def test_every_success_response_has_a_schema_or_no_content(self):
        for path, method, op in self.operations:
            for code, response in op['responses'].items():
                if not str(code).startswith('2') or str(code) == '204':
                    continue
                if '$ref' in response:
                    response = self.api['components']['responses'][response['$ref'].split('/')[-1]]
                with self.subTest(path=path, method=method, code=code):
                    self.assertTrue(response.get('content'), response)
                    self.assertTrue(all(v.get('schema') for v in response['content'].values()))

    def test_finance_staff_is_administrator_only_and_has_mfa(self):
        for path, _, op in self.operations:
            if not path.startswith('/admin/finance/') and path != '/admin/payments/switches':
                continue
            policy = op['x-operation-policy']
            with self.subTest(path=path):
                self.assertEqual(policy['roles'], ['administrator'])
                self.assertTrue(policy['mfa'])

    def test_staff_cannot_initiate_an_arbitrary_payee_payout(self):
        self.assertNotIn('post', self.api['paths']['/admin/finance/payouts'])
        self.assertIn('post', self.api['paths']['/me/finance/payouts'])

    def test_scoped_finance_read_does_not_require_a_conflicting_auditor_grant(self):
        policy = self.api['paths']['/admin/finance/policies']['get']['x-operation-policy']
        self.assertEqual(policy['grants_all'], [])
        self.assertIn('fin_policy_author', policy['grants_any'])
        self.assertIn('fin_policy_approver', policy['grants_any'])
        self.assertIn('fin_auditor', policy['grants_any'])

    def test_points_cannot_nominate_a_finance_owned_payee(self):
        snapshot = self.schemas['P2EligibleSnapshot']
        fields = snapshot['properties']['rows']['items']['properties']
        self.assertIn('creator_user_id', fields)
        self.assertNotIn('payee_id', fields)
        for field in ['row_count', 'page_start', 'page_digest', 'digest', 'next_cursor']:
            self.assertIn(field, snapshot['required'])
        operation = self.api['paths']['/internal/points/eligible-snapshots/{id}']['get']
        self.assertTrue(any(p.get('name') == 'Expected-Snapshot-Digest' and p.get('required')
                            for p in operation['parameters']))

    def test_destination_is_bound_by_finance_onboarding_not_client_provider_recipient(self):
        schema = self.schemas['P2PayoutDestination']
        validator = Draft202012Validator(schema)
        valid = {'onboarding_session_id': '123e4567-e89b-42d3-a456-426614174000'}
        self.assertTrue(validator.is_valid(valid))
        self.assertFalse(validator.is_valid({'provider_recipient_ref': 'another-recipient'}))
        self.assertFalse(validator.is_valid({**valid, 'beneficiary_id': 'forged'}))
        self.assertNotIn('provider_recipient_ref', self.schemas['P2DestinationView']['properties'])

    def test_policy_approval_rejects_generic_moderation_outcomes_and_actor_injection(self):
        validator = Draft202012Validator(self.schemas['P2FinanceApproval'])
        valid = {'outcome': 'approve', 'reason_code': 'reviewed', 'version': 1,
                 'evidence_reference': '123e4567-e89b-42d3-a456-426614174000', 'content_hash': 'a' * 64}
        self.assertTrue(validator.is_valid(valid))
        for bad in [{**valid, 'outcome': 'hide'}, {**valid, 'approver_id': 'forged'},
                    {**valid, 'approval_ordinal': 2}, {**valid, 'version': 0}]:
            self.assertFalse(validator.is_valid(bad))

    def test_policy_kind_has_typed_values_and_draft_null_never_means_approved(self):
        def validator(name):
            return Draft202012Validator({'$ref': 'https://contract.invalid/api#/components/schemas/' + name},
                                        registry=self.registry)
        reference = '123e4567-e89b-42d3-a456-426614174000'
        fixture = {'book': 'sandbox', 'kind': 'rounding', 'effective_at': '2027-01-01T00:00:00Z',
                   'evidence_reference': 'synthetic-schema-fixture-only', 'values': {
                       'currency_registry_ref': reference, 'decimal_precision': 38,
                       'minor_unit_rounding': 'ROUND_HALF_EVEN',
                       'allocation_remainder': 'largest_fractional_remainder',
                       'remainder_tie_break': 'ascending_payee_id',
                       'fx_policy_ref': {'not_applicable': True, 'justification_reference': reference}}}
        self.assertTrue(validator('P2FinancialPolicy').is_valid(fixture))
        self.assertTrue(validator('P2SubmittedFinancialPolicy').is_valid(fixture))
        missing = {**fixture, 'values': {**fixture['values'], 'minor_unit_rounding': None}}
        self.assertTrue(validator('P2FinancialPolicy').is_valid(missing))
        self.assertFalse(validator('P2SubmittedFinancialPolicy').is_valid(missing))
        for bad in [{**fixture, 'kind': 'arbitrary'},
                    {**fixture, 'values': {**fixture['values'], 'allow_self_approval': 'yes'}},
                    {**fixture, 'book': 'live'}]:
            self.assertFalse(validator('P2FinancialPolicy').is_valid(bad))

    def test_advertising_billable_fact_cannot_supply_a_monetary_total(self):
        fields = self.schemas['P2BillingFact']['properties']
        self.assertNotIn('total', fields)
        self.assertNotIn('money', fields)
        self.assertIn('quantity', fields)
        self.assertIn('policy_id', fields)
        self.assertFalse(self.schemas['P2BillingFact']['additionalProperties'])

    def test_finance_fact_readers_are_private_and_cannot_leak_documents(self):
        paths = ['/internal/advertising/billable-fact-sets/{id}',
                 '/internal/events/order-pricing/{id}',
                 '/internal/creators/eligibility-snapshots/{id}',
                 '/internal/business/eligibility-snapshots/{id}',
                 '/internal/identity/financial-eligibility/{id}']
        for path in paths:
            op = self.api['paths'][path]['get']
            self.assertIn(op['x-implementation'], {'planned', 'local'})  # E5b built the Events order-pricing read
            self.assertEqual(op['security'], [{'serviceIdentity': []}])
            self.assertEqual(op['x-operation-policy']['grants_all'], ['finance:service_identity'])
        fields = self.schemas['P2FinancialEligibilityAssertion']['properties']
        for private in ['birth_date', 'email', 'identity_document', 'password', 'session_token']:
            self.assertNotIn(private, fields)

    def test_public_event_projection_does_not_expose_review_fields(self):
        public = self.schemas['P2PublicEvent']['properties']
        self.assertNotIn('revision_id', public)
        self.assertNotIn('review_state', public)
        self.assertNotIn('claimed_by', public)
        organizer = self.schemas['P2OrganizerOrder']['properties']
        for private in ['account_id', 'buyer_id', 'reservation_id', 'pricing_snapshot_hash', 'payment_id']:
            self.assertNotIn(private, organizer)

    def test_removed_comment_cannot_return_text_or_author(self):
        validator = Draft202012Validator(self.schemas['P2Comment'])
        comment = {'id': '123e4567-e89b-42d3-a456-426614174000',
                   'video_id': '123e4567-e89b-42d3-a456-426614174001',
                   'text': None, 'author': None, 'state': 'deleted', 'version': 1,
                   'created_at': '2026-11-28T10:00:00Z', 'removal_source': 'author',
                   'decision_id': None, 'appeal_allowed': False, 'pinned': False, 'visible_reply_count': 0,
                   'own': True}
        self.assertTrue(validator.is_valid(comment))
        self.assertFalse(validator.is_valid({**comment, 'text': 'deleted private text'}))
        self.assertFalse(validator.is_valid({**comment, 'author': {
            'public_account_id': comment['id'], 'display_name': 'Leaked', 'avatar_asset_id': None}}))

    def test_comment_report_reuses_moderation_and_own_cases_hide_staff_assignment(self):
        operation = self.api['paths']['/comments/{comment_id}/reports']['post']
        self.assertEqual(operation['x-service-owner'], 'moderation')
        self.assertEqual(operation['x-event-contract']['publications'],
                         ['kolovibe.moderation.report.created.v1'])
        self.assertNotIn('claimed_by', self.schemas['P2OwnCaseView']['properties'])
        self.assertNotIn('reviewer_id', self.schemas['P2OwnCaseView']['properties'])
        self.assertNotIn('subject_id', self.schemas['P2TicketDisputeCreate']['properties'])

    def test_quiet_hours_reject_invalid_clock_and_missing_enabled_fields(self):
        validator = Draft202012Validator(self.schemas['P2Preferences'])
        base = {'version': 1, 'categories': [], 'quiet_hours': {'enabled': True, 'timezone': 'Africa/Monrovia',
                                                'start': '22:00', 'end': '07:00'}}
        self.assertTrue(validator.is_valid(base))
        for clock in ['24:00', '29:59', '12:60', '9:00']:
            self.assertFalse(validator.is_valid({**base, 'quiet_hours': {**base['quiet_hours'], 'start': clock}}))
        self.assertFalse(validator.is_valid({'version': 1, 'categories': [], 'quiet_hours': {'enabled': True}}))

    def test_mandatory_notification_channels_cannot_be_disabled(self):
        validator = Draft202012Validator(self.schemas['P2Preferences'])
        security = {'category': 'security', 'inbox': True, 'email': True, 'push': False}
        self.assertTrue(validator.is_valid({'version': 1, 'categories': [security]}))
        self.assertFalse(validator.is_valid({'version': 1, 'categories': [{**security, 'inbox': False}]}))
        self.assertFalse(validator.is_valid({'version': 1, 'categories': [{**security, 'email': False}]}))
        self.assertFalse(validator.is_valid({'version': 1, 'categories': [{**security, 'category': 'arbitrary'}]}))

    def test_notification_context_is_source_owned_and_not_bearer_accessible(self):
        for event, rule in self.events['notification_resolution']['events'].items():
            path = '/internal/' + rule['owner'] + '/notification-context/{resource_id}'
            # P3-TD-17: a signed POST with a JSON body, because the internal signature never covers a query string.
            self.assertNotIn('get', self.api['paths'][path])
            operation = self.api['paths'][path]['post']
            with self.subTest(event=event):
                self.assertEqual(operation['security'], [{'serviceIdentity': []}])
                self.assertEqual(operation['x-operation-policy']['grants_all'], ['identity:service_identity'])
                # Phase 3 built the Engagement read locally, and audit BE-24 the Finance read; every other owner's
                # read is still design only.
                self.assertEqual(operation['x-implementation'],
                                 'local' if rule['owner'] in ('engagement', 'finance') else 'planned')
                self.assertEqual(operation['operationId'], rule['operation'])
                self.assertEqual([v['in'] for v in operation['parameters']], ['path'])
                body = operation['requestBody']['content']['application/json']['schema']
                self.assertEqual(set(body['required']), {'event_id', 'event_type', 'aggregate_version', 'cursor'})
                self.assertFalse(body['additionalProperties'])
                self.assertIn(event, body['properties']['event_type']['enum'])

    def test_every_user_notification_fact_has_resolution_and_delivery_does_not_recurse(self):
        incoming = {v['event_type'] for v in self.events['events']
                    if v['status'] in ('planned', 'local') and v['consumer'] == 'identity'
                    and v['queue'] == 'kolovibe.identity.notify'}
        privacy = {v['event_type'] for v in self.events['events']
                   if v['status'] == 'planned' and v['consumer'] == 'identity' and v['queue'] != 'kolovibe.identity.notify'}
        self.assertTrue(all('.privacy.' in kind for kind in privacy), privacy)
        self.assertFalse(privacy & set(self.events['notification_resolution']['events']))
        telemetry = 'kolovibe.identity.notification.delivered.v1'
        self.assertEqual(incoming - {telemetry}, set(self.events['notification_resolution']['events']))
        self.assertNotIn(telemetry, self.events['notification_resolution']['events'])

    def test_google_sdk_uses_configuration_extension_not_direct_ad_decisions(self):
        extension = self.api['x-target-contract-extensions']['app_configuration']
        self.assertEqual(extension['extension_field'], 'ads')
        self.assertEqual(extension['operation_id'],
                         self.api['paths']['/app/compatibility']['get']['operationId'])
        self.assertNotIn('ads', self.schemas['AppCompatibility'].get('properties', {}))
        self.assertFalse(any(path.startswith('/me/ads/') for path in self.api['paths']))
        self.assertEqual(self.schemas['P2GoogleMobileAdsConfig']['properties']['mode'], {'const': 'test'})

    def test_network_report_does_not_require_an_invented_preexisting_ad_object(self):
        target = self.schemas['P2ReportTarget']['oneOf'][1]
        validator = Draft202012Validator(target)
        report = {'type': 'google_ad', 'response_id': 'synthetic-sdk-response',
                  'placement_id': 'feed_native', 'platform': 'android', 'format': 'native'}
        self.assertTrue(validator.is_valid(report))
        self.assertFalse(validator.is_valid({**report, 'actor_id': 'forged'}))
        self.assertFalse(validator.is_valid({**report, 'destination_url': 'https://untrusted.invalid'}))

    def test_distinct_comment_report_event_is_not_a_final_or_monetary_decision(self):
        events = [e for e in self.events['events']
                  if e['event_type'] == 'kolovibe.moderation.report.created.v1']
        self.assertEqual([(e['producer'], e['consumer'], e['status']) for e in events],
                         [('moderation', 'engagement', 'planned')])
        data = self.events['schemas'][events[0]['schema']]['properties']['data']
        for private in ['reporter_id', 'response_id', 'comment_text', 'money', 'points']:
            self.assertNotIn(private, data['properties'])
        self.assertIn('distinct_reporter_count', data['required'])
        self.assertIn('never final delete', events[0]['effect'])

    def test_generic_command_placeholders_are_confined_to_blocked_provider_acknowledgements(self):
        for path, _, op in self.operations:
            if op.get('x-implementation') != 'planned':
                continue
            request = op.get('requestBody', {}).get('content', {}).get('application/json', {}).get('schema', {})
            self.assertNotEqual(request.get('$ref'), '#/components/schemas/P2Action', path)
            for response in op['responses'].values():
                schema = response.get('content', {}).get('application/json', {}).get('schema', {})
                if schema.get('$ref') == '#/components/schemas/P2Reference':
                    self.assertTrue(path.startswith('/webhooks/'), path)
                    self.assertIn('BLOCKED', op['description'])

    def test_creator_controls_and_revision_history_are_planned_and_owned(self):
        # Phase 3 batch 2 built the FP-CM creator controls (`local`); Events E2a built the revision history (`local`).
        for path, method, owner, states in [
            ('/creators/me/comment-settings', 'put', 'engagement', {'planned', 'local'}),
            ('/creators/me/videos/{video_id}/pinned-comment', 'put', 'engagement', {'planned', 'local'}),
            ('/creators/me/videos/{video_id}/held-comments/{comment_id}/release', 'post', 'engagement',
             {'planned', 'local'}),
            ('/admin/comments/configuration', 'put', 'engagement', {'planned', 'local'}),
            ('/organizers/{id}/events/{event}/revisions', 'get', 'events', {'planned', 'local'}),
        ]:
            operation = self.api['paths'][path][method]
            self.assertEqual(operation['x-service-owner'], owner)
            self.assertIn(operation['x-implementation'], states)


class ReviewWorkpaperTests(unittest.TestCase):
    def test_all_27_sections_record_owner_direction_without_signatures_and_pinned_sources(self):
        rows = list(csv.DictReader(io.StringIO((ROOT / 'docs/requirements/detail_baseline_review.csv').read_text())))
        self.assertEqual(len(rows), 27)
        self.assertEqual(len({r['desk_finding'] for r in rows}), 27)
        for row in rows:
            self.assertEqual(hashlib.sha256((ROOT / row['source_file']).read_bytes()).hexdigest(),
                             row['candidate_source_sha256'])
            # DEC-P2-17 records owner direction only; it is never a review signature.
            self.assertIn(row['owner_decision'], {'Direction accepted', 'Direction accepted; external dependency open'})
            self.assertIn('DEC-P2-17', row['decision_reference'])
            self.assertIn('not a review signature', row['decision_reference'])
            self.assertEqual(row['actual_decision_date'], '2026-11-30')
            self.assertIn('does not supply technical, security, legal, research or independent review signatures',
                          row['remaining_section_review'])
            if row['owner_decision'].endswith('external dependency open'):
                self.assertIn('Open:', row['conditions'])
            source = (ROOT / row['source_file']).read_text()
            self.assertIn(f"Full-product amendment, section {row['section']} (owner direction DEC-P2-17", source)
            for key in ['recommended_default', 'alternative_and_consequence',
                        'security_privacy_financial_impact', 'architecture_contract_trace',
                        'acceptance_scenarios', 'proposed_owner_wording']:
                self.assertTrue(row[key], (row['section'], key))

    def test_all_49_threats_have_actual_source_links_and_unsigned_residual_risk(self):
        rows = list(csv.DictReader(io.StringIO((ROOT / 'docs/architecture/DOC-203_STRIDE_Risk_Register.csv').read_text())))
        self.assertEqual({r['ID'] for r in rows}, {f'TM-{i:03}' for i in range(1, 50)})
        for row in rows:
            self.assertTrue((ROOT / row['Current_source_evidence']).is_file())
            self.assertTrue(row['Missing_mitigation_or_evidence'])
            self.assertTrue(row['Required_reviewer'])
            self.assertIn('UNVERIFIED', row['Residual_severity'])

    def test_all_open_decision_rows_have_candidates_without_forged_approval(self):
        rows = list(csv.DictReader(io.StringIO((ROOT / 'docs/architecture/DOC-209_Consolidated_Open_Decisions.csv').read_text())))
        self.assertEqual(len(rows), 26)
        for row in rows:
            for key in ['Recommended_candidate', 'Alternative_or_consequence',
                        'Required_validation_and_external_input', 'GitHub_issue', 'Approval_wording']:
                self.assertTrue(row[key], (row['ID'], key))
            reference = row['Actual_approval_reference']
            if reference:
                self.assertIn('DEC-P2-', reference)
                self.assertIn('2026-11-30', reference)
                self.assertIn('scope/defaults only', reference)
                if row['ID'] == 'ADR-013':
                    self.assertIn('implementation and verification open', row['Status'])
                else:
                    self.assertIn('remaining gates open', row['Status'])

    def test_owner_defaults_are_sandbox_scoped_and_do_not_forge_missing_policies(self):
        policy = yaml.load((ROOT / 'docs/architecture/PHASE-02_Provisional_Policy.yaml').read_text(),
                           Loader=yaml.CSafeLoader)
        self.assertFalse(policy['production_enforcement'])
        finance = policy['finance']
        self.assertEqual(finance['creator_share_basis_points'] + finance['platform_share_basis_points'], 10000)
        self.assertEqual(finance['minimum_payout'], {'USD': '20.00', 'LRD': None})
        self.assertFalse(finance['historical_points_auto_expire'])
        for field in ['tax_policy', 'fx_source_and_rate', 'reserve_policy']:
            self.assertIsNone(finance[field])
        # DEC-P2-27 O11 moved the sandbox rounding mode into the live key with its code (issue 314).
        self.assertEqual(finance['rounding_mode'], policy['dec_p2_27']['finance_sandbox']['rounding_mode'])
        self.assertEqual(policy['rabbitmq']['maximum_delivery_attempts'], 10)
        self.assertEqual(policy['rabbitmq']['dead_letter_retention_days'], 14)
        self.assertEqual(policy['events']['reservation_seconds'], 600)
        self.assertEqual(policy['events']['commission_basis_points'], 500)
        self.assertEqual(policy['advertising']['organic_items_per_sponsored_placement'], 10)

    def test_image_readiness_does_not_grant_publication_or_foreign_subject_access(self):
        api = yaml.load((ROOT / 'docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml').read_text(),
                        Loader=yaml.CSafeLoader)
        schema = api['components']['schemas']['P2ImageView']
        validator = Draft202012Validator(schema)
        asset = {'id': '123e4567-e89b-42d3-a456-426614174000', 'purpose': 'event_image',
                 'subject_id': '123e4567-e89b-42d3-a456-426614174001', 'state': 'ready'}
        self.assertFalse(validator.is_valid(asset))
        asset['derivative_id'] = '123e4567-e89b-42d3-a456-426614174002'
        self.assertTrue(validator.is_valid(asset))
        asset['state'] = 'quarantined'
        self.assertFalse(validator.is_valid(asset))
        policy = api['paths']['/me/image-assets']['post']['x-operation-policy']['object']
        self.assertIn('subject/revision/purpose', policy)
        self.assertIn('Missing owner/policy fails closed', api['x-shared-image-pipeline']['rule'])

    def test_all_threats_map_to_controls_without_executed_or_signed_assurance(self):
        threats = list(csv.DictReader(io.StringIO((ROOT / 'docs/architecture/DOC-203_STRIDE_Risk_Register.csv').read_text())))
        controls = list(csv.DictReader(io.StringIO((ROOT / 'docs/architecture/DOC-206_Control_Verification_Matrix.csv').read_text())))
        ids = {r['ID'] for r in controls}
        for threat in threats:
            self.assertLessEqual(set(threat['Control_refs'].split('; ')), ids)
        for control in controls:
            self.assertEqual(control['Execution status'], 'NOT RUN')
            self.assertFalse(control['Actual_review_reference'])


class SecurityDesignReviewTests(unittest.TestCase):
    """DEC-P2-17 section 6: design rules found or confirmed by the 30 November STRIDE design review."""

    @classmethod
    def setUpClass(cls):
        cls.api = yaml.load((ROOT / 'docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml').read_text(),
                            Loader=yaml.CSafeLoader)

    def planned(self):
        for path, item in self.api['paths'].items():
            for method, op in item.items():
                if method in ('get', 'post', 'put', 'patch', 'delete') and op.get('x-implementation') == 'planned':
                    yield path, method, op

    def test_planned_design_rules_hold(self):
        for path, method, op in self.planned():
            policy = op['x-operation-policy']
            refs = [p.get('$ref', '') for p in op.get('parameters', [])]
            if path.endswith('/notification-context/{resource_id}'):
                # P3-TD-17: a read-only POST (the body is signed, a query string is not); repeating it changes nothing.
                self.assertTrue(policy['state'].startswith('Read-only'), path)
            elif method != 'get' and not path.startswith('/webhooks/'):
                self.assertTrue(any(r.endswith('P2Idempotency') for r in refs), (method, path))
            if path.startswith('/admin'):
                self.assertTrue(policy['mfa'], (method, path))
                self.assertLessEqual(set(policy['roles']), {'administrator', 'moderator'}, (method, path))
            if '{' in path:
                self.assertTrue(policy['object'], (method, path))
            if path.startswith('/webhooks/'):
                self.assertTrue(any('providerSignature' in s for s in op['security']), path)

    def test_payout_destination_binding_requires_step_up(self):
        for path in ('/me/finance/payout-destinations', '/creators/me/payout-onboarding'):
            op = self.api['paths'][path]['post']
            self.assertTrue(op['x-operation-policy']['step_up'], path)
            self.assertIn('#/components/parameters/P2StepUp', [p.get('$ref') for p in op['parameters']])

    def test_grant_subject_cannot_self_grant(self):
        for path, method, op in self.planned():
            if path.startswith('/admin/finance/grants'):
                self.assertIn('three distinct accounts', op['x-operation-policy']['object'], (method, path))
            if path.startswith(('/admin/event-grants', '/admin/ad-grants')) and method == 'post':
                self.assertIn('may not create a grant for their own account', op['x-operation-policy']['object'])
            if path == '/admin/event-grants/{id}' and method == 'delete':
                # DEC-P2-24 (O-E02-3): revocation is administrator-only and only narrows access.
                self.assertEqual(op['x-operation-policy']['roles'], ['administrator'])
                self.assertIn('Administrator only (DEC-P2-24', op['x-operation-policy']['object'])

    def test_no_advertising_event_reaches_points(self):
        catalogue = yaml.load((ROOT / 'packages/contracts/events/catalogue.yaml').read_text(), Loader=yaml.CSafeLoader)
        for event in catalogue['events']:
            if event['producer'] == 'advertising':
                self.assertNotEqual(event['consumer'], 'points', event['event_type'])

    def test_image_limits_and_bomb_guard_are_recorded(self):
        policy = yaml.load((ROOT / 'docs/architecture/PHASE-02_Provisional_Policy.yaml').read_text(),
                           Loader=yaml.CSafeLoader)['shared_images']
        # DEC-P2-17 values under the DEC-P2-24 (O-E17-2) canonical key names.
        self.assertEqual(policy['max_input_bytes'], {'avatar_profile': 5242880, 'business_image': 10485760,
                                                     'event_image': 10485760, 'ad_creative': 10485760})
        self.assertEqual((policy['max_decoded_pixels'], policy['max_width'], policy['max_height'],
                          policy['wall_timeout_seconds']), (25000000, 8192, 8192, 15))
        self.assertFalse(policy['svg_enabled'] or policy['animated_enabled'])
        design = (ROOT / 'docs/architecture/PHASE-02_Shared_Image_Pipeline.md').read_text()
        self.assertIn('from the image header before any full decode', design)
        review = (ROOT / 'docs/architecture/PHASE-02_STRIDE_Design_Review_2026-11-30.md').read_text()
        self.assertEqual(review.count('\n| TM-'), 49)
        self.assertIn('not independent security assurance', review)


class PrivacyFanOutTests(unittest.TestCase):
    """DEC-P2-18: erasure completes only when every service that holds the person's data confirms."""

    def test_every_personal_data_service_is_in_the_erasure_and_export_fan_out(self):
        catalogue = yaml.load((ROOT / 'packages/contracts/events/catalogue.yaml').read_text(), Loader=yaml.CSafeLoader)
        routes = {(e['event_type'], e['producer'], e['consumer']) for e in catalogue['events']}
        built = ['engagement', 'creators', 'moderation', 'content', 'business']
        for service in built:
            for kind in ('privacy.erasure_requested', 'privacy.export_requested'):
                self.assertIn((kind, 'identity', service), routes)
            for kind in ('privacy.erasure_confirmed', 'privacy.export_delivered'):
                self.assertIn((kind, service, 'identity'), routes)
        for service in ('finance', 'events', 'advertising', 'points'):
            for kind in ('erasure_requested', 'export_requested'):
                self.assertIn((f'kolovibe.identity.privacy.{kind}.v1', 'identity', service), routes)
            for kind in ('erasure_confirmed', 'export_delivered'):
                self.assertIn((f'kolovibe.{service}.privacy.{kind}.v1', service, 'identity'), routes)
                event = next(e for e in catalogue['events'] if e['event_type'] == f'kolovibe.{service}.privacy.{kind}.v1')
                self.assertEqual(event['queue'], 'kolovibe.identity')
        request = catalogue['schemas']['kolovibe_identity_privacy_erasure_requested_v1']['properties']['data']
        self.assertEqual(request['properties']['service'], {'enum': ['finance', 'events', 'advertising', 'points']})

    def test_points_retention_is_an_explicit_decision_not_a_silent_gap(self):
        plan = (ROOT / 'docs/privacy/account-erasure-plan-PROPOSED.md').read_text()
        self.assertIn('| Points | Ledger entries, receipts, daily counts | Retain (append-only ledger; non-cash)', plan)


class OwnerReviewSessionPackTests(unittest.TestCase):
    PACK = ROOT / 'docs/governance/phases/PHASE-02_Owner_Review_Session_E05_E06.md'

    def test_pack_is_unsigned_and_names_the_exact_sources(self):
        text = self.PACK.read_text()
        self.assertIn('`896a56114b541fd00795510e3d5e5b4bf2f06b99`', text)
        self.assertIn('This is a **preparation pack**, not a review', text)
        record = text.split('## 5. Your decision record')[1].split('## 6. ')[0]
        rows = [line for line in record.splitlines()
                if line.startswith('| ') and not line.startswith(('| Field', '| ---'))]
        self.assertEqual(len(rows), 9)
        for line in rows:  # every row filled from the owner's DEC-P2-22 words, none left blank
            self.assertFalse(line.endswith('| | |'), line)
        self.assertIn('DEC-P2-22 (owner decision in words; no signature inserted)', record)
        self.assertNotIn('REJECT:', record)
        self.assertEqual(text.count('- [x]'), 0)
        for item in [f'E05-{n}' for n in range(1, 12)] + [f'E06-{n}' for n in range(1, 11)]:
            self.assertIn(f'| {item} |', text)

    def test_pack_counts_match_the_canonical_sources(self):
        text = self.PACK.read_text()
        catalogue = yaml_at(REVIEWED_E02_E04_E14_E17_E18_E21, 'packages/contracts/events/catalogue.yaml')
        # The pack records the DEC-P2-22 baseline (1.3.0-review). DEC-P2-24 later added two Finance-to-Events routes;
        # counts are read at the DEC-P2-24 merge so later implementation status changes do not alter them.
        added = {'kolovibe.finance.refund.failed.v1', 'kolovibe.finance.dispute.resolved.v1'}
        routes = [e for e in catalogue['events'] if e['event_type'] not in added]
        self.assertEqual(len(catalogue['events']) - len(routes), 2)
        self.assertIn(f"{len(routes)} producer-to-consumer routes over {len({e['event_type'] for e in routes})} event types",
                      text)
        self.assertEqual(sum(e['status'] == 'planned' for e in routes), 47)
        api = yaml_at(REVIEWED_E02_E04_E14_E17_E18_E21, 'docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml')
        planned = [op for item in api['paths'].values() for method, op in item.items()
                   if method in ('get', 'post', 'put', 'patch', 'delete') and op.get('x-implementation') == 'planned']
        self.assertEqual(len(planned), 293)
        self.assertIn('All 134 planned reads', text)


class DecisionP2_21Tests(unittest.TestCase):
    """DEC-P2-21 applies O-1..O-5 as design rules. It is not an E05/E06 verdict."""

    def setUp(self):
        load = lambda path: yaml.load((ROOT / path).read_text(), Loader=yaml.CSafeLoader)
        self.catalogue = load('packages/contracts/events/catalogue.yaml')
        self.api = load('docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml')
        self.policy = load('docs/architecture/PHASE-02_Provisional_Policy.yaml')

    def test_retry_counts_initial_delivery_and_worst_case_is_recomputed(self):
        retry = self.catalogue['transport']['retry_policy']
        self.assertEqual(retry['maximum_delivery_attempts'], 10)
        self.assertEqual(retry['maximum_redeliveries'], retry['maximum_delivery_attempts'] - 1)
        self.assertIn('initial delivery is attempt 1', retry['attempt_counting'])
        base, cap = retry['backoff_base_seconds'], retry['backoff_cap_seconds']
        self.assertEqual((base, cap), (2, 900))
        bounds = [min(cap, base * 2 ** (n - 1)) for n in range(1, retry['maximum_redeliveries'] + 1)]
        self.assertEqual(sum(bounds), 1022)
        self.assertIn('1022 seconds', retry['backoff'])
        rabbit = self.policy['rabbitmq']
        self.assertTrue(rabbit['initial_delivery_counts'])
        self.assertEqual(rabbit['worst_case_cumulative_backoff_seconds'], sum(bounds))
        self.assertEqual((rabbit['backoff_base_seconds'], rabbit['backoff_cap_seconds']), (base, cap))
        self.assertFalse(rabbit['failure_injection_verified'])
        self.assertIn('Not run', retry['verification_required'])

    def test_dead_letters_hold_no_export_payload_and_obligations_outlive_expiry(self):
        transport = self.catalogue['transport']
        retry = transport['retry_policy']
        self.assertEqual(retry['dlq_retention_days'], 14)
        self.assertNotIn('dlq_proposed_retention_days', retry)
        self.assertIn('never stored in dead-letter records', retry['dlq_content'])
        self.assertIn('never closes', retry['dlq_expiry'])
        self.assertIn('never replayed from a', transport['privacy_export_recovery'])
        self.assertIn('current at the time of recovery', transport['privacy_export_recovery'])

    def test_signing_migration_covers_exactly_the_unsigned_built_routes(self):
        migration = self.catalogue['transport']['legacy_signing_migration']
        legacy = [e for e in self.catalogue['events'] if e['envelope'] == 'legacy']
        self.assertTrue(all(e['status'] == 'built' for e in legacy))
        self.assertIn(f'The {len(legacy)} built routes', migration['scope'])
        self.assertEqual(len(legacy), 21)
        # Phase 3 built it in code (PR #356); cut-over per route needs an approved operations plan.
        self.assertIn(migration['status'], ('PLANNED, not built', 'BUILT in code (Phase 3), NOT cut over on any environment'))
        self.assertTrue(any('removal of unsigned acceptance' in r for r in migration['requirements']))

    def test_idempotency_retention_fails_closed_until_per_capability_expiry_exists(self):
        retention = self.api['x-governance']['idempotency-retention']
        self.assertEqual(retention['nonfinancial_minimum_hours'], 24)
        for term in ['dispute', 'refund', 'payout', 'reconciliation', 'recordkeeping']:
            self.assertIn(term, retention['financial'])
        self.assertIn('fail closed', retention['per_capability_expiry'])
        self.assertIsNone(self.policy['idempotency']['per_capability_expiry'])
        self.assertEqual(self.policy['idempotency']['nonfinancial_minimum_hours'], 24)

    def test_decision_is_recorded_without_a_verdict_and_pack_hashes_match(self):
        record = (ROOT / 'docs/governance/Owner_Decisions_Phase2_2026-11-30.md').read_text()
        section = record.split('## DEC-P2-21 —')[1]
        self.assertIn("It is not the owner's E05 or E06 review verdict", section)
        self.assertIn('remain **BLOCKED**', section)
        pack = OwnerReviewSessionPackTests.PACK.read_text().split('## 6. ')[1]
        for path in ['docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml', 'packages/contracts/events/catalogue.yaml',
                     'docs/architecture/PHASE-02_Provisional_Policy.yaml', 'packages/contracts/README.md',
                     'docs/architecture/PHASE-02_Contract_Design_Review_2026-11-30.md']:
            # Section 6 pins the revision the owner reviewed (9d67813); later reviewed changes may move the files on.
            row = next(line for line in pack.splitlines() if f'`{path}`' in line)
            self.assertRegex(row, r'`[0-9a-f]{64}` \|$')
            self.assertTrue((ROOT / path).exists(), path)
        self.assertIn('stay **BLOCKED**', pack)


class DecisionP2_22Tests(unittest.TestCase):
    """E05/E06 pass only at the design level, with every condition and later gate kept."""

    def test_record_keeps_owner_dispositions_conditions_and_blocked_dependencies(self):
        record = (ROOT / 'docs/governance/Owner_Decisions_Phase2_2026-11-30.md').read_text().split('## DEC-P2-22 —')[1]
        self.assertIn('`9d678135e91249faef01e60ca367a6e18d54fd92`', record)
        for item in [f'E05-{n}' for n in range(1, 12)] + [f'E06-{n}' for n in range(1, 11)]:
            self.assertIn(f'| {item} | ACCEPT', record)
        self.assertNotIn('REJECT', record)
        self.assertIn('not independent assurance', record)
        self.assertIn('PASS at the architecture-design level only', record)
        self.assertIn('Phase 3 is not authorized', record)
        self.assertNotIn('PLACEHOLDER', record)
        for condition in ['independent accounting approval stays mandatory', 'P2-E19', '#311', 'signed domain-v1']:
            self.assertIn(condition, record)

    def test_recorded_hashes_are_the_reviewed_files(self):
        import re
        record = (ROOT / 'docs/governance/Owner_Decisions_Phase2_2026-11-30.md').read_text().split('## DEC-P2-22 —')[1]
        check = next(line for line in record.splitlines() if line.startswith('| Exact contract hashes |'))
        digests = re.findall(r'`([0-9a-f]{64})`', check)
        self.assertEqual(len(digests), 5)
        pack = OwnerReviewSessionPackTests.PACK.read_text().split('## 6. ')[1]
        for digest in digests:
            self.assertIn(digest, pack)


class MembershipRoleContextTests(unittest.TestCase):
    """F-E02-1: organizer and advertiser roles follow EV-R-005 and AD-R-005, never a shared superset."""
    ROLES = {'organizers': {'owner', 'manager', 'checkin'}, 'advertisers': {'owner', 'manager', 'analyst'}}

    def setUp(self):
        self.api = yaml.load((ROOT / 'docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml').read_text(),
                             Loader=yaml.CSafeLoader)

    def test_operation_memberships_stay_inside_their_context(self):
        seen = {family: set() for family in self.ROLES}
        for path, item in self.api['paths'].items():
            family = path.split('/')[1]
            for method, op in item.items():
                if method not in METHODS or family not in self.ROLES:
                    continue
                roles = set((op.get('x-operation-policy') or {}).get('membership_any') or [])
                self.assertLessEqual(roles, self.ROLES[family], f'{method} {path}')
                seen[family] |= roles
                text = op.get('x-authorization', '')
                for role in {'owner', 'manager', 'checkin', 'analyst'} - self.ROLES[family]:
                    self.assertNotIn(f',{role};', text, f'{method} {path}')
        self.assertEqual(seen, {'organizers': {'owner', 'manager'}, 'advertisers': {'owner', 'manager', 'analyst'}})

    def test_member_schemas_are_split_by_context(self):
        schemas = self.api['components']['schemas']
        for shared in ['P2Invite', 'P2Member', 'P2MemberView', 'P2InvitationReceipt', 'P2MemberViewList']:
            self.assertNotIn(shared, schemas)
        for context, family in [('Organizer', 'organizers'), ('Advertiser', 'advertisers')]:
            for kind in ['Member', 'MemberView']:
                self.assertEqual(set(schemas[f'P2{context}{kind}']['properties']['role']['enum']), self.ROLES[family])
            for kind in ['Invite', 'InvitationReceipt']:  # owner is never invited
                self.assertEqual(set(schemas[f'P2{context}{kind}']['properties']['role']['enum']),
                                 self.ROLES[family] - {'owner'})
        self.assertEqual(set(schemas['P2OrganizerView']['properties']['membership_role']['enum']),
                         self.ROLES['organizers'])


class OwnerReviewSessionE02PackTests(unittest.TestCase):
    PACK = ROOT / 'docs/governance/phases/PHASE-02_Owner_Review_Session_E02.md'

    def test_pack_is_unsigned_and_complete(self):
        text = self.PACK.read_text()
        self.assertIn('This is a **preparation pack**, not a review', text)
        record = text.split('## 5. Your decision record')[1].split('## 6. ')[0]
        rows = [line for line in record.splitlines() if line.startswith('| ') and not line.startswith(('| Field', '| ---'))]
        self.assertEqual(len(rows), 9)
        self.assertTrue(all(line.endswith('| |') for line in rows))
        for item in [f'E02-{n}' for n in range(1, 13)] + [f'S{n}' for n in range(1, 19)]:
            self.assertIn(f'| {item} |', text)
        for finding in ['F-E02-1', 'F-E02-2', 'F-E02-3', 'F-E02-4']:
            self.assertIn(f'| {finding} |', text)

    def test_pack_counts_and_hashes_match_the_sources(self):
        text = self.PACK.read_text()
        api = yaml_at(REVIEWED_E02_E04_E14_E17_E18_E21, 'docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml')
        ops = [(p, m, o) for p, item in api['paths'].items() for m, o in item.items()
               if m in METHODS and 'Events' in (o.get('tags') or [])]
        writes = [o for p, m, o in ops if m != 'get']
        policies = [o['x-operation-policy'] for p, m, o in ops]
        self.assertIn(f'{len(ops)} Events operations in DOC-205, all `planned` ({len(ops) - len(writes)} reads, '
                      f'{len(writes)} writes, every write with `P2Idempotency`)', text)
        self.assertTrue(all(o.get('x-implementation') == 'planned' for p, m, o in ops))
        self.assertTrue(all(any('P2Idempotency' in str(x) for x in o.get('parameters', [])) for o in writes))
        self.assertEqual(sum(bool(pol.get('step_up')) for pol in policies), 15)
        self.assertEqual(sum(bool(pol.get('mfa')) for pol in policies), 30)
        catalogue = yaml_at(REVIEWED_E02_E04_E14_E17_E18_E21, 'packages/contracts/events/catalogue.yaml')
        routes = [e for e in catalogue['events'] if 'events' in (e['producer'], e['consumer'])]
        self.assertIn(f'{len(routes)} catalogue routes that Events produces or consumes', text)
        types = {e['event_type'] for e in routes}
        self.assertIn('kolovibe.finance.dispute.opened.v1', types)
        # O-E02-1 option (a) was approved and applied under DEC-P2-24.
        self.assertLessEqual({'kolovibe.finance.dispute.resolved.v1', 'kolovibe.finance.refund.failed.v1'}, types)
        table = text.split('## 6. ')[1]
        for line in table.splitlines():
            if line.startswith('| ') and '`' in line:
                path = line.split('`')[1]
                self.assertIn(hashlib.sha256(at_commit(REVIEWED_E02_E04_E14_E17_E18_E21, path)).hexdigest(), line, path)


class OwnerReviewSessionE04PackTests(unittest.TestCase):
    PACK = ROOT / 'docs/governance/phases/PHASE-02_Owner_Review_Session_E04.md'

    def test_pack_is_unsigned_counts_match_and_hashes_pin_sources(self):
        text = self.PACK.read_text()
        self.assertIn('This is a **preparation pack**, not a review', text)
        record = text.split('## 5. Your decision record')[1].split('## 6. ')[0]
        rows = [line for line in record.splitlines() if line.startswith('| ') and not line.startswith(('| Field', '| ---'))]
        self.assertEqual(len(rows), 9)
        self.assertTrue(all(line.endswith('| |') for line in rows))
        self.assertEqual(text.count('- [x]'), 0)
        for item in [f'E04-{n}' for n in range(1, 13)] + ['F-E04-1', 'F-E04-2', 'O-E04-1', 'O-E04-2', 'O-E04-3']:
            self.assertIn(f'| {item} |', text)
        api = yaml_at(REVIEWED_E02_E04_E14_E17_E18_E21, 'docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml')
        ops = [o for item in api['paths'].values() for m, o in item.items()
               if m in METHODS and 'Notifications' in (o.get('tags') or [])]
        contexts = [p for p in api['paths'] if p.endswith('/notification-context/{resource_id}')]
        self.assertIn(f'{len(ops)} Notifications operations in DOC-205, all `planned`', text)
        self.assertTrue(all(o.get('x-implementation') == 'planned' for o in ops))
        self.assertIn(f'{len(contexts)} internal `notification-context` reads', text)
        catalogue = yaml_at(REVIEWED_E02_E04_E14_E17_E18_E21, 'packages/contracts/events/catalogue.yaml')
        self.assertIn(f"{len(catalogue['notification_resolution']['events'])} recipient rules", text)
        for line in text.split('## 6. ')[1].splitlines():
            if line.startswith('| ') and '`' in line:
                path = line.split('`')[1]
                self.assertIn(hashlib.sha256(at_commit(REVIEWED_E02_E04_E14_E17_E18_E21, path)).hexdigest(), line, path)


class OwnerReviewSessionE21PackTests(unittest.TestCase):
    PACK = ROOT / 'docs/governance/phases/PHASE-02_Owner_Review_Session_E21.md'

    def test_pack_covers_every_adr_keeps_unapproved_items_explicit_and_pins_sources(self):
        text = self.PACK.read_text()
        self.assertIn('This is a **preparation pack**, not a review', text)
        record = text.split('## 5. Your decision record')[1].split('## 6. ')[0]
        rows = [line for line in record.splitlines() if line.startswith('| ') and not line.startswith(('| Field', '| ---'))]
        self.assertEqual(len(rows), 9)
        self.assertTrue(all(line.endswith('| |') for line in rows))
        self.assertEqual(text.count('- [x]'), 0)
        table = text.split('## 1. ')[1].split('## 2. ')[0]
        for n in range(11, 24):
            row = next(line for line in table.splitlines() if line.startswith(f'| ADR-{n:03} '))
            self.assertGreaterEqual(row.count(' | '), 5, n)
        for explicit in ['Production mTLS rollout', 'Exact plans, counts and quotes', 'Provider and region',
                         'Purchase, region, exact plan and the full production budget']:
            self.assertIn(explicit, table)
        adr = {r['ID']: r for r in csv.DictReader(io.StringIO(
            (ROOT / 'docs/architecture/DOC-207_ADR_Register.csv').read_text(encoding='utf-8')))}
        self.assertNotIn('for owner review', adr['ADR-016']['Decision'])
        self.assertNotIn('approval pending #305/#141', adr['ADR-022']['Mitigations_and_followups'])
        self.assertIn('not yet approved', adr['ADR-012']['Decision'])
        for line in text.split('## 6. ')[1].splitlines():
            if line.startswith('| ') and '`' in line:
                path = line.split('`')[1]
                self.assertIn(hashlib.sha256(at_commit(REVIEWED_E02_E04_E14_E17_E18_E21, path)).hexdigest(), line, path)


class RemainingOwnerReviewPackTests(unittest.TestCase):
    """E17, E18 and E14 packs are unsigned, complete and pinned to their sources."""
    ITEMS = {'E17': [f'E17-{n}' for n in range(1, 11)] + ['F-E17-1', 'F-E17-2', 'O-E17-1', 'O-E17-2', 'O-E17-3'],
             'E18': [f'E18-{n}' for n in range(1, 8)] + ['F-E18-1'],
             'E14': [f'E14-{n}' for n in range(1, 8)] + ['O-E14-1']}

    def test_packs(self):
        for name, items in self.ITEMS.items():
            with self.subTest(pack=name):
                text = (ROOT / f'docs/governance/phases/PHASE-02_Owner_Review_Session_{name}.md').read_text()
                self.assertIn('This is a **preparation pack**, not a', text)
                record = text.split('## 5. Your decision record')[1].split('## 6. ')[0]
                rows = [line for line in record.splitlines()
                        if line.startswith('| ') and not line.startswith(('| Field', '| ---'))]
                self.assertGreaterEqual(len(rows), 8)
                self.assertTrue(all(line.endswith('| |') for line in rows))
                self.assertEqual(text.count('- [x]'), 0)
                for item in items:
                    self.assertIn(f'| {item} |', text)
                for line in text.split('## 6. ')[1].splitlines():
                    if line.startswith('| ') and '`' in line:
                        path = line.split('`')[1]
                        self.assertIn(hashlib.sha256(at_commit(REVIEWED_E02_E04_E14_E17_E18_E21, path)).hexdigest(), line, path)
        signoff = (ROOT / 'docs/governance/phases/PHASE-02_Owner_Review_Session_E14.md').read_text()
        signoff = signoff.split('## 3. Sign-off by role')[1].split('## 4. ')[0]
        for role in ['Product owner', 'Technical reviewer', 'Security reviewer (internal)']:
            self.assertIn(f'| {role} | | | | | |', signoff)

    def test_traceability_matrix_rows_are_well_formed_and_counted(self):
        rows = list(csv.reader(io.StringIO(
            (ROOT / 'docs/governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv').read_text(encoding='utf-8'))))
        header, body = rows[0], rows[1:]
        self.assertEqual({len(row) for row in body}, {len(header)})
        self.assertEqual(len(body), 71)
        records = [dict(zip(header, row)) for row in body]
        for key in ['User role', 'Design risk trace', 'Accountable review owner', 'Later mandatory verification']:
            self.assertTrue(all(r[key].strip() for r in records), key)
        self.assertFalse(any(r['Design risk trace'].startswith('Mark Allen') for r in records))
        untested = sorted(r['Requirement ID'] for r in records if r['Automated test'].strip() == 'None')
        # The 19 December 2026 reconciliation (at cea6766) named the tests that now exist for the five rows the
        # E14 review saw as untested (FP-EN-05, FP-GA-01, FP-MB-02, FP-OP-02, FP-OP-06). The E14-reviewed state is
        # still checked against the historical commit below; naming a test is not acceptance evidence.
        self.assertEqual(untested, [])
        excluded = [r for r in records if r['Automated test'].strip() == '—']
        self.assertEqual([r['Requirement ID'] for r in excluded], ['FP-X-01', 'FP-X-02'])
        historical = list(csv.reader(io.StringIO(
            at_commit(
                REVIEWED_E02_E04_E14_E17_E18_E21,
                'docs/governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv',
            ).decode('utf-8')
        )))
        historical_untested = sum(
            1 for row in historical[1:] if row[12].strip() == 'None'
        )
        review = (ROOT / 'docs/governance/phases/PHASE-02_Owner_Review_Session_E14.md').read_text()
        self.assertIn(f'{len(historical) - 1} feature rows', review)
        self.assertIn(
            f'{len(historical) - 1 - historical_untested} rows name an existing automated test',
            review,
        )
        closure = (ROOT / 'docs/privacy/PRIVACY_Closure_Matrix.md').read_text()
        self.assertIn(
            f'{len(body) - len(untested) - len(excluded)} of {len(body) - len(excluded)} applicable '
            'traceability rows name an existing automated test',
            closure,
        )


class DecisionP2_24Tests(unittest.TestCase):
    """DEC-P2-24 applies the owner's E02, E04, E21, E17, E18 and E14 directions as design corrections.
    It is not a review verdict and records no signature."""

    FINANCE_TO_EVENTS = {'kolovibe.finance.refund.failed.v1', 'kolovibe.finance.dispute.resolved.v1'}
    UUID = '123e4567-e89b-42d3-a456-426614174000'

    def setUp(self):
        load = lambda path: yaml.load((ROOT / path).read_text(), Loader=yaml.CSafeLoader)
        self.catalogue = load('packages/contracts/events/catalogue.yaml')
        self.api = load('docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml')
        self.policy = load('docs/architecture/PHASE-02_Provisional_Policy.yaml')
        self.schemas = self.api['components']['schemas']

    def envelope(self, event_type, data):
        return {'schema_version': 1, 'event_id': self.UUID, 'producer': 'finance', 'type': event_type,
                'occurred_at': '2026-11-30T14:00:00Z', 'aggregate_id': self.UUID, 'aggregate_version': 2,
                'correlation_id': self.UUID, 'payload_hash': 'a' * 64, 'data': data}

    def test_register_records_directions_without_a_verdict(self):
        text = (ROOT / 'docs/governance/Owner_Decisions_Phase2_2026-11-30.md').read_text()
        entry = text.split('## DEC-P2-24 —')[1]
        self.assertIn('`3ed6c2d74b977578cc7bea82c99f2a4dbb239e42`', entry)
        self.assertIn('changes no acceptance verdict', entry)
        self.assertIn('9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN', entry)
        self.assertIn('DO NOT record my Stage 1 product, technical or internal-security signatures', entry)
        self.assertIn('**Status: EFFECTIVE.', text.split('## DEC-P2-23 —')[1].split('## DEC-P2-24')[0])

    def test_finance_to_events_terminal_facts_are_signed_strict_and_finance_owned(self):
        routes = [e for e in self.catalogue['events'] if e['event_type'] in self.FINANCE_TO_EVENTS]
        self.assertEqual(sorted((e['producer'], e['consumer'], e['status'], e['envelope']) for e in routes),
                         # refund.failed is built on both sides (audit BE-09); dispute.resolved is not.
                         [('finance', 'events', 'local', 'domain-v1'), ('finance', 'events', 'planned', 'domain-v1')])
        for route in routes:
            self.assertIn('envelope signature', route['authorization'])
            self.assertIn('transport.finance_to_events_outcomes', route['effect'])
        refund = Draft202012Validator(self.catalogue['schemas']['kolovibe_finance_refund_failed_v1'],
                                      format_checker=FormatChecker())
        event = self.envelope('kolovibe.finance.refund.failed.v1',
                              {'order_id': self.UUID, 'refund_id': self.UUID, 'failure_class': 'provider_rejected'})
        self.assertTrue(refund.is_valid(event))
        for changed in [{'producer': 'events'}, {'type': 'kolovibe.finance.refund.settled.v1'},
                        {'aggregate_version': 0}, {'payload_hash': 'bad'}]:
            self.assertFalse(refund.is_valid({**event, **changed}), changed)
        self.assertFalse(refund.is_valid({**event, 'data': {**event['data'], 'money': '10.00'}}))
        dispute = Draft202012Validator(self.catalogue['schemas']['kolovibe_finance_dispute_resolved_v1'])
        data = {'payment_id': self.UUID, 'dispute_id': self.UUID, 'hold_id': self.UUID, 'outcome': 'rejected'}
        for outcome in ['upheld', 'rejected', 'withdrawn']:
            self.assertTrue(dispute.is_valid(self.envelope('kolovibe.finance.dispute.resolved.v1',
                                                           {**data, 'outcome': outcome})))
        self.assertFalse(dispute.is_valid(self.envelope('kolovibe.finance.dispute.resolved.v1',
                                                        {**data, 'outcome': 'refunded'})))

    def test_duplicate_delayed_reordered_and_contradictory_outcomes_are_specified(self):
        rules = self.catalogue['transport']['finance_to_events_outcomes']
        self.assertIn('sole monetary authority', rules['monetary_authority'])
        self.assertIn('integrity conflict', rules['duplicates'])
        self.assertIn('reconciliation snapshot', rules['ordering'])
        self.assertIn('never reacquires inventory', rules['delayed'])
        self.assertIn('first verified terminal fact', rules['contradictory'])
        self.assertIn('never applied automatically', rules['contradictory'])
        self.assertIn('DEC-P2-21', rules['recovery'])
        self.assertIn('only from a verified payment.succeeded', rules['ticket_issuance'])
        self.assertIn('Online only', rules['admission'])
        self.assertIn('Not run', rules['verification_required'])
        order = self.api['x-resource-lifecycles']['order']
        self.assertIn('refund.failed moves refund_pending -> exception', order['rules'].replace('\n', ' '))
        self.assertIn('exception', order['states'])
        self.assertIn('No offline admission', self.api['x-resource-lifecycles']['ticket']['rules'])

    def test_event_grant_revocation_is_administrator_only_with_mfa_step_up(self):
        op = self.api['paths']['/admin/event-grants/{id}']['delete']
        policy = op['x-operation-policy']
        self.assertEqual(policy['roles'], ['administrator'])
        self.assertTrue(policy['mfa'])
        self.assertTrue(policy['step_up'])
        self.assertTrue(op['x-authorization'].startswith('roles=administrator;'))
        self.assertIn('audited', policy['object'])
        self.assertIn('another administrator', policy['object'])

    def test_consent_purpose_is_one_enum_and_evidence_is_server_owned(self):
        op = self.api['paths']['/me/consents/{purpose}']['put']
        path_param = next(p for p in op['parameters'] if p.get('name') == 'purpose')
        self.assertEqual(path_param['schema'], {'$ref': '#/components/schemas/P2ConsentPurpose'})
        purposes = self.schemas['P2ConsentPurpose']['enum']
        self.assertEqual(purposes, self.schemas['P2ConsentView']['properties']['purpose']['enum'])
        body = self.schemas['P2Consent']
        self.assertEqual(set(body['properties']), {'version', 'granted'})
        self.assertFalse(body['additionalProperties'])
        validator = Draft202012Validator(body)
        self.assertTrue(validator.is_valid({'version': '2026-11', 'granted': True}))
        self.assertFalse(validator.is_valid({'version': '2026-11', 'granted': True, 'evidence_ref': 'client'}))
        self.assertFalse(validator.is_valid({'version': '2026-11', 'granted': True, 'purpose': 'marketing_push'}))
        record = self.schemas['P2ConsentState']
        self.assertLessEqual({'evidence_id', 'wording_hash', 'source', 'recorded_at'}, set(record['required']))
        self.assertEqual(record['properties']['purpose'], {'$ref': '#/components/schemas/P2ConsentPurpose'})
        authority = self.api['x-governance']['consent-authority']
        self.assertIn('no planned purpose is granted by inference', authority['marketing_consent_compatibility'])
        built = self.api['paths']['/me/marketing-consent']['put']
        self.assertEqual(built['x-implementation'], 'local')
        self.assertEqual(set(built['requestBody']['content']['application/json']['schema']['properties']),
                         {'granted', 'version'})

    def test_console_configuration_rule_and_emergency_disable(self):
        params = self.api['components']['parameters']
        self.assertFalse(params['P2StepUpWhenEnabling']['required'])
        self.assertTrue(params['P2StepUp']['required'])
        for key, header in [('templates', 'P2StepUp'), ('channels', 'P2StepUpWhenEnabling')]:
            op = self.api['paths'][f'/admin/notifications/{key}/{{key}}']['put']
            policy = op['x-operation-policy']
            with self.subTest(key=key):
                self.assertEqual(policy['roles'], ['administrator'])
                self.assertTrue(policy['mfa'])
                self.assertIn('Configuration object rule (DEC-P2-24', policy['object'])
                self.assertNotIn('case decision', policy['object'])
                self.assertIn('version must equal the current stored version', policy['object'])
                self.assertIn('audited', policy['object'])
                self.assertTrue(policy['step_up'])
                self.assertIn(f'#/components/parameters/{header}', [p.get('$ref') for p in op['parameters']])
        channel = self.api['paths']['/admin/notifications/channels/{key}']['put']
        self.assertIn('enabled false is the emergency disable and needs no step-up',
                      channel['x-operation-policy']['step_up']['condition'])

    def test_provider_retry_uses_dec_p2_21_bounds_and_keeps_the_inbox(self):
        retry = self.catalogue['notification_resolution']['provider_retry']
        broker = self.catalogue['transport']['retry_policy']
        self.assertEqual((retry['maximum_attempts'], retry['backoff_base_seconds'], retry['backoff_cap_seconds']),
                         (broker['maximum_delivery_attempts'], broker['backoff_base_seconds'],
                          broker['backoff_cap_seconds']))
        self.assertIn('Retry-After', retry['retry_after'])
        self.assertIn('never retried', retry['permanent_failures'])
        self.assertIn('inbox item stays', retry['terminal'])
        self.assertIn('no duplicate', retry['terminal'])
        self.assertIn('Not run', retry['verification_required'])
        self.assertFalse(self.policy['notifications']['provider_retry']['verified'])
        isolation = self.catalogue['notification_resolution']['dispatcher_isolation']
        self.assertIn('never the Identity privacy queue', isolation)
        self.assertEqual(len(self.catalogue['notification_resolution']['events']), 19)

    def test_ingress_wording_and_mtls_stay_explicit(self):
        def rows(name):
            return {r['ID']: r for r in csv.DictReader(io.StringIO(
                (ROOT / f'docs/architecture/{name}').read_text(encoding='utf-8')))}
        for name, field in [('DOC-207_ADR_Register.csv', 'Decision'),
                            ('DOC-209_Consolidated_Open_Decisions.csv', 'Recommended_candidate')]:
            with self.subTest(name=name):
                register = rows(name)
                ingress = register['ADR-021'][field]
                self.assertIn('Cloudflare Tunnel connectors on at least two managers', ingress)
                self.assertIn('host-installed Nginx', ingress)
                self.assertIn('no public 80/443 listener', ingress)
                self.assertIn('no load-balancer service', ingress)
                self.assertNotIn('separately managed failover ingress', ingress)
                mtls = register['ADR-012'][field]
                self.assertIn('not yet approved', mtls)
                self.assertIn('DEC-P2-24 (O-E21-2)', mtls)

    def test_adr_and_open_decision_registers_are_well_formed(self):
        for name in ['DOC-207_ADR_Register.csv', 'DOC-209_Consolidated_Open_Decisions.csv']:
            rows = list(csv.reader(io.StringIO((ROOT / f'docs/architecture/{name}').read_text(encoding='utf-8'))))
            with self.subTest(name=name):
                self.assertEqual({len(row) for row in rows[1:]}, {len(rows[0])})

    def test_image_purposes_are_planned_closed_and_policy_keys_are_canonical(self):
        purposes = ['event_image', 'ad_creative', 'avatar_profile', 'business_image']
        self.assertEqual(self.schemas['P2AssetIntent']['properties']['purpose']['enum'], purposes)
        self.assertEqual(self.schemas['P2ImageView']['properties']['purpose']['enum'], purposes)
        images = self.policy['shared_images']
        keys = ['max_input_bytes', 'max_width', 'max_height', 'max_decoded_pixels', 'max_frames',
                'max_output_bytes', 'cpu_budget_seconds', 'wall_timeout_seconds', 'memory_limit_bytes',
                'scratch_limit_bytes', 'upload_expiry_seconds', 'quarantine_retention_hours',
                'derivative_variants', 'metadata_strip_policy', 'decoder_allowlist', 'scanner_policy']
        design = (ROOT / 'docs/architecture/PHASE-02_Shared_Image_Pipeline.md').read_text()
        self.assertIn(', '.join(f'`{k}`' for k in keys[:-1]) + f' and `{keys[-1]}`', design)
        for key in keys:
            self.assertIn(key, images)
        for retired in ['max_dimension_px', 'decoder_timeout_seconds', 'strip_metadata', 'allowed_formats',
                        'business_event', 'still_to_select']:
            self.assertNotIn(retired, images)
            self.assertNotIn(retired, images['max_input_bytes'])
        # DEC-P2-27 O7 set the formerly unmeasured keys; each live value equals the approved record.
        approved = self.policy['dec_p2_27']['shared_images']
        for key in ['max_output_bytes', 'cpu_budget_seconds', 'memory_limit_bytes', 'scratch_limit_bytes',
                    'upload_expiry_seconds', 'quarantine_retention_hours']:
            self.assertEqual(images[key], approved[key], key)
        self.assertEqual(images['scanner_policy'], {'scanners': approved['scanners']})
        self.assertEqual(images['additional_fail_closed_settings'],
                         {'worker_concurrency': approved['worker_concurrency'],
                          'idempotency_expiry_hours': approved['idempotency_expiry_hours']})
        self.assertEqual([{k: v[k] for k in ('name', 'max_edge', 'format')} for v in images['derivative_variants']],
                         approved['derivative_variants'])
        self.assertIn('not verified staging capacity', images['benchmark_candidates']['status'])
        self.assertEqual(images['max_frames'], 1)
        self.assertEqual(images['decoder_allowlist'], ['JPEG', 'PNG', 'WebP'])
        self.assertEqual(set(images['purposes']), set(purposes))
        self.assertFalse(any(v['capability_enabled'] for v in images['purposes'].values()))
        authority = self.api['x-shared-image-pipeline']['purpose_authority']
        self.assertIn('Identity', authority['avatar_profile'])
        self.assertIn('fails closed', authority['avatar_profile'])
        self.assertEqual(set(authority), set(purposes))


class TraceabilityAcceptanceCriteriaTests(unittest.TestCase):
    """DEC-P2-24 (O-E14-1 option b): feature-specific criteria for the 65 rows without a detailed set."""

    TEMPLATE = ('verify success, unauthorized foreign object, stale/replayed command, dependency unavailable and '
                'recovery against canonical operation; no runtime result inferred')
    TAIL = ' Design criteria only; no runtime result is inferred.'
    SOURCES = {'FR': 'platform_SRS_v0_2_scope_approved.md', 'NFR': 'platform_SRS_v0_2_scope_approved.md',
               'EV-R': 'EVT-Requirements_PRD_SRS_PROPOSED.md', 'AD-R': 'AD-Requirements_PRD_SRS_PROPOSED.md',
               'FN-R': 'FIN-Requirements_PRD_SRS_PROPOSED.md',
               'BZ-R': 'DOC-020_Business_Requirements_and_Scope_PROPOSED.md'}

    def setUp(self):
        rows = list(csv.reader(io.StringIO(
            (ROOT / 'docs/governance/phase1/PHASE-01_Feature_Traceability_Matrix.csv').read_text(encoding='utf-8'))))
        self.header, body = rows[0], rows[1:]
        self.records = [dict(zip(self.header, row)) for row in body]

    def test_structure_and_classifications_are_preserved(self):
        self.assertEqual(len(self.header), 28)
        self.assertEqual(len(self.records), 71)
        status = Counter(r['Current implementation status'].split(' (')[0] for r in self.records)
        allowed = {'Accepted with evidence', 'Ready for comprehensive testing', 'Development complete', 'Partial',
                   'Missing', 'Blocked by approval', 'Defective', 'Explicitly excluded'}
        self.assertLessEqual(set(status), allowed)
        # Reconciled 19 December 2026 at cea6766. No row has staging, device or external acceptance evidence.
        self.assertEqual(status['Accepted with evidence'], 0)
        self.assertEqual(status['Ready for comprehensive testing'], 24)
        self.assertEqual(status['Development complete'], 9)
        self.assertEqual(status['Defective'], 1)
        self.assertEqual(status['Explicitly excluded'], 2)
        detailed = [r for r in self.records if r['Detailed approved requirements'].strip()]
        self.assertEqual(len(detailed), 6)
        self.assertTrue(all(r['Journey acceptance design'].endswith(self.TEMPLATE) for r in detailed))

    def test_every_other_row_has_feature_specific_measurable_criteria(self):
        rows = [r for r in self.records if not r['Detailed approved requirements'].strip()]
        self.assertEqual(len(rows), 65)
        criteria = set()
        for r in rows:
            text = r['Journey acceptance design']
            with self.subTest(row=r['Requirement ID']):
                self.assertNotIn(self.TEMPLATE, text)
                self.assertTrue(text.startswith(f"{r['Feature']} — {r['User role']}. Pass when: (1) "), text[:120])
                self.assertIn(' (2) ', text)
                self.assertTrue(text.endswith(f" Source: {r['Source requirement']}.{self.TAIL}"))
                self.assertNotIn('assword', text)
                criteria.add(text.split(' Pass when: ')[1].split(' Source: ')[0])
        self.assertEqual(len(criteria), 65)

    def test_cited_requirement_ids_exist_in_the_approved_sources(self):
        for r in self.records:
            text = r['Journey acceptance design']
            if ' Pass when: ' not in text:
                continue
            body = text.split(' Pass when: ')[1].split(' Source: ')[0]
            for match in re.finditer(r'\b(NFR|FR|EV-R|AD-R|FN-R|BZ-R)-(\d{3})\b', body):
                source = (ROOT / 'docs/requirements' / self.SOURCES[match.group(1)]).read_text(encoding='utf-8')
                with self.subTest(row=r['Requirement ID'], cited=match.group(0)):
                    self.assertRegex(source, rf'\b{re.escape(match.group(0))}\b')

    def test_e14_signatures_stay_empty(self):
        text = (ROOT / 'docs/governance/phases/PHASE-02_Owner_Review_Session_E14.md').read_text()
        signoff = text.split('## 3. Sign-off by role')[1].split('## 4. ')[0]
        for role in ['Product owner', 'Technical reviewer', 'Security reviewer (internal)']:
            self.assertIn(f'| {role} | | | | | |', signoff)


class DecisionP2_25Tests(unittest.TestCase):
    """DEC-P2-25 amends the phase-entry rule only. It changes no Phase 2 verdict and waives no external gate."""

    GOV = ROOT / 'docs/governance'
    TRACKER = GOV / 'phases/PHASE-02_External_Assurance_Tracker.md'
    COLUMNS = ['ID', 'Responsible party', 'Exact outstanding evidence', 'Affected capability',
               'Blocking development dependency, if any', 'Mandatory release gate', 'Completion action']

    def test_register_amends_phase_rule_without_a_verdict(self):
        text = (self.GOV / 'Owner_Decisions_Phase2_2026-11-30.md').read_text()
        self.assertEqual(text.count('## DEC-P2-25 —'), 1)
        entry = text.split('## DEC-P2-25 —')[1].split('## DEC-P2-26 —')[0]
        self.assertIn('**BLOCKED: 9 PASS / 14 BLOCKED / 0 FAIL / 0 NOT RUN**', entry)
        self.assertIn('"Does not falsely declare Phase 2 PASS."', entry)
        self.assertIn('Production stays NO-GO', entry)
        self.assertIn('no Redis', entry)

    def test_external_assurance_tracker_is_single_and_complete(self):
        text = self.TRACKER.read_text()
        header = '| ' + ' | '.join(self.COLUMNS) + ' |'
        self.assertEqual(text.count(header), 1)
        rows = [line for line in text.splitlines() if line.startswith('| EA-')]
        self.assertEqual([r.split('|')[1].strip() for r in rows], [f'EA-{n:02d}' for n in range(1, 11)])
        for row in rows:
            cells = [c.strip() for c in row.strip().strip('|').split('|')]
            self.assertEqual(len(cells), len(self.COLUMNS), row[:40])
            self.assertTrue(all(cells), row[:40])
        for criterion in ['P2-E01', 'P2-E03', 'P2-E13', 'P2-E15', 'P2-E16', 'P2-E19', 'P2-E20', 'P2-E22']:
            self.assertIn(criterion, text)
        for issue in [133, 136, 137, 139, 140, 141, 165, 274, 315, 322]:
            self.assertIn(f'issues/{issue})', text)
        self.assertIn('Nothing in this tracker is waived', text)
        others = [p.name for p in (self.GOV / 'phases').glob('*.md') if 'External_Assurance' in p.name]
        self.assertEqual(others, [self.TRACKER.name])

    def test_phase_status_statements_reflect_the_amendment(self):
        tracker = (self.GOV / 'PHASE_EXECUTION_TRACKER.md').read_text()
        self.assertNotIn('| Next phase | Phase 3 is not authorized |', tracker)
        self.assertIn('**Phase 3 conditionally entered under [DEC-P2-25]', tracker)
        self.assertIn('**BLOCKED — 13 PASS /10 BLOCKED /0 FAIL**', tracker)
        readme = (ROOT / 'docs/README.md').read_text()
        self.assertNotIn('Phase 3 is unauthorized', readme)
        mandate = (self.GOV / 'Full_Application_Mandate_2026-11-27.md').read_text()
        self.assertIn('11. Stop and request authorization to begin the next phase.', mandate)
        self.assertIn('**Amended 2 December 2026 by [DEC-P2-25]', mandate)
        self.assertIn('as amended by [DEC-P2-25]', (ROOT / 'AGENTS.md').read_text())
        package = (self.GOV / 'phases/PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md').read_text()
        consolidation = package.split('### 4a.')[1].split('## 5.')[0]
        for criterion in ['P2-E02', 'P2-E04', 'P2-E17', 'P2-E21', 'P2-E14', 'P2-E18']:
            self.assertEqual(consolidation.count(f'| {criterion} '), 1, criterion)
        self.assertIn('none of which is recorded', consolidation)


class DecisionP2_26Tests(unittest.TestCase):
    """DEC-P2-26 records the owner's card confirmation of E02, E04, E17 and E21 at the design level only."""

    CONFIRMED = ['P2-E02', 'P2-E04', 'P2-E17', 'P2-E21']

    def test_register_records_confirmation_on_exact_revision(self):
        text = (ROOT / 'docs/governance/Owner_Decisions_Phase2_2026-11-30.md').read_text()
        self.assertEqual(text.count('## DEC-P2-26 —'), 1)
        entry = text.split('## DEC-P2-26 —')[1]
        self.assertIn('Merge commit `eea6bde', entry)
        self.assertIn('"Confirm all four"', entry)
        self.assertIn('**PASS at the architecture-design level only**', entry)
        self.assertIn('**BLOCKED: 13 PASS / 10 BLOCKED / 0 FAIL / 0 NOT RUN**', entry)
        self.assertIn('none is recorded', entry)

    def test_report_verdicts_match_the_record(self):
        report = (ROOT / 'docs/governance/phases/PHASE-02_Completion_Report.md').read_text()
        rows = {line.split('|')[1].strip(): line.rsplit('|', 2)[-2].strip()
                for line in report.splitlines() if line.startswith('| P2-E')}
        for criterion in self.CONFIRMED:
            self.assertEqual(rows[criterion], 'PASS (architecture design, DEC-P2-26)')
        for criterion in ['P2-E14', 'P2-E18']:
            self.assertEqual(rows[criterion], 'BLOCKED')


class DecisionP2_27Tests(unittest.TestCase):
    """DEC-P2-27 records the owner's O1 to O13 choices without changing a verdict or live policy key."""

    def test_register_records_the_card_choice_and_its_limits(self):
        text = (ROOT / 'docs/governance/Owner_Decisions_Phase2_2026-11-30.md').read_text()
        self.assertEqual(text.count('## DEC-P2-27 —'), 1)
        entry = text.split('## DEC-P2-27 —')[1]
        self.assertIn('"Approve all as written"', entry)
        for row in range(1, 14):
            self.assertIn(f'\n| O{row} |', entry)
        self.assertIn('It changes no Phase 2 verdict', entry)
        self.assertIn('**BLOCKED: 13 PASS / 10 BLOCKED / 0 FAIL / 0 NOT RUN**', entry)
        self.assertIn('authorizes no production deployment', entry)

    def test_values_are_recorded_apart_from_live_keys(self):
        policy = yaml.load((ROOT / 'docs/architecture/PHASE-02_Provisional_Policy.yaml').read_text(),
                           Loader=yaml.CSafeLoader)
        self.assertFalse(policy['production_enforcement'])
        block = policy['dec_p2_27']
        self.assertFalse(block['production_enforcement'])
        self.assertEqual(block['events_tickets']['checkin_opens_minutes_before_start'], 180)
        self.assertEqual(block['broker']['producer_writable_dead_letter_exchange'], False)
        self.assertEqual(block['audience']['minimum_age'], 18)
        # Live keys keep failing closed until an implementation PR moves a value with its code and tests.
        self.assertIsNone(policy['finance']['tax_policy'])
        # O11 moved with the creator-pool engine (issue 314): the live keys carry the approved sandbox values.
        self.assertEqual(policy['finance']['rounding_mode'], block['finance_sandbox']['rounding_mode'])
        self.assertEqual(policy['finance']['allocation_hold_days'], block['finance_sandbox']['allocation_hold_days'])
        # O7 is the first block moved: its live keys now carry the approved values (issue 384).
        self.assertEqual(policy['shared_images']['scanner_policy']['scanners'], block['shared_images']['scanners'])


class ClosurePackageTests(unittest.TestCase):
    PACKAGE = ROOT / 'docs/governance/phases/PHASE-02_Closure_and_Phase3_Entry_Package.md'

    def test_package_lists_every_blocked_criterion_once_and_authorizes_nothing(self):
        text = self.PACKAGE.read_text()
        blocked = ['E01', 'E03', 'E13', 'E14', 'E15', 'E16', 'E18', 'E19', 'E20', 'E22']
        for criterion in blocked + ['E02', 'E04', 'E05', 'E06', 'E17', 'E21']:
            self.assertEqual(text.count(f'\n| {criterion} '), 1, criterion)
        self.assertIn('**BLOCKED. 13 PASS / 10 BLOCKED / 0 FAIL / 0 NOT RUN**', text)
        closed = text.split('### 1a.')[1].split('## 2.')[0]
        self.assertIn('| E05 OpenAPI | **PASS, architecture design**', closed)
        self.assertIn('| E06 Event catalogue | **PASS, architecture design**', closed)
        self.assertIn('| Next phase authorized | **No** at this pass (30 November). Since 2 December 2026: **conditional Phase 3 entry under DEC-P2-25**', text)
        self.assertIn('No waiver is proposed', text)
        report = (ROOT / 'docs/governance/phases/PHASE-02_Completion_Report.md').read_text()
        verdicts = [line.rsplit('|', 2)[-2].strip() for line in report.splitlines() if line.startswith('| P2-E')]
        self.assertEqual(len(verdicts), 23)
        self.assertEqual(sum(v == 'BLOCKED' for v in verdicts), 10)
        self.assertEqual(sum(v.strip('*').startswith('PASS') for v in verdicts), 13)


class ProductionInfrastructureProposalTests(unittest.TestCase):
    EVIDENCE = ROOT / 'docs/evidence/phase2-2026-11-30-production-infra'
    DOC = ROOT / 'docs/architecture/PHASE-02_Production_AWS_Architecture_PROPOSED.md'

    def test_cost_model_reproduces_recorded_output(self):
        import importlib.util
        import json
        import tempfile
        spec = importlib.util.spec_from_file_location('cost_model', ROOT / 'scripts/phase2_production_cost_model.py')
        model = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(model)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out.json'
            model.main(str(self.EVIDENCE / 'aws_price_list_extract.json'), str(out))
            self.assertEqual(json.loads(out.read_text()), json.loads((self.EVIDENCE / 'cost_model_output.json').read_text()))
        recorded = json.loads((self.EVIDENCE / 'cost_model_output.json').read_text())['results']
        self.assertEqual(recorded['eu-west-1']['A_rds']['ondemand']['total_usd'], 1452.13)
        self.assertIn('$1,452.13', self.DOC.read_text())

    def test_proposal_keeps_unresolved_choices_blocked_and_authorizes_nothing(self):
        text = self.DOC.read_text()
        self.assertTrue(text.startswith('# Production AWS architecture — proposal for owner approval'))
        self.assertIn('Nothing has been purchased, created, resized, deployed or reconfigured', text)
        self.assertIn('is **not** evidence for 99.9%', text)
        for blocked in ('latency from Liberia (probe)', 'legal residency review (#136)', 'BLOCKED** on #274'):
            self.assertIn(blocked, text)
        self.assertGreaterEqual(text.count('BLOCKED'), 8)
        for heading in range(1, 15):
            self.assertIn(f'\n## {heading}. ', text)

    def test_adr_and_inf_rows_reference_the_proposal_without_approval(self):
        adr = {r['ID']: r for r in csv.DictReader(io.StringIO(
            (ROOT / 'docs/architecture/DOC-207_ADR_Register.csv').read_text(encoding='utf-8')))}
        self.assertTrue(adr['ADR-023']['Status'].startswith('PROPOSED'))
        self.assertIn('not approved', adr['ADR-023']['Status'])
        rows = [r for r in csv.DictReader(io.StringIO(
            (ROOT / 'docs/architecture/DOC-209_Consolidated_Open_Decisions.csv').read_text(encoding='utf-8')))
                if r['ID'].startswith('INF-')]
        self.assertEqual(len(rows), 14)
        for row in rows:
            self.assertIn('30 Nov 2026 section 7 proposal', row['Remaining_choice_or_evidence'], row['ID'])


if __name__ == '__main__':
    unittest.main()
