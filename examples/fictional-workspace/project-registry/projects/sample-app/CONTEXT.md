# Sample App Context

Stable project ID: `sample-app`

## Resolution

Look up `sample-app` in `project-registry/workspaces.json`. Resolve its symbolic
worktree as `<LOCAL_CLONE_ROOT>/sample-app` in the machine-local data plane.

Require the fictional identity `git.example.invalid/example-labs/sample-app`,
Default Branch `main`, and `pull_request` integration mode before Remote work.

## Context loading and checks

In the resolved repository, read applicable agent rules, project memory, current
Git state, and relevant implementation files. Verify repository identity, remote,
branch, and cleanliness before changing the worktree.

Load `shared-api` only when the task affects their declared shared interface,
build, migration, test, or verification boundary. The `field-notes` relation is
a routing hint and never loads that Project Context automatically.
