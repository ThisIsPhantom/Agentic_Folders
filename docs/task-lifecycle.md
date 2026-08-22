# Task lifecycle

This guide is the canonical owner of Agentic Folders task states, machine-local evidence, approval scope, invalidation, and recovery. Use [OPERATE_WITH_AI.md](../OPERATE_WITH_AI.md) for the eight daily phases and [code-project-workflow.md](code-project-workflow.md) for Git commands.

## Normal states

The exact lifecycle is:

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

- `RECEIVED`: the request exists, but its project has not been selected.
- `RESOLVED`: exactly one existing project is selected.
- `NEW_PROJECT`: the durable work passed new-project evaluation and is following the preview-first creation path.
- `PREPARED`: the exact non-code target or isolated code task basis is safe to use.
- `WORKING`: in-scope implementation or deliverable work is in progress.
- `VERIFIED`: required local evidence has been collected and the result is ready for its next gate.
- `AWAITING_APPROVAL`: frozen review evidence is ready and no task remote mutation has occurred.
- `INTEGRATING`: matching concrete approval is recorded and only the approved plan may execute.
- `COMPLETED`: the result is verified at its required destination and final preservation or cleanup is reported.

Non-code work may move directly from `VERIFIED` to `COMPLETED` when no risky action remains. A code task that requires remote integration must pass through `AWAITING_APPROVAL`; it cannot complete directly from `VERIFIED`.

## Side states and stop behavior

The exact side states are:

```text
BLOCKED
CONFLICT
FAILED
APPROVAL_INVALIDATED
```

Entering any side state requires a non-empty recovery reason and one permitted normal recovery target. A side state is a real stop: do not continue work, integration, or cleanup until the recorded condition changes. Recovery may return only to that exact recorded target, then clears the recovery fields.

- `BLOCKED` means a prerequisite, identity, policy, authorization, capability, containment, or safe-state condition is missing. Preserve all resources, state what is needed, and normally recover to the state that encountered the block.
- `CONFLICT` means competing changes need deliberate resolution. Preserve the task branch and worktree. A conflict found during work can recover to `WORKING`; an approval-stage conflict can recover to `AWAITING_APPROVAL`. A conflict during integration clears approval, keeps the former review as stale evidence, and recovers to `WORKING`.
- `FAILED` records a failed operation or required check. Preserve exact non-secret diagnostics and recover only to the state from which the operation can be safely retried. An integration-stage failure may retain matching review and approval, but it never implies success.
- `APPROVAL_INVALIDATED` means the approved evidence is no longer current. Clear active review and approval, preserve the former review as stale evidence, record `VERIFIED` as the recovery target, and stop. A new review report and new approval are required.

Invalid transitions are rejected. `COMPLETED` has no next state, and side states cannot transition directly to other side states.

## Machine-local state record

When persisted, reconstructible task evidence lives at `<LOCAL_RUNTIME_ROOT>/tasks/<task-id>/state.json`; it is machine-local and non-canonical. The exact structural example and schema are [task-state.example.json](../templates/local/task-state.example.json) and [task-state.schema.json](../templates/local/task-state.schema.json), while Runtime validation remains authoritative.

The record contains schema version; Task ID; Project ID and kind; lifecycle state; Repository, Default Branch, integration mode, task branch, and worktree; basis ref and SHA; head and tree SHAs; sorted changed paths and modes; stable patch ID; binary target hashes; named check outcomes; current or stale review; approval evidence; performed remote action identifiers; and recovery target and reason. It contains no transcript, hidden reasoning, secrets, volatile branch inventory, or synchronized history. Delete it only after verified completion when no recovery evidence is needed.

## Review evidence and AWAITING_APPROVAL

Enter `AWAITING_APPROVAL` only when the worktree is clean, all intended work is locally committed on the isolated task branch, the basis/head/tree and diff evidence are frozen, check outcomes and limitations are exact, and no task remote mutation has occurred.

The frozen fingerprint binds the reviewed Repository, Task ID and branch, review time, clean and committed assertions, basis/head/tree identities, sorted changed paths and modes, stable textual patch fingerprint, binary target-blob hashes, named checks, and the absence of prior remote actions. The state-level `remoteActions` and review-level `remoteActions` must both be empty at this gate.

Present this report:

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

Include the final diff or a precise diff summary. Name each remote action planned after approval. Finish with exactly:

```text
Approval to integrate this change into main?
```

## Concrete approval scope

Record approval only after an explicit response such as `Approved`, `Approval to merge`, `Merge`, or `Integrate into main`. It authorizes the named Repository, named task branch, frozen reviewed diff fingerprint, described integration mode, and current task only.

Within that exact scope, approval may permit rechecking identity and remote state, fetching, pushing the approved task branch, creating one configured pull request, integrating into the configured Default Branch, verifying the result, synchronizing safe local state, and cleaning verified task resources. Every action still depends on host capability, active Workspace Policy, and provider or repository rules. Capability is never authorization.

Approval does not cover another Repository, extra or unreviewed changes, deployments, releases, publication beyond the described integration, force operations, history rewrite, visibility changes, or repository creation or deletion. The original request, broad standing permission, prior approval, and provider access are not substitutes for this Task Authorization.

## Re-check and invalidation

Before entering `INTEGRATING`, re-read the state, verify that approval matches its review fingerprint and integration mode, re-verify Repository identity, fetch when permitted, record the newest `origin/<defaultBranch>`, and compare it with the reviewed basis.

When the remote basis advanced, approval remains current only if the update is conflict-free and purely technical; changed paths and modes remain identical; the stable textual patch fingerprint and binary target-blob hashes remain identical; relevant checks pass again; and behavior, scope, and risk did not materially change.

Any conflict, manual conflict resolution, path or mode change, textual or binary fingerprint change, new behavior or risk, failed required check, different unreviewed task commit, prior task remote action, or uncertainty about equivalence requires `APPROVAL_INVALIDATED`. Do not repair the evidence in place: preserve it as stale review, recover to `VERIFIED`, freeze a fresh review, and ask again.

## Recovery and completion

Record one exact recovery target and concise non-secret reason whenever work stops. Preserve branches, worktrees, staged recovery directories, approvals that remain valid under Runtime rules, and any unrelated state. Never use recovery as authority for destructive cleanup.

Enter `COMPLETED` only after the requested local or remote result is verified. The final report must distinguish successful checks, failed checks, skipped or unavailable checks, performed actions, cleaned resources, preserved resources, and actions not performed.
