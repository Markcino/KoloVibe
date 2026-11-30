# Shared image limits: malformed-image benchmark (30 November 2026)

This benchmark checks the owner's provisional limits (DEC-P2-17 section 5) against a malformed-image corpus. It is design evidence for P2-E17 (#308). It is **not** the Content pipeline, a security review or a staging measurement.

| Item | Value |
| --- | --- |
| Harness | [`scripts/phase2_image_limit_benchmark.py`](../../../scripts/phase2_image_limit_benchmark.py). Each case runs in a child process with a 1 GiB address-space cap and the 15-second decoder timeout |
| Reference decoder | Pillow 11.3.0 (WebP enabled), Python 3.13, run in an isolated virtual environment. Pillow is not a project dependency, so CI does not run this harness |
| Machine | Cloud development container, 4 vCPU, 16 GiB. **Not** the staging VMs |
| Raw results | [benchmark.json](benchmark.json) |
| Result | **13 of 13 cases behaved as expected.** No case reached the timeout or the memory cap |

| Case | Purpose | Verdict | Time (s) | Peak RSS (MiB) |
| --- | --- | --- | --- | --- |
| 12 MP JPEG carrying EXIF and GPS | business/event | accepted; re-encoded derivative has no EXIF, GPS or XMP | 0.70 | 193 |
| PNG at exactly 25 MP | business/event | accepted | 1.54 | 362 |
| 12 MP WebP | ad creative | accepted | 0.68 | 285 |
| Avatar over 5 MB | avatar | rejected before decoding (size) | 0.00 | 128 |
| 25,005,000-pixel PNG | business/event | rejected (pixels) | 0.00 | 130 |
| 8193 px wide PNG | business/event | rejected (dimension) | 0.00 | 129 |
| Tiny PNG whose header claims 65535 × 65535 (bomb) | business/event | rejected from the header, before decoding | 0.00 | 129 |
| Truncated JPEG | business/event | rejected (malformed) | 0.04 | 130 |
| SVG with an `onload` script | avatar | rejected (signature) | 0.00 | 128 |
| Animated GIF | avatar | rejected (signature) | 0.00 | 128 |
| Animated WebP | avatar | rejected (frames) | 0.00 | 130 |
| PNG body behind a JPEG signature (polyglot) | avatar | rejected (malformed) | 0.00 | 129 |
| Random bytes | avatar | rejected (signature) | 0.00 | 128 |

About 128 MiB of each peak is the forked parent process. A 25 MP decode therefore needs roughly **235 MiB above the baseline**, and about 360 MiB in total for each worker.

## Findings

1. **The limits hold as set; no adjustment is needed for safety.** Every malformed or over-limit case was rejected in under 0.05 seconds, and checking headers before decoding stopped the bomb case without allocating its canvas. The largest accepted image decoded in 1.5 seconds, a tenth of the 15-second timeout. That headroom is needed on the staging VMs, which have 2 burstable vCPUs.
2. **Design defect found and corrected in the design: Pillow's own bomb guard is not enough.** At the configured limit, Pillow only *warns* (`DecompressionBombWarning`). It raises an error only above twice the limit. The pipeline must therefore enforce `max_decoded_pixels` and `max_dimension` itself, from the header, before calling `load()`, as the harness does. This has been added to the [shared image pipeline design](../../architecture/PHASE-02_Shared_Image_Pipeline.md).
3. **Resource consequence (to confirm on staging).** At about 360 MiB per 25 MP worker, the 1.86 GiB available on VM2 (27 November inspection) supports **one worker** while keeping the approved 25% memory headroom next to the other services. Proposal: `memory_limit_bytes` 512 MiB per worker and concurrency 1, until the image service is measured on staging hardware. This is a proposal, not a selected value.
4. **Still to select, with staging measurements:** memory, concurrency, scratch, upload expiry, quarantine retention, derivative sizes and the scanner policy (`still_to_select` in the [provisional policy](../../architecture/PHASE-02_Provisional_Policy.yaml)).
