# Agent Instructions

This repository publishes a provider-neutral blueprint for building an agentic folder system.

## Working rules

- Read `PROJECT_MEMORY.md` and the relevant design or plan before changing files.
- Keep every example fictional. Never add personal names, real customer data, credentials, private repository names, machine-specific user paths, or copied workspace inventories.
- Treat synced folders as the control plane and local Git worktrees as the data plane. Never recommend active `.git` directories inside a cloud-synced folder.
- Prefer portable paths and placeholders such as `<SYNC_ROOT>`, `<LOCAL_CLONE_ROOT>`, and `<OWNER>/<REPOSITORY>`.
- Preserve existing user data. Migration guidance must be inventory-first, additive, reversible, and explicit about destructive actions.
- Do not publish, deploy, delete, force-push, change repository visibility, or expose secrets without explicit authorization.
- Use Python standard-library tooling where practical and keep the reference kit usable on Windows, macOS, and Linux.
- Run the repository validator and test suite before claiming completion.
- Update `PROJECT_MEMORY.md` when durable architecture, commands, decisions, or verified results change.

## Definition of done

- Documentation, templates, examples, schemas, validator behavior, and tests agree.
- Public-content scans find no personal data, secrets, or machine-specific user paths.
- All internal Markdown links resolve.
- All tests and validation checks pass, or any unavailable capability is reported precisely.
