# Project Memory

## Last Verified

2026-08-22 - The `source-checking` metadata, immutable revision, source table,
review evidence, and final active pointer were validated together.

## Project Overview

Skill Library is the one synchronized non-code system project for reusable native
Skill research, revision, review, activation, retirement, and rollback.

## Current State

`source-checking` is active at revision `20260822-42efce256102` with canonical
tree digest `42efce2561021260e9bd67242acb59c2b42bd4c393e643509855ac9bb5b46ace`.
Its reviewed package contains no Script.

## Architecture and Key Paths

Each `skills/<skill-id>/skill.json` owns lifecycle pointers. Immutable package
bytes live under `revisions/<revision-id>`. Generated managed installations live
only beneath each computer's symbolic `local-skills` root.

## Commands and Verification

Use the Skill Library and Fictional Workspace tests to recompute the canonical
fingerprint, validate metadata and sources, and confirm content-derived identity.

## Decisions

- Decision ID: `source-checking-automatic-activation`
- Date: 2026-08-22
- Status: accepted
- Decision: Activate the reviewed Script-free `source-checking` revision in
  `automatic` invocation mode only after exact revision approval.
- Rationale: The narrow description and behavior checks support one unique
  evidence-dependent match while excluding stylistic and project-only facts.
- Sources: `reviews/source-checking/20260822-42efce256102.md`

## Dependencies

Activation depends on exact metadata, revision, source, and approval digests.
Materialization additionally depends on a valid independent machine root and a
matching managed target or absent destination.

## Important Findings

One exact activation approval carries to another computer only for identical
canonical revision bytes; local containment and ownership checks still repeat.
Review reports stay outside native Skill directories so explicit and automatic
resolution see only canonical metadata and revision inventory.

## Known Pitfalls

Workspace Policy never substitutes for revision approval, and an unmanaged local
Skill target must never be overwritten, moved, adopted, or deleted.

## Open Issues and Risks

The fictional sources are not evidence for real-world claims. No open package
integrity risk is recorded for the example bytes.

## Recent Material Changes

- 2026-08-22: Added and activated the reviewed content-derived
  `source-checking` revision for the fictional scenarios.
