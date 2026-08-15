# Template: Root context router

## Template variables

- `<SYNC_ROOT>`: synchronized control-plane root.
- `<PROJECT_ID>`: stable project identifier.
- `<DOMAIN_ID>`: stable domain identifier.

## Deployable body

# Context Router

The synchronized control plane starts at `<SYNC_ROOT>`.

## Context layers

- Layer 0: permanent rules in `AGENTS.md`.
- Layer 1: this root router.
- Layer 2: domain and project routers.
- Layer 3: repository-local truth for code projects.

## Routes

| Request | Stable ID | Context | Boundary |
|---|---|---|---|
| Requests for a code project | `<PROJECT_ID>` | `project-registry/projects/<PROJECT_ID>/CONTEXT.md` | Resolve a machine-local worktree through the registry |
| Requests for a non-code domain | `<DOMAIN_ID>` | `domains/<DOMAIN_ID>/CONTEXT.md` | Keep suitable content in the synchronized control plane |
