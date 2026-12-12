"""Image byte fixtures built in code, so no binary or hostile file is committed and no scanner sees a payload.

Every value in POLICY is a test fixture chosen to make cases small and fast. None is an approved limit; the
approved and unset values live only in docs/architecture/PHASE-02_Provisional_Policy.yaml.
"""
import copy
import struct
import zlib

PURPOSES = ("event_image", "ad_creative", "avatar_profile", "business_image")

# Test fixture only (see the module docstring).
POLICY = {
    "max_input_bytes": {purpose: 262144 for purpose in PURPOSES},
    "max_width": 640,
    "max_height": 480,
    "max_decoded_pixels": 200000,
    "max_frames": 1,
    "max_output_bytes": 131072,
    "cpu_budget_seconds": 10,
    "wall_timeout_seconds": 20,
    "memory_limit_bytes": 1073741824,
    "scratch_limit_bytes": 4194304,
    "upload_expiry_seconds": 300,
    "quarantine_retention_hours": 24,
    "derivative_variants": [{"name": "thumb", "max_edge": 32, "format": "jpeg", "quality": 5},
                            {"name": "display", "max_edge": 64, "format": "jpeg", "quality": 4}],
    "metadata_strip_policy": ["EXIF", "GPS", "XMP", "comments"],
    "decoder_allowlist": ["JPEG", "PNG", "WebP"],
    "scanner_policy": {"scanners": ["content_structural_v1"]},
    "additional_fail_closed_settings": {"worker_concurrency": 1, "idempotency_expiry_hours": 24},
    "purposes": {purpose: {"status": "planned", "capability_enabled": True} for purpose in PURPOSES},
    "svg_enabled": False,
    "animated_enabled": False,
}


def policy(**changes):
    value = copy.deepcopy(POLICY)
    value.update(changes)
    return value


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width=80, height=60, *, extra=(), header=None, idat=None, trailing=b""):
    """A decodable RGB PNG, or one whose header claims other dimensions (`header`) over a tiny body."""
    claimed = header or (width, height)
    rows = b"".join(b"\x00" + bytes((x * 13 + y * 7) % 256 for x in range(width * 3)) for y in range(height))
    body = idat if idat is not None else zlib.compress(rows)
    ihdr = struct.pack(">IIBBBBB", claimed[0], claimed[1], 8, 2, 0, 0, 0)
    chunks = [_chunk(b"IHDR", ihdr), *(_chunk(kind, data) for kind, data in extra), _chunk(b"IDAT", body),
              _chunk(b"IEND", b"")]
    return b"\x89PNG\r\n\x1a\n" + b"".join(chunks) + trailing


def _segment(marker, body):
    return bytes((0xFF, marker)) + struct.pack(">H", len(body) + 2) + body


EXIF_WITH_GPS = b"Exif\x00\x00MM\x00\x2a\x00\x00\x00\x08" + b"GPSLatitude=6.3;GPSLongitude=-10.8;Make=Fixture"
XMP = b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>creator=fixture</x:xmpmeta>"
ICC = b"ICC_PROFILE\x00\x01\x01" + b"\x00" * 16


def jpeg_structure(width=16, height=12, *, frames=1, sof=0xC0, components=3, metadata=True, trailing=b""):
    """A structurally complete JPEG (not decodable pixels) for header and stripping tests."""
    parts = [b"\xff\xd8", _segment(0xE0, b"JFIF\x00\x01\x02\x00\x00\x01\x00\x01\x00\x00")]
    if metadata:
        parts += [_segment(0xE1, EXIF_WITH_GPS), _segment(0xE1, XMP), _segment(0xE2, ICC),
                  _segment(0xFE, b"fixture comment")]
    parts.append(_segment(0xDB, b"\x00" + bytes(range(1, 65))))
    for _ in range(frames):
        body = b"\x08" + struct.pack(">HH", height, width) + bytes((components,))
        body += b"".join(bytes((index + 1, 0x11, 0)) for index in range(components))
        parts.append(_segment(sof, body))
    parts.append(_segment(0xC4, b"\x00" + b"\x01" + b"\x00" * 15 + b"\x00"))
    parts.append(_segment(0xDA, b"\x01\x01\x00\x00\x3f\x00"))
    parts.append(b"\x12\x34\xff\x00\x56\xff\xd0\x78")  # entropy data with a stuffed byte and a restart marker
    parts.append(b"\xff\xd9")
    return b"".join(parts) + trailing


def insert_jpeg_metadata(data):
    """Put EXIF with GPS, XMP, ICC and a comment right after the SOI of a real encoder-produced JPEG."""
    assert data[:2] == b"\xff\xd8"
    return (data[:2] + _segment(0xE1, EXIF_WITH_GPS) + _segment(0xE1, XMP) + _segment(0xE2, ICC)
            + _segment(0xFE, b"fixture comment") + data[2:])


def _riff(chunks):
    body = b"WEBP"
    for kind, data in chunks:
        body += kind + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) % 2 else b"")
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _vp8l(width, height):
    bits = (width - 1) | ((height - 1) << 14)
    return b"\x2f" + struct.pack("<I", bits) + b"\x00" * 7


def webp_lossless(width=16, height=12, *, trailing=b""):
    return _riff([(b"VP8L", _vp8l(width, height))]) + trailing


def webp_extended(width=16, height=12, *, animated=False):
    flags = 0x02 if animated else 0x00
    header = bytes((flags, 0, 0, 0)) + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    chunks = [(b"VP8X", header)]
    if animated:
        chunks += [(b"ANIM", b"\x00" * 6), (b"ANMF", b"\x00" * 16 + _vp8l(width, height))]
    else:
        chunks += [(b"EXIF", EXIF_WITH_GPS), (b"VP8L", _vp8l(width, height))]
    return _riff(chunks)


# A local-file header of a ZIP archive, as appended by "image plus archive" polyglots.
ZIP_TAIL = b"PK\x03\x04\x14\x00\x00\x00\x00\x00" + b"\x00" * 16 + b"payload.txt" + b"fixture"
SVG_WITH_SCRIPT = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect/></svg>'
ANIMATED_GIF = b"GIF89a\x01\x00\x01\x00\x00\x00\x00!\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00;"
