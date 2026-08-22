# Project Memory

## Last Verified

2026-08-22 - Travel Notes routing and synchronized non-code boundaries were
checked against the fictional Registry.

## Project Overview

Travel Notes stores fictional journey planning and travel observations.

## Current State

The active non-code project is available at `projects/travel-notes`; it was
introduced through the additive new-project workflow represented by scenario B.

## Architecture and Key Paths

`CONTEXT.md` owns project routing and `PROJECT_MEMORY.md` owns durable project
facts. Both files are canonical synchronized control-plane content.

## Commands and Verification

Use the Fictional Workspace tests and offline content/link validator from the kit
repository root.

## Decisions

- Decision ID: `travel-notes-separate-scope`
- Date: 2026-08-22
- Status: accepted
- Decision: Keep travel planning separate from field research notes.
- Rationale: Travel Notes has an independent purpose, durable files, and future
  continuation boundary.
- Sources: `CONTEXT.md`, `../../SCENARIOS.md`

## Dependencies

No project dependency or Remote identity is required.

## Important Findings

Exclusive final-directory reservation and population prepare the complete but
unroutable skeleton; only the atomic Registry replacement activates the route.

## Known Pitfalls

Do not create a second project when an exact Travel Notes identity, alias, or
path already resolves.

## Open Issues and Risks

No open project-specific risk is recorded.

## Recent Material Changes

- 2026-08-22: Established the Travel Notes project as an ordinary synchronized
  non-code scope.
