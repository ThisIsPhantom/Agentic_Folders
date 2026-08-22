# Template: Repository project memory

## Template variables

- `<DATE>`: last verification or material-change date in `YYYY-MM-DD` form.
- `<PROJECT_NAME>`: human-readable project name.
- `<DECISION_ID>`: stable project-scoped decision identifier.

## Deployable body

# Project Memory

## Last Verified

`<DATE>` - Record the last completed verification for `<PROJECT_NAME>`.

## Project Overview

Describe the repository purpose and scope.

## Current State

Record the verified implementation state.

## Architecture and Key Paths

Document stable components, data flow, and repository-relative paths.

## Commands and Verification

Record working commands and their latest verified outcomes.

## Decisions

Record durable decisions with this exact structure:

- Decision ID: `<DECISION_ID>`
- Date: `<DATE>`
- Status: proposed, accepted, superseded, or retired
- Decision: concise technical decision
- Rationale: why the decision was selected
- Sources: repo-relative or public source references

## Dependencies

Record verified external and project dependencies and their boundaries.

## Important Findings

Keep reusable findings and proven solutions.

## Known Pitfalls

List constraints and approaches to avoid.

## Open Issues and Risks

Record unresolved work and risks.

## Recent Material Changes

- `<DATE>`: Summarize only a recent material change.

Do not store chat transcripts, reasoning traces, execution logs, temporary branch lists,
unverified claims, or secrets. Code-project memory changes are
reviewed and integrated with the task branch.
