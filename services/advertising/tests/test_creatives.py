"""AD E3 creatives: immutable versions, text and disclosure rules, typed destinations and the closed outward link."""
from unittest import mock
from uuid import uuid4

from django.test import SimpleTestCase, override_settings

from service import destinations, flags
from service.errors import ApiError
from service.models import AuditEvent, Campaign, CreativeVersion

from .support import POLICY, CampaignTestCase


class CreativeTests(CampaignTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = self.create_campaign()

    def test_create_makes_a_draft_first_version_that_every_member_reads(self):
        creative = self.create_creative(self.campaign, actor=self.manager)
        self.assertEqual((creative["state"], creative["review_state"], creative["version"]), ("draft", "not_submitted", 1))
        self.assertEqual(creative["destination"]["kind"], "business_listing")
        self.assertNotIn("reason_code", creative)
        for member in (self.owner, self.manager, self.analyst):
            status, body = self.call("creative_get", {"advertiser_id": self.org, "campaign_id": self.campaign["id"],
                                                      "creative_id": creative["id"]}, actor=member)
            self.assertEqual((status, body["id"], body["headline"]), (200, creative["id"], "Fresh bread daily"))
        self.assertEqual(len(self.versions(self.campaign, creative, actor=self.analyst)), 1)
        self.assertEqual(self.get_campaign(self.campaign)["creative_ids"], [creative["id"]])
        status, body = self.call("creative_create", self.creative_body(self.campaign), actor=self.analyst)
        self.assertEqual((status, body["code"]), (404, "not_found"))
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.creative_created").exists())

    def test_text_is_bounded_plain_and_cannot_imitate_the_label(self):
        for extra in ({"headline": ""}, {"headline": "x" * 41}, {"body": "y" * 121}, {"headline": "Bread\nnow"},
                      {"headline": "<b>Bread</b>"}, {"body": "Click <a href=x>here</a>"}, {"headline": 7},
                      {"headline": "Bread\u0000"}):
            with self.subTest(extra=extra):
                status, _ = self.call("creative_create", self.creative_body(self.campaign, **extra), actor=self.owner)
                self.assertEqual(status, 400)
        for extra in ({"headline": "SPONSORED: bread"}, {"body": "An official KoloVibe notice"},
                      {"headline": "\uff33\uff50\uff4f\uff4e\uff53\uff4f\uff52\uff45\uff44"}, {"headline": "advertisement"}):
            with self.subTest(extra=extra):
                status, body = self.call("creative_create", self.creative_body(self.campaign, **extra),
                                         actor=self.owner)
                self.assertEqual((status, body["code"]), (409, "reserved_term"))

    def test_images_wait_for_the_content_pipeline(self):
        status, body = self.call("creative_create", self.creative_body(self.campaign, asset_id=str(uuid4())),
                                 actor=self.owner)
        self.assertEqual((status, body["code"]), (400, "field_not_supported"))

    def test_in_app_destinations_are_typed_ids(self):
        for destination in ({"kind": "event", "ref": "not-a-uuid"}, {"kind": "profile", "ref": str(uuid4())},
                            {"kind": "event"}, {"kind": "event", "ref": str(uuid4()), "extra": 1}, "https://x.com"):
            with self.subTest(destination=destination):
                status, _ = self.call("creative_create", self.creative_body(self.campaign, destination=destination),
                                      actor=self.owner)
                self.assertEqual(status, 400)
        event = str(uuid4())
        creative = self.create_creative(self.campaign, destination={"kind": "event", "ref": event})
        self.assertEqual(creative["destination"], {"kind": "event", "ref": event})

    def test_outward_links_are_refused_while_their_flag_is_closed(self):
        self.assertFalse(flags.EXTERNAL_DESTINATIONS)
        status, body = self.call("creative_create", self.creative_body(
            self.campaign, destination={"kind": "external_https", "ref": "https://shop.example.org/bread"}),
            actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "external_destination_disabled"))
        with mock.patch.object(flags, "EXTERNAL_DESTINATIONS", True):
            creative = self.create_creative(self.campaign, destination={"kind": "external_https",
                                                                        "ref": "https://Shop.Example.org/bread?x=1"})
        self.assertEqual(creative["destination"]["ref"], "https://shop.example.org/bread?x=1")
        self.assertEqual(CreativeVersion.objects.get().destination_host, "shop.example.org")
        # Stored while the flag was open, it cannot be submitted once the flag is closed again.
        row = self.versions(self.campaign, creative)[0]
        status, body = self.submit_version(self.campaign, creative, row)
        self.assertEqual((status, body["code"]), (409, "external_destination_disabled"))

    def test_versions_are_immutable_and_an_edit_is_a_new_version(self):
        creative = self.create_creative(self.campaign)
        first = self.versions(self.campaign, creative)[0]
        data = self.creative_body(self.campaign, creative_id=creative["id"], headline="Two loaves, one price")
        status, second = self.call("creative_version_create", data, actor=self.owner)
        self.assertEqual((status, second["state"]), (202, "draft"))
        rows = {row["id"]: row for row in self.versions(self.campaign, creative)}
        self.assertEqual(rows[first["id"]]["state"], "superseded")  # the unsubmitted draft it replaced
        self.assertEqual(rows[first["id"]]["headline"], "Fresh bread daily")
        status, submitted = self.submit_version(self.campaign, creative, second)
        self.assertEqual((status, submitted["state"]), (202, "submitted"))
        status, body = self.call("creative_version_create", data, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "version_in_review"))
        self.assertEqual(self.submit_version(self.campaign, creative, rows[first["id"]])[1]["code"], "state_conflict")
        status, body = self.submit_version(self.campaign, creative, submitted)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        self.assertEqual(CreativeVersion.objects.get(pk=second["id"]).headline, "Two loaves, one price")

    def test_approved_version_keeps_its_content_while_a_new_one_is_reviewed(self):
        creative, approved = self.approved_creative(self.campaign)
        data = self.creative_body(self.campaign, creative_id=creative["id"], headline="New headline")
        status, newer = self.call("creative_version_create", data, actor=self.owner)
        self.assertEqual(status, 202)
        self.submit_version(self.campaign, creative, newer)
        kept = CreativeVersion.objects.get(pk=approved["id"])
        self.assertEqual((kept.state, kept.headline), ("approved", "Fresh bread daily"))
        status, decided = self.review("creative", newer["id"])
        self.assertEqual((status, decided["state"]), (202, "approved"))
        self.assertEqual(CreativeVersion.objects.get(pk=approved["id"]).state, "superseded")

    def test_closed_campaigns_take_no_creative_changes(self):
        creative = self.create_creative(self.campaign)
        Campaign.objects.filter(pk=self.campaign["id"]).update(state="cancelled")
        status, body = self.call("creative_create", self.creative_body(self.campaign), actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        row = self.versions(self.campaign, creative)[0]
        self.assertEqual(self.submit_version(self.campaign, creative, row)[1]["code"], "state_conflict")

    def test_cross_campaign_and_cross_creative_ids_are_404(self):
        creative = self.create_creative(self.campaign)
        other_campaign = self.create_campaign()
        other = self.create_creative(other_campaign)
        other_row = self.versions(other_campaign, other)[0]
        base = {"advertiser_id": self.org, "campaign_id": self.campaign["id"]}
        for name, data in (("creative_get", {"creative_id": other["id"]}),
                           ("creative_version_list", {"creative_id": other["id"]}),
                           ("creative_version_submit", {"creative_id": creative["id"], "version_id": other_row["id"],
                                                        "version": 1}),
                           ("creative_version_create", {**self.creative_body(self.campaign),
                                                        "creative_id": other["id"]})):
            with self.subTest(operation=name):
                status, body = self.call(name, {**base, **data}, actor=self.owner)
                self.assertEqual((status, body["code"]), (404, "not_found"))

    def test_missing_text_policy_fails_closed(self):
        for name in ("creative_headline_max_length", "creative_reserved_terms"):
            with self.subTest(missing=name), override_settings(
                    ADVERTISING_POLICY={k: v for k, v in POLICY.items() if k != name}):
                status, body = self.call("creative_create", self.creative_body(self.campaign), actor=self.owner)
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        with override_settings(ADVERTISING_POLICY={**POLICY, "creative_headline_max_length": 121}):
            status, body = self.call("creative_create", self.creative_body(self.campaign), actor=self.owner)
            self.assertEqual((status, body["code"]), (503, "policy_unavailable"))  # wider than DOC-205 allows


class DisclosureBypassTests(CampaignTestCase):
    """DR-AD-62: text cannot read as a reserved term through hidden characters, look-alikes or separators."""

    def setUp(self):
        super().setUp()
        self.campaign = self.create_campaign()

    def attempt(self, headline=None, body=None):
        extra = {} if headline is None else {"headline": headline}
        if body is not None:
            extra["body"] = body
        return self.call("creative_create", self.creative_body(self.campaign, **extra), actor=self.owner)

    def test_invisible_and_layout_characters_are_refused(self):
        for text in ("Spon\u200bsored", "Sp\u00adonsored", "Spon\u2060sored", "Spon\ufeffsored",
                     "\u202ederosnopS", "Fresh\u00a0bread", "Fresh\u3000bread", "Bread\u3164", "Bread\u2800",
                     "Bread\U000e0041", "Bread\u2028now", "Bread\ue000"):
            with self.subTest(text=ascii(text)):
                status, body = self.attempt(text)
                self.assertEqual((status, body["code"]), (400, "invalid_request"))
        status, body = self.attempt(body="Spon\u200bsored offer")
        self.assertEqual(status, 400)

    def test_look_alike_letters_from_another_script_are_refused(self):
        for text in ("\u0405ponsored", "Sp\u043ensored", "Spons\u03bfred", "\u041a\u043e\u043b\u043e Vibe",
                     "\u043f\u0440\u0438\u0432\u0435\u0442", "Bread \u0663"):
            with self.subTest(text=ascii(text)):
                status, body = self.attempt(text)
                self.assertEqual((status, body["code"]), (409, "script_not_accepted"))

    def test_other_scripts_are_policy_and_never_mixed_into_a_word(self):
        policy = {**POLICY, "creative_text_scripts": ["latin", "cyrillic"]}
        with override_settings(ADVERTISING_POLICY=policy):
            self.assertEqual(self.attempt("\u043f\u0440\u0438\u0432\u0435\u0442 Monrovia")[0], 202)
            self.assertEqual(self.attempt("\u0405ponsored")[1]["code"], "script_not_accepted")
        without = {k: v for k, v in POLICY.items() if k != "creative_text_scripts"}
        with override_settings(ADVERTISING_POLICY=without):
            self.assertEqual(self.attempt()[1]["code"], "policy_unavailable")

    def test_reserved_terms_match_across_separators_case_and_marks(self):
        for text in ("Spon sored", "S.P.O.N.S.O.R.E.D", "spon-sored deal", "Sp\u00f3nsored", "Spo\u0301nsored",
                     "\U0001d412ponsored", "Paid partnership", "paid-partnership", "PaidPartnership",
                     "Our PAID   PARTNERSHIP offer", "Kolo vibe official"):
            with self.subTest(text=ascii(text)):
                status, body = self.attempt(text)
                self.assertEqual((status, body["code"]), (409, "reserved_term"))

    def test_ordinary_text_still_passes(self):
        for text in ("Caf\u00e9 cr\u00e8me on Broad St", "Sponsorship packages", "Partnership, paid weekly",
                     "Fresh bread 24/7", "Advert of the day"):
            with self.subTest(text=text):
                self.assertEqual(self.attempt(text)[0], 202)
        self.assertEqual(self.attempt(body="Line one\nLine two")[0], 202)
        self.assertEqual(self.attempt("\uff1cb\uff1e Bread")[0], 400)  # fullwidth markup


def with_userinfo(*parts):
    """An address carrying userinfo, assembled at run time so the source holds no credential-shaped literal."""
    return "https://" + ":".join(parts) + "@shop.example.org/"


@override_settings(ADVERTISING_POLICY=POLICY)
class ExternalDestinationValidatorTests(SimpleTestCase):
    """AC-AD-022: every unsafe outward address is refused, though the route stays closed (flags.py)."""

    UNSAFE = [
        "javascript:alert(1)", "data:text/html,hi", "file:///etc/passwd", "http://shop.example.org/",
        "ftp://shop.example.org/", with_userinfo("user", "x"), with_userinfo("user"),
        "https://127.0.0.1/", "https://10.0.0.8/x", "https://192.168.1.1/", "https://[::1]/", "https://[fe80::1]/",
        "https://0x7f000001/", "https://2130706433/", "https://localhost/", "https://shop.localhost/",
        "https://printer.local/", "https://db.internal/", "https://bit.ly/abc", "https://www.bit.ly/abc",
        "https://t.co/xyz", "https://redirect.example.com/go", "https://xn--pple-43d.com/",
        "https://shop.example.org/?next=https://evil.example.net/", "https://shop.example.org/?u=%2F%2Fevil.net",
        "https://shop.example.org/%68ttps%3A%2F%2Fevil.net", "https://shop.example.org:8443/",
        "https://shop.example.org./", "https://shop..example.org/", "https://shop/", "https://shop.example.org/\tx",
        "https://shop.example.org/<script>", "https://sh\u00f6p.example.org/", "https://shop.example.org/" + "a" * 2048,
        "", " https://shop.example.org/", "https:shop.example.org/", "https:///shop", "https://shop.example.123/",
        "https://shop.example.org/\\evil",
    ]

    def test_unsafe_addresses_are_refused(self):
        for ref in self.UNSAFE:
            with self.subTest(ref=ref):
                with self.assertRaises(ApiError) as raised:
                    destinations.external_https(ref)
                self.assertEqual(raised.exception.code, "unsafe_destination")

    def test_a_plain_https_address_is_normalised(self):
        self.assertEqual(destinations.external_https("https://Shop.Example.org/a/b?c=d#e"),
                         ("https://shop.example.org/a/b?c=d#e", "shop.example.org"))

    def test_the_blocked_host_list_is_policy_and_fails_closed(self):
        with override_settings(ADVERTISING_POLICY={k: v for k, v in POLICY.items()
                                                   if k != "destination_blocked_hosts"}):
            with self.assertRaises(ApiError) as raised:
                destinations.external_https("https://shop.example.org/")
            self.assertEqual(raised.exception.code, "policy_unavailable")
        with override_settings(ADVERTISING_POLICY={**POLICY, "destination_blocked_hosts": ["127.0.0.1"]}):
            with self.assertRaises(ApiError):
                destinations.external_https("https://shop.example.org/")
