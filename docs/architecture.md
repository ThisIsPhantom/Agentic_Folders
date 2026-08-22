# Architecture

Agentic Folders separates durable routing from live project state. This page owns the layer, plane, dependency, and ownership model; the [implementation guide](implementation-guide.md) owns installation mechanics.

## Four context layers

| Layer | Responsibility | Typical file |
|---|---|---|
| 0 | Permanent rules plus selectively loaded active reviewed Skills | Root `AGENTS.md` and canonical Skill revisions |
| 1 | Compact request-to-stable-ID routing | Root `CONTEXT.md` |
| 2 | Domain narrowing and project leaf resolution | Domain and project `CONTEXT.md` files |
| 3 | Current source, tests, Git state, repository rules, and durable repository memory | Repository-local files |

Load layers from general to specific. Layer 0 governs every request; layer 1 chooses a stable target; layer 2 narrows the context; layer 3 is loaded only when a selected code project needs repository truth.

## Three storage planes

| Plane | Owns | Must not own |
|---|---|---|
| Synchronized control plane | Workspace Policy, Registry, routing, durable non-secret knowledge, and canonical immutable Skill revisions | Active Git metadata, credentials, caches, locks, runtime logs, or installed Skill copies |
| Machine-local data plane | Active worktrees, dependencies, caches, locks, task/runtime state, and generated managed Skill copies | Cross-computer routing truth or canonical Skill source |
| Remote history plane | Canonical Git history and transport between independent worktrees | Synchronized workspace context or implicit authorization |

Non-code material may remain in the synchronized plane when its sensitivity and provider suitability are approved. Code content lives in a machine-local worktree and uses remote history for reconciliation. Canonical reviewed Skill bytes synchronize as immutable revisions; native host installations are reconstructible generated copies under the local Skill root.

## Package and Policy boundary

The `agentic_folders` package validates Registry and Policy data, safe project creation, task transitions, Git preflight evidence, and Skill revision materialization. It does not semantically route natural language, execute Git-provider mutations, activate Skills without review approval, run Skill Scripts, deploy, publish, or operate as a daemon.

Workspace Policy is synchronized intent, not a permission source by itself. Each computer supplies five machine-local root mappings through [machine.example.json](../templates/local/machine.example.json): `sync-projects`, `local-clones`, `local-tasks`, `local-runtime`, and `local-skills`. Every local data root, including the native Skill installation root, must resolve outside synchronized roots.

For code resolution, the synchronized Registry code record owns the portable `localDirectory` and credential-free Repository identity; machine configuration owns the `local-clones` root and the other absolute root mappings. Joining those two values yields the candidate worktree path, which must resolve outside every synchronized root before use.

## Dependency direction

Dependencies point downward: permanent rules guide the root router, the root router selects domain or project leaves, and a code leaf resolves repository-local truth. A leaf may reference its governing stable ID but must not copy root policy or volatile Git state upward.

This direction keeps startup context small and prevents synchronized files from becoming a stale shadow of a repository. See [routing and context](routing-and-context.md) for lookup behavior.

## Ownership

| Information | Canonical owner | Update trigger |
|---|---|---|
| Safety and operating order | Root rules | A durable workspace-wide rule changes |
| Stable route, aliases, portable `localDirectory`, and Repository identity | Synchronized Registry | An approved routing or code-project identity changes |
| Absolute clone-root location | Machine configuration `local-clones` mapping | Computer bootstrap or approved relocation |
| Local task, runtime, and managed Skill roots | Machine-local root mapping | Computer bootstrap or approved relocation |
| Source, tests, branch, and working state | Active repository | Normal repository work |
| Durable repository facts | Repository `PROJECT_MEMORY.md` | A verified reusable fact changes |
| Git history transport | Authorized remote repository | An explicitly authorized Git operation |
| Canonical Skill metadata and immutable revisions | Synchronized `skill-library` project | Reviewed Draft, activation, retirement, or rollback |
| Native Skill installation | Generated managed machine-local copy | Policy-permitted materialization of one approved revision |

## Implemented contracts

The [root rules template](../templates/root/AGENTS.md) implements layer 0, the [root router template](../templates/root/CONTEXT.md) implements layer 1, and the [code leaf template](../templates/project/CODE_CONTEXT.md) bridges layer 2 to layer 3. The [Registry schema](../templates/registry/workspaces.schema.json), [Workspace Policy schema](../templates/root/WORKSPACE_POLICY.schema.json), and [machine-root schema](../templates/local/machine.schema.json) define the V2 boundaries without storing private machine paths in synchronized routing.
