# Owner architecture review session: P2-E17 (shared image processing and consent)

> **Decided 2 December 2026 (DEC-P2-26, 05:48 UTC).** The owner confirmed P2-E17 **PASS at the architecture-design level** on merge commit `eea6bde` ([record](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-26--owner-confirmation-of-p2-e02-p2-e04-p2-e17-and-p2-e21)). The text below is the preparation record and is kept unchanged.

> **Corrected revision for your formal review (DEC-P2-24, 30 November 2026).** On 30 November at 13:30 UTC you accepted the recommended directions for this criterion, with the requirement to apply and verify the corrections before any verdict changes. They are recorded as [DEC-P2-24](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-24--owner-review-directions-for-e02-e04-e21-e17-e18-and-e14) and applied to the sources in section 6, whose hashes now identify the corrected files. O-E17-3 is applied: the unmeasured settings are null and fail closed, and the benchmark's 512 MiB and concurrency 1 are recorded as candidates only, not as staging capacity. Section 5 stays empty: DEC-P2-24 is your direction, not your review verdict, and this criterion stays **BLOCKED** until you formally review the corrected revision. The [corrected acceptance package](PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md) lists every change.

**Prepared 30 November 2026 for Mark Allen Gbalazeh**, acting as architecture reviewer under DEC-P2-01. This is a **preparation pack**, not a review. It holds no signature or finding of yours and changes no verdict. P2-E17 stays **BLOCKED**, and the gate count does not change, until you review the exact revision below and record your decision. No pipeline, bucket, worker or staging setting is created or changed.

## Revision under review

The revision is the merge commit of the pull request that adds this pack. Its SHA exists only after merge, so name it in your decision. The file hashes in section 6 identify the content whatever the commit.

**What P2-E17 requires** (approved amendment, DEC-P2-15-A): image purpose, ownership, authorization, decoder limits, sanitization, quarantine and state contracts, plus a technical review. Pass condition: no public object exists until an accepted derivative exists, and a missing limit or decoder policy fails closed. Runtime proof is due in Phase 3 (#308, #149), then the Phase 10 adversarial image tests.

**How to use this pack.** For each item in section 1, record ACCEPT, ACCEPT WITH CONDITION or REJECT. Then decide the open choices in section 3. Approved decisions (GD-05 Content-owned pipeline, GD-06 Identity consent store, DEC-P2-02, DEC-P2-04, DEC-P2-17 section 5 limits) are not asked again.

## 1. Decisions you assess

**Scope as measured on this revision:** 3 planned image operations (`POST /me/image-assets`, `GET` and `DELETE /me/image-assets/{id}`); schemas `P2AssetIntent`, `P2ImageHandoff` and `P2ImageView`; the 8-step [pipeline design](../../architecture/PHASE-02_Shared_Image_Pipeline.md); the `shared_images` block of the provisional policy; and the 13-case [malformed-image benchmark](../../evidence/phase2-2026-11-30-image-limits/README.md).

| ID | Decision | What the design says | Where | Recommendation | Design or runtime |
| --- | --- | --- | --- | --- | --- |
| E17-1 | Ownership | One Content-owned pipeline. Events and Advertising store asset UUIDs and attach only a ready derivative; no service adds its own decoder | GD-05; pipeline intro | ACCEPT | Design now |
| E17-2 | Intent and authorization | An intent binds purpose, subject UUID, claimed type, size and SHA-256. Content validates the live session and asks the owning service whether this actor may edit this subject and revision. Actor, owner, approval and state are never taken from the client. A missing purpose policy or owner authorization fails closed | Pipeline steps 1 and 2; `P2AssetIntent` | ACCEPT WITH CONDITION: F-E17-1 (section 2) | Design now |
| E17-3 | Upload handoff | Content generates a private quarantine key. The handoff has a short expiry, fixed key, type, size and checksum conditions, and no public ACL or listing right. An app return is not completion; Content checks real storage metadata, checksum and length | Pipeline step 2; `P2ImageHandoff` | ACCEPT | Later runtime: expired, wrong-purpose, wrong-subject and checksum-mismatch tests |
| E17-4 | Decoder safety | The real file signature decides the type. Only JPEG, PNG and WebP; SVG, active content, polyglots and animation are rejected. Decoding runs in an unprivileged worker with no outbound network, a read-only system filesystem, private scratch quota and bounded concurrency. The pipeline enforces pixel and dimension limits itself, because Pillow only warns at the limit (benchmark finding 2) | Pipeline step 3; benchmark | ACCEPT | Later runtime: bomb, polyglot and truncation corpus in Phase 10 |
| E17-5 | Limits | Avatar or profile 5 MB; business, event and advertising images 10 MB; 25 MP decoded; 8,192 px maximum side; 15 s decoder timeout. All 13 benchmark cases behaved as expected | Policy `shared_images`; DEC-P2-17 | ACCEPT (already approved for benchmarking; confirm only) | Later runtime: staging measurement |
| E17-6 | Sanitization and derivatives | Sanitized re-encoded derivatives; EXIF, GPS, XMP and comments removed; Content-generated names; private R2. The original upload is never rendered externally. Digests, dimensions and policy and decoder versions are kept with an immutable purpose, subject and revision binding | Pipeline step 5 | ACCEPT | Later runtime: metadata-stripping tests |
| E17-7 | Lifecycle | quarantined, processing, then ready or rejected; deleted from any non-deleted state. Only `ready` carries a derivative id, enforced by the schema. Reject reasons are bounded codes with no stack, path or bytes. A retry cannot publish a second result or change the binding | Pipeline step 6; `P2ImageView` | ACCEPT | Design now |
| E17-8 | Delivery | Delivery rechecks the owning domain's current published or approved state and the visibility, age and consent policy before issuing a bounded signed read. No source URL, bucket key or permanent public ACL. Owner preview and public rendition are separate authorizations | Pipeline step 7 | ACCEPT | Later runtime: revocation and takedown tests |
| E17-9 | Privacy and holds | Export, deletion and holds follow DEC-P2-04. Deleted media is hidden at once, eligible bytes are purged within the approved window, and every obligation is reapplied after restore | Pipeline step 8 | ACCEPT | Later runtime: restore-safe deletion tests |
| E17-10 | Consent link | Image delivery that depends on consent (for example personalized advertising) reads the Identity purpose consent record (GD-06). The consent contract itself is reviewed under E04 | GD-06; ADR-NT-001 | ACCEPT, subject to the O-E04-1 decision on the consent contract | Design now |

## 2. Findings from preparation

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| F-E17-1 | Medium | `P2AssetIntent` and `P2ImageView` allow only `event_image` and `ad_creative`. DEC-P2-17 also sets limits for avatar or profile images and for business images, and the benchmark tested avatar cases. Avatar and business images therefore have approved limits but no intent purpose, so they cannot use the shared pipeline as the contract stands | **Applied under DEC-P2-24 (O-E17-1 a).** `P2AssetIntent` and `P2ImageView` add `avatar_profile` and `business_image` as planned purposes; every purpose has a closed capability flag in `shared_images.purposes`. Business authorizes business images; the owner of avatar authorization is not yet assigned by an approved requirement, so avatar intents fail closed |
| F-E17-2 | Low | The pipeline names 16 required policy keys (for example `max_width`, `max_height`, `max_frames`, `max_output_bytes`, `cpu_budget_seconds`, `wall_timeout_seconds`, `metadata_strip_policy`, `decoder_allowlist`). The provisional policy uses other names for the approved values (`max_dimension_px`, `decoder_timeout_seconds`, `strip_metadata`, `allowed_formats`) and has no `max_frames`, `max_output_bytes` or `cpu_budget_seconds`. Missing keys fail closed, so this is not unsafe, but the two lists should match before implementation | **Applied under DEC-P2-24 (O-E17-2 a).** The policy `shared_images` block now uses the 16 pipeline names as the one schema, with the approved values mapped and the unmeasured keys null (fail closed) |

## 3. Open design choices (your decision is needed)

| ID | Choice | Options | Recommendation |
| --- | --- | --- | --- |
| O-E17-1 | Purposes (F-E17-1) | (a) Add `avatar_profile` and `business_image` as planned purposes with their DEC-P2-17 limits, behind closed capability flags, so every image uses the one pipeline; (b) leave them out until those features are scheduled | **(a).** GD-05 wants one pipeline, and the limits are already approved |
| O-E17-2 | Policy key names (F-E17-2) | (a) Adopt the pipeline's 16 names as canonical and map the approved values onto them: `max_width` and `max_height` 8,192, `max_frames` 1, `wall_timeout_seconds` 15, `decoder_allowlist` JPEG, PNG and WebP, `metadata_strip_policy` EXIF, GPS, XMP and comments. `max_output_bytes` and `cpu_budget_seconds` stay unset, so they fail closed until measured; (b) keep both lists | **(a).** One list, no new values invented |
| O-E17-3 | Values still to select | (a) Record `memory_limit_bytes`, worker concurrency, `scratch_limit_bytes`, `upload_expiry_seconds`, `quarantine_retention_hours`, `derivative_variants` and `scanner_policy` as fail-closed configuration, measured on staging in Phase 3 (#308); (b) set the benchmark's proposals now: 512 MiB per worker, concurrency 1, others unset | **(a), with the benchmark proposals as starting candidates.** The benchmark ran in the development container, not on the staging VMs, so it is not a capacity measurement |

## 4. Review checklist

- [ ] E17-1 to E17-10 dispositions recorded
- [ ] O-E17-1 to O-E17-3 decided
- [ ] Later-runtime obligations correctly placed (DEC-P2-15-A)

## 5. Your decision record (empty until you supply it)

| Field | E17 |
| --- | --- |
| Reviewer and role | |
| Exact commit and file hashes reviewed | |
| Review date (UTC) | |
| Verdict (PASS / FAIL / BLOCKED) | |
| Items accepted, conditioned or rejected | |
| Open choices O-E17-1 to O-E17-3 | |
| Findings and severity | |
| Conditions and due gate | |
| Signature or decision reference | |

The owner's review covers the image design. Independent security assurance remains under P2-E15. Once you send your decision in words, it will be recorded as a DEC-P2 entry and any accepted choice will be applied.

## 6. Files and hashes for this revision

| Item | Path | SHA-256 |
| --- | --- | --- |
| Shared image pipeline design | `docs/architecture/PHASE-02_Shared_Image_Pipeline.md` | `dff1bc081cff92ce80642aa08d7ae94b55f63cc706a983ddd9bdcfe8cd2f63ee` |
| Malformed-image benchmark | `docs/evidence/phase2-2026-11-30-image-limits/README.md` | `36827af5858c994a818eb10581d18974958ceb35dbfb9dfeb5a1d0ce403ec8d2` |
| Canonical OpenAPI, version 1.4.0-review | `docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml` | `eb6466214dddd8c10127707b8f2db9b8709a15fe7976ea5a6a6cf9530e91ab3d` |
| Provisional policy | `docs/architecture/PHASE-02_Provisional_Policy.yaml` | `73a4d85f8aee3e4a0926ccf8d891b3bcdd663d9e44674c381b5bc6816a65bed9` |

If any of these files changes before you record your decision, the hashes no longer match and this pack must be refreshed.
