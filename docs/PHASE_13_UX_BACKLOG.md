# Phase 13 owner feedback and UX backlog

This is a living record. Approved behavior is defined in the
[design specification](PHASE_13_DESIGN_SPECIFICATION.md). Source inspection and
[13.1B browser evidence](PHASE_13_VISUAL_BASELINE.md) are distinct from owner reports.
Record a reproducible case and verification result before changing an investigation to
confirmed or marking an item resolved.

| ID | Type / status and evidence | Target and dependencies | Acceptance |
|---|---|---|---|
| UXB13-01 | Design / open. Reading size currently affects primarily clinical text and associated preview. | 13.2, FD13-06 | Four retained presets scale surrounding interface and narrative without affecting print or remounting drafts. |
| UXB13-02 | Design / open. Owner reports excessive type and vertical space in selected layouts. The visual baseline shows substantial spacing before specimen fields. | 13.3/13.6 | Compare approved nominal density and large-text reflow against the playground and reference screens. |
| UXB13-03 | Design / open. Horizontal navigation and report landing surface in baseline. | 13.4/13.6, FD13-01–04 | Guarded sidebar and usable authorized queues, preserving direct report links. |
| UXB13-04 | Investigation / reported. Recently opened sometimes empty. Cause unverified. | 13.6/13.8 | Reproduce by session, access and persisted history; distinguish true empty, loading and failure. |
| UXB13-05 | Design / open. Current new report entry interacts with patient search and case modal. | 13.6, FD13-04 if summary data expands | Confirm patient context and complete case preparation in dedicated workspace; preserve validation and explicit submission. |
| UXB13-06 | Enhancement / planned. Partial birth-date search. | 13.8, FD13-07 | Test approved matching and no incomplete canonical birth dates. |
| UXB13-07 | Design / open. Owner reports date-entry friction; native and specialized fields coexist. | 13.3/13.6 | Test segmented paste, ambiguity, timezone-neutral serialization, keyboard/calendar and chronology. |
| UXB13-08 | Design / open. Owner requests efficient patient table and authorized summaries. | 13.6, FD13-05 | Exact column order, neutral zebra density, keyboard opening and authorized server sorting/counts. |
| UXB13-09 | Investigation / reported. Owner observed a registration issue with the synthetic name “Sameera Sameer”. Cause unverified. | 13.6 | Reproduce from approved registration flow, establish actual state/validation cause and preserve uniqueness and duplicate review. |
| UXB13-10 | Design / open. Read-only patient and case metadata sometimes appears as input fields. | 13.6 | Aligned facts and explicit authorized corrections with identity/draft continuity. |
| UXB13-11 | Design / open. Owner wants short specimen labels and clearer context. | 13.6 | Notebook tabs use canonical labels beyond Z, full accessible names and metadata header, with UUIDs and clinical text preserved. |
| UXB13-12 | Design / open. Preserve preferred textarea resizing while improving editor layout. | 13.6/13.8 | Native vertical resize, stable caret/height, alternate accessible operation and footer that keeps final content reachable. |
| UXB13-13 | Design / open. Review assignment control and reason presentation. | 13.6, FD13-04 for wider summaries | Actual assignee and authorization shown consistently; preserve existing reason and audit rules. |
| UXB13-14 | Investigation / reported. Reporting pathologist font inconsistency. | 13.6/13.9 | Reproduce editor versus print typography and verify the actual actor label and applicable token. |
| UXB13-15 | Enhancement / planned. Automatic lists and limited narrative formatting. | 13.8/13.9, FD13-08 | Follow approved safe storage and formatting boundary; test contributions, history and exports. |
| UXB13-16 | Prior fix / label absent in current App source. Recheck during editor migration. | 13.6 | Keep obsolete Save and continue in another tab action out of the editor and preserve lease and conflict protection. |
| UXB13-17 | Design / open. Required-field clarity. Shared wrapper and workflow-specific controls coexist. | 13.3/13.6 | Visible label/required state, accessible inline error, actionable feedback and preserved exception reasons. |
| UXB13-18 | Design / open. Amendment and addendum editor improvements. | 13.6 | Normal editor for amendments, dedicated report-owned addendum writer, exact immutable history and safety obligations. |
| UXB13-19 | Investigation / reported. Fixative/preservation presentation. App uses free text, suggestions or read-only values by context. | 13.6 | Reproduce affected input and verify canonical source, current catalogue and historic values before changing choices. |
| UXB13-20 | Design / open. Replace current template library presentation with approved searchable compact table. | 13.6 | Catalogue metadata only, preserved applicability, archives and confirmed contributions. |
| UXB13-21 | Enhancement / deferred. Graphical template authoring. | Beyond 13, FD13-09 | Separate clinical, licensing and publication approval before implementation. |
| UXB13-22 | Design / open. Phase 10 U01–U04 profile density/alignment, referral action and search, preferences hierarchy, admin navigation. | 13.7 | Verify layout with long/dense values under existing admin, audit and role restrictions. |
| UXB13-23 | Confirmed defect / open. UX13-06 in 13.1B, 335 px document at 320 px after scaled template dismissal. | 13.3–13.6, verify in 13.10 | Existing test passes at 320 px/200% with Extra large, return focus and full context. No global hiding of overflow. |
