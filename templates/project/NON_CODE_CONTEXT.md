# Template: Non-code project context

## Template variables

- `<PROJECT_ID>`: stable project identifier.
- `<PROJECT_NAME>`: human-readable project name.
- `<SYNC_ROOT>`: synchronized control-plane root.

## Deployable body

# <PROJECT_NAME> Non-code Context

Stable project ID: `<PROJECT_ID>`

## Resolution

Resolve this project at `<SYNC_ROOT>/projects/<PROJECT_ID>` in the synchronized
control plane. Load this leaf context and the applicable root and domain context.

## Boundary

Keep suitable non-secret project content in the synchronized project path. This
project does not require repository resolution or Git setup.
