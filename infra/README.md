# Infrastructure

Infrastructure configuration for KoloVibe's private service network and reverse-proxy boundary: Docker Swarm, host Nginx, Cloudflare ingress, PostgreSQL and RabbitMQ (not Redis).

- **Staging** runs on AWS: `swarm/staging-aws.yml`, described in the [AWS staging as-built record](../docs/architecture/R1_AWS_Staging_As_Built_2026-11-23.md) and the [AWS staging deployment record](../docs/operations/AWS_Staging_Deployment_Verification_2026-11-10.md). The as-built record is a historical snapshot until staging is re-verified.
- **Legacy:** `swarm/staging.yml` is the earlier Oracle stack. It is kept only as a reference for shared configuration and is not a deployment target. The Oracle VM records were removed on 20 December 2026 and are in Git history at `b8d2fd9`.

Production (OVHcloud Option B, DEC-P2-20) has its own prepared, not-proven artifacts in [production/](production/README.md), with the [deploy and rollback runbook](../docs/operations/Production_Deploy_and_Rollback_Runbook.md). They are not deployed and nothing here makes production go-live ready.
