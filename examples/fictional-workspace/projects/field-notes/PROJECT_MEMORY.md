# Project Memory

## Last Verified

2026-08-22 - Field Notes routing, synchronized boundaries, and durable fact
placement were checked against the fictional Registry and scenarios.

## Project Overview

Field Notes stores fictional field observations and research notes.

## Current State

The active non-code project is available at `projects/field-notes` and uses no
Git worktree or Remote identity.

## Architecture and Key Paths

`CONTEXT.md` owns routing boundaries. This file stores only durable project facts
and decisions; task deliverables remain in task-relevant note files.

## Commands and Verification

Use the Fictional Workspace tests and offline content/link validator from the kit
repository root.

## Decisions

- Decision ID: `field-notes-one-off-knowledge`
- Date: 2026-08-22
- Status: accepted
- Decision: Keep useful project-specific one-off facts in this memory rather
  than creating global Skills.
- Rationale: The fact changes future Field Notes work but is not a reusable
  cross-project procedure.
- Sources: `CONTEXT.md`, `../../SCENARIOS.md`

## Dependencies

No project dependency is required. The Sample App relation is a routing hint
declared from the other project and never authorizes automatic loading.

## Important Findings

In this fictional notebook, Example Ridge uses blue triangle wayfinding marks.

## Known Pitfalls

The phrase "expedition observations" can plausibly mean Field Notes or Travel
Notes; without an exact match, ask which project owns it.

## Open Issues and Risks

No open project-specific risk is recorded.

## Recent Material Changes

- 2026-08-22: Recorded the fictional wayfinding observation as one-off project
  knowledge without creating a Skill Draft.
