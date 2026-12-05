# Engineering standards

KoloVibe is developed by Mark Allen Gbalazeh (@Markcino), the sole developer, with AI assistance. The mobile application is backed by independently owned services. Mark records owner self-review against functionality, security and release-readiness criteria; AI assistance does not constitute independent security assurance.

## Pull requests and code ownership

- Changes to application behavior and services require a pull request and documented owner self-review.
- Protect the default branch and require relevant CI checks before merging.
- Record architecture-impacting decisions and review changes to API contracts.
- Keep credentials and personal data out of commits, issue descriptions and logs.

## Application delivery requirements

- Reproducible builds and pinned development toolchains.
- Automated checks for Dart, Python and API contracts.
- Database ownership enforced by separate database roles.
- Authenticated and authorized service communication.
- Documented migrations, rollback and backup restoration.
- Redacted structured logs, trace IDs and operational alerts.
- Security scanning of dependencies, images and source code.
- Access-controlled environment configuration and deployment credentials.

## Release review

The following are engineering release requirements, **not assertions that they have passed**:

- [ ] Flutter native builds, static analysis, widget and device checks.
- [ ] Independent service builds and contract verification.
- [ ] Database permission isolation and migration verification.
- [ ] Service authentication and least-privilege authorization.
- [ ] Idempotent event delivery and audited non-cash points ledger.
- [ ] Protected edge-to-service networking and safe proxy headers.
- [ ] Observability, backup restoration and rollback exercises.
- [ ] Security assessment and authorized deployment approval.

There is no production deployment or security certification implied by the repository layout.

## Repository protection

Protect `main` through the active default-branch repository ruleset with
required pull requests, documented owner self-review, administrator
enforcement, resolved conversations and strict/up-to-date CI. For the
sole-developer workflow, require zero approving reviews and disable mandatory
code-owner, latest-push, and unattributed-change extra approvals. Require exactly the 16 pull-request
contexts listed in the [canonical ruleset payload](../.github/branch-protection/main.json):
Django services, Flutter, security/SBOM, osv-scan, disposable RabbitMQ broker,
shared/media/web image build and scans, and all eight service image scans.
Keep bypass actors empty and preserve deletion/non-fast-forward protections.
The JSON is policy-as-code, not proof of effective server-side enforcement;
verify the active ruleset and branch-rule readback as documented in
[FND-01](FND-01_repository_governance.md).

Follow [FND-01 governance provenance](engineering/FND-01_repository_governance.md). FND-01 is owner-declared complete on 1 November 2026; that declaration is distinct from independently verified effective settings. Appointing another developer or reviewer is not required for this development workflow. No new independent branch-protection claim is made by the declaration.
