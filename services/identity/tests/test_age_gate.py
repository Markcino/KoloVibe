"""DEC-P2-27 O12 (DST-D3, #388): the pilot audience is 18 and over, checked at sign-up. The date of birth decides the
check and is never stored; only when the age was confirmed and the minimum then in force are kept."""
import json
import secrets
from datetime import datetime, timezone as dt_timezone

from django.test import RequestFactory, TestCase, override_settings

from service import accounts, legal
from service.access_export import identity_part
from service.erasure import deidentify
from service.models import Account, EmailVerification
from tests.mailbox import outbox

ACCEPTED = {kind: legal.DOCUMENTS[kind].version for kind in legal.REQUIRED}


@override_settings(EMAIL_HOST="smtp.example.test", DEFAULT_FROM_EMAIL="noreply@example.test")
class AgeGateTests(TestCase):
    def register(self, born, email="adult@example.test"):
        body = {"email": email, "password": secrets.token_urlsafe(24), "display_name": "New", "accepted": ACCEPTED}
        if born is not None:
            body["date_of_birth"] = born
        request = RequestFactory().post("/internal/auth/register", json.dumps(body), content_type="application/json",
                                        REMOTE_ADDR="127.0.0.1")
        return accounts.register(request)

    def test_an_adult_is_registered_with_the_confirmation_but_never_the_date_of_birth(self):
        response = self.register("1990-05-17")
        self.assertEqual(response.status_code, 201)
        account = Account.objects.get()
        self.assertIsNotNone(account.age_confirmed_at)
        self.assertEqual(account.age_minimum_years, 18)
        stored = json.dumps({field.name: str(getattr(account, field.name)) for field in Account._meta.fields})
        self.assertNotIn("1990", stored)
        self.assertNotIn("05-17", stored)
        self.assertEqual(identity_part(account)["account"][0]["age_confirmed_at"], account.age_confirmed_at.isoformat())

    def test_a_person_under_the_minimum_age_is_refused_before_anything_is_created_or_sent(self):
        response = self.register("2015-01-01")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "age_requirement_not_met")
        self.assertFalse(Account.objects.exists())
        self.assertFalse(EmailVerification.objects.exists())
        self.assertEqual(outbox(), [])

    def test_a_missing_malformed_future_or_implausible_date_is_invalid(self):
        for born in (None, "", "1990-5-17", "17/05/1990", "1990-02-30", "2999-01-01", "1800-01-01", 19900517,
                     "1990-05-17T00:00:00"):
            with self.subTest(born=born):
                response = self.register(born)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(Account.objects.exists())

    def test_the_birthday_counts_only_once_it_has_begun_everywhere(self):
        # 11:00 UTC on 12 December 2026 is still 11 December at UTC-12.
        morning = datetime(2026, 12, 12, 11, 0, tzinfo=dt_timezone.utc)
        self.assertTrue(accounts.meets_minimum_age("2008-12-11", morning))
        self.assertFalse(accounts.meets_minimum_age("2008-12-12", morning))
        self.assertTrue(accounts.meets_minimum_age("2008-12-12", datetime(2026, 12, 13, 12, 0, tzinfo=dt_timezone.utc)))
        # A 29 February birthday turns 18 on 1 March in a common year.
        self.assertFalse(accounts.meets_minimum_age("2008-02-29", datetime(2026, 2, 28, 23, 0, tzinfo=dt_timezone.utc)))
        self.assertTrue(accounts.meets_minimum_age("2008-02-29", datetime(2026, 3, 1, 13, 0, tzinfo=dt_timezone.utc)))

    @override_settings(MINIMUM_ACCOUNT_AGE_YEARS=21)
    def test_the_minimum_comes_from_configuration(self):
        noon = datetime(2026, 12, 12, 12, 0, tzinfo=dt_timezone.utc)
        self.assertFalse(accounts.meets_minimum_age("2006-01-01", noon))
        self.assertTrue(accounts.meets_minimum_age("2005-01-01", noon))

    def test_erasure_clears_the_age_confirmation(self):
        self.register("1990-05-17")
        account = Account.objects.get()
        deidentify(account)
        account.refresh_from_db()
        self.assertIsNone(account.age_confirmed_at)
        self.assertIsNone(account.age_minimum_years)
