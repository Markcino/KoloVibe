"""Header-only inspection of untrusted image bytes, before any decoder sees them (P2-E17 design steps 3 to 5).

Nothing here decodes pixels. The type comes from the file signature and a complete walk of the container structure,
never from the client's MIME type or a name. Width, height, decoded pixels and frame count are read from the header
and enforced here, because a library's own bomb guard only warns at its limit (benchmark finding 2,
docs/evidence/phase2-2026-11-30-image-limits/README.md). The walk is strict: an unknown or truncated structure, a
bad checksum, a second image, an animation or any byte after the end of the image is rejected, which also refuses
the usual polyglots (an archive, script or document appended to or hidden behind a valid image).

Every rejection carries a bounded reason code only; no parser message, offset or byte reaches a caller or a log.
"""
from dataclasses import dataclass
import struct
import zlib

from . import clamav

JPEG, PNG, WEBP = "JPEG", "PNG", "WebP"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PNG_CHUNKS = 100000
MAX_JPEG_SEGMENTS = 100000
# JPEG frame types FFmpeg's mjpeg decoder handles as ordinary images: baseline, extended and progressive Huffman.
JPEG_FRAMES = {0xC0, 0xC1, 0xC2}
JPEG_OTHER_FRAMES = {0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
JPEG_TABLES = {0xC4, 0xCC, 0xDB, 0xDD, 0xFE} | set(range(0xE0, 0xF0))
PNG_KNOWN = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sBIT", b"sRGB", b"cICP",
             b"mDCv", b"cLLi", b"tEXt", b"zTXt", b"iTXt", b"bKGD", b"hIST", b"pHYs", b"sPLT", b"eXIf", b"tIME",
             b"acTL", b"fcTL", b"fdAT"}
PNG_ANIMATION = {b"acTL", b"fcTL", b"fdAT"}
PNG_DEPTHS = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}
WEBP_EXTENDED = {b"ICCP", b"ALPH", b"VP8 ", b"VP8L", b"EXIF", b"XMP "}
# Active or foreign content that has no place anywhere inside a still image, metadata included. Matched without
# case. Every marker is long enough that a chance match inside compressed data is negligible.
ACTIVE_MARKERS = (b"<script", b"<?php", b"<svg", b"<html", b"<!doctype html", b"<iframe", b"javascript:",
                  b"%pdf-1.", b"%pdf-2.")


class Rejected(Exception):
    """The bytes are not an acceptable image; `reason` is a bounded DOC-205 reason code."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ImageInfo:
    kind: str
    width: int
    height: int
    frames: int


def sniff(data):
    """The container type from its signature alone, or Rejected("unsupported_type")."""
    if data[:3] == b"\xff\xd8\xff":
        return JPEG
    if data[:8] == PNG_SIGNATURE:
        return PNG
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return WEBP
    raise Rejected("unsupported_type")


def _jpeg_segments(data):
    """Yield (marker, start, end) for every marker segment up to and including EOI; reject anything else.

    `start` is the offset of the 0xFF of the marker and `end` the offset just past the segment (past the
    entropy-coded data, for a scan). EOI must be the last two bytes of the file.
    """
    if data[:2] != b"\xff\xd8":
        raise Rejected("malformed")
    yield 0xD8, 0, 2
    position, count, length = 2, 0, len(data)
    while True:
        count += 1
        if count > MAX_JPEG_SEGMENTS or position + 2 > length or data[position] != 0xFF:
            raise Rejected("malformed")
        start = position
        while position < length and data[position] == 0xFF:  # fill bytes before a marker
            position += 1
        if position >= length:
            raise Rejected("malformed")
        marker = data[position]
        position += 1
        if marker == 0xD9:
            if position != length:
                raise Rejected("trailing_data")
            yield marker, start, position
            return
        if marker in (0x00, 0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            raise Rejected("malformed")  # no stray, second-SOI or restart marker outside a scan
        if position + 2 > length:
            raise Rejected("malformed")
        size = struct.unpack(">H", data[position:position + 2])[0]
        if size < 2 or position + size > length:
            raise Rejected("malformed")
        end = position + size
        if marker == 0xDA:
            # Entropy-coded data runs to the next marker that is neither a stuffed 0x00 nor a restart marker.
            scan = end
            while True:
                scan = data.find(b"\xff", scan)
                if scan < 0 or scan + 1 >= length:
                    raise Rejected("malformed")
                following = data[scan + 1]
                if following == 0x00 or 0xD0 <= following <= 0xD7 or following == 0xFF:
                    scan += 1 if following == 0xFF else 2
                    continue
                break
            end = scan
        yield marker, start, end
        position = end


def _jpeg(data):
    frame = None
    scans = 0
    for marker, start, end in _jpeg_segments(data):
        if marker in JPEG_OTHER_FRAMES:
            raise Rejected("unsupported_type")  # lossless, arithmetic or hierarchical coding
        if marker in JPEG_FRAMES:
            if frame is not None:
                raise Rejected("frame_limit")
            body = data[start + 4:end]
            if len(body) < 6:
                raise Rejected("malformed")
            height, width = struct.unpack(">HH", body[1:5])
            components = body[5]
            if components not in (1, 3) or len(body) != 6 + 3 * components:
                raise Rejected("unsupported_type")
            frame = (width, height)
        elif marker == 0xDA:
            if frame is None:
                raise Rejected("malformed")
            scans += 1
        elif marker not in JPEG_TABLES and marker not in (0xD8, 0xD9, 0xDD):
            raise Rejected("malformed")
    if frame is None or scans == 0 or 0 in frame:
        raise Rejected("malformed")  # a zero height (DNL) is not accepted either
    return ImageInfo(JPEG, frame[0], frame[1], 1)


def _png(data):
    position, chunks, header, frames, seen_data, ended = 8, 0, None, 1, False, False
    seen_palette, seen_transparency, data_ended, palette_entries = False, False, False, 0
    length = len(data)
    while position < length:
        chunks += 1
        if chunks > MAX_PNG_CHUNKS or position + 12 > length:
            raise Rejected("malformed")
        size = struct.unpack(">I", data[position:position + 4])[0]
        kind = data[position + 4:position + 8]
        end = position + 12 + size
        if size > 0x7FFFFFFF or end > length:
            raise Rejected("malformed")
        body = data[position + 8:position + 8 + size]
        if zlib.crc32(kind + body) != struct.unpack(">I", data[end - 4:end])[0]:
            raise Rejected("malformed")
        if chunks == 1:
            if kind != b"IHDR" or size != 13:
                raise Rejected("malformed")
            width, height, depth, colour, compression, filtering, interlace = struct.unpack(">IIBBBBB", body)
            if (compression != 0 or filtering != 0 or interlace not in (0, 1)
                    or depth not in PNG_DEPTHS.get(colour, ())):
                raise Rejected("malformed")
            header = (width, height)
        elif kind == b"IHDR" or kind not in PNG_KNOWN:
            raise Rejected("malformed")
        if kind == b"acTL":
            if size != 8:
                raise Rejected("malformed")
            frames = max(frames, struct.unpack(">I", body[:4])[0], 2)  # any animation control is animation
        elif kind in PNG_ANIMATION:
            frames = max(frames, 2)
        if kind == b"PLTE":
            if (seen_palette or seen_transparency or seen_data or colour in (0, 4) or size == 0 or size % 3
                    or size > 768 or (colour == 3 and size // 3 > 2 ** depth)):
                raise Rejected("malformed")
            seen_palette = True
            palette_entries = size // 3
        elif kind == b"tRNS":
            valid_size = ((colour == 0 and size == 2) or (colour == 2 and size == 6)
                          or (colour == 3 and seen_palette and 1 <= size <= palette_entries))
            if seen_transparency or seen_data or not valid_size:
                raise Rejected("malformed")
            if colour in (0, 2) and any(int.from_bytes(body[i:i + 2], "big") >= 2 ** depth
                                        for i in range(0, size, 2)):
                raise Rejected("malformed")
            seen_transparency = True
        elif kind == b"IDAT":
            if data_ended or (colour == 3 and not seen_palette):
                raise Rejected("malformed")
            seen_data = True
        elif seen_data:
            data_ended = True
        position = end
        if kind == b"IEND":
            if size != 0:
                raise Rejected("malformed")
            ended = True
            break
    if not ended or not seen_data or header is None:
        raise Rejected("malformed")
    if position != length:
        raise Rejected("trailing_data")
    if 0 in header:
        raise Rejected("malformed")
    return ImageInfo(PNG, header[0], header[1], frames)


def _vp8(body):
    if len(body) < 10 or body[3:6] != b"\x9d\x01\x2a" or body[0] & 0x01:
        raise Rejected("malformed")  # not a key frame
    width, height = struct.unpack("<HH", body[6:10])
    return width & 0x3FFF, height & 0x3FFF


def _vp8l(body):
    if len(body) < 5 or body[0] != 0x2F:
        raise Rejected("malformed")
    bits = struct.unpack("<I", body[1:5])[0]
    if bits >> 29:
        raise Rejected("malformed")  # the version field must be zero
    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1


def _webp(data):
    length = len(data)
    if length < 20:
        raise Rejected("malformed")
    declared = struct.unpack("<I", data[4:8])[0] + 8
    if declared < length:
        raise Rejected("trailing_data")
    if declared != length:
        raise Rejected("malformed")
    chunks, position = [], 12
    while position < length:
        if position + 8 > length:
            raise Rejected("malformed")
        kind = data[position:position + 4]
        size = struct.unpack("<I", data[position + 4:position + 8])[0]
        end = position + 8 + size
        if end > length:
            raise Rejected("malformed")
        chunks.append((kind, data[position + 8:end]))
        position = end + (size & 1)  # chunks are padded to an even size
        if position > length or (size & 1 and data[end:end + 1] != b"\x00"):
            raise Rejected("malformed")
    kinds = [kind for kind, _ in chunks]
    if kinds in ([b"VP8 "], [b"VP8L"]):
        width, height = (_vp8 if kinds[0] == b"VP8 " else _vp8l)(chunks[0][1])
        return ImageInfo(WEBP, width, height, 1)
    if not kinds or kinds[0] != b"VP8X":
        raise Rejected("malformed")
    header = chunks[0][1]
    if len(header) != 10:
        raise Rejected("malformed")
    flags = header[0]
    width = 1 + int.from_bytes(header[4:7], "little")
    height = 1 + int.from_bytes(header[7:10], "little")
    if flags & 0x02 or b"ANIM" in kinds or b"ANMF" in kinds:
        return ImageInfo(WEBP, width, height, 2)
    if any(kind not in WEBP_EXTENDED for kind in kinds[1:]):
        raise Rejected("malformed")
    images = [(kind, body) for kind, body in chunks[1:] if kind in (b"VP8 ", b"VP8L")]
    if len(images) != 1 or (b"ALPH" in kinds and images[0][0] != b"VP8 "):
        raise Rejected("malformed")
    if (_vp8 if images[0][0] == b"VP8 " else _vp8l)(images[0][1]) != (width, height):
        raise Rejected("malformed")
    return ImageInfo(WEBP, width, height, 1)


def inspect(data):
    """The type and header geometry of a complete, structurally valid single image, or Rejected."""
    kind = sniff(data)
    return {JPEG: _jpeg, PNG: _png, WEBP: _webp}[kind](data)


def check_limits(info, policy):
    """Enforce the policy's geometry from the header, before any decode (benchmark finding 2)."""
    if info.frames > policy.max_frames:
        raise Rejected("frame_limit")
    if info.width > policy.max_width or info.height > policy.max_height:
        raise Rejected("dimension_limit")
    if info.width * info.height > policy.max_decoded_pixels:
        raise Rejected("pixel_limit")


def scan(data, scanners):
    """Run every configured scanner; an unknown scanner name or a scanner without a verdict fails closed."""
    for name in scanners:
        if name == "clamav":
            # DEC-P2-27 O7: ClamAV in the sandboxed worker, in addition to the structural screen and re-encoding.
            try:
                clamav.scan_bytes(data)
            except clamav.Infected:
                raise Rejected("scanner_rejected") from None
            except clamav.Unavailable:
                raise Rejected("scanner_unavailable") from None
            continue
        if name != "content_structural_v1":
            raise Rejected("scanner_unavailable")
        # The structural walk in inspect() already refuses trailing data, second images and unknown structures.
        # This adds the active-content markers that could hide inside metadata of an otherwise valid image.
        lowered = data.lower()
        if any(marker in lowered for marker in ACTIVE_MARKERS):
            raise Rejected("scanner_rejected")


def strip_jpeg_metadata(data):
    """A copy of an encoder-produced JPEG keeping only what a decoder needs, or Rejected("output_invalid").

    Every APP1 to APP15 segment (EXIF, GPS, XMP, ICC, maker notes, MPF) and every comment is dropped; APP0 survives
    only as a plain JFIF header. The result is inspected again before it is returned.
    """
    try:
        kept = []
        for marker, start, end in _jpeg_segments(data):
            if marker == 0xFE or 0xE1 <= marker <= 0xEF:
                continue
            if marker == 0xE0 and data[start + 4:start + 9] != b"JFIF\x00":
                continue
            kept.append(data[start:end])
        clean = b"".join(kept)
        info = _jpeg(clean)
    except Rejected:
        raise Rejected("output_invalid") from None
    if metadata_markers(clean):
        raise Rejected("output_invalid")
    return clean, info


def metadata_markers(data):
    """The metadata segment markers still present in a JPEG (APP1 to APP15 and COM); used to verify stripping."""
    return [marker for marker, _, _ in _jpeg_segments(data) if marker == 0xFE or 0xE1 <= marker <= 0xEF]
