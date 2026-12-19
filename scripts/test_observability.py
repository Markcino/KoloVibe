"""OPS-20/21/22: the production collector, its privacy defaults and its runbook links stay as reviewed (DEC-P2-29)."""
import json
from pathlib import Path
import re
import secrets
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "infra/observability"
NODE = (OBS / "alloy/node.alloy").read_text()
CLUSTER = (OBS / "alloy/cluster.alloy").read_text()
LOGS = (OBS / "alloy/modules/logs-shipping.alloy").read_text()
TRACES = (OBS / "alloy/modules/traces.alloy").read_text()
ALLOY = {"node": NODE, "cluster": CLUSTER, "logs": LOGS, "traces": TRACES}
RUNBOOK = (ROOT / "docs/operations/Production_Incident_Response_Runbook.md").read_text()


def code(text):
    """The configuration without its // comments."""
    return "\n".join(line.split("//", 1)[0] if not line.lstrip().startswith("//") else ""
                     for line in text.splitlines())


def redaction_rules():
    block = LOGS[LOGS.index("BEGIN REDACTION"):LOGS.index("END REDACTION")]
    pairs = re.findall(r'expression = ("(?:[^"\\]|\\.)*")\s*\n\s*replace\s*= ("(?:[^"\\]|\\.)*")', block)
    return [(re.compile(json.loads(expression)), json.loads(replace)) for expression, replace in pairs]


def redact(line):
    """Loki's replace stage: every capture group of every match is replaced by the replacement."""
    for pattern, replacement in redaction_rules():
        out, last = [], 0
        for match in pattern.finditer(line):
            for index in range(1, (pattern.groups or 0) + 1):
                start, end = match.span(index)
                if start < 0:
                    continue
                out.append(line[last:start])
                out.append(replacement)
                last = end
        out.append(line[last:])
        line = "".join(out)
    return line


def stack(name):
    return yaml.safe_load((OBS / name).read_text())


class CollectorSecretsTests(unittest.TestCase):
    def test_credentials_and_endpoints_come_only_from_swarm_secret_files(self):
        for name, text in ALLOY.items():
            body = code(text)
            with self.subTest(config=name):
                self.assertNotRegex(body, r"https?://", "no endpoint may be written in a config")
                self.assertNotRegex(body, r"(?i)glc_|password\s*=\s*\"")
                for block in re.findall(r'local\.file "[^"]+" \{(.*?)\}', body, re.S):
                    self.assertRegex(block, r'filename\s*=\s*"/run/secrets/kolovibe_[a-z_]+"')
                for token in re.findall(r'local\.file "([^"]*(?:token|dsn))" \{(.*?)\}', body, re.S):
                    self.assertIn("is_secret = true", token[1], token[0])
                for password in re.findall(r"password\s*=\s*(\S+)", body):
                    self.assertRegex(password, r"^local\.file\.[a-z_]+_token\.content$")

    def test_every_secret_a_config_reads_is_an_external_secret_of_the_stack_that_mounts_it(self):
        base, logs, traces = stack("stack.yml"), stack("stack.logs.yml"), stack("stack.traces.yml")
        for document in (base, logs, traces):
            for name, entry in document["secrets"].items():
                self.assertEqual(entry, {"external": True}, name)
        wanted = {
            "node": set(base["services"]["alloy-node"]["secrets"]),
            "cluster": set(base["services"]["alloy-cluster"]["secrets"]),
            "logs": set(logs["services"]["alloy-node"]["secrets"]),
            "traces": set(traces["services"]["alloy-cluster"]["secrets"]),
        }
        for name, text in ALLOY.items():
            files = set(re.findall(r'"/run/secrets/(kolovibe_[a-z_]+)"', code(text)))
            self.assertLessEqual(files, wanted[name], name)

    def test_the_image_must_be_pinned_by_digest_and_nothing_is_published(self):
        text = (OBS / "stack.yml").read_text()
        self.assertIn("${KOLOVIBE_ALLOY_IMAGE:?", text)
        for service in stack("stack.yml")["services"].values():
            self.assertNotIn("ports", service)
            self.assertIn("limits", service["deploy"]["resources"])
            self.assertIn("127.0.0.1:12345", " ".join(service["command"]))


class PrivacyDefaultTests(unittest.TestCase):
    def test_log_shipping_and_traces_are_off_unless_the_privacy_clearance_is_named(self):
        base = (OBS / "stack.yml").read_text()
        self.assertNotIn("logs-shipping.alloy", base)
        self.assertNotIn("traces.alloy", base)
        self.assertNotIn("loki.write", NODE + CLUSTER)
        self.assertNotIn("otelcol.exporter", NODE + CLUSTER)
        self.assertIn("${KOLOVIBE_LOG_SHIPPING_APPROVAL:?", (OBS / "stack.logs.yml").read_text())
        self.assertIn("${KOLOVIBE_TRACE_SHIPPING_APPROVAL:?", (OBS / "stack.traces.yml").read_text())
        self.assertIn("#136", LOGS)
        self.assertIn("#136", TRACES)

    def test_the_local_sli_pipeline_forwards_no_log_line(self):
        sli = NODE[NODE.index('loki.process "sli"'):]
        self.assertRegex(sli, r"^loki\.process \"sli\" \{\s*(//[^\n]*\n\s*)*forward_to = \[\]")
        self.assertEqual(re.findall(r'loki\.source\.docker "[^"]+"', NODE), ['loki.source.docker "services"'])

    def test_shipped_lines_pass_every_redaction_before_the_write(self):
        stages = LOGS[LOGS.index('loki.process "redact"'):LOGS.index('loki.write "grafana_cloud"')]
        self.assertIn("forward_to = [loki.write.grafana_cloud.receiver]", stages)
        self.assertIn('forward_to    = [loki.process.redact.receiver]', LOGS)
        self.assertGreaterEqual(len(redaction_rules()), 8)
        for pattern, _ in redaction_rules():
            # RE2 (Alloy) has no lookaround; a Python-only construct would silently fail to load.
            self.assertNotRegex(pattern.pattern, r"\(\?<?[=!]")
            self.assertGreaterEqual(pattern.groups, 1, pattern.pattern)

    def test_tokens_personal_data_and_addresses_are_redacted(self):
        bearer = secrets.token_urlsafe(24)
        opaque = secrets.token_urlsafe(40)
        jwt = "eyJ" + secrets.token_urlsafe(12) + "." + secrets.token_urlsafe(20) + "." + secrets.token_urlsafe(20)
        credential = secrets.token_hex(6)
        samples = {
            f'{{"message":"call failed Authorization: Bearer {bearer}"}}': bearer,
            f'{{"message":"session {jwt}"}}': jwt,
            f'{{"message":"login password={credential} rejected"}}': credential,
            f'{{"message":"payload \\"api_key\\": \\"{credential}\\""}}': credential,
            '{"message":"invite sent to someone@example.org"}': "someone@example.org",
            '{"message":"sms to +2317700000000"}': "+2317700000000",
            '{"message":"card 4111 1111 1111 1111 declined"}': "4111 1111 1111 1111",
            '{"message":"peer 203.0.113.7 reset"}': "203.0.113.7",
            f'{{"message":"x","detail":"{opaque}"}}': opaque,
            f'{{"message":"key {secrets.token_hex(16)} leaked"}}': None,
        }
        for line, secret in samples.items():
            with self.subTest(line=line[:30]):
                result = redact(line)
                if secret is None:
                    self.assertRegex(result, r'"message":"key \[token\] leaked"')
                else:
                    self.assertNotIn(secret, result)
                    self.assertIn("[", result)

    def test_the_request_id_and_access_fields_survive_redaction(self):
        request_id = secrets.token_hex(16)
        line = json.dumps({"ts": "2026-12-19T10:00:00Z", "level": "INFO", "service": "gateway",
                           "logger": "kolovibe.access", "request_id": request_id, "event": "request",
                           "method": "GET", "route": "/api/v1/videos/{id}", "status": 200, "duration_ms": 42},
                          separators=(",", ":"))
        self.assertEqual(redact(line), line)

    def test_traces_drop_credential_and_personal_attributes(self):
        self.assertIn('otelcol.processor.attributes "redact"', TRACES)
        for key in ("enduser.id", "client.address", "url.query", "url.full"):
            self.assertIn(f'key    = "{key}"', TRACES)
        self.assertIn("traces = [otelcol.processor.attributes.redact.input]", TRACES)


class SeriesBudgetTests(unittest.TestCase):
    def test_every_scrape_goes_through_an_allow_list(self):
        for name, text in (("node", NODE), ("cluster", CLUSTER)):
            body = code(text)
            for scrape, block in re.findall(r'prometheus\.scrape "([^"]+)" \{(.*?)\n\}', body, re.S):
                target = re.search(r"forward_to\s*=\s*\[prometheus\.relabel\.([a-z_]+)\.receiver\]", block)
                self.assertIsNotNone(target, f"{name}/{scrape} must forward to a relabel allow-list")
                chain = target.group(1)
                for _ in range(3):
                    relabel = re.search(r'prometheus\.relabel "%s" \{(.*?)\n\}' % chain, body, re.S).group(1)
                    nxt = re.search(r"forward_to = \[prometheus\.relabel\.([a-z_]+)\.receiver\]", relabel)
                    if not nxt:
                        break
                    chain = nxt.group(1)
                self.assertIn('action        = "keep"', relabel, f"{name}/{scrape}")
                self.assertIn("prometheus.remote_write.grafana_cloud.receiver", relabel)

    def test_sli_labels_stay_low_cardinality(self):
        sli = NODE[NODE.index('loki.process "sli"'):]
        for labels in re.findall(r"stage\.labels \{\s*values = \{([^}]*)\}", sli):
            names = set(re.findall(r"([a-z_]+)\s*=", labels))
            self.assertLessEqual(names, {"logger", "service", "status_class", "signal"})
            self.assertNotIn("request_id", names)
            self.assertNotIn("route", names)


class RunbookTests(unittest.TestCase):
    def test_every_alert_and_synthetic_check_has_a_runbook_section(self):
        source = (OBS / "rules/alerts.source.yaml").read_text()
        names = set(re.findall(r"- alert: (\w+)", source))
        checks = yaml.safe_load((OBS / "synthetic/checks.yaml").read_text())["checks"]
        names |= {check["alert"]["name"] for check in checks}
        headings = set(re.findall(r"(?m)^### (KoloVibe\w+)$", RUNBOOK))
        self.assertEqual(names - headings, set())
        for check in checks:
            self.assertEqual(check["alert"]["runbook_url"],
                             "docs/operations/Production_Incident_Response_Runbook.md#" + check["alert"]["name"].lower())
            self.assertIn("<OWNER_VALUE", str(check["target"]))

    def test_contact_points_and_escalation_hold_placeholders_only(self):
        alerting = (OBS / "grafana/alerting/contact-points.yaml").read_text()
        template = (ROOT / "docs/operations/Production_On_Call_Escalation_Template.md").read_text()
        for text in (alerting, template, RUNBOOK):
            self.assertNotRegex(text, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
            self.assertNotRegex(text, r"\+\d{8,}")
        self.assertEqual(set(re.findall(r"addresses: (\S+)", alerting)),
                         {"${KOLOVIBE_ONCALL_PAGE_EMAILS}", "${KOLOVIBE_ONCALL_TICKET_EMAILS}"})
        policies = yaml.safe_load((OBS / "grafana/alerting/notification-policies.yaml").read_text())
        routes = policies["policies"][0]["routes"]
        self.assertEqual({tuple(route["object_matchers"][0]) for route in routes},
                         {("severity", "=", "critical"), ("severity", "=", "warning")})
        self.assertIn("NOT DONE", template)
        self.assertIn("Not exercised", RUNBOOK)


if __name__ == "__main__":
    unittest.main()
