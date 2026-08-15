# Sample App Context

Stable project ID: `sample-app`

## Resolution

Look up `sample-app` in `project-registry/workspaces.json`. Resolve its symbolic
worktree as `<LOCAL_CLONE_ROOT>/sample-app` in the machine-local data plane.

## Context loading and checks

In the resolved repository, read applicable agent rules, project memory, current
Git state, and relevant implementation files. Verify repository identity, remote,
branch, and cleanliness before changing the worktree.
