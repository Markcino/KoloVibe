"""FP-NT delivery providers. The only module that calls FCM or sends notification email (NT-R-001).

`PushProvider.send` and `EmailProvider.send` answer "ok", "invalid_token" (push only: the token must be deleted) or
"transient" (retry with backoff). They never raise for a provider failure and never log a token, an address or a
title: only an error class and, for push, the last six characters of the token (FP-NT section 6).

Selection is explicit configuration and fails closed:
- KOLOVIBE_PUSH_PROVIDER: "null" (default; records nothing as sent to a device) or "fcm". FCM needs
  KOLOVIBE_FCM_PROJECT_ID and KOLOVIBE_FCM_CREDENTIALS_FILE (a Google service-account JSON key held as a Swarm
  secret, NT-D1 a KoloVibe-owned project). No credential is in Git.
- KOLOVIBE_NOTIFICATION_EMAIL: "null" (default) or "smtp", the existing verified Identity sender (NT-R-016).
"""
import json
import logging
import os
import smtplib
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FCM_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
INVALID_TOKEN_CODES = {"UNREGISTERED", "INVALID_ARGUMENT", "SENDER_ID_MISMATCH"}
EMAIL_FOOTER = ("Open the KoloVibe app to see the details. You can change which messages you receive in the app's "
                "notification settings.")


class NullPush:
    """Tests, local development and staging until a Firebase project is approved: no device is contacted."""
    name = "null"

    def send(self, token, platform, title, data):
        return "ok"


class NullEmail:
    name = "null"

    def send(self, address, title):
        return "ok"

    def send_message(self, address, subject, body):
        return "ok"


def _b64(raw):
    import base64
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class FcmPush:
    """FCM HTTP v1 with a short-lived OAuth access token minted from the service-account key (RS256 JWT bearer)."""
    name = "fcm"

    def __init__(self, project_id, credentials_file, opener=urlopen):
        with open(credentials_file, encoding="utf-8") as handle:
            credentials = json.load(handle)
        if not project_id or credentials.get("type") != "service_account":
            raise RuntimeError("FCM needs a project id and a service-account credential")
        self.project, self.credentials, self.opener = project_id, credentials, opener
        self._access, self._expires = None, 0

    def _assertion(self, now):
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        claims = _b64(json.dumps({"iss": self.credentials["client_email"], "scope": FCM_SCOPE, "aud": TOKEN_URL,
                                  "iat": now, "exp": now + 3600}).encode())
        key = serialization.load_pem_private_key(self.credentials["private_key"].encode(), password=None)
        signature = key.sign(f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{header}.{claims}.{_b64(signature)}"

    def _token(self):
        now = int(time.time())
        if self._access and now < self._expires - 60:
            return self._access
        body = urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                          "assertion": self._assertion(now)}).encode()
        with self.opener(Request(TOKEN_URL, data=body, method="POST"), timeout=5) as response:
            answer = json.loads(response.read(65536))
        self._access, self._expires = answer["access_token"], now + int(answer.get("expires_in", 3600))
        return self._access

    def send(self, token, platform, title, data):
        # NT-R-006: a generic title and the opaque notification id only; no body text, names or message content.
        message = {"message": {"token": token, "notification": {"title": title}, "data": data,
                               "android": {"priority": "high"},
                               "apns": {"headers": {"apns-priority": "10"}}}}
        try:
            request = Request(FCM_URL.format(project=self.project), data=json.dumps(message).encode(), method="POST",
                              headers={"Authorization": "Bearer " + self._token(),
                                       "Content-Type": "application/json"})
            with self.opener(request, timeout=5) as response:
                response.read(65536)
            return "ok"
        except HTTPError as error:
            code = ""
            try:
                details = json.loads(error.read(65536)).get("error", {}).get("details", [])
                code = next((item.get("errorCode", "") for item in details if "errorCode" in item), "")
            except (ValueError, AttributeError, TypeError):
                pass
            if error.code in (400, 404) and code in INVALID_TOKEN_CODES:
                logger.info("Push token rejected by FCM; device removed (token ...%s)", token[-6:])
                return "invalid_token"
            logger.warning("FCM delivery failed status=%s code=%s", error.code, code or "none")
            return "transient"
        except (URLError, OSError, ValueError, KeyError, TypeError) as error:
            logger.warning("FCM delivery failed type=%s", type(error).__name__)
            return "transient"


class SmtpEmail:
    name = "smtp"

    def send(self, address, title):
        try:
            send_mail(title, f"{title}.\n\n{EMAIL_FOOTER}\n", settings.DEFAULT_FROM_EMAIL, [address],
                      fail_silently=False)
            return "ok"
        except (smtplib.SMTPException, OSError) as error:
            logger.warning("Notification email failed type=%s", type(error).__name__)
            return "transient"

    def send_message(self, address, subject, body):
        """A complete, approved message (the #310 completion notice), sent as written."""
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [address], fail_silently=False)
            return "ok"
        except (smtplib.SMTPException, OSError) as error:
            logger.warning("Notification email failed type=%s", type(error).__name__)
            return "transient"


class Providers:
    def __init__(self, push, email):
        self.push, self.email = push, email


def configured():
    push_name = os.getenv("KOLOVIBE_PUSH_PROVIDER", "null")
    email_name = os.getenv("KOLOVIBE_NOTIFICATION_EMAIL", "null")
    if push_name == "null":
        push = NullPush()
    elif push_name == "fcm":
        push = FcmPush(os.getenv("KOLOVIBE_FCM_PROJECT_ID", ""), os.getenv("KOLOVIBE_FCM_CREDENTIALS_FILE", ""))
    else:
        raise RuntimeError("Unknown push provider")
    if email_name == "null":
        email = NullEmail()
    elif email_name == "smtp":
        if not settings.EMAIL_HOST or not settings.DEFAULT_FROM_EMAIL:
            raise RuntimeError("Notification email needs the configured Identity sender")
        email = SmtpEmail()
    else:
        raise RuntimeError("Unknown notification email provider")
    return Providers(push, email)
