# Implementation Guide

This guide owns the environment-neutral setup sequence, variable mapping, template instantiation, and local validation commands. For authority and privacy decisions, use [security boundaries](security-boundaries.md); for existing-data movement, use [migration safety](migration-safety.md).

## Setup sequence

1. Complete read-only discovery of applicable rules, candidate synchronized roots, all local roots, existing projects, sync boundaries, and risky filesystem objects.
2. Classify each known project as code or non-code and assign a stable ID plus globally unique aliases.
3. Present the roots, routes, classifications, exclusions, intended writes, and verification as a proposal; wait for approval.
4. Create checkpoint evidence for any existing material that will be copied or replaced.
5. Instantiate only the approved V2 templates, inactive Policy, machine mapping, and versioned Registry; register the single `skill-library` system project.
6. Reconcile code projects with machine-local worktrees after Git identity and cleanliness checks.
7. Configure the least invasive supported AI entry point, validate the result, and report remaining authorization needs.

The copy/paste [AI implementation contract](../IMPLEMENT_WITH_AI.md) expands these steps into mandatory phases.

## Variable mapping

| Variable | Operator-approved value | Constraint |
|---|---|---|
| `<SYNC_ROOT>` | Synchronized control-plane root | Must not contain an active Git worktree |
| `<SYNC_PROJECTS_ROOT>` | Approved synchronized non-code project root | Used by the `sync-projects` machine mapping |
| `<LOCAL_CLONE_ROOT>` | Machine-local worktree root | Must remain outside synchronized provider boundaries |
| `<LOCAL_TASK_ROOT>` | Machine-local isolated task-worktree root | Must remain outside synchronized provider boundaries |
| `<LOCAL_RUNTIME_ROOT>` | Machine-local locks and reconstructible task-state root | Must not synchronize |
| `<LOCAL_CODEX_SKILL_ROOT>` | Machine-local managed native Skill root | Generated copies only; must not synchronize |
| `<PROJECT_ID>` | Stable project identifier | Portable and stable across computers |
| `<PROJECT_NAME>` | Human-readable project name | Safe to store in the selected plane |
| `<DOMAIN_ID>` / `<DOMAIN_NAME>` | Stable domain identity and label | Routes downward without copying project truth |
| `<OWNER>` / `<REPOSITORY>` | Approved repository identity | Credentials never appear in the value |
| `<DATE>` | Verified date | Use `YYYY-MM-DD` |

Registry paths are relative to their declared roots. Follow the strict V2 field and path rules recorded in the [Registry schema](../templates/registry/workspaces.schema.json), and keep absolute values only in the machine-local [root mapping](../templates/local/machine.example.json).

## Template instantiation

Start with [root agent rules](../templates/root/AGENTS.md), [root routing](../templates/root/CONTEXT.md), [root memory](../templates/root/PROJECT_MEMORY.md), the inactive [Workspace Policy](../templates/root/WORKSPACE_POLICY.json), and one private machine mapping based on [machine.example.json](../templates/local/machine.example.json). Add a [domain router](../templates/domain/CONTEXT.md) only where it improves selective routing.

For code projects, instantiate the [code leaf](../templates/project/CODE_CONTEXT.md), [repository rules](../templates/project/AGENTS.md), and [repository memory](../templates/project/PROJECT_MEMORY.md). For ordinary non-code projects, use the [non-code leaf](../templates/project/NON_CODE_CONTEXT.md) without adding a Git requirement. Instantiate the [Skill Library context](../templates/project/SKILL_LIBRARY_CONTEXT.md) once as the registered synchronized non-code project `skill-library`; individual Skills never become Registry projects. Populate V2 from the [Registry example](../templates/registry/workspaces-v2.example.json), replacing every declared variable with an approved value.

The `agentic_folders` helpers supply preview-first Registry migration, project creation, Git evidence, task-state, and Skill validation/materialization. Run their preview path before every mutation and apply only the proposal the operator approved; the helpers do not infer authorization.

## Initial Skill materialization

Wait for synchronized Skill metadata and immutable revision bytes to converge. Validate the exact active revision and its digest, verify that `local-skills` resolves to `<LOCAL_CODEX_SKILL_ROOT>` outside synchronization, and preview the managed install. Apply only when active Policy permits it. Refuse an existing target without the expected managed marker, preserve stages or backups on failure, and never adopt, move, overwrite, or delete an unmanaged Skill directory. The full lifecycle remains in [skill-library.md](skill-library.md).

## Validation commands

Run from this kit's repository root:

```text
python -m unittest discover -s tests -v
python -m validator
```

The test suite verifies contracts and examples. The [repository validator](../validator/repository.py) checks required files, controlled content, Markdown links, and manifests without network access. A non-zero result must be classified and resolved or handed off precisely; see [troubleshooting](troubleshooting.md).
