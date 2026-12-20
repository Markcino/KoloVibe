"""Container liveness probe for the console image and stacks (audit SEC-09): `python -m web.healthcheck`.

The deployed profiles redirect plain HTTP and accept only their approved hostnames, so the probe sends the first
approved hostname as Host and `X-Forwarded-Proto: https`, the header the reviewed proxy sets. No hostname is written
here or in the image: it comes from the settings profile (staging's fixed host, production's
KOLOVIBE_WEB_ALLOWED_HOSTS). Importing the settings also re-runs their fail-closed checks, so a task whose mounted
configuration stopped loading reports unhealthy.

Trust: staging keeps its existing anchor, the self-signed console certificate, with hostname checking. Production
verifies the chain against the internal CA (the certificate names the service, not the loopback address the probe
connects to, so the hostname check is off; the chain is still verified).
"""
import ssl
import sys
import urllib.request

URL = "https://127.0.0.1:8001/health/live"
STAGING_TRUST = "/run/secrets/web_tls_cert"


def request_for(settings):
    """The probe request and TLS context for one loaded settings module."""
    if settings.ENVIRONMENT == "production":
        context = ssl.create_default_context(cafile=settings.GATEWAY_CA)
        context.check_hostname = False
    else:
        context = ssl.create_default_context(cafile=STAGING_TRUST)
    request = urllib.request.Request(URL, headers={"Host": settings.ALLOWED_HOSTS[0], "X-Forwarded-Proto": "https"})
    return request, context


def probe(settings, opener=urllib.request.urlopen):
    request, context = request_for(settings)
    # A fixed loopback https URL, never user input.
    with opener(request, context=context, timeout=3) as response:  # nosec B310
        return 0 if response.status == 200 else 1


def main():
    try:
        from web import settings

        return probe(settings)
    except Exception as error:  # any failure is unhealthy; print only the type, never configuration values
        print("console unhealthy: " + type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
