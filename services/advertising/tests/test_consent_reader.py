"""DEC-P2-27 O5: the Identity purpose-consent reader. One account, one purpose, a strict answer, fail closed."""
import json
from unittest import mock
from uuid import uuid4

from django.test import SimpleTestCase

from service import consent


class Answer:
    def __init__(self, body, status=200):
        self.status, self.body = status, body if isinstance(body, bytes) else json.dumps(body).encode()

    def read(self, limit):
        return self.body[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ConsentReaderTests(SimpleTestCase):
    def setUp(self):
        self.account = uuid4()

    def answer(self, **extra):
        return {"account_id": str(self.account), "purpose": "ads_delivery", "granted": True, "version": 1, **extra}

    def test_the_wired_reader_is_identity(self):
        self.assertIs(consent.READER, consent.identity_reader)

    def test_it_asks_identity_for_one_account_and_purpose_and_honours_the_answer(self):
        with mock.patch.object(consent, "signed_internal_request", return_value=Answer(self.answer())) as peer:
            self.assertTrue(consent.granted(self.account, consent.DELIVERY, 1))
        self.assertEqual(peer.call_args.args, ("identity", "/internal/consents/advertising"))
        self.assertEqual(peer.call_args.kwargs["method"], "POST")
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"]),
                         {"account_id": str(self.account), "purpose": "ads_delivery"})
        with mock.patch.object(consent, "signed_internal_request", return_value=Answer(self.answer())):
            self.assertFalse(consent.granted(self.account, consent.DELIVERY, 2))  # another wording revision
        withdrawn = self.answer(granted=False, version=None)
        with mock.patch.object(consent, "signed_internal_request", return_value=Answer(withdrawn)):
            self.assertFalse(consent.granted(self.account, consent.DELIVERY, 1))

    def test_any_unexpected_answer_or_failure_is_not_granted(self):
        bad = [self.answer(account_id=str(uuid4())), self.answer(purpose="ads_measurement"),
               self.answer(granted="true"), self.answer(version=0), self.answer(version="1"),
               {**self.answer(), "extra": 1}, [], b"not json", b"x" * 2000]
        for body in bad:
            with self.subTest(body), mock.patch.object(consent, "signed_internal_request",
                                                       return_value=Answer(body)):
                self.assertFalse(consent.granted(self.account, consent.DELIVERY))
        with mock.patch.object(consent, "signed_internal_request", return_value=Answer(self.answer(), status=202)):
            self.assertFalse(consent.granted(self.account, consent.DELIVERY))
        with mock.patch.object(consent, "signed_internal_request", side_effect=OSError):
            self.assertFalse(consent.granted(self.account, consent.DELIVERY))
        # No peer configured at all (this test environment): not granted, never an error.
        self.assertFalse(consent.granted(self.account, consent.MEASUREMENT))
