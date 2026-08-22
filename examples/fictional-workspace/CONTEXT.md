# Example Labs Workspace Context

This synchronized control plane starts at the fictional workspace root.

## Resolution precedence

Resolve exactly one primary project by explicit Stable ID, Repository identity,
or path; otherwise use the verified current project, an exact Registry name or
alias, one unique domain-and-context match, then new-project evaluation.

## Dynamic routing

Consult `project-registry/workspaces.json` for the current project list. Load
only these Root rules, the relevant Domain, the selected Project Context, and
task-relevant sources. Relations never load context automatically. Reject an
ambiguous match and ask one precise question instead of creating a duplicate.

## Storage planes

Non-code source stays under its exact portable `syncedPath`. Code source and
active Git metadata resolve through symbolic machine-local roots. Remote history
and generated local Skill installations are never synchronized project source.
