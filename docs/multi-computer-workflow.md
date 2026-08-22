# Multi-Computer Workflow

Each computer shares safe routing knowledge but owns an independent local data plane. This guide covers synchronization order and Git reconciliation; initial structure belongs to the [implementation guide](implementation-guide.md).

## Synchronize control first

Allow the synchronized control plane to converge before resolving a project. Confirm that Workspace Policy, Registry, root rules, routers, project leaves, and canonical Skill metadata and immutable revisions agree. Inspect synchronization conflict copies rather than choosing a winner. Do not open or create a worktree from a stale mapping, and never use the sync provider to transport active `.git` metadata.

The [root router template](../templates/root/CONTEXT.md) keeps routes portable, while each machine resolves the same stable ID against its approved local clone root.

## Bootstrap independent worktrees

On a new computer, audit existing local folders and Git state before creating anything. Create and validate that computer's independent mapping for `sync-projects`, `local-clones`, `local-tasks`, `local-runtime`, and `local-skills`; every local data root must resolve outside synchronized roots. For each code project, verify the declared repository identity and local destination, then adopt a clean matching worktree or clone only when active Policy, Task Authorization, and host capability permit the remote operation. Create dependencies and caches locally.

Non-code projects suitable for the provider can be used from their synchronized paths after sensitivity and conflict checks. They do not need a parallel Git bootstrap.

Validate the synchronized Skill Library separately. When Policy permits materialization, install only the same approved revision digest into this computer's managed `local-skills` root. The revision-specific activation approval carries across computers for identical canonical bytes; local containment, ownership, and managed-target checks still run on each machine.

## Reconcile through remote history

Fetch and integrate canonical Git history through the configured remote rather than copying a worktree between computers. Before any fetch, pull, push, or repository creation, verify remote identity, branch, cleanliness, unpublished commits, and the exact authorization scope.

The [Registry V2 example](../templates/registry/workspaces-v2.example.json) records credential-free Repository identity and a portable `localDirectory`; each computer joins that segment to its own `local-clones` root. Neither Registry data nor machine configuration grants remote access or permission to publish.

## Preserve unpublished state

If a computer has uncommitted changes, unpushed commits, conflicting files, or an uncertain remote, stop reconciliation and preserve that state. Record the divergence, keep recoverable evidence, and ask the operator to choose a merge, branch, archive, or other repository-appropriate recovery.

Do not reset, overwrite, force-update, or delete one computer's work to make it resemble another. Use the outcome categories in [troubleshooting](troubleshooting.md) to report the block and safe next action.

Task state, locks, stages, backups, dependencies, caches, worktrees, native catalogs, and installed Skill copies do not synchronize. Reconstruct code state from verified remote Git history and Skill installations from synchronized immutable revisions plus the active pointer. A sync provider is exchange, not a distributed lock or a substitute for remote history.
