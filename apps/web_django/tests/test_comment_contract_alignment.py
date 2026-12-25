"""E-17: the console's comment-context validator agrees with DOC-205 and with what the Gateway actually sends.

The console is a separate deployable with its own strict response validators. On 21 December the Gateway began
sending DOC-205's `own` field inside the comment and every comment report page failed closed. Two checks stop that
drift from recurring:

* the console's field sets are compared with the DOC-205 schemas (P2CommentModerationContext and P2Comment);
* the shared vector packages/contracts/vectors/comment_moderation_context_v1.json, which the Gateway's own test
  (services/gateway/tests/test_moderation.py) proves is exactly the Gateway's response, passes this validator, and
  tests/test_comment_moderation.py shows it on the report page.
"""

import json
from pathlib import Path

import yaml
from django.test import SimpleTestCase

from web import comment_views, policy_versions

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = ROOT / "docs" / "architecture" / "DOC-205_OpenAPI_3_1_DRAFT.yaml"
VECTOR = json.loads((ROOT / "packages" / "contracts" / "vectors" / "comment_moderation_context_v1.json").read_text())


class CommentContextContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.schemas = yaml.safe_load(CONTRACT.read_text())["components"]["schemas"]

    def test_the_context_fields_are_exactly_doc_205(self):
        context = self.schemas["P2CommentModerationContext"]
        self.assertEqual(comment_views.CONTEXT_FIELDS, set(context["properties"]))
        self.assertEqual(context["properties"]["comment"], {"$ref": "#/components/schemas/P2Comment"})
        self.assertEqual(comment_views.COMMENT_FIELDS, set(self.schemas["P2Comment"]["properties"]))

    def test_the_standings_are_exactly_doc_205(self):
        self.assertEqual(comment_views.STANDINGS,
                         set(self.schemas["P2CommentModerationContext"]["properties"]["author_standing"]["enum"]))

    def test_the_shared_vector_is_valid_doc_205_shape_and_passes_the_console_validator(self):
        response = VECTOR["response"]
        self.assertEqual(set(response), set(self.schemas["P2CommentModerationContext"]["properties"]))
        self.assertEqual(set(response["comment"]), set(self.schemas["P2Comment"]["properties"]))
        self.assertTrue(comment_views.valid_context(response, response["report_id"]))


class PolicyVersionRuleTests(SimpleTestCase):
    """E-16: the console, the stack validator and the services cite policy versions with one rule."""

    def test_the_rule_is_the_doc_205_photo_decision_pattern(self):
        spec = yaml.safe_load(CONTRACT.read_text())
        schema = spec["paths"]["/moderation/photos/{photo_id}/decisions"]["post"]["requestBody"]["content"][
            "application/json"]["schema"]["properties"]["policy_version"]
        self.assertEqual("^" + policy_versions.RULE.pattern + "$", schema["pattern"])

    def test_states(self):
        for value, expected in (("", "unset"), (None, "unset"), ("comment_policy_v1", "configured"),
                                ("LOCAL-TEST-comment-v0", "misconfigured"), ("a" * 81, "misconfigured"),
                                (1, "misconfigured")):
            with self.subTest(value=value):
                self.assertEqual(policy_versions.state(value), expected)
