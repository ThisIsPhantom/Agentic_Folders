# Implementation Guide

This guide owns the environment-neutral setup sequence, variable mapping, template instantiation, and local validation commands. For authority and privacy decisions, use [security boundaries](security-boundaries.md); for existing-data movement, use [migration safety](migration-safety.md).

## Setup sequence

1. Complete read-only discovery of applicable rules, candidate synchronized roots, local clone roots, existing projects, sync boundaries, and risky filesystem objects.
2. Classify each known project as code or non-code and assign a stable ID plus globally unique aliases.
3. Present the roots, routes, classifications, exclusions, intended writes, and verification as a proposal; wait for approval.
4. Create checkpoint evidence for any existing material that will be copied or replaced.
5. Instantiate only the approved templates and populate the versioned registry.
6. Reconcile code projects with machine-local worktrees after Git identity and cleanliness checks.
7. Configure the least invasive supported AI entry point, validate the result, and report remaining authorization needs.

The copy/paste [AI implementation contract](../IMPLEMENT_WITH_AI.md) expands these steps into mandatory phases.

## Variable mapping

| Variable | Operator-approved value | Constraint |
|---|---|---|
| `<SYNC_ROOT>` | Synchronized control-plane root | Must not contain an active Git worktree |
| `<LOCAL_CLONE_ROOT>` | Machine-local worktree root | Must remain outside synchronized provider boundaries |
| `<PROJECT_ID>` | Stable project identifier | Portable and stable across computers |
| `<PROJECT_NAME>` | Human-readable project name | Safe to store in the selected plane |
| `<DOMAIN_ID>` / `<DOMAIN_NAME>` | Stable domain identity and label | Routes downward without copying project truth |
| `<OWNER>` / `<REPOSITORY>` | Approved repository identity | Credentials never appear in the value |
| `<DATE>` | Verified date | Use `YYYY-MM-DD` |

Registry paths are relative to their declared roots. Follow the strict field and path rules recorded in the [workspace schema](../templates/registry/workspaces.schema.json).

## Template instantiation

Start with [root agent rules](../templates/root/AGENTS.md), [root routing](../templates/root/CONTEXT.md), and [root memory](../templates/root/PROJECT_MEMORY.md). Add a [domain router](../templates/domain/CONTEXT.md) only where it improves selective routing.

For code projects, instantiate the [code leaf](../templates/project/CODE_CONTEXT.md), [repository rules](../templates/project/AGENTS.md), and [repository memory](../templates/project/PROJECT_MEMORY.md). For non-code projects, use the [non-code leaf](../templates/project/NON_CODE_CONTEXT.md) without adding a Git requirement. Populate the registry from the [manifest example](../templates/registry/workspaces.example.json), replacing every declared variable with an approved value.

## Validation commands

Run from this kit's repository root:

```text
python -m unittest discover -s tests -v
python -m validator
```

The test suite verifies contracts and examples. The [repository validator](../validator/repository.py) checks required files, controlled content, Markdown links, and manifests without network access. A non-zero result must be classified and resolved or handed off precisely; see [troubleshooting](troubleshooting.md).
