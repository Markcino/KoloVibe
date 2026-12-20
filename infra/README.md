# Infrastructure

> **Superseded in part (19 December 2026).** The Oracle VM1 and VM2 description below is historical. Staging runs on AWS (`swarm/staging-aws.yml`; [AWS as-built record](../docs/architecture/R1_AWS_Staging_As_Built_2026-11-23.md)). The production candidate is OVHcloud Option B under DEC-P2-20 ([production design candidate](../docs/architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md)). `swarm/staging.yml` is the legacy Oracle stack ([archive register](../docs/archive/ARCHIVE_REGISTER.md)).

Infrastructure configurations will support KoloVibe's private service network and dedicated reverse-proxy boundary.

The 2026-11-01 ADR-003 implementation amendment records Nginx installed as a host service on Oracle VM1 alongside the single Swarm manager, outside Swarm, with VM2 as worker. This supersedes the dedicated-third-VM assumption for the pilot and does not provide high availability. The owner reports Cloudflare Tunnel hostnames `api.cabetechs.shop` (API) and `kolovibe.cabetechs.shop` (application). Actual Tunnel ingress, Nginx virtual hosts, origin authentication, encrypted gateway transport, certificate responsibility, network isolation, secrets, capacity and recovery still require verification. RabbitMQ DHI with Celery is the broker; Redis is not the current KoloVibe broker.

The [AWS staging deployment record](../docs/operations/AWS_Staging_Deployment_Verification_2026-11-10.md) describes the separately operated AWS Swarm stack and its verification. This directory contains the Oracle deployment candidate and shared configuration.

Production (OVHcloud Option B, DEC-P2-20) has its own prepared, not-proven artifacts in [production/](production/README.md), with the [deploy and rollback runbook](../docs/operations/Production_Deploy_and_Rollback_Runbook.md). They are not deployed and nothing here makes production go-live ready.
