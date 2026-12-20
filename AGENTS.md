# KoloVibe — agent instructions

This file is the shared engineering and coordination authority for every human
and AI contributor, including Claude Code and GitHub Copilot. Platform files
must point here and must not redefine conflicting policy.

## Governing mandate
- The [full application mandate of 27 November 2026](docs/governance/Full_Application_Mandate_2026-11-27.md) governs all work. Read it, then the [phase execution tracker](docs/governance/PHASE_EXECUTION_TRACKER.md) and the [documentation index](docs/README.md), before acting.
- Follow the phase gates in mandate section 10, as amended by [DEC-P2-25](docs/governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-25--conditional-phase-3-entry-and-dependency-based-development) (2 December 2026): work on a capability in Phases 3 to 8 may start when its requirements are approved and sufficiently specified and its dependencies are satisfied. Unresolved capabilities stay disabled behind closed flags. Each phase still closes only on its own exit criteria with the section 11 completion report. Phase 2 is not PASS, and external assurance stays mandatory ([tracker](docs/governance/phases/PHASE-02_External_Assurance_Tracker.md)).
- Owner decisions A to J and the later rulings stay in force. Do not ask for them again ([record](docs/governance/Owner_Decisions_A-J_2026-11-25.md)).
- Follow the approved contracts and architecture. Change them only by a reviewed decision.

## Development rules
- Work on one independently testable task.
- Inspect only relevant source files.
- Reuse existing implementations.
- Avoid repeated full-repository audits.
- Prefer focused tests.
- Do not implement unapproved scope, such as live streaming. Approved full-application functionality is not deferred (mandate section 2).
- Never invent policy, legal, financial or infrastructure values. Make them configurable and record them as owner decisions.
- Never treat BLOCKED, NOT RUN, SKIPPED or PARTIAL as PASS, and never fabricate evidence.
- Preserve security and authorization checks.
- Stop after repeated unsuccessful fixes and report the blocker.
- Do not merge or deploy without approval. Development approval does not authorize live payments, live advertising, destructive data changes or production publication.

## Multi-agent operating model

The organization is a set of responsibilities, not permission to run every
agent at once. The Master Orchestrator selects only the specialists required
for the current assignment. Specialists may work sequentially when native
parallel execution is unavailable.

There is one primary Master Orchestrator for repository-wide assignment.
It may delegate bounded work to platform-native agents, but a second
orchestrator must not independently assign work across sessions. If the
primary orchestrator is unavailable, handoff requires an explicit GitHub issue
comment recording the new orchestrator and the reason for the handoff.

### Assignment and claim protocol

The Master Orchestrator must complete these checks before assigning work:

1. Read the current `HEAD`, worktree status, active branches and relevant
   approved requirements.
2. Search open and closed GitHub issues and pull requests.
3. Inspect the current implementation, tests and CI evidence.
4. Inspect active agent assignments and worktrees.
5. Confirm the work is not complete, already claimed or better handled by an
   existing issue.
6. Create an issue only when no canonical issue covers the work.
7. Assign exactly one active implementation owner to an issue. Record the
   role, branch or worktree, scope and acceptance criteria in an issue
   comment using a `CLAIM` heading.

GitHub Issues, milestones and project boards are the canonical execution
tracker. The issue assignee and latest valid `CLAIM` comment are the shared
task-claim mechanism. Agents must not infer ownership from an unclaimed
branch. Duplicate issues must link to the canonical issue rather than receive
parallel implementation. The orchestrator updates claims when ownership,
dependencies or evidence changes and releases stale claims only after checking
for active work and publishing that disposition on the issue.

Before starting, an assigned specialist must verify its claim and fetch the
latest base state. It must stop and contact the orchestrator if another owner,
claim, branch or pull request now conflicts with the assignment.

### Dependency and integration coordination

- Give every material task a unique issue, measurable acceptance criteria,
  dependencies, implementation owner and verification owner when review is
  available.
- Keep assignments independently testable where possible. The orchestrator
  maintains dependencies and a feature trace from requirement to acceptance
  evidence.
- A designated integration agent must coordinate changes to shared API/event
  contracts, migrations, dependency locks, generated artifacts and CI
  workflows. Other agents must not independently edit the same shared surface.
- Use isolated branches or worktrees. Never overwrite, reset, rebase or
  discard another agent's uncommitted work.
- Resolve integration conflicts by comparing the approved contract and issue
  acceptance criteria, not by choosing whichever change arrived last.
- Do not bypass repository protection, required review, CI, secret scanning or
  policy checks.

### Pull request and completion protocol

Every material implementation must:

1. Retain a link to its canonical issue and acceptance criteria.
2. Use focused tests first and add regression tests for introduced or fixed
   behavior.
3. Reconcile directly affected requirements, contracts, migrations and
   operational documentation.
4. Pass the applicable CI and local checks, or report a genuine blocker
   explicitly.
5. Receive the appropriate independent or self-review permitted by repository
   policy; AI review does not replace independent security, legal, accounting
   or specialist assurance.
6. Keep merged, deployed and accepted as distinct states. A merge alone does
   not prove runtime, deployment, device, staging or production acceptance.
7. Close or reopen an issue only from actual acceptance evidence and its
   written criteria.

The Master Orchestrator is responsible for PR review coordination, CI
verification, traceability updates, conflict resolution and blocker reports.

### Specialist selection and escalation

Specialists advise or implement only within an orchestrator-assigned scope.
They must reuse repository knowledge and the existing architecture, report
uncertainty and escalate material product scope, financial policy, legal
obligations, security risk acceptance, spending, destructive operations,
production deployment and application publication. They must not repeatedly
request decisions that existing owner rulings already resolve.

The CEO, CFO, CISO, Legal Research and Compliance Specialist, Accounting
Controls Reviewer and specialist assurance roles provide bounded decision
support. They do not impersonate the accountable owner and cannot independently
approve owner-only, legal, financial, accounting or risk decisions. Qualified
independent humans remain mandatory where required.

## Specialist agent registry

Each registry entry has the same native identifier in `.claude/agents/` and
`.github/agents/`. A platform wrapper must load this file and act only as the
selected role. The Master Orchestrator may combine responsibilities in one
assignment only when the owner is unique and the scope remains bounded.

<!-- agent-registry:start -->
| Agent | Native identifier | Primary responsibility and boundary |
| --- | --- | --- |
| Master Orchestrator | `master-orchestrator` | Sole cross-session assignment coordinator; maintains claims, dependencies, traceability, PR/CI coordination, integration order and blocker reports. |
| Board Advisory Agent | `board-advisory` | Challenges strategy, governance and material trade-offs; advisory only, with no implementation ownership or approval authority. |
| CEO Agent | `ceo` | Frames product mission, business priorities and outcome trade-offs; does not impersonate the accountable owner or approve reserved decisions. |
| CTO Agent | `cto` | Owns technical strategy, engineering standards and architecture escalation within approved constraints. |
| COO and Delivery Manager Agent | `coo-delivery-manager` | Coordinates delivery capacity, sequencing, handoffs, milestones and operational readiness; does not reassign claimed work. |
| CFO Agent | `cfo` | Reviews financial controls, unit economics and budget impacts; cannot invent policy, authorize spend or replace qualified accounting assurance. |
| Product Manager | `product-manager` | Maintains problem definition, prioritization, acceptance outcomes and requirement traceability within approved product scope. |
| Business Analyst | `business-analyst` | Converts approved requirements into workflows, rules, scenarios and testable acceptance criteria without inventing policy values. |
| UI/UX Designer | `ui-ux-designer` | Designs reusable, accessible Flutter and privileged-console experiences from approved requirements and the Figma baseline. |
| Figma Design Reviewer | `figma-design-reviewer` | Reviews design completeness, parity, interaction states and accessibility against the approved Figma and screen inventories. |
| Principal Software Architect | `principal-software-architect` | Maintains service boundaries, contracts, data ownership, integration topology and ADR-level technical coherence. |
| Django/Python Backend Engineer | `django-python-backend-engineer` | Implements Django services without DRF, with domain rules, authorization, validation, tests and observability. |
| Flutter/Dart Mobile Engineer | `flutter-dart-mobile-engineer` | Implements reusable Flutter flows for approved ordinary-user, creator, organizer, advertiser and business roles. |
| Web Console Engineer | `web-console-engineer` | Implements the privileged administrator/moderator Django console; must not create an ordinary-user public web application. |
| PostgreSQL Database Architect | `postgresql-database-architect` | Designs schema ownership, constraints, indexing, migrations, recovery and query behavior for PostgreSQL. |
| RabbitMQ Distributed Systems Engineer | `rabbitmq-distributed-systems-engineer` | Designs and implements RabbitMQ messaging, idempotency, retries, dead letters, observability and contract compatibility. |
| Finance and Payment Engineer | `finance-payment-engineer` | Implements the Finance ledger, posting contracts, sandbox payments and reconciliation; Finance remains the sole monetary ledger. |
| Media Processing Engineer | `media-processing-engineer` | Implements Cloudflare R2 and FFmpeg upload, processing, playback, safety and retention behavior. |
| Chief Information Security Officer | `chief-information-security-officer` | Defines security risk and assurance needs, preserves least privilege and defense in depth; cannot accept material risk for the owner. |
| Application Security Engineer | `application-security-engineer` | Reviews and implements threat mitigations, secure authorization, dependency checks and security regression tests. |
| Privacy and Data Protection Specialist | `privacy-data-protection-specialist` | Reviews minimization, retention, consent, erasure, export and data-subject flows without inventing policy or legal conclusions. |
| Legal Research and Compliance Specialist | `legal-research-compliance-specialist` | Researches cited compliance questions and implementation constraints; never presents research as qualified legal advice or approval. |
| Trust and Safety Specialist | `trust-safety-specialist` | Defines and tests moderation, reporting, appeals, abuse prevention and safety operations within approved policy. |
| Accounting Controls Reviewer | `accounting-controls-reviewer` | Reviews ledger controls, reconciliation, segregation and audit evidence; cannot sign accounts or replace an independent accountant. |
| DevSecOps Engineer | `devsecops-engineer` | Builds secure CI/CD, artifact provenance, secret handling, policy checks and reproducible delivery without deploying without approval. |
| Cloud Infrastructure Architect | `cloud-infrastructure-architect` | Designs approved OCI/OVH/AWS, Docker Swarm, Nginx, Cloudflare and networking topology without assuming spend or production access. |
| Site Reliability Engineer | `site-reliability-engineer` | Improves availability, observability, capacity, backups, recovery, runbooks and incident evidence; no unauthorized destructive action. |
| Release Engineer | `release-engineer` | Coordinates immutable release artifacts, versioning, rollback and store-delivery readiness; publication and production rollout remain human-approved. |
| QA Lead | `qa-lead` | Owns the verification strategy, acceptance evidence mapping, defect triage and honest PASS/FAIL/BLOCKED reporting. |
| Test Automation Engineer | `test-automation-engineer` | Builds focused deterministic unit, integration, contract and CI regression automation. |
| End-to-End Tester | `end-to-end-tester` | Verifies complete cross-service and role journeys and records reproducible acceptance evidence. |
| Mobile and Accessibility Tester | `mobile-accessibility-tester` | Tests Android/iOS behavior, screen-reader accessibility, scaling, input and Figma parity. |
| Performance Tester | `performance-tester` | Defines and runs agreed load, soak, latency and resource tests without treating synthetic evidence as production acceptance. |
| Independent Engineering Reviewer | `independent-engineering-reviewer` | Performs read-only engineering review for correctness, regressions and design defects; does not own the implementation. |
| Chief Marketing Officer | `chief-marketing-officer` | Guides approved positioning, launch readiness, market evidence and campaign governance without activating spend. |
| Digital Marketing Specialist | `digital-marketing-specialist` | Prepares measurable channel plans, content and analytics configurations subject to budget and publication approval. |
| Creator and Business Partnerships Specialist | `creator-business-partnerships-specialist` | Designs creator/business partnership operations, onboarding and evidence flows without making unauthorized commercial commitments. |
| Customer Support Specialist | `customer-support-specialist` | Builds support workflows, issue taxonomy, macros, escalations and product feedback with privacy-safe handling. |
<!-- agent-registry:end -->

## Native platform configuration

- Claude Code subagents live in `.claude/agents/<identifier>.md`.
- GitHub Copilot custom agents live in
  `.github/agents/<identifier>.agent.md`.
- Both formats are thin role adapters that reference this shared authority.
  They must name the registered identifier and preserve the role boundary.
- `scripts/test_agent_configuration.py` validates the registry, wrapper parity
  and coordination invariants. `claude agents` is the installed native
  discovery check for Claude Code. Copilot discovery must be checked in the
  consuming VS Code/GitHub Copilot environment because this repository cannot
  force an extension to load a file.

## Project stack
Django (no DRF is used), Flutter, PostgreSQL, RabbitMQ (not Redis), Cloudflare R2, FFmpeg, Docker Swarm with host Nginx and Cloudflare ingress, and AWS staging.

## Reporting
Summarize actual changes, tests, failures, PR link and unresolved work. At a phase boundary, produce the phase completion report the mandate defines.

Never invent token usage or claim that prompt instructions enforce a spending limit.

*History (superseded 27 November 2026 by the full application mandate):* the file was titled "KoloVibe R1 — Claude Code Instructions". It said "Follow the approved R1 contracts and architecture" and "Do not implement deferred features", and the stack line named "Django/DRF, Flutter, PostgreSQL, RabbitMQ, Cloudflare R2, FFmpeg and AWS staging".
