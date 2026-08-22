# Implement Agentic Folders on this machine

You are implementing a selective, file-backed context system for the operator of this machine. Read every file listed under Required reading before taking action. Do not assume that this repository grants filesystem, Git-hosting, browser, or operating-system permissions.

This contract owns installation, additive migration, and first-time computer bootstrap only. After handoff, use [OPERATE_WITH_AI.md](OPERATE_WITH_AI.md) for daily work. Use [docs/skill-library.md](docs/skill-library.md) for the complete Skill lifecycle; do not reproduce either long workflow during installation.

## Required reading

Read these files before discovery:

- [Architecture](docs/architecture.md)
- [Implementation guide](docs/implementation-guide.md)
- [Routing and context](docs/routing-and-context.md)
- [Multi-computer workflow](docs/multi-computer-workflow.md)
- [Migration safety](docs/migration-safety.md)
- [Security boundaries](docs/security-boundaries.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Daily operating contract](OPERATE_WITH_AI.md)
- [Skill Library](docs/skill-library.md)
- [Root agent-rules template](templates/root/AGENTS.md)
- [Root router template](templates/root/CONTEXT.md)
- [Inactive public Policy](templates/root/WORKSPACE_POLICY.json) and [schema](templates/root/WORKSPACE_POLICY.schema.json)
- [Machine-root example](templates/local/machine.example.json) and [schema](templates/local/machine.schema.json)
- [Registry V2 example](templates/registry/workspaces-v2.example.json) and [schema](templates/registry/workspaces.schema.json)

Use the [fictional workspace](examples/fictional-workspace/CONTEXT.md) only to understand structure. Do not treat its names as operator data.

## Non-negotiable safety rules

- Perform read-only discovery before any proposal and obtain approval before any write.
- STOP when identity, ownership, sensitivity, destination, or authorization is unclear.
- Preserve existing files, dirty worktrees, conflicting variants, and recovery evidence. Do not silently overwrite, move, or remove them.
- Access or full control alone is never authorization for an action.
- A standing authorization is valid only when the operator states its exact scope; apply it only inside that scope.
- Never infer authorization for repository visibility, publishing, later pushes, deployments, deletion, or force operations from access, previous work, or approval for a different action.
- Keep passwords, tokens, private keys, private URLs, account identifiers, customer data, and machine-specific personal paths out of generated context.
- Keep active Git worktrees and `.git` metadata outside synchronized folders.
- Do not claim this kit grants filesystem, Git-hosting, browser, sync-provider, or operating-system permissions.

## Inputs to discover

Gather only what is necessary and report sensitive details generically:

- applicable agent rules and existing context or memory files,
- candidate synchronized roots and their provider boundaries,
- candidate machine-local clone, task-worktree, runtime, and managed native Skill roots,
- existing code and non-code projects, stable names, aliases, and ownership,
- Git repository identity, remotes, branches, status, and uncommitted work,
- conflicts, duplicate folders, symlinks or reparse points, and inaccessible paths,
- material that must be excluded because it is secret, private, generated, cached, or unsuitable for synchronization,
- the host agent's actual tools and permissions.

Do not modify timestamps, create probe files, initialize repositories, contact a remote service, or request broad access during discovery.

## Workflow phases

### 1. Read the kit

Read every required file, inspect the manifest contract, and identify the templates that apply. Separate documented rules from assumptions and operator-specific facts still needing confirmation.

### 2. Read-only discovery

Inspect the available environment without writing. Identify roots, sync boundaries, project kinds, applicable rules, repository state, conflicts, sensitive material, and link-like filesystem objects. Record unknowns and stop conditions.

### 3. Proposal

Present a written proposal containing the synchronized control-plane root; all five `sync-projects`, `local-clones`, `local-tasks`, `local-runtime`, and `local-skills` mappings; stable IDs; aliases; code and non-code classifications; routes; exclusions; intended writes; migration method; verification; and any requested external action. Map `local-skills` to `<LOCAL_CODEX_SKILL_ROOT>` outside synchronized roots. Include a read-only new-project proposal for unmatched work. Wait for explicit operator approval.

### 4. Checkpoint

After proposal approval and before migration or replacement, inventory in-scope source material and record hashes or equivalent comparison evidence. Preserve ambiguous variants. State where rollback evidence will remain and which actions are still unauthorized.

### 5. Control-plane creation

Instantiate approved root rules, root routing, domain contexts, project leaves, project memory, Workspace Policy, machine mapping, and the versioned workspace Registry. Bootstrap one registered synchronized non-code system project with Stable ID `skill-library`; individual Skills are not Registry projects. Keep the reusable public template as an inactive public Policy until the operator deliberately configures a real Policy. Use operator-approved names and portable relative paths. Create only items covered by the approval.

### 6. Code-project reconciliation

For each code project, verify repository identity, remote, branch, status, local destination, and manifest mapping before adopting or cloning. Never overwrite a dirty or ambiguous worktree. Create or use a remote repository only with explicit scoped authorization for that repository and action.

### 7. Loader or entry-point setup

Configure the least invasive supported entry point so the host agent begins at the synchronized root and loads context selectively. Configure generated managed native Skill installations under `<LOCAL_CODEX_SKILL_ROOT>/<skill-id>/`, separate from the canonical synchronized revisions, without activating or installing a Draft. Describe any manual host-product step accurately; do not imply unsupported capabilities.

### 8. Verification

Validate required files, strict UTF-8, internal links and fragments, Registry and Policy semantics, all five machine roots, path portability, secret absence, routing scenarios, code/non-code/Skill boundaries, and independent-computer bootstrap behavior. Initial Skill materialization may copy only a validated approved active revision into a managed target; preserve unmanaged targets unchanged. Run project-specific checks for every changed code repository.

### 9. Handoff

Report exact files created or changed, preserved source material, commands and results, outcome category, assumptions, blocked items, rollback evidence, and every action that still needs authorization. Do not describe an unperformed check as successful.

## Required outcomes

### Code project outcome

A code project has synchronized routing and control files that resolve a stable ID through the manifest to a machine-local Git worktree. Repository-local rules, memory, source, tests, and live Git state remain with that worktree. Create or use a remote repository only with explicit scoped authorization; remote history never implies approval to publish or push.

### Non-code project outcome

A suitable non-code project has a synchronized folder and context, with no Git by default. Keep secret, regulated, unsuitable, or machine-local runtime material outside that folder and record only safe routing facts.

### Unmatched work

Route unmatched work into a read-only new-project proposal. Present the proposed stable ID, classification, destination, context path, exclusions, and verification, then obtain approval before creating any folder or context.

### Skill Library bootstrap outcome

The synchronized Registry contains exactly one `skill-library` project. Canonical immutable Skill revisions remain synchronized, while generated managed native Skill installations live under the machine's `local-skills` mapping. Daily research, review, activation, invocation, and rollback follow [docs/skill-library.md](docs/skill-library.md), not this bootstrap contract.

## Outcome categories

- **Ready:** preflight succeeded and an approved next action can proceed safely.
- **Blocked:** data or ambiguous state was preserved and the operator must decide or provide access.
- **Configuration error:** a path, manifest, identity, route, or template violates the documented contract.
- **Operation failed:** an approved filesystem or external operation failed after preflight.

Use the [troubleshooting decision table](docs/troubleshooting.md) to choose the safe next action. A preservation block is not a generic failure.

## Verification checklist

- Confirm every generated file uses portable paths and contains no secret or private operator data.
- Confirm root, domain, and project routes resolve by stable ID and do not duplicate repository truth.
- Confirm code worktrees are machine-local and non-code projects do not gain an unnecessary Git requirement.
- Confirm the inactive public Policy, V2 Registry, `skill-library` project, five machine roots, and managed Skill target boundary agree.
- Run `python -m unittest discover -s tests -v` and `python -m validator` from this kit's repository root.
- Run applicable repository-specific tests, builds, linters, type checks, and formatters for changed code projects.
- Inspect final diffs, status, manifest mappings, and preserved checkpoint evidence.

## Final handoff format

Return a concise report with these headings:

1. **Outcome:** category and summary.
2. **Changes:** exact paths and purpose.
3. **Verification:** commands actually run and results.
4. **Preserved data:** source, conflicts, hashes, and rollback evidence retained.
5. **Assumptions and blocks:** unresolved facts and their safe next action.
6. **Authorization still required:** each external, destructive, publishing, deployment, or force action not performed.
