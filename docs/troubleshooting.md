# Troubleshooting

Use outcomes that describe the actual state and the safest next action. This guide owns operational classification; validation mechanics are defined by the [repository validator](../validator/repository.py).

## Outcome decision table

| Outcome | Evidence | Safe next action |
|---|---|---|
| Ready | Required preflight passed, destination and identity match, and the next operation is approved | Perform only that approved operation, then verify |
| Blocked | Existing data, ambiguous identity, missing access, conflict, dirty worktree, or unresolved sensitivity was preserved | Report the preserved state and request one precise decision or permission |
| Configuration error | A manifest, path, route, template, link, encoding, or repository identity violates the documented contract | Correct the configuration without mutating unrelated data, then rerun validation |
| Operation failed | An approved filesystem or external operation failed after successful preflight | Preserve partial state, capture generic evidence, and provide recovery or retry instructions |

Do not relabel a preservation block as an operation failure. Do not report Ready merely because a command exited successfully; verify the intended postcondition.

## Common diagnoses

- **Required file finding:** create the documented component from its template, then rerun the validator.
- **Broken Markdown link:** correct the repository-relative target or normalized heading fragment; never replace it with a machine-local absolute path.
- **Manifest finding:** compare the entry with the [manifest schema](../templates/registry/workspaces.schema.json) and keep credentials out of clone URLs.
- **Nested Git metadata:** move or recreate the active worktree in the machine-local data plane only after inventory and approval.
- **Dirty or divergent worktree:** preserve changes and commits, verify remote identity, and ask for a repository-specific reconciliation choice.
- **Missing tool permission:** describe the unavailable capability and the smallest manual or authorized step needed.

## Stable V2 codes and recovery

Treat a stable code as a stop condition with explicit recovery, not as permission to retry destructively. The [task lifecycle](task-lifecycle.md), [code workflow](code-project-workflow.md), and [Skill Library](skill-library.md) own the long contracts.

| Code | Meaning | Safe recovery |
|---|---|---|
| `AMBIGUOUS_PROJECT` | More than one project can own the request | Preserve scope and ask for one exact Stable ID, identity, or path |
| `POLICY_INACTIVE` | No standing Workspace Policy permits the planned action | Keep the preview read-only; deliberately configure and activate a valid Workspace Policy, then re-plan. Task Authorization cannot substitute for inactive Policy; separate task approval may still be required after Policy permits the operation |
| `PATH_OUTSIDE_ROOT` | A resolved path escapes its approved mapped root | Do not mutate it; correct the mapping or select an approved contained destination |
| `IDENTITY_MISMATCH` | Local or remote Repository evidence differs from the Registry | Stop Git mutation and reconcile credential-free identity before a fresh preflight |
| `REGISTRY_CHANGED` | Canonical Registry or migration candidate changed after planning | Preserve both versions, re-read current bytes, and generate a new preview |
| `REGISTRY_PROMOTION_LOCKED` | Another cooperative local Registry promotion holds the secure lock | Preserve all files, wait for that writer, then re-read and review current bytes |
| `DIRTY_WORKTREE_BLOCKED` | Safe task isolation cannot be proved around existing work | Preserve the dirty worktree and use a verified separate worktree or request one reconciliation decision |
| `APPROVAL_REQUIRED` | Frozen evidence lacks matching integration approval | Stop before remote actions and present the exact review report |
| `APPROVAL_INVALIDATED` | The reviewed diff, basis, checks, behavior, or risk changed | Preserve stale approval, re-verify, freeze a new review, and ask again |
| `REMOTE_VERIFICATION_FAILED` | Provider result and fetched remote history do not agree | Preserve task resources, fetch permitted evidence again, and reconcile the actual remote result |
| `SKILL_APPROVAL_REQUIRED` | Activation lacks exact revision-specific approval | Keep the review revision inactive and present its digest, sources, tests, flags, and pointer change |
| `SKILL_CHANGED` | Metadata, immutable bytes, conflict copies, inventory, digest, or pointer changed | Preserve every revision and reconcile the digest or pointer before a new preview |
| `SKILL_REVISION_INVALID` | Revision structure or bytes do not match the canonical contract | Leave referenced bytes untouched, repair an unreferenced Draft or create a new immutable revision |
| `SKILL_UNMANAGED_TARGET` | The local target lacks provable managed ownership or has changed | Leave the unmanaged target byte-identical and choose a separate target or request manual reconciliation |
| `SKILL_LOCK_FAILED` | The owner-only local lock namespace or persistent lock file failed security validation | Preserve canonical and local Skill data; repair ownership, mode, DACL, or link state before retrying |

Never clean a branch, worktree, stage, backup, revision, or local Skill merely because recovery failed. A retry begins from newly observed evidence and repeats the applicable preview and authorization gate.

## Diagnostic handling

Run `python -m validator` from the kit root. Exit code `0` means no repository findings, `1` means validation findings, and `2` means the requested root is invalid. Diagnostics identify a rule and repository-relative path without echoing matched secrets.

After a correction, rerun the affected check and the complete validator. Record commands actually executed, remaining findings, preserved evidence, and any action still awaiting authorization. The [CLI implementation](../validator/cli.py) defines output and exit-code behavior.
