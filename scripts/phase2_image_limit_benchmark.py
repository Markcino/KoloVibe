"""Phase 2 benchmark of the provisional shared-image limits (DEC-P2-17 section 5).

Reference only: it validates the owner's provisional engineering limits against a malformed-image corpus with
Pillow as the reference decoder, in a child process per case with a hard memory cap and the 15-second decoder
timeout. It is not the Content pipeline, it is not run by CI (Pillow is not a project dependency), and its numbers
describe the machine it ran on, not staging.

    python scripts/phase2_image_limit_benchmark.py OUTPUT.json
"""
import io
import json
import multiprocessing as mp
import os
import platform
import resource
import struct
import sys
import time
import zlib

from PIL import Image, ImageFile, features

LIMITS = {
    "max_input_bytes": {"avatar": 5 * 1024 * 1024, "business_event": 10 * 1024 * 1024, "ad_creative": 10 * 1024 * 1024},
    "max_decoded_pixels": 25_000_000,
    "max_dimension": 8192,
    "formats": {"JPEG", "PNG", "WEBP"},
    "max_frames": 1,
    "decoder_timeout_seconds": 15,
}
MEMORY_CAP_BYTES = 1024 * 1024 * 1024  # per-case worker cap for the benchmark, not a proposed production value
SIGNATURES = {b"\xff\xd8\xff": "JPEG", b"\x89PNG\r\n\x1a\n": "PNG"}


def sniff(data):
    for magic, kind in SIGNATURES.items():
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def validate_and_sanitize(data, purpose):
    """Reference order: size, signature, header-only dimensions, frames, then a bounded decode and re-encode."""
    if len(data) > LIMITS["max_input_bytes"][purpose]:
        return "reject:input_too_large", None
    kind = sniff(data)
    if kind is None:
        return "reject:unsupported_signature", None
    Image.MAX_IMAGE_PIXELS = LIMITS["max_decoded_pixels"]
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != kind or image.format not in LIMITS["formats"]:
                return "reject:format_mismatch", None
            width, height = image.size
            if max(width, height) > LIMITS["max_dimension"]:
                return "reject:dimension", None
            if width * height > LIMITS["max_decoded_pixels"]:
                return "reject:pixels", None
            if getattr(image, "n_frames", 1) > LIMITS["max_frames"]:
                return "reject:animated", None
            image.load()
            clean = Image.new(image.mode if image.mode in ("RGB", "RGBA", "L") else "RGB", image.size)
            clean.paste(image.convert(clean.mode))
            out = io.BytesIO()
            clean.save(out, format="WEBP", quality=85)  # new container: no EXIF, GPS, XMP, ICC or comments
            return "accept", out.getvalue()
    except Image.DecompressionBombError:
        return "reject:pixels", None
    except (OSError, SyntaxError, ValueError, struct.error, EOFError):
        return "reject:malformed", None


def _worker(data, purpose, queue):
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_CAP_BYTES, MEMORY_CAP_BYTES))
    start = time.perf_counter()
    try:
        verdict, output = validate_and_sanitize(data, purpose)
    except MemoryError:
        verdict, output = "reject:memory_cap", None
    elapsed = time.perf_counter() - start
    stripped = None
    if output is not None:
        with Image.open(io.BytesIO(output)) as check:
            stripped = not (check.info.get("exif") or check.info.get("xmp") or check.getexif())
    queue.put({"verdict": verdict, "seconds": round(elapsed, 3),
               "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
               "metadata_stripped": stripped})


def run_case(name, data, purpose, expected):
    queue = mp.Queue()
    proc = mp.Process(target=_worker, args=(data, purpose, queue))
    proc.start()
    proc.join(LIMITS["decoder_timeout_seconds"])
    if proc.is_alive():
        proc.kill()
        proc.join()
        result = {"verdict": "reject:timeout", "seconds": LIMITS["decoder_timeout_seconds"]}
    elif proc.exitcode != 0:
        result = {"verdict": f"reject:worker_exit_{proc.exitcode}"}
    else:
        result = queue.get()
    result.update({"case": name, "purpose": purpose, "input_bytes": len(data), "expected": expected,
                   "pass": result["verdict"].startswith(expected)})
    return result


def encode(image, fmt, **kw):
    out = io.BytesIO()
    image.save(out, format=fmt, **kw)
    return out.getvalue()


def png_header_only(width, height):
    """A tiny PNG whose header claims a huge canvas (decompression-bomb style)."""
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" * 1024)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def corpus():
    photo = Image.radial_gradient("L").resize((4000, 3000)).convert("RGB")
    exif = Image.Exif()
    exif[0x010F] = "TestCamera"
    exif[0x8825] = {1: "N", 2: (6.0, 18.0, 0.0)}  # GPS IFD
    big = Image.radial_gradient("L").resize((5000, 5000)).convert("RGB")  # exactly 25 MP
    over = Image.new("RGB", (5001, 5000))
    wide = Image.new("RGB", (8193, 10))
    jpeg = encode(photo, "JPEG", quality=90, exif=exif)
    frames = [Image.new("RGB", (64, 64), c) for c in ("red", "blue")]
    return [
        ("jpeg_12mp_with_exif_gps", jpeg, "business_event", "accept"),
        ("png_25mp_at_limit", encode(big, "PNG", compress_level=1), "business_event", "accept"),
        ("webp_12mp", encode(photo, "WEBP", quality=80), "ad_creative", "accept"),
        ("avatar_over_5mb", os.urandom(16) + b"\x00" * (5 * 1024 * 1024), "avatar", "reject:input_too_large"),
        ("pixels_over_limit", encode(over, "PNG", compress_level=9), "business_event", "reject:pixels"),
        ("dimension_over_8192", encode(wide, "PNG"), "business_event", "reject:dimension"),
        ("png_bomb_header_65535x65535", png_header_only(65535, 65535), "business_event", "reject"),
        ("truncated_jpeg", jpeg[: len(jpeg) // 3], "business_event", "reject:malformed"),
        ("svg_active_content", b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "avatar",
         "reject:unsupported_signature"),
        ("gif_animated", encode(frames[0], "GIF", save_all=True, append_images=frames[1:]), "avatar",
         "reject:unsupported_signature"),
        ("webp_animated", encode(frames[0], "WEBP", save_all=True, append_images=frames[1:]), "avatar",
         "reject:animated"),
        ("png_named_as_jpeg_polyglot", b"\xff\xd8\xff" + encode(frames[0], "PNG"), "avatar", "reject"),
        ("random_bytes", os.urandom(4096), "avatar", "reject:unsupported_signature"),
    ]


def main(path):
    results = [run_case(*case) for case in corpus()]
    report = {
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": {"python": platform.python_version(), "pillow": Image.__version__,
                    "webp": features.check("webp"), "cpus": os.cpu_count(), "platform": platform.platform()},
        "limits": {**LIMITS, "formats": sorted(LIMITS["formats"])},
        "benchmark_memory_cap_bytes": MEMORY_CAP_BYTES,
        "results": results,
        "all_pass": all(r["pass"] for r in results),
    }
    with open(path, "w") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps({"all_pass": report["all_pass"],
                      "failed": [r["case"] for r in results if not r["pass"]]}))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
