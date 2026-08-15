# Routing and Context

Routing answers one question: which smallest trustworthy context should be loaded for this request? The [architecture guide](architecture.md) defines where each context lives; this guide owns identifiers, selection, leaves, and memory care.

## Stable IDs and aliases

A stable ID is the durable key for a project or domain. Human-friendly aliases may change, but they must remain globally unique without regard to case. Route human requests through aliases to the stable ID, then use that ID for context paths and registry lookup.

Code and non-code entries follow different manifest fields. The [manifest validator](../validator/manifest.py) rejects ambiguous IDs, aliases, canonical paths, repository identities, and unknown properties.

## Selective loading

Begin with permanent root rules and the compact root router. Load a domain router only when it helps disambiguate the request, then load the selected project leaf. For code work, the leaf points to repository-local rules, memory, current Git state, and only the source or tests relevant to the task.

Do not preload unrelated project leaves, full workspace inventories, or volatile repository facts into synchronized root context. Selective loading reduces stale context and limits unnecessary exposure.

## Leaf routers

The [code leaf template](../templates/project/CODE_CONTEXT.md) resolves a stable ID through the machine manifest to a local worktree, verifies repository identity, and then loads repository-local truth. It stores no literal machine path in synchronized context.

The [non-code leaf template](../templates/project/NON_CODE_CONTEXT.md) resolves a safe synchronized project folder and has no Git remote requirement. A leaf stays short: identity, resolution, context to load, and its storage boundary.

Requests with no route do not trigger folder creation. They produce a read-only proposal for a new stable ID, classification, location, exclusions, and context path; the operator approves before any routing file or folder is created.

## Memory maintenance

Root memory records verified architecture, commands, decisions, pitfalls, and open risks for the context system. Repository memory records the same classes of durable fact for one codebase. Neither is a transcript, secret store, live branch inventory, or substitute for source documentation.

Update an existing section when a reusable fact changes, remove stale or duplicate statements, attach a verification date, and distinguish verified facts from assumptions. The [repository memory template](../templates/project/PROJECT_MEMORY.md) supplies the canonical headings.
