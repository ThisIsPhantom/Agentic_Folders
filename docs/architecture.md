# Architecture

Agentic Folders separates durable routing from live project state. This page owns the layer, plane, dependency, and ownership model; the [implementation guide](implementation-guide.md) owns installation mechanics.

## Four context layers

| Layer | Responsibility | Typical file |
|---|---|---|
| 0 | Permanent operating contract and safe-stop rules | Root `AGENTS.md` |
| 1 | Compact request-to-stable-ID routing | Root `CONTEXT.md` |
| 2 | Domain narrowing and project leaf resolution | Domain and project `CONTEXT.md` files |
| 3 | Current source, tests, Git state, repository rules, and durable repository memory | Repository-local files |

Load layers from general to specific. Layer 0 governs every request; layer 1 chooses a stable target; layer 2 narrows the context; layer 3 is loaded only when a selected code project needs repository truth.

## Three storage planes

| Plane | Owns | Must not own |
|---|---|---|
| Synchronized control plane | Safe policies, routing, templates, manifest, and durable non-secret knowledge | Active Git metadata, credentials, caches, locks, or runtime logs |
| Machine-local data plane | Active worktrees, dependency stores, caches, locks, and runtime state | Cross-computer routing truth |
| Remote history plane | Canonical Git history and transport between independent worktrees | Synchronized workspace context or implicit authorization |

Non-code material may remain in the synchronized plane when its sensitivity and provider suitability are approved. Code content lives in a machine-local worktree and uses remote history for reconciliation.

## Dependency direction

Dependencies point downward: permanent rules guide the root router, the root router selects domain or project leaves, and a code leaf resolves repository-local truth. A leaf may reference its governing stable ID but must not copy root policy or volatile Git state upward.

This direction keeps startup context small and prevents synchronized files from becoming a stale shadow of a repository. See [routing and context](routing-and-context.md) for lookup behavior.

## Ownership

| Information | Canonical owner | Update trigger |
|---|---|---|
| Safety and operating order | Root rules | A durable workspace-wide rule changes |
| Stable route and aliases | Root/domain router and manifest | An approved routing fact changes |
| Machine-local worktree location | Machine's manifest mapping | Bootstrap or approved relocation |
| Source, tests, branch, and working state | Active repository | Normal repository work |
| Durable repository facts | Repository `PROJECT_MEMORY.md` | A verified reusable fact changes |
| Git history transport | Authorized remote repository | An explicitly authorized Git operation |

## Implemented contracts

The [root rules template](../templates/root/AGENTS.md) implements layer 0, the [root router template](../templates/root/CONTEXT.md) implements layer 1, and the [code leaf template](../templates/project/CODE_CONTEXT.md) bridges layer 2 to layer 3. The [manifest schema](../templates/registry/workspaces.schema.json) defines portable machine mappings.
