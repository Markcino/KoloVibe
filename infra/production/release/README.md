# Production release manifest (`kolovibe.release-manifest/v1`)

The only deployment input for image digests. `scripts/ops/production_release_manifest.py` drafts, validates and
exports it. Every image is pinned by `@sha256` digest (tags, including `:latest`, are refused), and the manifest also
pins the git revision, the newest migration per service and the SHA-256 of the stack files and broker definitions
template it was validated against, so a manifest cannot be replayed against a different stack.

Fields: `format`, `release_id`, `previous_release_id` (the rollback target), `revision`, `created_at`, `images`
(`services`, `media_worker`, `web`, `rabbitmq`, `edge_bridge`, `r2_proxy`), `migration_heads`, `files_sha256`.
[`example-release-manifest.json`](example-release-manifest.json) shows the shape with fake digests; it is not a release.

Commit each real manifest under `docs/operations/releases/` through a reviewed PR. Build provenance
(`gh attestation verify` on every digest) is audit OPS-26 and is not in CI yet, so today the manifest's integrity rests
on review and the CI `published-image-<sha>` artifact.
