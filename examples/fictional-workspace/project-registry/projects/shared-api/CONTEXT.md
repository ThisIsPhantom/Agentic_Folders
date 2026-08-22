# Shared API Context

Stable project ID: `shared-api`

## Resolution

Resolve the exact Registry record and symbolic worktree
`<LOCAL_CLONE_ROOT>/shared-api` in the machine-local data plane. Require the
fictional identity `git.example.invalid/example-labs/shared-api`, Default Branch
`main`, and `pull_request` integration mode before Remote work.

## Selective context and checks

Read repository-local rules and project memory only inside the resolved isolated
worktree. Load Sample App context only when a concrete shared-interface change
requires consumer verification; no relation authorizes unrelated edits.
