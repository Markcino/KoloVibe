"""The shared image policy (P2-E17, DEC-P2-17, DEC-P2-24 O-E17-1 to O-E17-3), read from a reviewed file only.

The file (`KOLOVIBE_CONTENT_IMAGE_POLICY_FILE`, loaded into settings.CONTENT_IMAGE_POLICY) holds the `shared_images`
block of docs/architecture/PHASE-02_Provisional_Policy.yaml as JSON: the 16 canonical keys, the per-purpose
capability flags and `additional_fail_closed_settings.worker_concurrency`. Nothing here supplies a value. An absent
file, a null key, a malformed value or a closed purpose flag raises PolicyUnavailable, and the caller answers
503 policy_unavailable (DOC-205 "missing policy 503") or leaves the work untouched. The bounds below are what this
implementation or the file formats can honour (a JPEG dimension is 16 bits; SigV4 URLs live at most seven days);
they are not policy limits, and a value inside them is still only what the reviewed file says.
"""
from dataclasses import dataclass
import hashlib
import json
import re

from django.conf import settings

# Purpose -> the domain whose authorization interface decides who may edit the subject (DOC-205
# x-shared-image-pipeline.purpose_authority). DEC-P2-27 O7 assigns the avatar to Identity; like the others it stays
# closed until that domain registers its interface.
PURPOSE_OWNERS = {
    "event_image": "events",
    "ad_creative": "advertising",
    "business_image": "business",
    "avatar_profile": "identity",
}
PURPOSES = tuple(PURPOSE_OWNERS)
CONTENT_TYPES = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP"}
DECODERS = frozenset(CONTENT_TYPES.values())
REQUIRED_STRIP_TOKENS = frozenset({"EXIF", "GPS", "XMP", "comments"})
STRIP_TOKENS = REQUIRED_STRIP_TOKENS | {"ICC"}
# The scanners this code implements. `content_structural_v1` is the strict structural screen in
# image_inspection.scan(); it is not an antivirus engine. `clamav` is ClamAV reached through the worker's local clamd
# socket (DEC-P2-27 O7), in addition to the structural screen and re-encoding.
SCANNERS = frozenset({"content_structural_v1", "clamav"})
# DEC-P2-27 O7: the approved policy needs both; ClamAV is never the only screen.
REQUIRED_SCANNERS = frozenset({"content_structural_v1"})
DERIVATIVE_FORMATS = frozenset({"jpeg"})  # the media image carries the mjpeg encoder only
KEYS = ("max_input_bytes", "max_width", "max_height", "max_decoded_pixels", "max_frames", "max_output_bytes",
        "cpu_budget_seconds", "wall_timeout_seconds", "memory_limit_bytes", "scratch_limit_bytes",
        "upload_expiry_seconds", "quarantine_retention_hours", "derivative_variants", "metadata_strip_policy",
        "decoder_allowlist", "scanner_policy")
MAX_DIMENSION = 65535
MAX_BYTES = 1 << 40
MAX_SECONDS = 3600
SIGV4_MAX_SECONDS = 604800
MAX_VARIANTS = 8
MAX_CONCURRENCY = 64
NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")


class PolicyUnavailable(Exception):
    """The named setting is absent, null or malformed; the dependent operation fails closed."""

    def __init__(self, key):
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class Variant:
    name: str
    max_edge: int
    format: str
    quality: int


@dataclass(frozen=True)
class Policy:
    max_input_bytes: dict
    max_width: int
    max_height: int
    max_decoded_pixels: int
    max_frames: int
    max_output_bytes: int
    cpu_budget_seconds: int
    wall_timeout_seconds: int
    memory_limit_bytes: int
    scratch_limit_bytes: int
    upload_expiry_seconds: int
    quarantine_retention_hours: int
    derivative_variants: tuple
    metadata_strip_policy: frozenset
    decoder_allowlist: frozenset
    scanners: tuple
    worker_concurrency: int
    idempotency_expiry_hours: int
    enabled_purposes: frozenset
    digest: str


def _int(raw, key, upper, lower=1):
    if type(raw) is not int or not lower <= raw <= upper:
        raise PolicyUnavailable(key)
    return raw


def _tokens(raw, key, allowed):
    if (not isinstance(raw, list) or not raw or any(not isinstance(item, str) for item in raw)
            or len(set(raw)) != len(raw) or not set(raw) <= allowed):
        raise PolicyUnavailable(key)
    return frozenset(raw)


def _variants(raw, edge_limit):
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_VARIANTS:
        raise PolicyUnavailable("derivative_variants")
    variants = []
    for item in raw:
        if (not isinstance(item, dict) or set(item) != {"name", "max_edge", "format", "quality"}
                or not isinstance(item["name"], str) or not NAME.fullmatch(item["name"])
                or not isinstance(item["format"], str)
                or item["format"] not in DERIVATIVE_FORMATS):
            raise PolicyUnavailable("derivative_variants")
        variants.append(Variant(item["name"], _int(item["max_edge"], "derivative_variants", edge_limit),
                                item["format"], _int(item["quality"], "derivative_variants", 31, 2)))
    if len({variant.name for variant in variants}) != len(variants):
        raise PolicyUnavailable("derivative_variants")
    return tuple(variants)


def _scanners(raw):
    """Every named scanner runs, in a fixed order: the structural screen first, then ClamAV."""
    names = _tokens(raw, "scanner_policy", SCANNERS)
    if not REQUIRED_SCANNERS <= names:
        raise PolicyUnavailable("scanner_policy")
    return tuple(sorted(names, key=("content_structural_v1", "clamav").index))


def _purposes(raw):
    if not isinstance(raw, dict) or set(raw) != set(PURPOSES):
        raise PolicyUnavailable("purposes")
    enabled = set()
    for purpose, entry in raw.items():
        if not isinstance(entry, dict) or type(entry.get("capability_enabled")) is not bool:
            raise PolicyUnavailable("purposes")
        if entry["capability_enabled"]:
            enabled.add(purpose)
    return frozenset(enabled)


def purpose_enabled(purpose):
    """The closed capability flag alone, read without validating the rest (DEC-P2-24: every purpose starts closed)."""
    raw = settings.CONTENT_IMAGE_POLICY
    try:
        return raw["purposes"][purpose]["capability_enabled"] is True
    except (KeyError, TypeError):
        return False


def load():
    """The complete validated policy, or PolicyUnavailable naming the first unusable key.

    Every key is required, including those only the worker uses: accepting an upload that can never be processed
    would hold bytes in quarantine for nothing, so a gap anywhere closes the whole pipeline.
    """
    raw = settings.CONTENT_IMAGE_POLICY
    if not isinstance(raw, dict):
        raise PolicyUnavailable("shared_images")
    for key in KEYS:
        if raw.get(key) is None:
            raise PolicyUnavailable(key)
    if raw.get("svg_enabled", False) is not False or raw.get("animated_enabled", False) is not False:
        raise PolicyUnavailable("svg_enabled" if raw.get("svg_enabled", False) is not False else "animated_enabled")
    sizes = raw["max_input_bytes"]
    if not isinstance(sizes, dict) or set(sizes) != set(PURPOSES):
        raise PolicyUnavailable("max_input_bytes")
    max_input = {purpose: _int(sizes[purpose], "max_input_bytes", MAX_BYTES) for purpose in PURPOSES}
    width = _int(raw["max_width"], "max_width", MAX_DIMENSION)
    height = _int(raw["max_height"], "max_height", MAX_DIMENSION)
    # Only single-frame input is implemented; more frames needs a later reviewed policy and code (design step 3).
    frames = _int(raw["max_frames"], "max_frames", 1)
    scanner = raw["scanner_policy"]
    if not isinstance(scanner, dict) or set(scanner) != {"scanners"}:
        raise PolicyUnavailable("scanner_policy")
    extra = raw.get("additional_fail_closed_settings")
    concurrency = extra.get("worker_concurrency") if isinstance(extra, dict) else None
    if concurrency is None:
        raise PolicyUnavailable("worker_concurrency")
    idempotency = extra.get("idempotency_expiry_hours")
    if idempotency is None:
        raise PolicyUnavailable("idempotency_expiry_hours")
    strip_policy = _tokens(raw["metadata_strip_policy"], "metadata_strip_policy", STRIP_TOKENS)
    if not REQUIRED_STRIP_TOKENS <= strip_policy:
        raise PolicyUnavailable("metadata_strip_policy")
    policy = {
        "max_input_bytes": max_input,
        "max_width": width,
        "max_height": height,
        "max_decoded_pixels": _int(raw["max_decoded_pixels"], "max_decoded_pixels", width * height),
        "max_frames": frames,
        "max_output_bytes": _int(raw["max_output_bytes"], "max_output_bytes", MAX_BYTES),
        "cpu_budget_seconds": _int(raw["cpu_budget_seconds"], "cpu_budget_seconds", MAX_SECONDS),
        "wall_timeout_seconds": _int(raw["wall_timeout_seconds"], "wall_timeout_seconds", MAX_SECONDS),
        "memory_limit_bytes": _int(raw["memory_limit_bytes"], "memory_limit_bytes", MAX_BYTES),
        "scratch_limit_bytes": _int(raw["scratch_limit_bytes"], "scratch_limit_bytes", MAX_BYTES),
        "upload_expiry_seconds": _int(raw["upload_expiry_seconds"], "upload_expiry_seconds", SIGV4_MAX_SECONDS),
        "quarantine_retention_hours": _int(raw["quarantine_retention_hours"], "quarantine_retention_hours",
                                           24 * 366 * 10),
        "derivative_variants": _variants(raw["derivative_variants"], min(width, height)),
        "metadata_strip_policy": strip_policy,
        "decoder_allowlist": _tokens(raw["decoder_allowlist"], "decoder_allowlist", DECODERS),
        "scanners": _scanners(scanner["scanners"]),
        "worker_concurrency": _int(concurrency, "worker_concurrency", MAX_CONCURRENCY),
        "idempotency_expiry_hours": _int(idempotency, "idempotency_expiry_hours", 24 * 30),
        "enabled_purposes": _purposes(raw.get("purposes")),
    }
    canonical = {key: sorted(value) if isinstance(value, frozenset) else value for key, value in policy.items()}
    canonical["derivative_variants"] = [variant.__dict__ for variant in policy["derivative_variants"]]
    digest = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return Policy(**policy, digest=digest)


def for_purpose(purpose):
    """The policy for an open purpose. The flag is checked first so a closed purpose reports itself."""
    if purpose not in PURPOSE_OWNERS:
        raise ValueError("Unknown image purpose")
    if not purpose_enabled(purpose):
        raise PolicyUnavailable("purposes")
    policy = load()
    if purpose not in policy.enabled_purposes:
        raise PolicyUnavailable("purposes")
    return policy
