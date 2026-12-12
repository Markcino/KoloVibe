"""DEC-P2-27 O10: transactional email through Amazon SES's SMTP endpoint."""
import os
import ssl
from unittest.mock import patch

from django.core.mail import EmailMessage
from django.test import SimpleTestCase

from service.mail import SesSMTPBackend
from staging_runtime import ses_transport

HOST = "email-smtp.eu-west-1.amazonaws.com"


class SesTransportTests(SimpleTestCase):
    def test_the_regional_endpoint_on_a_submission_port_is_accepted(self):
        for host, port in ((HOST, 587), ("email-smtp.us-east-1.amazonaws.com", 2587),
                           ("email-smtp.ap-southeast-2.amazonaws.com", 587)):
            with self.subTest(host=host, port=port):
                ses_transport(host, port, "", "kolovibe-transactional")

    def test_other_hosts_ports_private_trust_and_bad_set_names_are_refused(self):
        for arguments in (("smtp.example.test", 587, "", ""), (HOST + ".evil.test", 587, "", ""),
                          ("email-smtp.eu-west-1.amazonaws.com.", 587, "", ""), (HOST, 25, "", ""),
                          (HOST, 465, "", ""), (HOST, 587, "/run/secrets/ca.pem", ""),
                          (HOST, 587, "", "bad name"), (HOST, 587, "", "x" * 65)):
            with self.subTest(arguments=arguments), self.assertRaises(RuntimeError):
                ses_transport(*arguments)


class SesBackendTests(SimpleTestCase):
    def backend(self):
        return SesSMTPBackend(host=HOST, port=587, use_tls=True, fail_silently=False)

    def test_only_public_trust_and_tls_1_2_or_later(self):
        with patch.dict(os.environ, {"KOLOVIBE_SMTP_CA_FILE": "/nonexistent/ca.pem"}):
            context = self.backend().ssl_context
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)

    def send(self, configuration_set):
        message = EmailMessage("Subject", "Body", "from@example.test", ["to@example.test"])
        backend = self.backend()
        backend.connection = object()
        with patch.dict(os.environ, {"KOLOVIBE_SES_CONFIGURATION_SET": configuration_set}), \
                patch("service.mail.VerifiedSMTPBackend._send", return_value=True) as parent:
            sent = backend._send(message)
        return sent, message, parent

    def test_the_configuration_set_is_named_on_every_message(self):
        sent, message, parent = self.send("kolovibe-transactional")
        self.assertTrue(sent)
        self.assertEqual(message.extra_headers["X-SES-CONFIGURATION-SET"], "kolovibe-transactional")
        parent.assert_called_once()

    def test_without_a_configuration_set_no_header_is_added(self):
        sent, message, _ = self.send("")
        self.assertTrue(sent)
        self.assertNotIn("X-SES-CONFIGURATION-SET", message.extra_headers)

    def test_a_malformed_configuration_set_sends_nothing(self):
        sent, _, parent = self.send("bad\r\nBcc: someone@example.test")
        self.assertFalse(sent)
        parent.assert_not_called()
