"""Image health probe: verify TLS identity and readiness, without bypassing Host.

D-04 (local control test, 20 December 2026): the probe used to call the service by its Swarm name, which Swarm
publishes in DNS only once the task is healthy, so a new task could never become healthy (and the Gateway probed its
public hostname). It now connects to the task's own loopback listener and still presents the service's name: as the
TLS server name, so the certificate chain AND name are verified against the internal CA, and as the Host header, so
ALLOWED_HOSTS is enforced exactly as for any caller. No name is resolved through DNS.

The name is the process's own service name when it is one of its allowed hosts (every reviewed stack lists it, the
Gateway first among its hosts), otherwise the first allowed host, as before.
"""

import http.client
import os
import socket
import ssl

PORT = 8000
LOOPBACK = "127.0.0.1"
READY = b'{"status": "ok"}'


def probe_name(environ=os.environ):
    hosts = [host.strip() for host in environ["KOLOVIBE_ALLOWED_HOSTS"].split(",") if host.strip()]
    service = environ.get("KOLOVIBE_SERVICE_NAME", "")
    return service if service in hosts else hosts[0]


class LoopbackHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to the loopback listener, verifying the certificate for `server_name` instead of the loopback address."""

    def __init__(self, server_name, context, timeout):
        super().__init__(LOOPBACK, PORT, context=context, timeout=timeout)
        self.server_name = server_name

    def connect(self):
        sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.server_name)


def ready(environ=os.environ, connection_class=LoopbackHTTPSConnection):
    name = probe_name(environ)
    context = ssl.create_default_context(cafile=environ["KOLOVIBE_INTERNAL_CA_FILE"])
    connection = connection_class(name, context, 8)
    try:
        # No redirect is followed: anything but 200 with the exact body is unhealthy.
        connection.request("GET", "/health/ready", headers={"Host": f"{name}:{PORT}"})
        response = connection.getresponse()
        return response.status == 200 and response.read(100) == READY
    finally:
        connection.close()


def main():
    if not ready():
        raise SystemExit("Staging readiness probe failed")


if __name__ == "__main__":
    main()
