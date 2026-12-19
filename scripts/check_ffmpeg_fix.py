#!/usr/bin/env python3
"""SEC-04: detect when a fix for the DEC-P2-31 FFmpeg findings exists, and prepare the media-image change.

The media worker's FFmpeg is a minimal upstream build packaged locally as apk `ffmpeg` at the upstream version
(infra/docker/ffmpeg/APKBUILD), so a fix arrives as an upstream FFmpeg point release (a `n<major>.<minor>.<patch>`
tag newer than the pinned pkgver). Alpine's own aports record which version fixes which CVE in the `secfixes`
block of community/ffmpeg/APKBUILD; a listed CVE is evidence of the fixed version.

    check (network; the scheduled CI job runs this):
        python3 scripts/check_ffmpeg_fix.py
    check offline (tests):
        python3 scripts/check_ffmpeg_fix.py --tags-file tags.txt --aports-file APKBUILD [--aports-file ...]
    prepare the image change once a release exists (edits the APKBUILD and the Dockerfile only):
        python3 scripts/check_ffmpeg_fix.py --prepare 9.1.1 --sha512 <128 hex digits of ffmpeg-9.1.1.tar.xz>

Exit status: 0 no fix found; 3 a candidate fix exists (action needed); 2 the check itself failed.
The sha512 must be taken from the release tarball by the engineer making the change (or from Alpine's APKBUILD for
the same tarball), never typed from memory.
"""
import argparse
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import sys
import http.client
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FFMPEG_GIT = "https://github.com/FFmpeg/FFmpeg"
# The GitHub mirror of Alpine aports serves the same APKBUILD as gitlab.alpinelinux.org.
APORTS_RAW = "https://raw.githubusercontent.com/alpinelinux/aports/{branch}/community/ffmpeg/APKBUILD"
APORTS_BRANCHES = ("master", "3.24-stable")
TAG = re.compile(r"refs/tags/n(\d+)\.(\d+)(?:\.(\d+))?$")
VERSION = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?$")
SHA512 = re.compile(r"^[0-9a-f]{128}$")
EXIT_NONE, EXIT_ERROR, EXIT_FIX = 0, 2, 3


def parse_version(text):
    match = VERSION.match(text)
    if not match:
        raise ValueError(f"not an FFmpeg release version: {text!r}")
    return tuple(int(part or 0) for part in match.groups())


def pinned_version(root=ROOT):
    apkbuild = (root / "infra/docker/ffmpeg/APKBUILD").read_text()
    match = re.search(r"(?m)^pkgver=(\S+)$", apkbuild)
    if not match:
        raise ValueError("APKBUILD has no pkgver")
    return match.group(1)


def acceptance(root=ROOT):
    return json.loads((root / "infra/docker/ffmpeg/risk-acceptance-2026-12-18.json").read_text())


def newer_releases(ls_remote_output, current):
    """Upstream release versions (from `git ls-remote --tags`) newer than `current` on the same major.minor line or
    a later line. Development tags (`-dev`) and peeled duplicates are ignored."""
    base = parse_version(current)
    found = set()
    for line in ls_remote_output.splitlines():
        ref = line.split("\t")[-1].strip().removesuffix("^{}")
        match = TAG.search(ref)
        if match:
            version = tuple(int(part or 0) for part in match.groups())
            if version > base:
                found.add(version)
    return [".".join(str(part) for part in version) for version in sorted(found)]


def secfixes(apkbuild_text):
    """{CVE id: fixed version} from an aports APKBUILD `# secfixes:` block."""
    fixes, version, inside = {}, None, False
    for line in apkbuild_text.splitlines():
        if line.strip() == "# secfixes:":
            inside = True
            continue
        if not inside:
            continue
        if not line.startswith("#"):
            break
        version_match = re.match(r"^#\s{2,}(\S+):\s*$", line)
        cve_match = re.match(r"^#\s+-\s+(CVE-\d{4}-\d+)\s*$", line)
        if version_match:
            version = version_match.group(1)
        elif cve_match and version:
            fixes[cve_match.group(1)] = version
    return fixes


def assess(cves, current, tags_output, aports_texts, today=None, expires=None):
    """A report dict; `fix_candidate` is true when an upstream release newer than the pin exists, or Alpine lists
    a fixed version for any accepted CVE."""
    releases = newer_releases(tags_output, current)
    listed = {}
    for text in aports_texts:
        for cve, version in secfixes(text).items():
            if cve in cves:
                listed[cve] = version
    report = {
        "pinned_version": current,
        "accepted_cves": len(cves),
        "newer_upstream_releases": releases,
        "alpine_secfixes_for_accepted_cves": listed,
        "fix_candidate": bool(releases or listed),
    }
    if today and expires:
        report["days_until_expiry"] = (date.fromisoformat(expires) - today).days
    return report


def fetch_tags():
    return subprocess.run(["git", "ls-remote", "--tags", FFMPEG_GIT], check=True, capture_output=True, text=True,
                          timeout=120).stdout


def fetch_aports():
    texts = []
    for branch in APORTS_BRANCHES:
        texts.append(https_get(APORTS_RAW.format(branch=branch)))
    return texts


def https_get(url, timeout=60):
    """GET an https URL only: the connection class cannot open file:, ftp: or plain http: URLs."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("only https URLs are fetched: " + url)
    connection = http.client.HTTPSConnection(parts.hostname, parts.port or 443, timeout=timeout)
    try:
        connection.request("GET", parts.path + ("?" + parts.query if parts.query else ""),
                           headers={"User-Agent": "kolovibe-ffmpeg-fix-watch"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError("GET %s answered %d" % (url, response.status))
        return response.read().decode("utf-8")
    finally:
        connection.close()


def prepare(version, sha512, root=ROOT):
    """Point the minimal FFmpeg build at a newer upstream release. Returns the files changed."""
    current = pinned_version(root)
    if parse_version(version) <= parse_version(current):
        raise ValueError(f"{version} is not newer than the pinned {current}")
    if not SHA512.match(sha512):
        raise ValueError("--sha512 must be 128 lowercase hex digits")
    apkbuild_path = root / "infra/docker/ffmpeg/APKBUILD"
    apkbuild = apkbuild_path.read_text()
    apkbuild, versions = re.subn(r"(?m)^pkgver=\S+$", f"pkgver={version}", apkbuild)
    apkbuild, releases = re.subn(r"(?m)^pkgrel=\d+$", "pkgrel=0", apkbuild)
    apkbuild, sums = re.subn(r"(?m)^[0-9a-f]{128}  ffmpeg-\S+\.tar\.xz$", f"{sha512}  ffmpeg-{version}.tar.xz", apkbuild)
    if (versions, releases, sums) != (1, 1, 1):
        raise ValueError("APKBUILD does not have exactly one pkgver, pkgrel and sha512 line")
    dockerfile_path = root / "infra/docker/Dockerfile.service"
    dockerfile, copies = re.subn(r"ffmpeg-[0-9.]+-r\d+\.apk", f"ffmpeg-{version}-r0.apk", dockerfile_path.read_text())
    if copies != 1:
        raise ValueError("Dockerfile.service does not copy exactly one versioned ffmpeg apk")
    apkbuild_path.write_text(apkbuild)
    dockerfile_path.write_text(dockerfile)
    return [apkbuild_path, dockerfile_path]


FOLLOW_UP = """Next steps (not automated; each is reviewed in the same pull request):
  1. Build the media image in CI and confirm Grype reports none of the DEC-P2-31 CVEs on the new version.
  2. Remove the ten FFmpeg rules from .grype.yaml and mark infra/docker/ffmpeg/risk-acceptance-2026-12-18.json as
     retired in the owner decision record (DEC-P2-31 follow-up); the scan gate itself stays unchanged.
  3. Update the version pins in scripts/test_shared_service_image.py, scripts/test_ffmpeg_scan_exceptions.py and
     scripts/test_ffmpeg_risk_acceptance.py, and re-check the minimal-build premises (check_ffmpeg_scan_exceptions).
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tags-file", type=Path, help="saved `git ls-remote --tags` output (offline)")
    parser.add_argument("--aports-file", type=Path, action="append", default=[],
                        help="saved aports community/ffmpeg/APKBUILD (offline; repeatable)")
    parser.add_argument("--prepare", metavar="VERSION")
    parser.add_argument("--sha512")
    args = parser.parse_args(argv)

    try:
        if args.prepare:
            for path in prepare(args.prepare, args.sha512 or ""):
                print(f"updated {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
            print(FOLLOW_UP)
            return EXIT_NONE
        record = acceptance()
        tags = args.tags_file.read_text() if args.tags_file else fetch_tags()
        aports = [path.read_text() for path in args.aports_file] if (args.tags_file or args.aports_file) else fetch_aports()
        report = assess(set(record["cves"]), pinned_version(), tags, aports, date.today(), record["expires"])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"FFmpeg fix check failed: {error}", file=sys.stderr)
        return EXIT_ERROR
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["fix_candidate"]:
        print("ACTION: a candidate FFmpeg fix exists for the DEC-P2-31 findings. Verify it, then run "
              "`--prepare <version> --sha512 <digest>`.\n" + FOLLOW_UP)
        return EXIT_FIX
    print("No upstream FFmpeg release newer than the pin and no Alpine secfix for the accepted CVEs.")
    return EXIT_NONE


if __name__ == "__main__":
    sys.exit(main())
