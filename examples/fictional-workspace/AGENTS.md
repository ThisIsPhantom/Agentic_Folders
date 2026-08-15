# Example Labs Workspace Rules

## Operating order

Inspect applicable context and existing state before writing. Preserve user data
and stop when identity, sensitivity, destination, or authorization is unclear.

## Storage boundary

This workspace is the synchronized control plane. Active Git worktrees and their
`.git` directories belong only in the machine-local data plane. The remote
history plane provides canonical Git history and transport between independent
local worktrees; its presence does not authorize publishing.

## Verification

Run the checks required by the selected project and report changes, results,
preserved data, blocked items, and actions that still need authorization.
