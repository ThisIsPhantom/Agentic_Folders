# Agentic Folders

Build a selective, file-backed context system that stays understandable, portable, and safe across AI tools and computers.

Already installed? Start each substantive task with the canonical [daily operating contract](OPERATE_WITH_AI.md). Use the separate [installation contract](IMPLEMENT_WITH_AI.md) only to install, migrate, or bootstrap a computer.

## Why agentic folders?

AI-assisted work becomes unreliable when every conversation must rediscover the same project names, boundaries, and commands. Agentic Folders keeps durable routing knowledge in small Markdown and JSON files, loads only the context relevant to a request, and leaves live project truth with the project that owns it.

The kit is provider-neutral. It gives a human or an AI agent an auditable architecture, reusable templates, a fictional example, and an offline validator. It does not install a service or grant any tool permissions.

## Architecture

Four routing layers connect three storage planes. The [architecture guide](docs/architecture.md) defines ownership and dependency direction in detail.

```mermaid
flowchart TD
    L0["Layer 0: permanent rules and active reviewed Skills"] --> L1["Layer 1: root router"]
    L1 --> L2["Layer 2: domain and project routers"]
    L2 --> L3["Layer 3: repository-local truth"]
    L0 --> CP["Control plane: synchronized context"]
    L1 --> CP
    L2 --> CP
    L3 --> LD["Local data plane: active worktrees and managed Skill copies"]
    CP -. "stable IDs and registry mappings" .-> LD
    LD <--> RH["Remote history plane: canonical Git history"]
```

The Control plane synchronizes non-secret Policy, routing, durable context, and canonical reviewed Skill revisions. The Local data plane holds active Git worktrees, task/runtime state, and generated native Skill installations. The Remote history plane transports canonical Git history between independently bootstrapped worktrees.

## Five-minute start

### Human path

1. Read the [German quickstart](QUICKSTART.de.md) or continue with the [implementation guide](docs/implementation-guide.md).
2. Review the [security boundaries](docs/security-boundaries.md) and decide which synchronized and machine-local roots are acceptable.
3. Instantiate the templates only after inventorying existing data and approving the proposed layout.
4. Run the offline validation commands before relying on the result.

### AI-assisted path

1. Give the agent the complete repository and [IMPLEMENT_WITH_AI.md](IMPLEMENT_WITH_AI.md).
2. Require the agent to finish read-only discovery and present a written proposal.
3. Check destinations, project classifications, exclusions, and requested external actions.
4. Approve only the exact writes and external operations you intend.

### Choose the right workflow

| Need | Start here |
|---|---|
| Install or migrate | [Implementation contract](IMPLEMENT_WITH_AI.md) |
| Daily use | [Operating contract](OPERATE_WITH_AI.md) |
| Existing non-code project | Resolve its synchronized project folder through the operating contract |
| Existing code project | Follow the [code-project workflow](docs/code-project-workflow.md) |
| New project | Use the operating contract's preview-first evaluation; do not create a duplicate |
| Remote integration | Use the review gate in the [task lifecycle](docs/task-lifecycle.md) |
| Skill Library | Use the canonical [Skill Library guide](docs/skill-library.md) |

## What the kit creates

- Root operating rules and a compact request router based on [root templates](templates/root/CONTEXT.md).
- An inactive public Workspace Policy plus five machine-root mappings for synchronized projects, clones, task worktrees, runtime state, and managed native Skills.
- Focused domain and project leaf contexts described in [routing and context](docs/routing-and-context.md).
- Versioned V1 and [V2 workspace manifest examples](templates/registry/workspaces-v2.example.json) that map stable project IDs without embedding machine paths.
- Repository-local rules and memory for code projects, while suitable non-code work can remain synchronized without Git.
- One synchronized `skill-library` project for reviewed immutable revisions; local installations are generated managed copies, not canonical source.
- A repeatable [multi-computer workflow](docs/multi-computer-workflow.md) and an additive [migration safety process](docs/migration-safety.md).
- Standard-library validation with outcome guidance in [troubleshooting](docs/troubleshooting.md).

## Safety boundaries

Inventory before writing, preserve existing data, and stop on ambiguous identity, ownership, sensitivity, destination, or authorization. Keep credentials out of context files. Never place an active `.git` directory inside the synchronized control plane.

Access to a filesystem, browser, Git host, or automation tool is a capability, not approval. Repository creation, visibility changes, publishing, later pushes, deployments, deletion, force operations, and irreversible migrations each require explicit authorization for their exact scope. See [security boundaries](docs/security-boundaries.md) and [migration safety](docs/migration-safety.md).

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

The [fictional workspace](examples/fictional-workspace/CONTEXT.md) shows six projects: two registered code projects, two synchronized non-code projects, one local-only code project, and the single Skill Library system project, all without real identities or machine paths.

## Validation

From the repository root, run:

```text
python -m unittest discover -s tests -v
python -m validator
```

The validator works offline, follows no symlinks outside the repository, redacts sensitive matches, and returns a non-zero exit code for findings. Its entry point is [`validator/__main__.py`](validator/__main__.py).

## Limitations

This kit cannot discover data that its host cannot access, authorize Git-hosting operations, configure every AI product, or replace backups and credential management. Operators remain responsible for sync-provider suitability, repository ownership, tool permissions, and review of proposed changes.

## Contributing and license

Contributions must follow [CONTRIBUTING.md](CONTRIBUTING.md), the repository [agent rules](AGENTS.md), and the fictional-data boundary in [SECURITY.md](SECURITY.md). Agentic Folders is available under the [MIT License](LICENSE).
