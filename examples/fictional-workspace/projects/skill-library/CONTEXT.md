# Skill Library Context

Stable project ID: `skill-library`

## Scope and source of truth

Use `projects/skill-library` in the synchronized control plane for Skill
research, revision, review, activation, retirement, and rollback. Individual
Skills under `skills/<skill-id>` are never Registry projects.

Keep the native Skill directory exact: it contains only `skill.json` and
`revisions`. Human review artifacts live separately at
`reviews/<skill-id>/<revision-id>.md`, so they cannot invalidate native Skill
resolution or immutable revision inventory.

## Lifecycle boundary

An explicit research-and-Skill request may create a validated immutable Draft
when the simulated Policy permits it, but it never authorizes activation.
Activation requires exact revision-specific approval. Only an active validated
revision may resolve or materialize, and reviewed Script permission remains
separate from task-specific Script authorization.

Generated installations belong beneath each computer's symbolic `local-skills`
root. Only targets with a matching managed marker may be replaced or rolled
back; unmanaged targets are preserved byte-for-byte.
