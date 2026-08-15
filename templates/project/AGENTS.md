# Template: Repository agent rules

## Template variables

- `<PROJECT_ID>`: stable project identifier.
- `<PROJECT_NAME>`: human-readable project name.

## Deployable body

# <PROJECT_NAME> Repository Rules

Stable project ID: `<PROJECT_ID>`

## Repository-local truth

Read repository rules, `PROJECT_MEMORY.md`, current Git state, and relevant source,
configuration, tests, and documentation before changing files.

Keep the active `.git` directory and worktree in the machine-local data plane,
never in the synchronized control plane. Preserve unrelated and uncommitted work.

## Verification

Run repository-defined tests, linting, type checks, formatting, and builds that
apply. Inspect the final diff and status, then report exact results and open risks.
