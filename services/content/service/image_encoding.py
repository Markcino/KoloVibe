"""Sanitized image derivatives with the media worker's FFmpeg (P2-E17 design steps 3 and 5).

The same isolation as service/media_encoding.py (no shell, fixed PATH and locale, file and pipe protocols only, one
thread, no metadata copied), with the policy's own limits applied to the child process: CPU seconds, address
space, the largest file it may write, the wall-clock timeout, the largest single allocation and the decoder's
pixel ceiling. A limit the platform cannot apply stops the run (EncoderUnavailable): it is never skipped. The
input format is forced from the inspected signature, so FFmpeg never probes for a different demuxer.
"""
import resource
import subprocess

from .image_inspection import JPEG, PNG, WEBP
from .media_encoding import SAFE_ENV, EncoderUnavailable, InvalidMedia

DEMUXERS = {JPEG: "jpeg_pipe", PNG: "png_pipe", WEBP: "webp_pipe"}
VERSION_TIMEOUT = 15


class RenderTimeout(InvalidMedia):
    pass


def _limits(policy, output_limit):
    """The child-side limits; runs between fork and exec, so it may only raise to abort the start."""
    cpu, memory = policy.cpu_budget_seconds, policy.memory_limit_bytes

    def apply():
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit, output_limit))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return apply


def _run(args, policy, output_limit):
    try:
        subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       env=SAFE_ENV, check=True, timeout=policy.wall_timeout_seconds,
                       preexec_fn=_limits(policy, output_limit))
    except subprocess.TimeoutExpired:
        raise RenderTimeout from None
    except subprocess.CalledProcessError:
        raise InvalidMedia from None
    except (OSError, subprocess.SubprocessError):
        # SubprocessError here means a limit could not be applied before exec: never run without it.
        raise EncoderUnavailable from None


def render(source, kind, variant, destination, policy, *, output_limit):
    """Decode one still image and write one re-encoded JPEG no larger than `variant.max_edge` on either side."""
    if kind not in DEMUXERS or variant.format != "jpeg":
        raise InvalidMedia
    if type(output_limit) is not int or not 1 <= output_limit <= min(policy.max_output_bytes,
                                                                    policy.scratch_limit_bytes):
        raise ValueError("Invalid image output limit")
    edge = int(variant.max_edge)
    _run([
        "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-max_alloc", str(policy.memory_limit_bytes),
        "-filter_threads", "1", "-protocol_whitelist", "file,pipe", "-f", DEMUXERS[kind],
        "-max_pixels", str(policy.max_decoded_pixels), "-threads", "1", "-i", str(source),
        "-map", "0:v:0", "-frames:v", "1", "-an", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
        "-vf", rf"scale=w=min({edge}\,iw):h=min({edge}\,ih):force_original_aspect_ratio=decrease",
        "-c:v", "mjpeg", "-q:v", str(int(variant.quality)), "-threads", "1",
        "-fs", str(output_limit), "-f", "image2", str(destination),
    ], policy, output_limit)
    if not destination.is_file() or not 0 < destination.stat().st_size <= output_limit:
        raise InvalidMedia


def decoder_version(policy):
    """`ffmpeg <version>` from the binary itself, recorded with every derivative (design step 5)."""
    try:
        result = subprocess.run(["ffmpeg", "-hide_banner", "-version"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=SAFE_ENV, check=True,
                                timeout=min(VERSION_TIMEOUT, policy.wall_timeout_seconds))
    except (OSError, subprocess.SubprocessError):
        raise EncoderUnavailable from None
    words = result.stdout[:200].decode("ascii", "replace").split()
    if len(words) < 3 or words[:2] != ["ffmpeg", "version"]:
        raise EncoderUnavailable
    return ("ffmpeg " + words[2])[:64]
