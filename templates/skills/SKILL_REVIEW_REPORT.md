# Template: Skill review report

## Template variables

- `<SKILL_ID>`: exact canonical Skill ID.
- `<REVIEW_REVISION>`: exact content-derived review revision ID.
- `<REVIEW_DIGEST>`: exact canonical revision tree digest.
- `<ACTIVE_REVISION>`: current active revision or `null`.
- `<INVOCATION_MODE>`: reviewed `automatic` or `explicit-only` mode.
- `<ALLOW_REVIEWED_SCRIPTS>`: reviewed `true` or `false` Script flag.
- `<SOURCES_DIGEST>`: exact source-evidence digest, including SHA-256(empty) when absent.
- `<SOURCE_SUMMARY>`: concise sources and supported statements.
- `<BEHAVIOR_TESTS>`: exact behavior and forward-test results.
- `<RISKS>`: known risks and limitations.
- `<PLANNED_ACTIVATION>`: exact metadata pointer change and installation boundary.

## Deployable body

# Skill Review Report

Skill ID: `<SKILL_ID>`

Review Revision: `<REVIEW_REVISION>`

Review Digest: `<REVIEW_DIGEST>`

Current Active Revision: `<ACTIVE_REVISION>`

Invocation Mode: `<INVOCATION_MODE>`

Reviewed Scripts Allowed: `<ALLOW_REVIEWED_SCRIPTS>`

Sources Digest: `<SOURCES_DIGEST>`

Sources: `<SOURCE_SUMMARY>`

Behavior Tests: `<BEHAVIOR_TESTS>`

Risks: `<RISKS>`

Planned Activation: `<PLANNED_ACTIVATION>`

This report does not activate the Skill and does not authorize Script execution.
Activation must re-read exact metadata and immutable revision bytes, compare the
current active pointer, and preserve every revision on mismatch.

Approval to activate this Skill revision?
