# Agentic Folders v2 Design

## Status

The core architecture was approved by the operator on 2026-08-20. The synchronized Skill Library extension was approved on 2026-08-22. This document is the complete written design contract for review before the amended implementation plan proceeds.

## Purpose

Agentic Folders v2 extends the existing provider-neutral implementation kit into a complete filesystem-native project and work coordinator for Codex. It connects four daily responsibilities:

1. project routing,
2. project lifecycle management, and
3. a safe Git task lifecycle, and
4. a synchronized lifecycle for reusable reviewed Codex Skills.

The operator gives Codex a task. Codex resolves exactly one project, uses or safely creates its project folder, starts code work from the latest verified remote default branch, works on an isolated task branch rather than `main`, verifies the result, and stops for a task-specific approval before any remote integration.

V2 remains a Markdown/JSON implementation kit with small deterministic Python helpers. It is not a database, daemon, hosted agent, or autonomous background service.

## Goals

1. Add a canonical daily operating contract without overloading the installation contract.
2. Resolve existing projects deterministically and prefer the current project unless the operator explicitly names another one.
3. Prepare durable new projects safely inside approved roots and activate their routing atomically when policy and task scope allow it.
4. Keep non-code projects in the synchronized control plane when their contents are suitable for synchronization.
5. Keep active Git repositories and every `.git` directory outside the synchronized control plane.
6. Start registered code tasks from the newest verified remote default-branch commit.
7. Protect all unrelated, dirty, ahead, divergent, or unpublished local Git work.
8. Require an isolated task branch and task worktree for every code change.
9. Require a concrete review gate before remote push, pull request creation, or default-branch integration.
10. Invalidate approval when a post-review remote update materially changes the reviewed diff or its risk.
11. Support `pull_request` and `direct_merge` integration modes without force operations.
12. Preserve Registry version 1 behavior and offer only additive, explicit, reversible migration.
13. Keep project relations limited to project dependencies and related-project hints.
14. Store only durable, verified knowledge in project memory.
15. Validate every deterministic operation offline with Python standard-library tooling and local Git fixtures.
16. Maintain a synchronized, revisioned library of reusable native Codex skills with review-gated activation and safe machine-local materialization.
17. Let the operator explicitly request research-to-skill work and let Codex suggest reusable skills without silently changing the current project scope.

## Non-goals

- No Semantica, Neo4j, FalkorDB, graph database, vector database, or embedding requirement.
- No general entity graph for people, technologies, events, or knowledge nodes.
- No cloud database, second central source of truth, or automatic full-text ingestion.
- No agent daemon, background service, file watcher, or synchronized runtime log.
- No GitHub authentication manager or generic deployment runner.
- No automatic deployment, release, publication, repository creation, or visibility change.
- No automatic force push, history rewrite, destructive migration, or data deletion.
- No active Git repository inside OneDrive or any other synchronized control-plane root.
- No natural-language router implemented in Python. Codex remains responsible for semantic intent resolution.
- No autonomous research daemon, automatic web-ingestion pipeline, or background Skill synchronizer.
- No automatic activation of a newly researched or materially changed Skill.
- No conversion of one-off project facts, private project context, or ordinary documentation into global Skills.

## Approaches considered

### Documentation-only extension

This would add the operating contract and templates but leave collision checks, path containment, exclusive project preparation and Registry activation, lifecycle transitions, and approval fingerprints to free-form agent behavior. It is small but insufficiently deterministic for the safety-critical parts of V2.

### Thin deterministic standard-library core — selected

The selected approach adds a focused `agentic_folders` Python package while preserving the existing read-only `validator`. The package handles exact Registry and Policy semantics, path safety, project creation transactions, task states, review fingerprints, and structured Git preflight. Codex handles natural-language intent, relevance, implementation, review judgment, and explicitly authorized provider operations.

This is the smallest approach that makes file mutation and authorization gates reliably testable without turning the kit into a service.

### Full workflow orchestrator

A full orchestrator could execute every Git and provider operation automatically. It would require credentials, provider integrations, recovery orchestration, and a much larger trusted surface. That conflicts with the provider-neutral implementation-kit boundary and is excluded.

## Preserved architecture

### Context layers

- **Layer 0 — permanent operating rules and reusable Skills:** root and repository `AGENTS.md` files define durable safety and working rules; active reviewed Skills add reusable, selectively loaded capabilities without overriding those rules.
- **Layer 1 — root router:** root `CONTEXT.md` selects one domain or project scope.
- **Layer 2 — domain and project routers:** domain contexts narrow routing; project contexts resolve source-of-truth locations and selectively declared context.
- **Layer 3 — repository-local truth:** code, repository instructions, tests, specifications, plans, and code-project memory remain in the active repository.

### Storage planes

- **Synchronized control plane:** Policy, Registry, routers, durable non-secret context, non-code projects, code-project pointers, and the canonical revisioned Skill Library.
- **Machine-local data plane:** active clones, task worktrees, dependencies, caches, locks, machine mappings, reconstructible task state, and generated native Codex Skill installations.
- **Remote history plane:** canonical Git history and transfer between computers.

An active `.git` directory is forbidden in the synchronized control plane. Synchronization of the control plane does not imply synchronization of active Git repositories.

## Canonical operating documents

`IMPLEMENT_WITH_AI.md` remains the canonical installation, migration, and first-time bootstrap contract.

`OPERATE_WITH_AI.md` becomes the canonical daily operating contract. It defines:

- scope resolution,
- existing-project and new-project handling,
- non-code project work,
- code-project preparation,
- implementation and verification,
- review and approval,
- post-approval re-fetch and integration,
- remote verification, and
- cleanup and final reporting.

The focused supporting documents are:

- `docs/task-lifecycle.md` for task states, evidence, approval scope, invalidation, and recovery;
- `docs/code-project-workflow.md` for Git identity, fetch, isolation, dirty-worktree protection, integration modes, verification, and cleanup;
- `docs/skill-library.md` for Skill research, immutable revisions, validation, review, activation, invocation, local materialization, and rollback.

## Deterministic core

The new `agentic_folders` package uses Python 3.11+ and only the standard library. Its conceptual units are:

- `models.py`: immutable or validated domain records and structured results;
- `registry.py`: V1/V2 loading, exact resolution, collision checks, relations, and optional migration;
- `policy.py`: synchronized Policy validation and machine-local root mapping;
- `projects.py`: real-path containment, duplicate detection, locks, staging, exclusive final-directory reservation, and Registry activation;
- `tasks.py`: lifecycle transitions, review evidence, approval scope, and integration eligibility;
- `git_preflight.py`: structured read-only Git identity, status, ref, and worktree evidence;
- `skills.py`: Skill revision validation, content fingerprints, activation compare-and-swap, resolution, and managed local materialization;
- `cli.py` and `__main__.py`: deterministic JSON-capable commands for the preceding operations.

The existing `validator` remains read-only and keeps its public command:

```text
python -m validator
```

It may reuse shared validation functions, but it does not create projects, mutate Git state, or perform external actions.

The deterministic core does not push, merge, create pull requests, deploy, release, or create repositories. It returns validated evidence and permitted action plans. Codex performs concrete approved operations through the available host and provider tools.

## Daily scope resolution

Every substantive request resolves to exactly one primary project. Resolution uses this precedence:

1. explicitly named Stable ID, repository identity, or project path;
2. current opened project or Git repository;
3. exact Registry project name or alias;
4. unique domain-and-context match determined by Codex;
5. new-project evaluation.

An explicit reference to a different project overrides the current directory. Otherwise, a verified current project is the default scope and similar wording must not redirect work elsewhere or create a duplicate project.

### Current code-project detection

1. Ask Git for the current worktree root without changing state.
2. Read canonical remote identities and the current common Git directory.
3. Match a credential-free canonical remote identity to exactly one registered code project.
4. Reject zero, multiple, or conflicting matches rather than guessing.
5. Confirm the resolved worktree is outside every synchronized root.

### Current non-code-project detection

1. Resolve the current path and every candidate project path without crossing an unchecked symlink or reparse boundary.
2. Consider only registered non-code paths inside approved synchronized roots.
3. Select the longest containing `syncedPath` match.
4. Reject equal or conflicting matches.

### Exact Registry matching

Stable IDs are canonical lowercase kebab-case. The optional lookup prefix `project:` is syntax and is not stored as part of an ID.

Names and aliases are normalized with Unicode normalization, leading/trailing whitespace removal, internal whitespace collapse, and Unicode case folding. Exact normalized equality is required. Fuzzy matching is reserved for Codex's domain/context step and must yield one unambiguous project.

Only Root, the relevant Domain, the selected Project Context, and task-relevant repository context are loaded. Other projects and relations are not loaded by default.

## Registry version 2

The Registry remains the canonical project index. The root shape is:

```json
{
  "version": 2,
  "projects": []
}
```

### Shared project fields

Every V2 project contains:

- `id`: portable lowercase kebab-case Stable ID;
- `name`: human-readable project name;
- `kind`: `code` or `non-code`;
- `aliases`: one or more alternate names, unique after normalization;
- `workspaceContext`: portable control-plane or repository-relative context path;
- `domainContexts`: zero or more portable Domain Context paths;
- `status`: project lifecycle status;
- optional `archivePath`: portable preserved-source location or `null`;
- optional `dependsOn`: project-ID array;
- optional `relatedTo`: project-ID array.

Allowed shared statuses are `active`, `paused`, and `archived`. Code projects additionally allow `local-only`.

IDs, names, aliases, Repository identities, synchronized project paths, and local directory segments must be collision-free under their defined canonical forms.

### Code-project fields

An active, paused, or archived code project contains:

- `repository`: canonical credential-free repository identity;
- `cloneUrl`: credential-free clone URL matching `repository`;
- `localDirectory`: one portable directory segment under `<LOCAL_CLONE_ROOT>`;
- `defaultBranch`: explicit valid Git branch name, normally `main`;
- `integrationMode`: `pull_request` or `direct_merge`.

A `local-only` project contains `localDirectory`, `defaultBranch`, and `integrationMode`. `repository` and `cloneUrl` may be absent until separate repository-creation and initial-publication authorization is given.

Code entries must not contain `syncedPath`.

### Non-code-project fields

A non-code project contains:

- `syncedPath`: portable path under a policy-approved synchronized project root.

Non-code entries must not contain `repository`, `cloneUrl`, `localDirectory`, `defaultBranch`, or `integrationMode`, and must not use `local-only` status.

### Project relations

`dependsOn` and `relatedTo` are the only supported project relation types.

`dependsOn` references must exist, must not reference the containing project, and must form an acyclic directed graph. A dependency is loaded only when the concrete task affects a shared interface, build, test, migration, or verification boundary.

`relatedTo` references must exist and must not reference the containing project. The query layer treats the relation as symmetric even when it is declared in only one project. It is a routing hint and never causes automatic context loading.

No arbitrary entity, relation, or knowledge-node model is introduced.

## Registry V1 compatibility and migration

The V2 loader and repository validator accept exact Registry V1 and exact Registry V2 documents in parallel. They reject mixed version shapes and unknown fields.

A V1 Registry is used without on-disk changes. The runtime adapter supplies only conservative in-memory defaults:

- no Standing Authorization is inferred;
- missing project name uses the Stable ID as a display fallback without creating a new alias;
- missing project status behaves as `active`;
- a missing Default Branch is resolved from verified remote metadata and must be unique, otherwise code preparation is blocked;
- missing integration mode behaves as `pull_request` unless an active valid Policy explicitly selects another supported default;
- absent relations behave as empty arrays;
- existing exact ID and alias routing continues to work.

Migration is optional and never automatic. The migration flow is:

1. load and validate V1;
2. derive a proposed V2 candidate;
3. validate the candidate;
4. show a semantic preview without writing by default;
5. on explicit write, create a separate `workspaces.v2.json` candidate without overwriting V1;
6. on explicit promotion, re-read both files, revalidate, keep a timestamped V1 backup, and atomically replace the canonical Registry file.

Registry migration does not move project directories, Git clones, worktrees, or history. Restoring the preserved V1 file rolls back the Registry migration.

## Workspace Policy and machine configuration

### Authorization layers

V2 distinguishes three independent concepts:

- **Capability:** the host or tool can technically access a filesystem, Git repository, or provider.
- **Policy:** the operator deliberately configured recurring permission for a narrow class of safe operations.
- **Task authorization:** the operator approved one concrete reviewed repository, branch, diff fingerprint, and integration plan.

Capability is never authorization. GitHub access alone is never permission to push or merge.

### Synchronized Policy

`WORKSPACE_POLICY.json` is synchronized and portable. Its schema version is independent of the Registry version.

The reusable public template is inactive and conservative:

```json
{
  "version": 1,
  "active": false,
  "projectCreation": {
    "approvedRootIds": ["sync-projects"],
    "autoCreateInsideApprovedRoots": false,
    "requireApprovalWhenAmbiguous": true
  },
  "git": {
    "readRegisteredRemotes": false,
    "fetchRegisteredRepositories": false,
    "cloneRegisteredRepositories": false,
    "createLocalTaskBranches": false,
    "createLocalTaskWorktrees": false,
    "commitLocalTaskBranches": false,
    "pushBeforeReviewApproval": false,
    "requireApprovalBeforeIntegration": true,
    "defaultIntegrationMode": "pull_request",
    "deleteRemoteTaskBranchAfterIntegration": false,
    "allowForceOperations": false
  },
  "skills": {
    "canonicalProjectId": "skill-library",
    "localRootId": "local-skills",
    "autoCreateDraftsFromExplicitRequests": false,
    "autoInstallActiveRevisions": false,
    "allowImplicitInvocation": false,
    "requireApprovalBeforeActivation": true,
    "allowReviewedScripts": false
  }
}
```

The desired operator mode deliberately enables safe creation, registered-repository reads, fetch/clone, and local task Git operations. It must preserve these invariants:

- `pushBeforeReviewApproval` is exactly `false`;
- `requireApprovalBeforeIntegration` is exactly `true`;
- `allowForceOperations` is exactly `false`;
- deployment, release, repository creation, visibility change, and history rewrite receive no Standing Authorization.

An operator-configured instance expressing the requested mode is:

```json
{
  "version": 1,
  "active": true,
  "projectCreation": {
    "approvedRootIds": ["sync-projects"],
    "autoCreateInsideApprovedRoots": true,
    "requireApprovalWhenAmbiguous": true
  },
  "git": {
    "readRegisteredRemotes": true,
    "fetchRegisteredRepositories": true,
    "cloneRegisteredRepositories": true,
    "createLocalTaskBranches": true,
    "createLocalTaskWorktrees": true,
    "commitLocalTaskBranches": true,
    "pushBeforeReviewApproval": false,
    "requireApprovalBeforeIntegration": true,
    "defaultIntegrationMode": "pull_request",
    "deleteRemoteTaskBranchAfterIntegration": false,
    "allowForceOperations": false
  },
  "skills": {
    "canonicalProjectId": "skill-library",
    "localRootId": "local-skills",
    "autoCreateDraftsFromExplicitRequests": true,
    "autoInstallActiveRevisions": true,
    "allowImplicitInvocation": true,
    "requireApprovalBeforeActivation": true,
    "allowReviewedScripts": true
  }
}
```

This configured example documents semantics; only the operator's deliberately installed local Workspace Policy is Standing Authorization.

Unknown Policy fields are rejected. Host and tool permissions continue to apply even when Policy permits an operation.

### Machine-local root mapping

Each computer has a non-synchronized machine configuration under `<LOCAL_RUNTIME_ROOT>`, for example `machine.json`:

```json
{
  "version": 1,
  "roots": {
    "sync-projects": "<SYNC_PROJECTS_ROOT>",
    "local-clones": "<LOCAL_CLONE_ROOT>",
    "local-tasks": "<LOCAL_TASK_ROOT>",
    "local-runtime": "<LOCAL_RUNTIME_ROOT>",
    "local-skills": "<LOCAL_CODEX_SKILL_ROOT>"
  }
}
```

The placeholders denote operator-selected absolute paths and are never literal installed values. The installed file may contain machine paths because it is local and non-canonical; public examples and synchronized files must not contain private user paths.

The configuration location is supplied explicitly through a CLI `--machine-config` argument, the documented `AGENTIC_FOLDERS_MACHINE_CONFIG` environment variable, or the host product's verified bootstrap configuration. The environment variable stores only the path to this non-secret file. There is no inferred home-directory fallback, which avoids a circular lookup for `<LOCAL_RUNTIME_ROOT>`.

`local-skills` points to the operator-approved managed installation area for Agentic Folders Skills, normally below the native Codex Skill root. It must be outside synchronized roots. Its installed children are generated data, not canonical Skill source.

Missing or invalid mappings block the affected operation. The system never guesses an absolute code, task, runtime, or Skill-installation path.

## Existing-project workflow

After one project resolves:

1. resolve its Stable ID;
2. load only Root, relevant Domain, Project Context, and task-relevant sources;
3. verify project status permits work;
4. determine `code` or `non-code` behavior;
5. operate only within the resolved scope unless a declared dependency becomes concretely relevant.

Paused or archived projects require an explicit operator decision before ordinary new work resumes.

## New-project decision

A new project is justified only when at least one durable boundary exists: independent purpose, files or deliverables, status, decisions, code or repository, meaningful independent continuation, or clear separation from existing projects.

An isolated file, quick experiment, subtask, naming variant, or alias is not a new project.

Automatic creation is allowed only when all of the following are true:

- no existing project or preserved folder plausibly represents the work;
- the work is durable and independently scoped;
- the project kind and Domain are unambiguous;
- ID, name, aliases, Repository identity, paths, and local directory do not collide;
- sensitive-data handling is understood and allowed;
- the target root is explicitly approved by active Policy;
- the normalized real target remains inside that approved root;
- no unchecked symlink or reparse boundary is crossed;
- no GitHub repository creation, publication, or other external mutation is required.

If two projects plausibly match, a Domain is security-sensitive or unclear, a same-project folder may already exist, a target is outside approved roots, or sensitive data is unresolved, Codex asks one precise question or returns `BLOCKED`.

## Exclusive project skeleton preparation and atomic routing activation

Project creation uses one Registry activation point rather than pretending that multiple ordinary files can be atomically committed as a filesystem transaction.

1. Read and validate Registry, Policy, and machine mappings.
2. Acquire a machine-local creation lock and record a Registry content fingerprint.
3. Normalize all identifiers and paths; repeat collision and containment checks.
4. Inspect existing same-kind directories and reject possible duplicates.
5. Create the minimal skeleton in a unique temporary sibling directory on the same volume as the final target.
6. Write `CONTEXT.md`, `PROJECT_MEMORY.md`, and any required project pointer files.
7. Validate the staged skeleton and ensure it contains no active `.git` directory in a synchronized root.
8. Exclusively reserve the final directory, prove that the reservation is still operation-owned, and populate it from the validated stage. The directory remains unregistered and unroutable at this point; no cross-platform atomic directory-rename guarantee is claimed.
9. Re-read Registry and compare its fingerprint. Re-run all ID, alias, path, and folder collision checks.
10. Build and validate the updated Registry document, then atomically replace the Registry file. This Registry replacement is the only atomic routing-activation point.
11. Mark the operation successful only after the newly active Registry route resolves to the complete skeleton.

Root and Domain routers contain a stable instruction to consult the Registry as the dynamic project index. They do not duplicate a mutable project list. The project leaf already exists before Registry activation, so Registry promotion makes the route consistent without a multi-file commit illusion.

On partial failure, existing data is never deleted. A prepared but unregistered directory may remain and is reported with an exact recovery action, but it is never treated as a valid route.

## Non-code project lifecycle

Suitable non-code projects live directly in the synchronized control plane:

```text
<SYNC_ROOT>/
└── projects/
    └── <PROJECT_ID>/
        ├── CONTEXT.md
        ├── PROJECT_MEMORY.md
        └── project deliverables
```

For a non-code task Codex:

1. checks synchronization state, conflict copies, duplicate folders, and path containment;
2. loads the project context and relevant existing files;
3. performs the requested non-destructive work inside the selected project;
4. preserves existing data and avoids parallel truths or unnecessary copies;
5. verifies the deliverable;
6. updates project memory only for durable verified facts or decisions;
7. transitions from `VERIFIED` directly to `COMPLETED` when no risky action remains.

The concrete task authorizes ordinary non-destructive edits in the resolved project. Deletion, irreversible migration, broad overwrite, movement outside approved roots, publication, external sending, permission changes, and unresolved sensitive-data processing require explicit approval.

## Registered code-project preparation

### Repository resolution

1. Resolve the Registry entry and expected Repository identity.
2. Validate that `cloneUrl` matches the credential-free Repository identity.
3. Resolve `<LOCAL_CLONE_ROOT>/<localDirectory>` using the current machine mapping.
4. Confirm the real local path stays outside every synchronized root and does not cross an unchecked link boundary.
5. If no clone exists and active Policy permits it, clone only the registered identity.
6. If a clone exists, verify its remote identity and inspect every worktree without changing state.

### Latest remote basis

For an existing clone:

1. verify the expected `origin` identity;
2. record `git status`, current branch, worktree list, and relevant refs;
3. run `git fetch origin --prune` only when active Policy permits registered-repository fetch;
4. verify `origin/<defaultBranch>` exists and record its exact commit;
5. use that remote-tracking commit as the task basis.

The workflow never blindly runs `git pull` and never assumes local `main` is clean, current, or safe.

### Dirty-worktree protection

Uncommitted, unpublished, ahead, or divergent work is never reset, deleted, overwritten, automatically stashed, or mixed into the new task.

If the primary clone is dirty or divergent, Codex attempts to create a separate task worktree directly from the verified remote-tracking commit. If Git cannot do so without altering existing work, the task becomes `BLOCKED` and all resources are preserved.

### Task identity and isolation

Each code task uses:

```text
task-id:  YYYYMMDD-<8-char-digest>
branch:   codex/<task-id>-<short-slug>
worktree: <LOCAL_TASK_ROOT>/<project-id>/<task-id>
```

The digest derives from the Stable Project ID, normalized task title, and verified basis SHA. Slugs are lowercase ASCII kebab-case, bounded in length, and valid under Git ref rules.

A previously existing task identity may be reused only when its stored Project ID, basis SHA, branch, worktree, and task evidence match exactly. Otherwise the collision returns `BLOCKED`.

The task branch and separate task worktree are created directly from `origin/<defaultBranch>`. Codex never performs feature work on the default branch.

## Repository task context and implementation

Inside the isolated task worktree Codex reads:

- all applicable `AGENTS.md` and `AGENTS.override.md` files;
- repository `CONTEXT.md`, `PROJECT_MEMORY.md`, and compatible repository instruction files;
- relevant specifications and plans;
- current Git status and task basis;
- relevant source, tests, configuration, and documentation.

It does not indiscriminately load the entire repository or unrelated project contexts.

Features and bug fixes follow test-driven development:

1. add a focused failing test;
2. run it and confirm the expected failure;
3. implement the smallest correct change;
4. run the focused test and relevant regression checks;
5. run applicable linters, type checks, builds, and validators;
6. inspect the final diff and repository status;
7. create clean local commits on the task branch when Policy permits.

No remote push, pull request, merge, deployment, release, or publication occurs during implementation and verification.

## Task-state model

The lifecycle is:

```text
RECEIVED
→ RESOLVED or NEW_PROJECT
→ PREPARED
→ WORKING
→ VERIFIED
→ AWAITING_APPROVAL
→ INTEGRATING
→ COMPLETED
```

Side states are:

```text
BLOCKED
CONFLICT
FAILED
APPROVAL_INVALIDATED
```

Non-code work may transition directly from `VERIFIED` to `COMPLETED` when no risky action remains. Code work with remote integration must pass through `AWAITING_APPROVAL`.

If state is persisted, it is machine-local at:

```text
<LOCAL_RUNTIME_ROOT>/tasks/<task-id>/state.json
```

The file stores only reconstructible operational evidence:

- schema version, Task ID, Project ID, and lifecycle state;
- Repository identity, Default Branch, task branch, and worktree path;
- basis ref and basis commit;
- current head and tree commits;
- sorted changed paths and file modes;
- stable patch fingerprint and binary target-blob hashes;
- executed, passed, failed, skipped, and unavailable checks;
- review time and exact reviewed evidence;
- task-specific approval evidence after explicit approval.

It contains no chat transcript, hidden reasoning, volatile branch inventory, secret, or synchronized canonical history. It may be reconstructed from Registry, Policy, and Git and safely deleted after verified completion.

Invalid state transitions are rejected by the deterministic core.

## Review evidence and `AWAITING_APPROVAL`

`AWAITING_APPROVAL` means all of the following are true:

- the task worktree is clean;
- all intended work is locally committed on the isolated task branch;
- the basis SHA, head SHA, tree SHA, changed paths, modes, and review fingerprints are frozen;
- executed and unavailable checks are reported exactly;
- risks and limitations are disclosed;
- no task remote mutation has occurred.

The review fingerprint combines:

- a stable Git patch ID for the complete basis-to-head textual change;
- a sorted canonical list of changed paths and modes generated with rename detection disabled;
- target blob hashes for binary files;
- the reviewed head and tree identities.

The required review report contains:

```text
Project:
Repository:
Task Branch:
Basis Commit from origin/default:
Current Task Commit:
Changed Files:
Functional Summary:
Tests and Results:
Checks Not Run:
Risks:
Known Limitations:
Planned Integration:
```

It includes the final diff or a precise diff summary and names every remote action that would follow approval. The final question is explicit:

```text
Approval to integrate this change into main?
```

The original task, a general earlier permission, or technical provider access is not integration approval.

## Concrete approval scope

An explicit response such as `Approved`, `Approval to merge`, `Merge`, or `Integrate into main` authorizes only:

- the named Repository,
- the named task branch,
- the frozen reviewed diff fingerprint,
- the described integration mode,
- the current task.

It may authorize rechecking the remote, fetching, pushing the approved task branch, creating one pull request when configured, integrating into the configured Default Branch, verifying the result, synchronizing safe local state, and cleaning verified task resources.

It does not authorize other repositories, additional unreviewed changes, deployments, releases, force operations, history rewrites, visibility changes, repository deletion, or repository creation.

## Post-approval re-fetch and invalidation

Approval does not permit a blind merge. Before integration Codex:

1. re-verifies provider and local Repository identity;
2. runs `git fetch origin --prune`;
3. records the new `origin/<defaultBranch>` commit;
4. compares it with the reviewed basis;
5. validates that the task head and review evidence still match the approved state.

If the remote basis is unchanged, integration may proceed under the configured mode.

If the remote basis advanced, Codex may bring the task branch onto the new basis only without overwriting other work. Approval remains valid only when all of the following are established:

- the update is conflict-free and purely technical;
- the changed paths and file modes are unchanged;
- the stable textual patch fingerprint is unchanged;
- binary target-blob hashes are unchanged;
- all relevant checks are rerun successfully;
- Codex verifies that behavior, scope, and risk did not materially change.

Conflicts, manual conflict resolution, changed paths or modes, changed patch or binary content, new behavior, new risk, failed required checks, a different unreviewed task commit, or uncertainty about equivalence transitions the task to `APPROVAL_INVALIDATED`. A new review report and new approval are then required.

A conflict transitions to `CONFLICT`, preserves branch and worktree, and reports precise recovery information. It is never improvised directly on the Default Branch.

## Integration modes

### `pull_request` — default

1. Push the exact approved task branch after the post-approval gate succeeds.
2. Create one pull request targeting the configured Default Branch.
3. Observe repository rules, branch protection, and required checks.
4. Do not merge while required checks are pending or failing.
5. Merge using an allowed repository method.
6. Record the provider-reported merge, squash, or rebase result commit.
7. Fetch and verify the remote Default Branch contains the reported result.

Provider and repository rules override the kit's preference. Failure or missing required checks leaves the task uncompleted and preserves its resources.

### `direct_merge` — explicit project configuration only

1. Rebase or otherwise fast-forward the task branch onto the newest verified `origin/<defaultBranch>` without changing its approved semantics.
2. Rerun all relevant checks.
3. Push the exact task head to `refs/heads/<defaultBranch>` with a normal non-force push.
4. Let Git reject any non-fast-forward race.
5. Fetch and verify that the remote Default Branch equals the expected task head.

Direct merge does not require checkout or mutation of a dirty, ahead, or divergent local Default Branch. Force push and force-with-lease are prohibited.

## Remote verification and cleanup

Provider response and a final Git fetch must agree.

For `direct_merge`, `origin/<defaultBranch>` must equal the expected integrated task head.

For `pull_request`, the provider-reported result commit must be equal to or an ancestor of the fetched remote Default Branch according to the provider's merge mode. The final report records the resulting remote SHA.

Cleanup begins only after successful remote verification:

1. remove the task worktree only when it is clean and points to the verified integrated task;
2. remove the local task branch only when its reviewed content is fully integrated;
3. remove the remote task branch only when Policy permits it;
4. fast-forward local Default Branch only when it is clean, contains no unique commits, and can advance without rewriting history;
5. preserve and report every unrelated, dirty, ahead, divergent, or unverifiable resource.

The completion report contains:

```text
Repository:
Merged PR or Commit:
Remote Default-Branch SHA:
Tests:
Cleaned Local Resources:
Preserved Resources:
Actions Not Performed:
```

## New code projects

When a task needs a new code project and no existing Repository is referenced:

1. create a code-project Registry entry with `local-only` status;
2. create the synchronized project pointer and context;
3. create the local code directory outside every synchronized root;
4. initialize local Git with the configured Default Branch, normally `main`;
5. create an isolated task branch and worktree for actual implementation;
6. implement, test, commit locally, and present `AWAITING_APPROVAL`.

Creating or publishing a GitHub Repository requires separate explicit authorization covering Owner, Repository name, visibility, Default Branch, and initial push. Until then, no Remote identity is invented and the project remains `local-only`.

If the task already names an existing Repository identity, Codex verifies it and may clone or fetch only under Registry and active Policy rules.

## Synchronized Skill Library

### Scope and routing

The Skill Library is one registered synchronized non-code system project with Stable ID `skill-library`. Individual Skills are not Registry projects and do not add a new project relation type.

Skill creation, research, revision, review, activation, retirement, and rollback resolve to `project:skill-library`. Loading an already active Skill supplements the current project's context and does not change that project's primary scope.

When Codex notices a potentially reusable workflow while working in another project, it may suggest a separate Skill Library task. It must not silently switch scope or copy project-private context into a global Skill. An explicit operator request such as “research this and make it a Skill” resolves directly to the Skill Library project.

### Canonical layout

The synchronized canonical layout is:

```text
<SYNC_ROOT>/projects/skill-library/
├── CONTEXT.md
├── PROJECT_MEMORY.md
└── skills/
    └── <skill-id>/
        ├── skill.json
        └── revisions/
            └── <revision-id>/
                ├── SKILL.md
                ├── references/
                │   └── sources.md
                ├── scripts/
                ├── assets/
                └── agents/
                    └── openai.yaml
```

Only files actually needed by a Skill are present. `SKILL.md` is the only universally required revision file. `references`, `scripts`, `assets`, and `agents/openai.yaml` are optional and follow the native Codex Skill conventions. A research-to-Skill Draft is a stricter workflow: it must contain a valid `references/sources.md` table before it can reach review.

The source-evidence state is always approval-bound. When `references/sources.md` is absent, its digest is the lowercase SHA-256 of empty bytes (`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`). Adding, removing, or changing the file changes the bound evidence state and requires a fresh activation plan and approval.

Skill IDs use lowercase letters, digits, and hyphens, are shorter than 64 characters, and equal both the Skill directory name and the `name` value in `SKILL.md` frontmatter.

Revision IDs have the form `YYYYMMDD-<12-hex-content-digest>`. The digest is derived from a canonical sorted tree of relative paths, modes, and SHA-256 file hashes for the revision. Revision directories are immutable after they are referenced by `skill.json`; changed bytes invalidate their revision ID and block activation or installation.

### Skill metadata

Each exact `skill.json` contains:

```json
{
  "version": 1,
  "id": "example-skill",
  "displayName": "Example Skill",
  "status": "active",
  "invocationMode": "automatic",
  "allowReviewedScripts": false,
  "activeRevision": "20260822-0123456789ab",
  "reviewRevision": null
}
```

Allowed status values are `draft`, `active`, and `retired`. Invocation mode is `automatic` or `explicit-only`.

- A new Draft has `activeRevision: null` and one `reviewRevision`.
- An active Skill may keep its previous immutable `activeRevision` while a different `reviewRevision` awaits review.
- Activation atomically moves the reviewed revision pointer to `activeRevision`, clears `reviewRevision`, and sets status `active`.
- Retirement disables loading and installation but does not delete revisions.
- Rollback is an explicit reviewed pointer change to a previously valid revision.

No central Skill Registry is added. Each Skill directory and its exact metadata are its canonical source of truth.

### Native Skill contract

`SKILL.md` contains concise YAML frontmatter with required `name` and `description`, followed by focused Markdown instructions. The description must state what the Skill does and when it applies precisely enough for automatic selection without attracting unrelated tasks.

Automatic native invocation is the default. `explicit-only` is represented in optional `agents/openai.yaml` using the supported invocation policy. Detailed conditional guidance belongs in linked `references`; deterministic repeated mechanics may use reviewed `scripts`; generated-output inputs belong in `assets`.

Skills contain only non-obvious durable guidance that changes future decisions. Generic advice, copied manuals, one-off findings, Chat transcripts, hidden reasoning, secrets, credentials, private project data, and speculative rules are prohibited.

### Research-to-Skill lifecycle

The lifecycle is:

```text
RESEARCH_REQUESTED
→ SOURCES_COLLECTED
→ DRAFT
→ VALIDATED
→ AWAITING_APPROVAL
→ ACTIVE
```

Codex performs research and source evaluation; the deterministic package does not implement a research agent or web crawler.

For a research-to-Skill task Codex:

1. defines the intended recurring requests and exclusions;
2. gathers authoritative or primary sources appropriate to the topic;
3. records each source, verification date, and the specific statement it supports in `references/sources.md`;
4. writes the smallest useful native Skill revision;
5. validates naming, frontmatter, contained links/resources, scripts, sources, secrets, and unfinished content;
6. runs scripts and observable behavior checks appropriate to risk;
7. uses an independent forward test for complex or security-sensitive Skills when delegation is available and authorized;
8. presents the revision, sources, trigger behavior, exclusions, permissions, tests, risks, and exact activation action;
9. stops at `AWAITING_APPROVAL`.

An explicit Skill-research request authorizes research and Draft creation inside the approved Skill Library root. It does not authorize activation. Codex may propose a Skill when a workflow appears reusable, but proposal alone authorizes neither research cost nor a persistent Draft outside the current task scope.

### Activation approval

Skill activation changes future cross-project behavior and always requires concrete approval for:

- Skill ID;
- exact review revision and content digest;
- invocation mode;
- whether reviewed scripts may be installed;
- sources and forward-test results;
- current active revision being replaced, if any.

General Workspace Policy, an earlier Skill approval, or permission to edit the Skill Library is not activation approval.

Before activation the helper re-reads and validates `skill.json`, verifies the immutable review revision digest, compares the expected active pointer, and repeats collision and content checks. It then atomically replaces `skill.json`. Concurrent metadata or revision changes return `SKILL_CHANGED` and preserve every revision.

### Invocation and precedence

Active Skills resolve in this order:

1. explicit `$skill-name` or exact Skill ID;
2. exact active Skill display name;
3. one unique active `automatic` description match selected by Codex;
4. no Skill.

Draft, retired, invalid, digest-mismatched, and `explicit-only` Skills never participate in implicit invocation. Ambiguous automatic matches load none and may trigger one precise question.

The deterministic CLI accepts automatic candidate IDs only with an explicitly supplied, valid Workspace Policy and passes the effective `can_invoke_skills_implicitly` decision into resolution. An absent, inactive, or disabled Policy selects no implicit Skill. Exact explicit ID or display-name resolution remains read-only and available without Policy; it grants no action authorization.

Skill instructions are subordinate to host/system instructions, Workspace Policy, applicable `AGENTS.md`, project context, security boundaries, and concrete Task Authorization. Activating a Skill grants no permission to execute its scripts or perform external or destructive actions.

If an active canonical Skill was approved after the current Codex session's native catalog was created, Codex may read its validated canonical `SKILL.md` directly for the current task. Native automatic discovery is guaranteed only after materialization and a new session/catalog refresh.

### Machine-local materialization

The approved active revision is materialized at:

```text
<LOCAL_CODEX_SKILL_ROOT>/<skill-id>/
```

The installed directory is generated machine-local data. It contains the active revision plus `.agentic-folders-managed.json` with Skill ID, canonical revision, tree digest, and previous managed digest. It is never the canonical source.

Materialization is allowed automatically only when active Policy permits `autoInstallActiveRevisions`. It:

1. validates the synchronized active revision and machine root;
2. prepares and validates a sibling local staging copy;
3. refuses an existing target without a matching managed marker;
4. verifies the target's current digest before replacement;
5. moves the old managed installation to a unique recovery backup;
6. installs the staged active revision;
7. verifies the installed tree and marker;
8. removes the operation-owned backup only after verification.

Failure restores the previous verified managed installation when possible or preserves staged/backup resources with exact recovery evidence. Unmanaged local Skills are never overwritten, moved, or deleted.

Once one revision is approved, materializing that same digest on another configured computer needs no new activation approval when Policy permits it.

### Deterministic Skill support

`agentic_folders.skills` provides:

- strict metadata and native revision validation;
- canonical tree fingerprints and immutable revision checks;
- Draft preparation without activation;
- activation compare-and-swap;
- exact explicit and implicit-resolution candidate filtering;
- safe managed local materialization and rollback evidence.

The CLI exposes preview-first commands:

```text
skill validate
skill prepare
skill activate
skill sync
skill resolve
```

Mutation commands require explicit apply flags. Activation still requires the concrete review approval in the operating contract; the CLI does not infer authorization from file contents.

## Context and memory

### `CONTEXT.md`

Project Context answers:

- What project is this?
- Where is its source of truth?
- Which additional contexts may be loaded for a concrete task?

It contains no volatile task history.

### `PROJECT_MEMORY.md`

The standardized compatible structure is:

```text
## Last Verified
## Project Overview
## Current State
## Architecture and Key Paths
## Commands and Verification
## Decisions
## Dependencies
## Important Findings
## Known Pitfalls
## Open Issues and Risks
## Recent Material Changes
```

Durable decisions use a stable project-scoped Decision ID, date, status, decision, rationale, and repo-relative or public source references. Sources remain ordinary human-readable references; no ingestion or graph store is added.

Code-project memory remains in the Repository and is reviewed and integrated with the task branch. Non-code project memory remains in the synchronized project folder. Root memory changes only for verified workspace-wide architecture, routing, or operating rules.

Chat transcripts, reasoning traces, execution logs, temporary branch lists, unverified claims, and secrets are prohibited.

## Structured outcomes and recovery

Deterministic commands return human-readable output by default and stable JSON when requested. Structured results contain:

- `status`,
- stable error `code`,
- concise redacted `message`,
- non-secret `evidence`, and
- exact safe `recovery` guidance.

Representative stable codes are:

- `AMBIGUOUS_PROJECT`,
- `POLICY_INACTIVE`,
- `PATH_OUTSIDE_ROOT`,
- `IDENTITY_MISMATCH`,
- `REGISTRY_CHANGED`,
- `DIRTY_WORKTREE_BLOCKED`,
- `APPROVAL_REQUIRED`,
- `APPROVAL_INVALIDATED`, and
- `REMOTE_VERIFICATION_FAILED`,
- `SKILL_APPROVAL_REQUIRED`,
- `SKILL_CHANGED`,
- `SKILL_REVISION_INVALID`, and
- `SKILL_UNMANAGED_TARGET`.

Failures do not trigger hidden cleanup. Prepared directories, task branches, worktrees, and evidence remain until their safe disposition is verified. Diagnostics never echo credentials, secret values, or rejected private paths into public artifacts.

## Security invariants

- Active Git metadata never exists in the synchronized control plane.
- Registry and Policy identities are credential-free.
- Public templates contain no real authorization, private paths, identities, or secrets.
- An inactive or absent Policy grants no Standing Authorization.
- Remote writes require both a permitting project configuration and a concrete approved review fingerprint.
- Force push, force-with-lease, history rewrite, deployment, release, repository creation, visibility change, and destructive actions are never automatically authorized.
- Existing data and unrelated Git work are preserved by default.
- Real-path containment is checked before every project or task directory mutation.
- Symlink and Windows reparse boundaries are not crossed without resolved containment proof.
- Provider results are independently verified through fetched remote history.
- Draft or retired Skills are never installed or implicitly loaded.
- Active Skill revision bytes must match their immutable content-derived revision ID.
- Skill activation requires concrete revision-specific review approval even when Skill materialization is allowed by Policy.
- Skills and Skill scripts cannot override Workspace Policy, project rules, or Task Authorization.
- Unmanaged machine-local Skills are never overwritten, moved, or deleted.

## Documentation and templates

V2 adds at least:

- `OPERATE_WITH_AI.md`;
- `docs/task-lifecycle.md`;
- `docs/code-project-workflow.md`;
- `docs/skill-library.md`;
- a synchronized Workspace Policy template and schema;
- a machine-local root-mapping example and schema;
- Registry V2 example while preserving the V1 example;
- Root Agent, Root Router, Domain Router, Code Context, Non-Code Context, Repository Agent, repository-memory, and non-code-memory templates;
- an optional machine-local task-state schema and example.
- a registered `skill-library` non-code system-project template;
- native Skill metadata, revision, source-reference, managed-installation, and review-report examples.

V2 updates consistently:

- `README.md`;
- `QUICKSTART.de.md`;
- `IMPLEMENT_WITH_AI.md`;
- `docs/architecture.md`;
- `docs/implementation-guide.md`;
- `docs/routing-and-context.md`;
- `docs/multi-computer-workflow.md`;
- `docs/migration-safety.md`;
- `docs/security-boundaries.md`;
- `docs/troubleshooting.md`;
- Registry schema and examples;
- templates;
- Fictional Workspace;
- repository `PROJECT_MEMORY.md`.
- Skill Library documentation, Policy fields, machine mapping, templates, and fictional scenarios.

English remains the primary repository language. `QUICKSTART.de.md` remains the concise German orientation.

## Fictional end-to-end workspace

The fictional workspace contains validated files and a human-readable scenario guide covering:

- **A — existing non-code project:** alias match, synchronized folder, work, verification, durable memory update;
- **B — new non-code project:** no match, Stable ID, exclusive unroutable skeleton preparation, atomic Registry activation, work;
- **C — existing code project:** Repository match, verified fetch, task branch/worktree, checks, `AWAITING_APPROVAL`;
- **D — approved integration:** explicit approval, re-fetch, equivalent rebase when needed, checks, pull request, merge, remote verification;
- **E — ambiguous routing:** two plausible projects, no new folder, one precise question;
- **F — dirty worktree:** unrelated work preserved, separate worktree or `BLOCKED`;
- **G — new code project without remote:** local code project, `local-only`, no automatic publication.
- **H — researched Skill Draft:** explicit request, source-backed immutable revision, validation, behavior test, `AWAITING_APPROVAL`, no activation;
- **I — approved Skill activation and second-computer install:** exact revision approval, atomic pointer update, managed local materialization, native/explicit resolution, and safe rollback evidence;
- **J — useful but one-off knowledge:** durable fact stays in the selected Project Memory and does not create a global Skill.

The reusable public Policy template remains inactive. Any active Policy in the fictional fixture is clearly labelled as simulated deliberate operator configuration and cannot authorize a real external action.

## Offline test strategy

The test suite continues to use `unittest`, Python standard-library temporary directories, and subprocess Git.

### Registry, Policy, and project tests

- exact Registry V1 backward compatibility;
- strict Registry V2 validation and unknown-field rejection;
- active and inactive Workspace Policy validation;
- Policy safety-invariant rejection;
- Stable ID, name, alias, Repository, path, and directory resolution;
- Unicode and case-insensitive alias collisions;
- code/non-code field separation and `local-only` rules;
- Default Branch and integration mode validation;
- approved-root containment and traversal rejection;
- symlink or reparse escape rejection when the platform permits fixture creation;
- duplicate-folder prevention;
- exclusive skeleton reservation/population, atomic Registry activation, and injected-failure preservation;
- Registry compare-and-swap failure after concurrent change;
- dependency existence, self-reference, and cycle rejection;
- related-project existence and symmetric query behavior;
- scope isolation and selective relation loading;
- multi-computer bootstrap with independent machine mappings.

### Skill Library tests

- exact Skill project, directory, Stable ID, metadata, and `SKILL.md` frontmatter agreement;
- valid automatic and `explicit-only` invocation modes;
- invalid, ambiguous, Draft, retired, and digest-mismatched Skills excluded from resolution;
- canonical sorted tree fingerprint and immutable revision ID validation;
- contained links, references, scripts, assets, and optional UI metadata;
- optional ordinary source evidence plus mandatory research-Draft source reference, verification date, and supported-statement requirements;
- no secrets, private project paths, copied transcripts, or unfinished scaffold content;
- Draft preparation that never changes the active pointer or local installation;
- activation requiring the exact reviewed revision and expected current pointer;
- concurrent metadata/revision change returning `SKILL_CHANGED` without deletion;
- reviewed Script opt-in and separate Task Authorization boundary;
- realistic independent forward test for one complex fictional Skill;
- managed local staging, verified replacement, recovery backup, and rollback;
- refusal to alter an unmanaged local Skill directory;
- explicit `$skill-name`, exact name, unique automatic match, and ambiguous-match behavior;
- current-session canonical fallback and next-session native materialization contract;
- two computers using one synchronized active revision with independent `local-skills` roots;
- no public network, background service, watcher, or autonomous research in deterministic tests.

### Git lifecycle tests

Tests create a temporary normal seed Repository, a temporary bare Repository as `origin`, and one or more temporary clones. They cover:

- exact registered Remote identity;
- fetch of the newest configured Default Branch;
- dirty primary-worktree preservation;
- separate task worktree creation from `origin/<defaultBranch>`;
- refusal to use the Default Branch as a task branch;
- deterministic task naming and collision blocking;
- clean local task commits;
- required `AWAITING_APPROVAL` before any Remote action plan;
- absence of Remote mutation before concrete approval;
- mandatory post-approval fetch evidence;
- unchanged-remote approval retention;
- materially changed diff approval invalidation;
- conflict preservation;
- `pull_request` action-plan gating without public provider access;
- non-force `direct_merge` against the local bare Remote;
- race rejection after a second clone advances the Remote;
- explicit refusal of every force operation;
- Remote Default-Branch verification;
- cleanup only after verified integration;
- preservation of unrelated branches, worktrees, and commits;
- rejection of `.git` directories under simulated synchronized roots.

Git lifecycle tests require no public network. They skip only when the Git executable is genuinely unavailable and record that exact reason. Platform-specific symlink tests may skip only when the host denies symlink creation.

### Repository-wide verification

The implementation must pass:

```text
python -m unittest discover -s tests -v
python -m validator
git diff --check
```

The repository validator continues to scan for broken links, unsafe paths, secrets, personal data, nested synchronized `.git` directories, unfinished prose, schema/example disagreement, and missing required files.

## Multi-computer behavior

A new computer receives only the synchronized control plane and remote history references. Bootstrap is:

1. wait for synchronized Registry, Policy, routers, and contexts to converge;
2. inspect conflict copies and refuse ambiguous synchronized state;
3. create and validate that computer's local root mapping;
4. validate every mapped root and ensure clone/task/runtime/Skill-installation roots are outside synchronized roots;
5. resolve registered code projects;
6. clone only registered Repository identities when active Policy permits;
7. fetch the configured Default Branch and create new isolated task resources locally;
8. validate the synchronized Skill Library and materialize only approved active revisions when Policy permits.

Task state, locks, caches, dependencies, active clones, worktrees, and installed Skill copies do not synchronize. Canonical code exchange occurs through verified remote Git history. Canonical Skill exchange occurs through immutable synchronized revisions and active metadata pointers.

## Rollback

V2 is additive:

- a V1 workspace requires no migration and continues to work;
- removing unused V2 helpers does not invalidate V1 files;
- an inactive or removed Policy returns behavior to conservative routing and task-authorized local edits;
- an optional Registry migration preserves the original V1 document and can be reversed by atomic restoration;
- project creation failure leaves existing data untouched and never activates an incomplete route;
- Git task failure preserves the isolated branch and worktree for inspection or later recovery;
- Skill activation failure preserves the previous active pointer and every immutable revision;
- local Skill materialization failure restores or preserves the previous verified managed installation and never touches unmanaged Skills;
- Skill rollback is an explicit reviewed pointer change to a previously validated revision;
- no rollback path requires force push or history rewrite.

## Acceptance criteria

- Registry V1 remains readable, valid, and usable.
- `IMPLEMENT_WITH_AI.md` and `OPERATE_WITH_AI.md` have distinct installation and daily-operation responsibilities.
- Existing projects resolve deterministically with current-project precedence.
- Safe durable projects can be created automatically only inside Policy-approved roots.
- Duplicate IDs, names, aliases, Repository identities, paths, and folders are prevented.
- Code and non-code projects enforce distinct exact field contracts.
- Active code and `.git` metadata never enter the synchronized control plane.
- Registered code work starts from the newest verified Remote Default Branch.
- No code task works directly on `main` or another configured Default Branch.
- Every code task uses an isolated local task branch and task worktree.
- Dirty, ahead, divergent, unpublished, and unrelated Git work is preserved.
- No Remote mutation occurs before the concrete review approval.
- Every code diff is locally committed, reviewed, and checked before approval is requested.
- Post-approval integration always re-verifies identity and re-fetches the Remote.
- Materially changed diffs transition to `APPROVAL_INVALIDATED`.
- `pull_request` and explicitly configured `direct_merge` modes are enforced without force operations.
- Successful integration is verified on the fetched Remote Default Branch before cleanup.
- Multi-computer bootstrap is documented and tested with independent local mappings.
- Project relations remain limited to `dependsOn` and `relatedTo`.
- One registered synchronized `skill-library` project stores revisioned native Skills without turning individual Skills into Registry projects.
- Research-to-Skill work creates inactive immutable Draft revisions with traceable sources and realistic validation.
- No Draft or material Skill change becomes active without exact revision-specific review approval.
- Active automatic and `explicit-only` Skills resolve deterministically and remain subordinate to Policy, project rules, and Task Authorization.
- Every computer installs only approved active revisions into a separate managed local Skill root, and unmanaged Skills are preserved.
- No graph, vector, cloud, daemon, watcher, or hidden runtime-history dependency is introduced.
- Public artifacts contain no secrets, real private paths, or real project identities.
- Documentation, templates, examples, schemas, deterministic helpers, validator behavior, and tests agree.
- The complete test suite passes, subject only to precisely reported missing Git or platform symlink capability.
- `python -m validator` exits with code 0.
- The final implementation diff is reviewed and presented at `AWAITING_APPROVAL`.
- No branch is pushed, no pull request is created, and no integration into `main` occurs before the operator's separate task-specific approval.
