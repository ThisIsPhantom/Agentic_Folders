# Template: Code project context

## Template variables

- `<PROJECT_ID>`: stable project identifier.
- `<PROJECT_NAME>`: human-readable project name.
- `<OWNER>`: fictional or operator-approved repository owner.
- `<REPOSITORY>`: repository name.
- `<DEFAULT_BRANCH>`: configured Default Branch.
- `<INTEGRATION_MODE>`: configured `pull_request` or `direct_merge` mode.

## Deployable body

# <PROJECT_NAME> Code Context

Stable project ID: `<PROJECT_ID>`

## Source of truth

Resolve `<PROJECT_ID>` through the Registry and machine configuration. Require
the credential-free Repository identity `<OWNER>/<REPOSITORY>`, Default Branch
`<DEFAULT_BRANCH>`, and integration mode `<INTEGRATION_MODE>`. Keep the active `.git`
directory and every worktree in the machine-local data plane, outside the
synchronized control plane.

## Selective context

In the isolated task worktree, read applicable `AGENTS.md`,
`AGENTS.override.md`, `CONTEXT.md`, `PROJECT_MEMORY.md`, current Git evidence,
and only task-relevant source, configuration, tests, specifications, and plans.

## Daily lifecycle

1. Resolve: verify Registry entry, Repository identity, machine roots, and status.
2. Fetch: fetch the registered Remote only when active Policy permits it.
3. Isolate: branch from the verified `origin/<DEFAULT_BRANCH>` commit into a separate task worktree.
4. Edit: use focused tests and preserve all unrelated work.
5. Verify: run relevant tests, checks, builds, validator, diff, and status review.
6. Review: commit locally only when effective Workspace Policy permits
   `commitLocalTaskBranches`, then freeze the exact basis-to-head evidence.
7. Approval: stop at `AWAITING_APPROVAL` for concrete Task Authorization.
8. Re-fetch: after approval, re-verify identity and fetch the Remote again.
9. Integrate: proceed only if reviewed behavior, scope, and risk remain equivalent.
10. Verify remote: fetch and confirm the approved result on the Remote Default Branch.
11. Cleanup: remove only verified task-owned resources and preserve everything else.

Use `OPERATE_WITH_AI.md`, `docs/task-lifecycle.md`, and
`docs/code-project-workflow.md` as the canonical long-form contracts. No remote
mutation occurs before concrete review approval, and no force operation occurs.
