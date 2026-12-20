# Architecture decisions

This folder holds the individual ADR records. It is an index, not a second decision register: the status, rationale and acceptance evidence of every ADR are in the [DOC-207 ADR register](../architecture/DOC-207_ADR_Register.csv) and the [open decision log](../architecture/DOC-207_Open_Decision_Log.csv), and the consolidated open decisions are in [DOC-209](../architecture/DOC-209_Consolidated_Open_Decisions.csv). Do not duplicate or silently approve drafts here, and do not enable a dependent feature or deployment until its decision and acceptance evidence are approved.

## Records in this folder

| ADR | Record | Status |
| --- | --- | --- |
| ADR-003, ADR-007 | [RabbitMQ broker and host-level Nginx implementation amendment (1 November 2026)](ADR-003_007_Implementation_Reconciliation_2026-11-01.md) | Accepted amendment; its "Oracle VM1" wording is historical, staging now runs on AWS |
| ADR-013 | [Django-native identity selection](ADR-013_Django_Native_Identity_Selection_2026-11-01.md), [session and MFA design v1.0](ADR-013_Client_Authentication_and_Session_Security_v1.0_APPROVED.md), [DOC-205 contract addendum](ADR-013_DOC-205_Contract_Design_Addendum_v1.0_APPROVED.md), [DOC-206 verification plan](ADR-013_DOC-206_Verification_Plan_v1.0_APPROVED.csv) | Design approved 1 November 2026; implementation and verification open |
| ADR-BIZ-001 | [Business bounded context](ADR-BIZ-001_Business_Bounded_Context_PROPOSED.md) | Proposed |
| ADR-EVT-001 | [Events and ticketing bounded context](ADR-EVT-001_Events_and_Ticketing_Bounded_Context_PROPOSED.md) | Proposed |
| ADR-AD-001 | [Advertising bounded context](ADR-AD-001_Advertising_Bounded_Context_PROPOSED.md) | Proposed |
| ADR-FIN-001 | [Financial bounded context and ledger](ADR-FIN-001_Financial_Bounded_Context_and_Ledger_PROPOSED.md) | Proposed |
| ADR-NT-001 | [Identity-owned notifications](ADR-NT-001_Identity_Notifications.md) | See the register |
| ADR-SEC-001 | [Identity purpose-separated keys](ADR-SEC-001_Identity_Purpose_Separated_Keys_PROPOSED.md) | Proposed |
| ADR-SEC-002 | [Identity-signed step-up attestations](ADR-SEC-002_Identity_Signed_Step_Up_Attestations_PROPOSED.md) | Proposed |

ADR-001 to ADR-010 are inherited baselines recorded only in the register. Their Redis, dedicated-third-VM and managed-video wording is superseded by the amendments above, RabbitMQ, private R2 with FFmpeg, and the [AWS staging as-built record](../architecture/R1_AWS_Staging_As_Built_2026-11-23.md). The production candidate is OVHcloud Option B ([design](../architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md), DEC-P2-20).
