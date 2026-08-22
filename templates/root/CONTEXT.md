# Template: Root context router

## Template variables

- `<SYNC_ROOT>`: synchronized control-plane root.

## Deployable body

# Context Router

The synchronized control plane starts at `<SYNC_ROOT>`.

## Context layers

- Layer 0: permanent rules and validated active Skills.
- Layer 1: this root router.
- Layer 2: the selected domain and project routers.
- Layer 3: repository-local truth for the selected code project.

## Resolution precedence

Resolve exactly one primary project in this order:

1. explicit reference to a Stable ID, Repository identity, or project path;
2. the verified current project or Git repository;
3. an exact Registry name or alias;
4. one unique domain-and-context match;
5. new-project evaluation.

An explicit reference may override the current project. Otherwise the current
project has precedence. Reject ambiguous or conflicting matches instead of
guessing or creating a duplicate.

## Dynamic routing

Consult the Registry dynamically at
`<SYNC_ROOT>/project-registry/workspaces.json`; do not duplicate its mutable
project list here. Load only Root, the relevant Domain, the selected Project
Context, and task-relevant repository sources. Relations never auto-load context.
