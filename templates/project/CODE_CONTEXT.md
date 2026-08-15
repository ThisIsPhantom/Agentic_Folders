# Template: Code project context

## Template variables

- `<PROJECT_ID>`: stable project identifier.
- `<PROJECT_NAME>`: human-readable project name.
- `<LOCAL_CLONE_ROOT>`: machine-local root for active worktrees.
- `<OWNER>`: fictional or operator-approved repository owner.
- `<REPOSITORY>`: repository name.

## Deployable body

# <PROJECT_NAME> Code Context

Stable project ID: `<PROJECT_ID>`

## Resolution

Look up `<PROJECT_ID>` in `project-registry/workspaces.json`. Confirm that the
repository identity is `<OWNER>/<REPOSITORY>`, then resolve the local worktree as
`<LOCAL_CLONE_ROOT>/<REPOSITORY>` in the machine-local data plane.

## Context loading

From the resolved repository, read applicable `AGENTS.md`, `PROJECT_MEMORY.md`,
relevant source and test files, and current Git state.

## Git safety

Verify repository identity, remote, branch, worktree cleanliness, and destination
before changes. Preserve unrelated work. Never place an active `.git` directory
inside the synchronized control plane.
