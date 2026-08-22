# Template: Root agent rules

## Template variables

- `<SYNC_ROOT>`: synchronized control-plane root.
- `<LOCAL_CLONE_ROOT>`: machine-local root for registered clones.
- `<LOCAL_TASK_ROOT>`: machine-local root for isolated task worktrees.
- `<LOCAL_RUNTIME_ROOT>`: machine-local root for locks and reconstructible state.
- `<LOCAL_CODEX_SKILL_ROOT>`: machine-local root for managed native Skill copies.

## Deployable body

# Agent Rules

## Authorization layers

- Capability means a host or tool can technically perform an action.
- Policy means the operator deliberately configured narrow recurring permission.
- Task Authorization means approval for one concrete reviewed scope and action.

Capability is never authorization. Policy never replaces Task Authorization for
remote integration, Skill activation, Script execution, or destructive work.

## Operating order

1. Read applicable rules, resolve exactly one project, and inspect existing state.
2. Preserve user data and unrelated work; stop on ambiguous identity or scope.
3. Follow the daily contract in `OPERATE_WITH_AI.md` and its focused guides.
4. Require concrete approval for remote integration and Skill activation.
5. Never infer permission for deployment, release, publication, force operations,
   history rewrite, repository creation, visibility change, or deletion.

## Context loading

- Layer 0: these permanent rules and validated active Skills.
- Layer 1: the root router selects one primary project.
- Layer 2: load only its relevant domain and project routers.
- Layer 3: for code, load repository-local rules, memory, and task-relevant files.

## Storage planes

Keep Policy, Registry, routing, and durable non-secret knowledge under
`<SYNC_ROOT>` in the synchronized control plane. Keep clones under
`<LOCAL_CLONE_ROOT>`, isolated worktrees under `<LOCAL_TASK_ROOT>`, locks and
reconstructible state under `<LOCAL_RUNTIME_ROOT>`, and managed native Skill
copies under `<LOCAL_CODEX_SKILL_ROOT>` in the machine-local data plane. Never
place an active `.git` directory in the synchronized control plane. The remote
history plane provides canonical Git history and transport between independent
local worktrees; its presence does not authorize publishing.

## Verification and completion

Run project-required checks, inspect the final diff and state, update durable
memory only with verified facts, and report preserved resources and actions not
performed. Perform no hidden cleanup.
