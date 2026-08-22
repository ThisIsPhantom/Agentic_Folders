# Routing and Context

Routing answers one question: which smallest trustworthy context should be loaded for this request? The [architecture guide](architecture.md) defines where each context lives; this guide owns identifiers, selection, leaves, and memory care.

## Stable IDs and aliases

A stable ID is the durable key for a project or domain. Human-friendly aliases may change, but they must remain globally unique without regard to case. Route human requests through aliases to the stable ID, then use that ID for context paths and registry lookup.

Code and non-code entries follow different Registry fields. The [Registry validator](../validator/manifest.py) rejects ambiguous IDs, aliases, canonical paths, repository identities, and unknown properties.

## Resolution precedence

Resolve exactly one primary project in this order:

1. explicitly named Stable ID, repository identity, or project path;
2. verified current project;
3. exact Registry project name or alias;
4. unique domain-and-context match determined by the agent;
5. new-project evaluation.

An explicit project reference overrides the current directory. Otherwise, the verified current project wins over similar wording. For code, match the current Git worktree's credential-free canonical remote identity to exactly one registered project and prove the worktree is outside synchronized roots. For non-code, use the longest unique containing `syncedPath`. Zero, multiple, equal, or conflicting matches are blocked rather than guessed.

## Selective loading

Begin with permanent root rules and the compact root router. Load a domain router only when it helps disambiguate the request, then load the selected project leaf. For code work, the leaf points to repository-local rules, memory, current Git state, and only the source or tests relevant to the task.

Do not preload unrelated project leaves, full workspace inventories, or volatile repository facts into synchronized root context. Selective loading reduces stale context and limits unnecessary exposure. Registry relations are limited to `dependsOn` and `relatedTo`; load a related project only when the selected task needs it, and never treat a relation as a scope switch or authorization.

## Leaf routers

The [code leaf template](../templates/project/CODE_CONTEXT.md) resolves a stable ID through the synchronized Registry. For a code record, join its portable `localDirectory` to the current machine configuration's `local-clones` root, resolve the result, prove it remains outside synchronized roots, verify the record's credential-free Repository identity, and only then load repository-local truth. Synchronized context stores no literal machine path.

The [non-code leaf template](../templates/project/NON_CODE_CONTEXT.md) resolves a safe synchronized project folder and has no Git remote requirement. A leaf stays short: identity, resolution, context to load, and its storage boundary.

Requests with no route do not trigger folder creation. They produce a read-only proposal for a new stable ID, classification, location, exclusions, and context path; the operator approves before any routing file or folder is created.

Before proposing a new project, check IDs, normalized names and aliases, repository identities, synchronized paths, local directory segments, preserved archives, and plausible existing project material. A quick file, subtask, alias, or naming variant belongs to the existing project and must not create a duplicate.

## Skill supplementation

All durable Skill creation, research, revision, review, activation, retirement, and rollback routes to one registered `skill-library` project; individual Skills are not projects or relation targets. During ordinary work, loading one matching validated active Skill supplements the selected context and does not change the primary project scope. Draft, retired, invalid, and ambiguous Skills add no context. The canonical matching and activation rules live in [skill-library.md](skill-library.md).

## Memory maintenance

Root memory records verified architecture, commands, decisions, pitfalls, and open risks for the context system. Repository memory records the same classes of durable fact for one codebase. Neither is a transcript, secret store, live branch inventory, or substitute for source documentation.

Update an existing section when a reusable fact changes, remove stale or duplicate statements, attach a verification date, and distinguish verified facts from assumptions. The [repository memory template](../templates/project/PROJECT_MEMORY.md) supplies the canonical headings.
