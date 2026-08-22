# Project Memory

## Last Verified

2026-08-22 - The synchronized V2 workspace, six-project Registry, simulated
Policy, scenarios, and Skill fixture were checked as one fictional example.

## Project Overview

This fictional workspace demonstrates selective V2 routing, safe project
lifecycle boundaries, and a synchronized revisioned Skill Library.

## Current State

The Registry has exactly six projects: two registered code projects, two
ordinary synchronized non-code projects, one local-only code project, and one
synchronized non-code Skill Library system project.

## Architecture and Key Paths

`project-registry/workspaces.json` is the dynamic project index. Root and Domain
routers select one Project Context. Code projects use symbolic machine-local
roots; non-code projects and canonical Skill revisions remain synchronized.

## Commands and Verification

- 2026-08-22: The focused Fictional/Registry/Policy/Skill/content run passed 152
  tests with 7 platform-specific skips.
- 2026-08-22: The full suite passed 431 tests with 13 platform-specific skips.
- 2026-08-22: `python -m validator` passed the complete repository.

## Decisions

- Decision ID: `fictional-v2-storage-boundary`
- Date: 2026-08-22
- Status: accepted
- Decision: Keep active Git metadata and generated Skill installations outside
  this synchronized example.
- Rationale: The synchronized tree is canonical control-plane content, while
  worktrees and managed native Skill copies are machine-local generated data.
- Sources: `AGENTS.md`, `CONTEXT.md`, `SCENARIOS.md`

## Dependencies

Sample App depends on Shared API only for concrete shared-interface boundaries.
Its Field Notes relation is a routing hint and never loads context automatically.

## Important Findings

Stable IDs connect Registry records, routers, memories, and scenario evidence.
The Skill Library remains one project; individual Skill IDs are not project IDs.

## Known Pitfalls

Do not treat symbolic local roots or the simulated active Policy as installed
machine configuration or real authorization.

## Open Issues and Risks

No unresolved fictional workspace risk is recorded. Real provider actions remain
outside this fixture and require capability plus concrete authorization.

## Recent Material Changes

- 2026-08-22: Expanded the example to the complete six-project V2 workspace and
  end-to-end scenarios A-J.
