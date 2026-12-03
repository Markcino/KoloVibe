#!/usr/bin/env python3
"""Validate the Claude Code and GitHub Copilot agent configuration."""

from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_AGENTS = (
    "master-orchestrator",
    "board-advisory",
    "ceo",
    "cto",
    "coo-delivery-manager",
    "cfo",
    "product-manager",
    "business-analyst",
    "ui-ux-designer",
    "figma-design-reviewer",
    "principal-software-architect",
    "django-python-backend-engineer",
    "flutter-dart-mobile-engineer",
    "web-console-engineer",
    "postgresql-database-architect",
    "rabbitmq-distributed-systems-engineer",
    "finance-payment-engineer",
    "media-processing-engineer",
    "chief-information-security-officer",
    "application-security-engineer",
    "privacy-data-protection-specialist",
    "legal-research-compliance-specialist",
    "trust-safety-specialist",
    "accounting-controls-reviewer",
    "devsecops-engineer",
    "cloud-infrastructure-architect",
    "site-reliability-engineer",
    "release-engineer",
    "qa-lead",
    "test-automation-engineer",
    "end-to-end-tester",
    "mobile-accessibility-tester",
    "performance-tester",
    "independent-engineering-reviewer",
    "chief-marketing-officer",
    "digital-marketing-specialist",
    "creator-business-partnerships-specialist",
    "customer-support-specialist",
)
CLAUDE_DIR = ROOT / ".claude" / "agents"
COPILOT_DIR = ROOT / ".github" / "agents"


def fail(message: str) -> None:
    raise AssertionError(message)


def registry_identifiers() -> list[str]:
    agents = (ROOT / "AGENTS.md").read_text()
    match = re.search(
        r"<!-- agent-registry:start -->(.*?)<!-- agent-registry:end -->",
        agents,
        re.DOTALL,
    )
    if not match:
        fail("AGENTS.md is missing the bounded agent registry")
    return re.findall(r"\|\s+`([^`]+)`\s+\|", match.group(1))


def validate_frontmatter(path: Path, expected_identifier: str) -> None:
    content = path.read_text()
    if not content.startswith("---\n") or "\n---\n" not in content[4:]:
        fail(f"{path.relative_to(ROOT)} is missing YAML frontmatter")
    frontmatter = content.split("\n---\n", 1)[0]
    identifier = re.search(r"^name:\s*([a-z0-9-]+)\s*$", frontmatter, re.MULTILINE)
    if identifier is None or identifier.group(1) != expected_identifier:
        fail(f"{path.relative_to(ROOT)} has the wrong name")
    if not re.search(r"^description:\s+\S+", frontmatter, re.MULTILINE):
        fail(f"{path.relative_to(ROOT)} has no description")
    if "AGENTS.md" not in content:
        fail(f"{path.relative_to(ROOT)} does not reference AGENTS.md")
    if expected_identifier not in content:
        fail(f"{path.relative_to(ROOT)} does not reference its registry role")


def main() -> None:
    identifiers = registry_identifiers()
    if identifiers != list(EXPECTED_AGENTS):
        fail("AGENTS.md registry differs from the approved specialist set")

    claude_files = sorted(CLAUDE_DIR.glob("*.md"))
    copilot_files = sorted(COPILOT_DIR.glob("*.agent.md"))
    expected_claude = {f"{identifier}.md" for identifier in EXPECTED_AGENTS}
    expected_copilot = {
        f"{identifier}.agent.md" for identifier in EXPECTED_AGENTS
    }
    if {path.name for path in claude_files} != expected_claude:
        fail("Claude agent files do not exactly match the registry")
    if {path.name for path in copilot_files} != expected_copilot:
        fail("Copilot agent files do not exactly match the registry")

    for identifier in EXPECTED_AGENTS:
        claude_file = CLAUDE_DIR / f"{identifier}.md"
        copilot_file = COPILOT_DIR / f"{identifier}.agent.md"
        validate_frontmatter(claude_file, identifier)
        validate_frontmatter(copilot_file, identifier)
        if claude_file.read_text() != copilot_file.read_text():
            fail(f"Claude and Copilot wrappers differ for {identifier}")

    agents = (ROOT / "AGENTS.md").read_text()
    required_protocols = (
        "one primary Master Orchestrator",
        "`CLAIM` comment",
        "one active implementation owner",
        "GitHub Issues, milestones and project boards are the canonical",
        "Never overwrite",
        "merged, deployed and accepted as distinct states",
    )
    for protocol in required_protocols:
        if protocol not in agents:
            fail(f"AGENTS.md is missing coordination invariant: {protocol}")

    print(
        f"Validated {len(EXPECTED_AGENTS)} roles across "
        f"{len(claude_files)} Claude and {len(copilot_files)} Copilot agents."
    )


if __name__ == "__main__":
    main()
