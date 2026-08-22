# Code project workflow

This is the canonical command-oriented guide for registered code-project preparation, isolation, integration, remote verification, and cleanup. The [task lifecycle](task-lifecycle.md) owns states and approval evidence; [OPERATE_WITH_AI.md](../OPERATE_WITH_AI.md) owns the eight daily phases.

Replace placeholders only with values resolved from the validated Registry, active Workspace Policy, machine mapping, and current task. Commands are examples of intended Git operations, not independent authorization. Execute them only through an available host capability and within Policy and concrete Task Authorization.

## Resolve identity and inspect without mutation

1. Resolve the code project and its credential-free Repository identity, `cloneUrl`, `localDirectory`, `defaultBranch`, and `integrationMode`.
2. Resolve `<LOCAL_CLONE_ROOT>/<localDirectory>` and prove that its real path is outside all synchronized roots without crossing an unchecked link boundary.
3. If the clone is absent, clone only the registered identity and only when active Policy permits it.
4. If it exists, inspect its identity and every worktree before changing state.

Useful read-only evidence includes:

```text
git -C <LOCAL_CLONE> remote get-url origin
git -C <LOCAL_CLONE> status --short --branch
git -C <LOCAL_CLONE> worktree list --porcelain
git -C <LOCAL_CLONE> show-ref --verify refs/remotes/origin/<defaultBranch>
```

Reject credentials in remote URLs, missing or conflicting Repository matches, unexpected remotes, active Git metadata in synchronized roots, and ambiguous Default Branches.

## Fetch the exact remote basis

When registered-repository fetch is allowed, run:

```text
git -C <LOCAL_CLONE> fetch origin --prune
git -C <LOCAL_CLONE> rev-parse refs/remotes/origin/<defaultBranch>
```

Record the returned commit as `basisSha` and use `origin/<defaultBranch>` as `basisRef`. The workflow never blindly runs `git pull`, never assumes local `main` is current, and never treats a local Default Branch as the task basis merely because it exists.

If fetch is not permitted or available, use only already verified evidence when the task can safely proceed; otherwise stop as `BLOCKED`. Do not claim the basis is newest without a successful current fetch.

## Protect dirty and unpublished work

Uncommitted, unpublished, ahead, or dirty or divergent local work is preserved exactly. Do not reset it, delete it, overwrite it, automatically stash it, switch its branch, or mix it into the task.

Inspect all worktrees and relevant refs. A dirty primary clone does not by itself justify modifying that clone: create the task worktree directly from the verified remote-tracking commit. If branch-name, worktree-path, or evidence collisions exist, reuse only an exact matching recorded task; otherwise stop as `BLOCKED`.

## Create the task branch and worktree

Derive deterministic task identity from the Stable Project ID, normalized task title, and basis SHA:

```text
task-id:  YYYYMMDD-<8-char-digest>
branch:   codex/<task-id>-<short-slug>
worktree: <LOCAL_TASK_ROOT>/<project-id>/<task-id>
```

After checking that neither branch nor target path conflicts, the authorized host action is equivalent to:

```text
git -C <LOCAL_CLONE> worktree add -b codex/<task-id>-<short-slug> <LOCAL_TASK_WORKTREE> origin/<defaultBranch>
git -C <LOCAL_TASK_WORKTREE> status --short --branch
git -C <LOCAL_TASK_WORKTREE> rev-parse HEAD
```

The branch and separate git worktree start from the recorded basis. Never perform feature work on the Default Branch. Local commits are permitted only when effective Policy allows `commitLocalTaskBranches`; implementation performs no remote action.

## Implement with test-driven development

Use this exact order for every feature or bug fix:

1. Write one focused failing test for the requested behavior or defect.
2. Run that focused test and confirm the expected RED rather than an unrelated setup failure.
3. Implement the smallest correct change that satisfies the focused behavior.
4. Rerun the focused test and confirm GREEN.
5. Run the relevant regression suite for adjacent behavior.
6. Run applicable linters, type checks, builds, and validators.
7. Inspect the final diff and worktree status for unintended changes, secrets, sensitive data, and missing documentation.
8. Create a local task commit only when effective Workspace Policy permits `commitLocalTaskBranches`.

Report every skipped or unavailable check accurately. Do not push, create a pull request, merge, deploy, release, or publish during implementation and local verification.

## Freeze the reviewed task

Run project checks, inspect the diff and status, and commit every intended change locally. Freeze basis SHA, head SHA, tree SHA, sorted changed paths and modes with rename detection disabled, stable textual patch ID, binary target-blob hashes, and exact check outcomes. The worktree must be clean and the head committed.

Follow [task-lifecycle.md](task-lifecycle.md) to enter `AWAITING_APPROVAL`, present the canonical report, and bind approval to the exact fingerprint and mode. No push, pull request, merge, or cleanup occurs before matching approval.

After approval, verify identities and run a fresh permitted `git fetch origin --prune`. If the basis advanced, preserve approval only when the lifecycle's equivalence rules all pass. Any material difference or uncertainty invalidates approval.

## Pull request mode

Use `pull_request` by default or when the Registry selects it:

1. Push the exact approved task head to its named task branch with a normal non-force push.
2. Create one pull request against the configured Default Branch.
3. Respect provider rules, branch protection, required reviews, and required checks.
4. Do not merge while a required check is pending or failing.
5. Merge by a provider-supported repository method and record the provider-reported result commit.
6. Fetch again and prove that result commit is equal to or an ancestor of the fetched remote Default Branch under the provider's merge mode.

Provider access alone is not Task Authorization. If the host lacks pull-request or merge capability, stop and report the exact manual action; do not claim integration.

## Direct merge mode

Use `direct_merge` only when the validated project configuration selects it and the approval names it:

1. Rebase or otherwise fast-forward the task branch onto the newest verified `origin/<defaultBranch>` without changing approved semantics.
2. Rerun every relevant check and revalidate approval evidence.
3. Push the exact task head to `refs/heads/<defaultBranch>` with a normal non-force push.
4. Let Git reject a non-fast-forward race; do not override it.
5. Fetch again and prove that the remote Default Branch equals the expected integrated task head.

Direct merge does not require checking out, updating, or cleaning a local Default Branch. Force push and force-with-lease are prohibited, as are all other history rewrites.

## Verify the remote result

Require agreement between provider evidence and a final Git fetch. Record the exact resulting remote SHA. A successful command, provider response, or pull-request page without matching fetched history is not completion.

For `direct_merge`, `origin/<defaultBranch>` must equal the expected task head. For `pull_request`, the provider result must be contained in fetched Default-Branch history according to the actual merge mode. A race, missing commit, failing required check, or unverifiable result leaves the task incomplete and preserves resources.

## Guarded cleanup

Begin cleanup only after remote verification:

1. Remove the task worktree only if it is clean and points to the verified integrated task.
2. Remove the local task branch only if its reviewed content is fully integrated.
3. Remove the remote task branch only if active Policy permits `deleteRemoteTaskBranchAfterIntegration` and provider rules allow it.
4. Fast-forward a local Default Branch only if it is clean, has no unique commits, and can advance without rewriting history.
5. Preserve every unrelated, dirty, ahead, divergent, conflicted, or unverifiable resource.

Never perform automatic cleanup after `BLOCKED`, `CONFLICT`, `FAILED`, or `APPROVAL_INVALIDATED`. Report cleaned and preserved resources separately; absence of clutter is not evidence that deletion was safe.
