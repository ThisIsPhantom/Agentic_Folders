# Template: Non-code project memory

## Template variables

- `<DATE>`: last verification or material-change date in `YYYY-MM-DD` form.
- `<PROJECT_NAME>`: human-readable project name.
- `<DECISION_ID>`: stable project-scoped decision identifier.

## Deployable body

# Project Memory

## Last Verified

`<DATE>` - Record the last completed verification for `<PROJECT_NAME>`.

## Project Overview

Describe the non-code project's purpose and scope.

## Current State

Record only verified current deliverables and status.

## Architecture and Key Paths

Document stable structure, ownership, and portable synchronized paths.

## Commands and Verification

Record checks that were actually performed and their results.

## Decisions

Record durable decisions with this exact structure:

- Decision ID: `<DECISION_ID>`
- Date: `<DATE>`
- Status: proposed, accepted, superseded, or retired
- Decision: concise project decision
- Rationale: why the decision was selected
- Sources: repo-relative or public source references

## Dependencies

Record verified external and project dependencies and their boundaries.

## Important Findings

Keep reusable verified facts and proven methods.

## Known Pitfalls

List known constraints and approaches to avoid.

## Open Issues and Risks

Record unresolved work, risks, and sensitive-data boundaries.

## Recent Material Changes

- `<DATE>`: Summarize only a recent material change.

Do not store chat transcripts, reasoning traces, execution logs, temporary branch lists,
unverified claims, or secrets. Keep this memory in the synchronized
non-code project folder.
