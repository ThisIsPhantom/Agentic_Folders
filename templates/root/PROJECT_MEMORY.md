# Template: Root project memory

## Template variables

- `<DATE>`: last verification or material-change date in `YYYY-MM-DD` form.
- `<PROJECT_NAME>`: workspace or system name.
- `<DECISION_ID>`: stable workspace-scoped decision identifier.

## Deployable body

# Project Memory

## Last Verified

`<DATE>` - Record the last completed verification for `<PROJECT_NAME>`.

## Project Overview

Describe the purpose and scope.

## Current State

Record only verified current state.

## Architecture and Key Paths

Document stable components, data flow, and portable relative paths.

## Commands and Verification

Record commands that were actually run and their results.

## Decisions

Record durable decisions with this exact structure:

- Decision ID: `<DECISION_ID>`
- Date: `<DATE>`
- Status: proposed, accepted, superseded, or retired
- Decision: concise workspace-wide decision
- Rationale: why the decision is durable
- Sources: repo-relative or public source references

## Dependencies

Record only verified workspace-wide dependencies and boundaries.

## Important Findings

Keep reusable findings and proven solutions.

## Known Pitfalls

List known constraints and approaches to avoid.

## Open Issues and Risks

Record unresolved work, risks, and technical debt.

## Recent Material Changes

- `<DATE>`: Summarize only a recent material change.

Root memory is only for verified workspace-wide architecture, routing, and
operating rules. Do not store chat transcripts, reasoning traces, execution
logs, temporary branch lists, unverified claims, or secrets.
