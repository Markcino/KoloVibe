"""Production release manifest: the ONLY deployment input for image digests. PREPARED, NOT PROVEN.

A manifest ties one release together (audit OPS-23): the git revision, every image by immutable digest, the
migration heads per service, and the hashes of the stack files and broker definitions template it was validated
against. The deploy runbook refuses a manifest that does not validate, and exports the image inputs only from it.

    python3 scripts/ops/production_release_manifest.py validate release.json
    python3 scripts/ops/production_release_manifest.py env release.json      # KEY=VALUE lines for the image inputs
    python3 scripts/ops/production_release_manifest.py draft --revision <sha> --release-id <id> \
        --services <digest ref> --media-worker <ref> --web <ref> --rabbitmq <ref> --edge-bridge <ref> --r2-proxy <ref>

Signing: the manifest is committed through a reviewed PR under docs/operations/releases/ and its digests must also be
verified with `gh attestation verify` once build provenance exists (audit OPS-26, not yet in CI).
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
FORMAT = "kolovibe.release-manifest/v1"
# manifest image key -> (stack input name, required repository pattern)
IMAGES = {
    "services": ("KOLOVIBE_IMAGE", r"ghcr\.io/markcino/kolovibe/services"),
    "media_worker": ("KOLOVIBE_MEDIA_IMAGE", r"ghcr\.io/markcino/kolovibe/media-worker"),
    "web": ("KOLOVIBE_WEB_IMAGE", r"ghcr\.io/markcino/kolovibe/web"),
    "rabbitmq": ("RABBITMQ_IMAGE", r"dhi\.io/rabbitmq"),
    "edge_bridge": ("EDGE_BRIDGE_IMAGE", r"[a-z0-9.-]+(/[a-z0-9._-]+)*/haproxy|haproxy"),
    "r2_proxy": ("R2_PROXY_IMAGE", r"[a-z0-9.-]+(/[a-z0-9._-]+)*/squid|squid"),
}
DIGEST = r"@sha256:[0-9a-f]{64}"
HASHED_FILES = ("infra/production/stack/production.yml", "infra/production/stack/migrations.yml",
                "infra/production/stack/data-relay.yml", "infra/production/rabbitmq/definitions.template.json")
MIGRATION_SERVICES = ("identity", "audit", "creators", "content", "moderation", "business", "engagement", "points",
                      "finance", "events", "advertising", "web")
# The console (D-02) keeps its migrations in its own app; every service keeps them in service/migrations.
MIGRATION_DIRECTORIES = {"web": "apps/web_django/web/migrations"}


def sha256(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def migration_heads():
    heads = {}
    for service in MIGRATION_SERVICES:
        directory = ROOT / MIGRATION_DIRECTORIES.get(service, f"services/{service}/service/migrations")
        names = sorted(p.stem for p in directory.glob("[0-9][0-9][0-9][0-9]_*.py"))
        heads[service] = names[-1] if names else None
    return heads


def validate(manifest, *, check_files=True):
    if manifest.get("format") != FORMAT:
        raise ValueError("Unknown manifest format")
    if not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("revision", ""))):
        raise ValueError("revision must be a full 40-character git SHA")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", str(manifest.get("release_id", ""))):
        raise ValueError("release_id is missing or malformed")
    previous = manifest.get("previous_release_id")
    if previous is not None and not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", str(previous)):
        raise ValueError("previous_release_id is malformed")
    images = manifest.get("images", {})
    if set(images) != set(IMAGES):
        raise ValueError("images must name exactly: " + ", ".join(sorted(IMAGES)))
    for key, (_, repository) in IMAGES.items():
        if not re.fullmatch("(?:%s)%s" % (repository, DIGEST), str(images[key])):
            raise ValueError(f"images.{key} must be {repository}@sha256:<64 hex> (tags such as :latest are refused)")
    if images["services"].split("@")[1] == images["media_worker"].split("@")[1]:
        raise ValueError("The media-worker image must be a different digest from the shared services image")
    heads = manifest.get("migration_heads", {})
    if set(heads) != set(MIGRATION_SERVICES):
        raise ValueError("migration_heads must name every service with migrations")
    if check_files:
        if heads != migration_heads():
            raise ValueError("migration_heads do not match the migrations in this checkout")
        expected = {path: sha256(path) for path in HASHED_FILES}
        if manifest.get("files_sha256") != expected:
            raise ValueError("files_sha256 do not match this checkout: validate the stack again and redraft")
    return manifest


def environment(manifest):
    validate(manifest)
    return {IMAGES[key][0]: value for key, value in manifest["images"].items()}


def draft(revision, release_id, images, previous=None):
    manifest = {"format": FORMAT, "release_id": release_id, "previous_release_id": previous, "revision": revision,
                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "images": images, "migration_heads": migration_heads(),
                "files_sha256": {path: sha256(path) for path in HASHED_FILES}}
    return validate(manifest)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "env"):
        sub.add_parser(name).add_argument("manifest")
    d = sub.add_parser("draft")
    d.add_argument("--revision", required=True)
    d.add_argument("--release-id", required=True)
    d.add_argument("--previous-release-id")
    for key in IMAGES:
        d.add_argument("--" + key.replace("_", "-"), required=True, dest=key)
    args = parser.parse_args(argv)
    try:
        if args.command == "draft":
            images = {key: getattr(args, key) for key in IMAGES}
            json.dump(draft(args.revision, args.release_id, images, args.previous_release_id), sys.stdout,
                      indent=2, sort_keys=True)
            sys.stdout.write("\n")
            return 0
        manifest = json.loads(Path(args.manifest).read_text())
        if args.command == "validate":
            validate(manifest)
            print("release manifest valid:", manifest["release_id"])
        else:
            for key, value in environment(manifest).items():
                print(f"{key}={value}")
        return 0
    except ValueError as error:
        print("manifest refused: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
