# Template: Repository agent rules

## Template variables

- `<PROJECT_ID>`: stable project identifier.
- `<PROJECT_NAME>`: human-readable project name.
- `<DEFAULT_BRANCH>`: configured Default Branch.

## Deployable body

# <PROJECT_NAME> Repository Rules

Stable project ID: `<PROJECT_ID>`

## Repository-local truth

Read applicable repository rules, `PROJECT_MEMORY.md`, current Git and task
evidence, and relevant source, configuration, tests, specifications, plans, and
documentation before changing files.

## Git boundaries

- Keep the active `.git` directory and worktree in the machine-local data plane,
  never in the synchronized control plane.
- Never work on the configured Default Branch `<DEFAULT_BRANCH>`; use one isolated
  task branch and one isolated task worktree from the verified Remote basis.
- Preserve unrelated, dirty, ahead, divergent, and unpublished work.
- No remote mutation before concrete Task Authorization for the frozen reviewed
  diff and integration plan.
- Never force-push, rewrite history, or perform hidden cleanup.

## Implementation and verification

Use focused failing tests before implementation, then run relevant regression,
lint, type, format, build, and validator checks. Inspect final diff and status,
commit only task changes locally when effective Workspace Policy permits
`commitLocalTaskBranches`, and report exact outcomes.
