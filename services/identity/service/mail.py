"""Verified STARTTLS SMTP; private CAs are explicit, never an insecure fallback.

`SesSMTPBackend` is the Amazon SES transport (DEC-P2-27 O10): the same verified STARTTLS session to the SES SMTP
endpoint, trusting only the public CA store, with the SES configuration set named on every message so bounces and
complaints are published to the operator (docs/operations/SES_Transactional_Email_Runbook.md).
"""

import os
import re
import ssl

from django.core.mail.backends.smtp import EmailBackend
from django.utils.functional import cached_property


class VerifiedSMTPBackend(EmailBackend):
    @cached_property
    def ssl_context(self):
        context = ssl.create_default_context(cafile=os.environ.get("KOLOVIBE_SMTP_CA_FILE") or None)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        return context


SES_CONFIGURATION_SET = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


class SesSMTPBackend(VerifiedSMTPBackend):
    @cached_property
    def ssl_context(self):
        context = ssl.create_default_context()  # SES presents a public certificate: no private CA is accepted
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        return context

    def _send(self, email_message):
        name = os.environ.get("KOLOVIBE_SES_CONFIGURATION_SET", "")
        if name:
            if not SES_CONFIGURATION_SET.fullmatch(name):
                return False
            email_message.extra_headers["X-SES-CONFIGURATION-SET"] = name
        return super()._send(email_message)
