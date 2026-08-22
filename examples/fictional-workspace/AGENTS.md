# Example Labs Workspace Rules

## Operating order

Resolve exactly one primary project through `project-registry/workspaces.json`,
then load only Root, the relevant Domain, that Project Context, and sources the
concrete request needs. A relation is a routing hint, not an automatic load.

`WORKSPACE_POLICY.json` is a simulated active Policy fixture. It demonstrates
configured standing capabilities inside this fictional example but never
authorizes a real external action, provider call, publication, or deployment.
Concrete approval remains mandatory where the Policy says so.

## Storage boundary

This workspace is the synchronized control plane. Active Git worktrees and their
`.git` directories belong only in the machine-local data plane. The remote
history plane provides canonical Git history and transport between independent
local worktrees; its presence does not authorize publishing.

The synchronized Skill Library is one non-code system project. Individual Skills
are not Registry projects. Draft creation never activates or installs a Skill,
and managed materialization never overwrites or moves an unmanaged target.

## Verification

Run the checks required by the selected project and report changes, results,
preserved data, blocked items, and actions that still need authorization.
