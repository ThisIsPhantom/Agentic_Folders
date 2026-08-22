# Operate Agentic Folders with AI

Use this contract for one substantive daily task after Agentic Folders is installed. [IMPLEMENT_WITH_AI.md](IMPLEMENT_WITH_AI.md) remains the canonical installation, migration, and first-time bootstrap contract. This document owns the eight daily phases; the focused guides own the long-form [task lifecycle](docs/task-lifecycle.md), [code workflow](docs/code-project-workflow.md), and [Skill Library](docs/skill-library.md) rules.

Capability is never authorization. At every phase, obey host and system instructions, active Workspace Policy, applicable project rules, and concrete Task Authorization. If the host cannot perform a permitted action, report the limitation; do not imply that Policy or approval creates a missing capability.

## 1. Receive and resolve one scope

1. Treat the request as `RECEIVED` and identify one primary project.
2. Resolve in order: an explicitly named Stable ID, repository identity, or path; the verified current project; an exact Registry name or alias; one unambiguous domain/context match; then new-project evaluation.
3. Let an explicit reference to another project override the current directory. Otherwise prefer the verified current project and do not create a duplicate for similar wording.
4. Load the Root router, relevant Domain router, selected Project Context, and only task-relevant sources.
5. For ordinary work, load a matching active Skill without changing the primary project. Route every Skill creation, research, revision, review, activation, retirement, or rollback task to `project:skill-library`; use the [Skill Library contract](docs/skill-library.md).

Stop as `BLOCKED` instead of guessing when identity, ownership, sensitivity, routing, or authorization is ambiguous.

## 2. Use or create one project

1. Use the resolved project when its status and kind permit the requested work.
2. Treat an isolated file, quick experiment, subtask, naming variant, or alias as part of an existing project, not a new project.
3. Consider a new project only for a durable independent boundary and only after duplicate, collision, sensitivity, approved-root, real-path containment, and link-boundary checks pass.
4. Create a project only when active Policy permits the exact local operation and no external mutation is required. Use the deterministic preview and activation flow; preserve every partial resource.
5. Ask one precise question or stop as `BLOCKED` when a plausible existing project, kind, Domain, target, sensitivity rule, or external action is unresolved.

Do not create a remote repository, publish, change visibility, or move preserved data merely because local project creation is permitted.

## 3. Prepare non-code or code work

For non-code work, verify synchronization state, conflict copies, exact Registry `syncedPath`, approved-root containment, and relevant existing files before editing.

For code work, follow the [code-project workflow](docs/code-project-workflow.md): verify the registered credential-free Repository identity, inspect all worktrees, fetch only when Policy permits it, use `origin/<defaultBranch>` as the basis, and create the deterministic task branch and isolated worktree. Never mix the task with dirty, ahead, divergent, or unpublished work. Never perform feature work on the Default Branch.

Transition to `PREPARED` only after the selected workspace and its basis are verified. Stop as `BLOCKED` if safe preparation would alter or hide existing work.

## 4. Work with selective context

1. Read applicable repository instructions, project memory, relevant specifications and plans, current task evidence, and only the source, tests, configuration, and documentation needed for the request.
2. Move to `WORKING` and make small, coherent, in-scope changes.
3. For features and fixes, add a focused failing test, confirm the expected failure, implement the smallest correct change, and run focused regression checks.
4. Preserve unrelated files and operator work. Never reset, delete, overwrite, automatically stash, or silently clean it.
5. Create local task commits only when effective Policy permits them.

If a collision or merge conflict appears, stop as `CONFLICT`, preserve the branch and worktree, and record exact recovery evidence. If an operation fails, stop as `FAILED`, preserve useful evidence and resources, and report the failed check or boundary.

## 5. Verify

1. Run the relevant tests, linters, type checks, builds, validators, and content checks actually available for the project.
2. Report each check as passed, failed, skipped, or unavailable; never present an unrun check as successful.
3. Inspect the final diff, repository status, changed paths and modes, secrets, sensitive data, and documentation consistency.
4. For code, ensure the task worktree is clean and every intended change is locally committed before freezing review evidence.
5. Update project memory only with durable verified facts or decisions.

Move to `VERIFIED` only when the deliverable and evidence agree. A failed required check moves to `FAILED` or back to work; it is not waived by tool access or an earlier approval.

## 6. Stop at the applicable approval gate

Complete ordinary non-code work directly from `VERIFIED` when no risky action remains. Obtain explicit approval before deletion, irreversible migration, broad overwrite, external sending, publication, permissions changes, unresolved sensitive-data processing, or another risky action.

For code integration, freeze the evidence and stop at `AWAITING_APPROVAL`. Present the exact report and final question defined in the [task lifecycle guide](docs/task-lifecycle.md). No push, pull request, merge, deployment, release, publication, or cleanup follows until approval identifies the reviewed Repository, task branch, diff fingerprint, integration mode, and current task.

For Skill activation, use its distinct revision-specific approval gate. Research or Draft permission does not activate a Skill.

## 7. Re-check and integrate only after concrete approval

1. Record approval only when it matches the frozen review evidence and configured integration mode.
2. Re-verify local and provider Repository identity, fetch the registered remote when permitted, and compare the latest remote Default Branch with the reviewed basis.
3. Continue only if the reviewed task head and evidence still match. A conflict enters `CONFLICT`.
4. If paths, modes, textual patch identity, binary hashes, behavior, scope, risk, required checks, or the reviewed task commit materially change—or equivalence is uncertain—enter `APPROVAL_INVALIDATED`. Preserve stale review evidence, return through `VERIFIED`, issue a new review report, and obtain new approval.
5. When approval remains valid, enter `INTEGRATING` and execute only the named [pull-request or direct-merge plan](docs/code-project-workflow.md). Use normal non-force operations and respect provider and repository rules.

Concrete integration approval does not authorize deployment, release, visibility change, repository creation or deletion, history rewrite, another Repository, or extra unreviewed work.

## 8. Verify remote state, clean safely, and report

1. Compare the provider result with a final permitted fetch and record the exact remote Default-Branch commit.
2. Mark `COMPLETED` only when the requested result is verified at its actual destination.
3. Apply guarded cleanup only to resources proved clean and fully integrated. Remove a remote task branch only when Policy permits it, and fast-forward a local Default Branch only when doing so cannot discard or rewrite work.
4. Preserve and report every dirty, ahead, divergent, unrelated, ambiguous, or unverifiable resource.
5. Report the result, changed files, checks and outcomes, integration result, cleaned resources, preserved resources, actions not performed, risks, and open issues.

There is no hidden cleanup: never conceal, discard, or reinterpret existing state during completion or recovery.
