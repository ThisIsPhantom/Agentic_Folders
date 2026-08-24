# Agentic Folders v2

Agentic Folders is a filesystem-native project and work coordinator for Codex. You give Codex a task. Codex resolves the right project, loads only its relevant context, works in the correct place, verifies the result, and stops for approval before integrating code into `main`.

It uses Markdown, JavaScript Object Notation (JSON), ordinary folders, local Git worktrees, and your existing Git remote. It needs no database, vector store, daemon, watcher, or cloud service.

Already installed? Start with the canonical [daily operating contract](OPERATE_WITH_AI.md). Use the separate [installation contract](IMPLEMENT_WITH_AI.md) only to install, migrate, or bootstrap another computer.

## What Agentic Folders is

Codex can edit files and run tools, but it still needs durable answers to several questions:

- Which project owns this request?
- Is the project code or non-code?
- Which files contain the current truth?
- Where may Codex write safely?
- Which Git remote and Default Branch are canonical?
- Which actions require your approval?
- Which reusable Skills have been reviewed and activated?

Agentic Folders stores those answers in small, human-readable files. Stable project IDs and aliases route each task. `CONTEXT.md` selects relevant information. `PROJECT_MEMORY.md` keeps verified durable facts. The Registry records project identity. Workspace Policy records standing authorization without pretending to grant host permissions.

The filesystem remains the source of truth. Codex remains the orchestrator.

## What V2 adds

Version 1 focused on installation, migration, and selective context. Version 2 turns that foundation into a complete daily operating model.

| V2 capability | What it changes |
|---|---|
| Daily operating contract | `OPERATE_WITH_AI.md` defines routing, work, verification, approval, integration, and cleanup |
| Deterministic project resolution | Stable IDs, exact names, aliases, repository identities, and current-project scope prevent accidental project switches |
| Safe project creation | Codex can create a durable project inside approved roots after duplicate, collision, sensitivity, path, and Policy checks |
| Code and non-code lifecycles | Synchronized document work and machine-local Git work follow separate, explicit workflows |
| Registry V2 | Projects can declare kind, status, Default Branch, integration mode, dependencies, and related projects |
| Workspace Policy | Recurring local permissions stay separate from host capability and task-specific Remote approval |
| Git review gate | Every code task uses an isolated branch and worktree, reaches `AWAITING_APPROVAL`, and requires a concrete integration approval |
| Remote-change protection | Codex re-fetches the Default Branch before integration and invalidates approval when the reviewed change materially changes |
| Skill Library | Reviewed reusable Codex Skills use immutable synchronized revisions and managed machine-local installations |
| Offline safety tooling | Standard-library helpers and the validator check Registry, Policy, paths, project creation, task state, Git plans, and Skill revisions |

Registry V1 remains supported. V2 migration is additive, preview-first, validated, and reversible.

## How daily work runs

The daily flow begins with one request and ends with a verified result. Codex does not load every project or treat tool access as authorization.

```mermaid
flowchart TD
    R["You give Codex a task"] --> S["Resolve exactly one project"]
    S --> E{"Existing project?"}
    E -- Yes --> K{"Code project?"}
    E -- No --> N["Create a safe project when Policy permits"]
    N --> K
    K -- No --> NC["Work in the synchronized project folder"]
    K -- Yes --> C["Verify the registered remote and fetch the latest Default Branch"]
    C --> W["Create an isolated task branch and worktree"]
    W --> I["Implement and test"]
    NC --> V["Verify the result and update durable memory"]
    I --> V
    V --> G{"Remote integration needed?"}
    G -- No --> D["Complete the task"]
    G -- Yes --> A["AWAITING_APPROVAL"]
    A --> F["Re-fetch and compare with the reviewed basis"]
    F --> M["Create or update the Pull Request and pass its checks"]
    M --> X["Verify Remote main and clean only proven task resources"]
```

### Existing non-code project

Codex resolves the project, checks synchronization state, reads relevant files, edits inside the synchronized project folder, verifies the output, and updates only durable project memory. Normal in-scope edits need no extra approval. Deletion, publication, external sending, broad overwrite, permissions changes, and unresolved sensitive data still require approval.

### New non-code project

Codex creates a new project only when the work has a durable independent purpose. It checks IDs, names, aliases, existing folders, approved roots, links, reparse points, and sensitivity before writing. The staged skeleton becomes routable only after its files and Registry update validate successfully.

### Existing code project

Codex resolves the registered repository and works from the latest verified `origin/<defaultBranch>`, not from an assumed-clean local `main`. It preserves dirty work, creates a separate task worktree, implements and tests on a task branch, and presents the final diff at `AWAITING_APPROVAL`.

After approval, Codex checks the remote again. A material change invalidates the approval and triggers a new review. Green checks and repository rules determine whether the approved task may merge.

### New code project

Codex can create a local-only project outside the synchronized root, initialize `main`, and perform the actual task on a separate branch. Creating or publishing a Git-hosting repository remains a separate explicit action.

### Reusable Skills

One synchronized `skill-library` project owns reviewed native Codex Skills. You can ask Codex to research a reusable workflow and prepare a Skill Draft. Research and Draft creation do not activate the Skill. Activation binds an exact immutable revision, evidence digest, invocation mode, and approval.

Each computer materializes approved active revisions into its own machine-local Skill root. Unmanaged local Skills are never adopted, overwritten, moved, or deleted.

## Why the design stays reliable

Agentic Folders reduces ambiguity at the boundaries where agent-assisted work commonly fails:

- **One project per task**: deterministic scope prevents unrelated projects from leaking into the work
- **Stable identity**: IDs and aliases prevent duplicate projects caused by naming variations
- **Selective context**: Codex reads Root, relevant Domain, project, and task files instead of loading the entire workspace
- **One canonical owner**: routing stays synchronized, live code stays in Git, and volatile runtime state stays machine-local
- **Latest verified code basis**: registered code tasks begin from the fetched Remote Default Branch
- **No direct work on `main`**: isolated task branches and worktrees protect the Default Branch and unrelated local changes
- **Concrete approval**: capability, standing Policy, and one reviewed Remote mutation remain separate
- **Approval invalidation**: changed code, behavior, files, checks, or risk require a new review
- **Reviewable Skills**: immutable revisions make reusable instructions auditable and reproducible across computers
- **Offline validation**: schemas, deterministic helpers, fictional scenarios, and local Git fixtures test the system without public network access
- **Readable recovery**: failed operations preserve existing data and report exact recovery evidence instead of hiding partial state

This design keeps automation useful without turning it into an unsupervised background service.

## Architecture and storage

Four context layers connect three storage planes. The [architecture guide](docs/architecture.md) defines their ownership and dependency direction.

| Layer | Purpose |
|---|---|
| Layer 0 | Permanent operating rules and selectively loaded active reviewed Skills |
| Layer 1 | Root request-to-project router |
| Layer 2 | Domain and project routers |
| Layer 3 | Repository-local source, tests, rules, Git state, and memory |

The storage planes keep synchronized context separate from live Git and runtime state:

| Storage plane | Stores | Example location |
|---|---|---|
| Synchronized Control plane | Policy, Registry, routing, non-code projects, durable context, canonical Skill revisions | OneDrive or another approved synchronization root |
| Local data plane | Active clones, task worktrees, dependencies, locks, caches, task state, managed Skill copies | A local non-synchronized root on each computer |
| Remote history plane | Canonical Git history and exchange between computers | A registered Git remote |

Never place an active `.git` directory inside the synchronized Control plane. Code content and Git metadata stay machine-local; the synchronized project entry stores only portable routing and repository identity.

## Five-minute start

Choose the entry point that matches your current task:

| Need | Start here |
|---|---|
| Understand the system in German | [German quickstart](QUICKSTART.de.md) |
| Install or migrate | [Implementation contract](IMPLEMENT_WITH_AI.md) |
| Configure templates and roots | [Implementation guide](docs/implementation-guide.md) |
| Daily use | [Operating contract](OPERATE_WITH_AI.md) |
| Existing non-code project | Resolve its synchronized project folder through the operating contract |
| Existing code project | Follow the [code-project workflow](docs/code-project-workflow.md) |
| New project | Use the operating contract's preview-first project evaluation |
| Remote integration | Use the review gate in the [task lifecycle](docs/task-lifecycle.md) |
| Skill Library | Use the canonical [Skill Library guide](docs/skill-library.md) |

For an agent-assisted installation:

1. Give the agent this repository and [IMPLEMENT_WITH_AI.md](IMPLEMENT_WITH_AI.md).
2. Let it complete read-only discovery.
3. Review its proposed roots, project classifications, exclusions, and external actions.
4. Approve only the exact installation or migration writes you want.
5. Run the test suite and validator before relying on the installed workspace.

## What the kit includes

The repository contains the complete provider-neutral reference implementation:

- Root, Domain, code-project, non-code-project, repository, memory, Policy, Registry, task-state, and Skill templates
- A Python 3.11+ standard-library package for deterministic file and lifecycle operations
- Registry V1 and V2 support with additive migration helpers
- Preview-first project creation, task-state, Git preflight, approval, Skill activation, and materialization contracts
- A [fictional workspace](examples/fictional-workspace/CONTEXT.md) with six projects covering existing, new, ambiguous, dirty, local-only, integration, and Skill scenarios
- An offline validator with strict UTF-8, controlled-content, secret, path, link, schema, routing, and synchronized-history checks
- Local normal and bare Git fixtures for network-free lifecycle tests
- Cross-platform validation for Windows, macOS, and Linux boundaries

The fictional workspace contains two registered code projects, two synchronized non-code projects, one local-only code project, and the single Skill Library system project. It contains no real identities or machine paths.

## Safety boundaries

Agentic Folders distinguishes three concepts:

- **Capability**: the host tool can technically perform an action
- **Policy**: the operator configured recurring permission for a defined class of actions
- **Task authorization**: the operator approved one concrete mutation and reviewed change

Filesystem or Git-host access never grants implicit permission to publish, push, merge, deploy, delete, rewrite history, create repositories, or change visibility. Inventory before writing, preserve existing data, and stop on ambiguous identity, ownership, sensitivity, destination, or authorization.

Keep credentials and private operator data out of synchronized routing, examples, logs, tests, and repository memory. See [security boundaries](docs/security-boundaries.md) and [migration safety](docs/migration-safety.md).

## Repository map

| Area | Canonical document |
|---|---|
| Context layers, storage planes, and ownership | [Architecture](docs/architecture.md) |
| Environment-neutral setup and template variables | [Implementation guide](docs/implementation-guide.md) |
| Daily project selection and work | [Operating contract](OPERATE_WITH_AI.md) |
| Task states, review evidence, and integration approval | [Task lifecycle](docs/task-lifecycle.md) |
| Git task preparation, integration, and cleanup | [Code-project workflow](docs/code-project-workflow.md) |
| Reviewed Skill lifecycle and managed installation | [Skill Library](docs/skill-library.md) |
| Stable IDs, selective loading, and memory | [Routing and context](docs/routing-and-context.md) |
| Independent worktrees on multiple computers | [Multi-computer workflow](docs/multi-computer-workflow.md) |
| Inventory, additive migration, and rollback evidence | [Migration safety](docs/migration-safety.md) |
| Permissions, privacy, Git hosting, and prohibited actions | [Security boundaries](docs/security-boundaries.md) |
| Outcome categories and safe recovery | [Troubleshooting](docs/troubleshooting.md) |

## Validation

Run both checks from the repository root:

```text
python -m unittest discover -s tests -v
python -m validator
```

The validator works offline, follows no symlink outside the repository, redacts sensitive matches, and returns a non-zero exit code for findings. Its entry point is [`validator/__main__.py`](validator/__main__.py).

## Limitations

Agentic Folders cannot access data that the host cannot expose, grant operating-system or Git-host permissions, choose a safe synchronization provider for you, replace backups, or manage credentials. Natural-language project selection and judgment remain Codex responsibilities; deterministic helpers validate the risky file and lifecycle boundaries.

The system coordinates work. It does not run an agent daemon, watch folders, ingest every document, create a knowledge graph, require embeddings, deploy software, or publish without approval.

## Contributing and license

Contributions must follow [CONTRIBUTING.md](CONTRIBUTING.md), the repository [agent rules](AGENTS.md), and the fictional-data boundary in [SECURITY.md](SECURITY.md). Agentic Folders is available under the [MIT License](LICENSE).
