# Template: Root agent rules

## Template variables

- `<SYNC_ROOT>`: synchronized control-plane root.
- `<LOCAL_CLONE_ROOT>`: machine-local data-plane root for active Git worktrees.

## Deployable body

# Agent Rules

## Operating order

1. Inspect applicable rules, routing context, and existing state before writing.
2. Preserve user data and unrelated changes.
3. Stop when identity, ownership, sensitivity, destination, or authorization is unclear.
4. Obtain explicit approval before destructive, publishing, deployment, or external actions.

## Context loading

- Layer 0: read these permanent root rules.
- Layer 1: use the root router to select a stable ID.
- Layer 2: load only the selected domain and project routers.
- Layer 3: for code work, load repository-local rules, memory, and current Git state.

## Storage planes

Keep routing and durable non-secret knowledge under `<SYNC_ROOT>`. Keep active
Git worktrees, dependency caches, locks, logs, and runtime state under
`<LOCAL_CLONE_ROOT>` in the machine-local data plane. Never place an active
`.git` directory in the synchronized control plane. The remote history plane
provides canonical Git history and transport between independent local
worktrees; its presence does not authorize publishing.

## Verification and completion

Run the checks required by the selected project and inspect changed files before
completion. Report changes, verification results, preserved data, assumptions,
blocked items, and actions that still require authorization.
