# SEC-04: retiring the DEC-P2-31 FFmpeg exception before 1 January 2027

**Status, 19 December 2026:** no fix exists yet. The change is prepared and a check detects the fix. The exception
is unchanged and still expires on **1 January 2027**, after which CI fails by design
(`scripts/test_ffmpeg_risk_acceptance.py`) until the rules are removed or the owner renews DEC-P2-31.

## How the media image gets FFmpeg

The media worker does not use Alpine's `ffmpeg` package. `infra/docker/ffmpeg/APKBUILD` builds a minimal upstream
FFmpeg (no network protocols, a short codec allowlist) from the `ffmpeg-9.1.tar.xz` release, pinned by SHA-512, and
packages it as an apk named `ffmpeg` at version `9.1-r0` so the SBOM and Grype see it. Grype therefore reports
upstream FFmpeg CVEs against version 9.1. A fix arrives as an **upstream FFmpeg point release** (or a later
release line), not as an Alpine package update. Changing the base image would not help: the version of the FFmpeg
we compile is what matches.

## What was checked on 19 December 2026

Run of `python3 scripts/check_ffmpeg_fix.py` (network, from this session):

| Source | Result |
| --- | --- |
| Upstream FFmpeg tags (`git ls-remote --tags https://github.com/FFmpeg/FFmpeg`) | Newest releases `n9.1` and `n9.0.3`; no `n9.1.x` point release and no `n9.2` release (only `n9.2-dev`) |
| Alpine aports `community/ffmpeg/APKBUILD`, `master` (edge) | `pkgver=9.1`, `pkgrel=1`; `secfixes` lists none of the ten DEC-P2-31 CVEs |
| Alpine aports `community/ffmpeg/APKBUILD`, `3.24-stable` | `pkgver=8.1.4`; `secfixes` lists none of the ten CVEs |

Result: `fix_candidate: false`, 13 days until expiry. Not checked: whether upstream's `release/9.1` branch has
unreleased backports for these CVEs (the CVE records were not reachable from this session), and whether the
affected components are absent from the minimal build (the method that retired the 19 November exceptions). Either
could retire the exception sooner and needs the CVE details.

Alternatives considered:
- **FFmpeg 9.0.3** (an older line): not adopted. Nothing shows it is unaffected, and the 19 November history
  shows the 9.0 line had its own findings.
- **Another base image (Debian, distroless)**: does not change the FFmpeg version we compile, so it does not
  remove the findings, and it would discard the Alpine 3.24 base the other images share.

## The detection

`.github/workflows/ci_cd.yml` job `ffmpeg-fix-watch` (weekly schedule and manual `ci` runs, not a required check)
runs `scripts/check_ffmpeg_fix.py`. It turns red (exit 3) when an upstream release newer than the pinned `pkgver`
exists, or when Alpine's aports record a fixed version for any accepted CVE. The step summary shows the report.
The next scheduled runs before expiry are Monday 21 and Monday 28 December 2026; a manual `ci` run checks at once.

## The prepared change

When a release exists, the media-processing engineer:

1. Downloads the release tarball, verifies its upstream signature, and computes its SHA-512 (or takes the value
   Alpine's APKBUILD records for the same tarball). Never type it from memory.
2. Runs `python3 scripts/check_ffmpeg_fix.py --prepare <version> --sha512 <digest>`, which updates `pkgver`,
   `pkgrel` and the checksum in the APKBUILD and the versioned apk name in `Dockerfile.service`, and refuses an
   older version or a malformed digest.
3. Lets CI build and scan the media image. If Grype no longer reports the ten CVEs, removes the ten FFmpeg rules
   from `.grype.yaml`, records the retirement under DEC-P2-31 in the owner decision record, and updates the version
   pins in `scripts/test_shared_service_image.py`, `scripts/test_ffmpeg_scan_exceptions.py` and
   `scripts/test_ffmpeg_risk_acceptance.py`. The scan gate itself (`fail-build: true`, `severity-cutoff: high`)
   stays unchanged.

If no release exists by 1 January 2027, the choice is the owner's: renew DEC-P2-31 for a stated period, or accept
that the media image (and so `publish` on `main`) is blocked until the fix ships. Media processing is not deployed
to production either way.
