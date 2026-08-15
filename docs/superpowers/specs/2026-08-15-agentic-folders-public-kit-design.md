# Agentic Folders Public Kit Design

## Status

Implemented and locally verified on 2026-08-15.

## Purpose

Agentic Folders is a public, provider-neutral implementation kit that an operator can give to Claude, ChatGPT, Codex, or another capable coding agent. The agent uses the repository to design and install a selective folder-based context system on the operator's own machine without receiving access to any private reference workspace.

The kit documents the architecture, supplies reusable templates, includes a completely fictional example, and provides local validation. It is not a background service and it is not a one-command installer that assumes a particular operating system, cloud provider, account, or directory layout.

## Audience

- People who work with multiple AI-assisted projects and want durable cross-session context.
- Operators who use more than one computer and need synchronized routing knowledge without synchronizing active Git metadata.
- AI agents tasked with auditing an existing folder estate and implementing the system safely.
- Contributors extending the generic templates, validator, or documentation.

## Goals

1. Explain the control-plane/data-plane model clearly enough for a human to evaluate it.
2. Give an AI agent an exact, phased implementation procedure with safe-stop conditions.
3. Provide neutral templates for root rules, routing, project memory, domains, project leaves, and a workspace manifest.
4. Demonstrate selective context loading with a small fictional workspace.
5. Validate structure, manifests, Markdown links, placeholders, secrets, and unsafe path leakage using only the Python standard library.
6. Keep the public repository free of personal data, private project identifiers, real credentials, and machine-specific user paths.
7. Support Windows, macOS, and Linux and remain compatible with common sync providers.

## Non-goals

- Reproducing any private workspace byte-for-byte.
- Shipping customer data, personal folder names, migration inventories, hashes, logs, or account details.
- Managing GitHub authentication or silently creating repositories.
- Running a daemon, file watcher, hosted agent, or cloud service.
- Replacing Git, a backup system, a password manager, or the AI product's own security model.
- Automatically deleting, moving, publishing, deploying, or rewriting user data.

## Approaches considered

### Documentation only

The smallest option would publish architecture prose and a few examples. It is easy to maintain but leaves too many implementation decisions to the receiving agent and makes outcomes inconsistent.

### AI implementation kit — selected

The selected approach combines documentation, an agent handoff prompt, templates, schemas, a fictional example, a validator, tests, and CI. It remains portable while giving an agent enough precision to produce repeatable results.

### Fully automatic installer

A universal installer would need to make assumptions about sync roots, operating systems, Git hosts, credentials, existing data, and risk tolerance. Those assumptions are unsafe and would make the public kit harder to audit. This option is explicitly excluded.

## System architecture

### Layer 0: permanent operating contract

The installed root `AGENTS.md` defines non-negotiable behavior: inspect before writing, preserve user data, load context selectively, keep secrets out of documentation, and request explicit authorization for destructive or external actions.

### Layer 1: root router

The installed root `CONTEXT.md` maps human requests to stable workspace, domain, or project identifiers. It remains compact and contains routing facts rather than live repository state.

### Layer 2: domain and project routers

Domain `CONTEXT.md` files narrow a request to a business or personal area. Project leaf routers resolve a stable project ID to its context and, for code, to a local worktree through a manifest. Dependencies point downward; leaf files do not duplicate root policy.

### Layer 3: repository-local truth

Each active code repository owns its `AGENTS.md`, `PROJECT_MEMORY.md`, source, tests, and live Git state. Repository memory records durable facts and verified commands, never credentials or transient branch inventories.

### Storage planes

- **Synchronized control plane:** routing files, templates, durable non-secret knowledge, workspace manifest, and operator documentation.
- **Machine-local data plane:** active Git worktrees, caches, dependency directories, locks, runtime state, and logs.
- **Remote history plane:** Git hosting used for canonical code history and transport between machines.

An active `.git` directory must not live in the synchronized control plane. Non-code projects may live entirely in the synchronized area when their contents are suitable for that provider.

## Public repository structure

```text
Agentic_Folders/
├── README.md
├── QUICKSTART.de.md
├── IMPLEMENT_WITH_AI.md
├── AGENTS.md
├── PROJECT_MEMORY.md
├── LICENSE
├── SECURITY.md
├── CONTRIBUTING.md
├── docs/
│   ├── architecture.md
│   ├── implementation-guide.md
│   ├── routing-and-context.md
│   ├── multi-computer-workflow.md
│   ├── migration-safety.md
│   ├── security-boundaries.md
│   └── troubleshooting.md
├── templates/
│   ├── root/
│   ├── domain/
│   ├── project/
│   └── registry/
├── examples/
│   └── fictional-workspace/
├── validator/
├── tests/
└── .github/workflows/validate.yml
```

Every committed path and example must be portable and fictional. Public templates use variables such as `<SYNC_ROOT>`, `<LOCAL_CLONE_ROOT>`, `<PROJECT_ID>`, and `<OWNER>/<REPOSITORY>`.

## AI implementation workflow

`IMPLEMENT_WITH_AI.md` is the primary machine-consumable entry point. It instructs the receiving agent to execute these phases:

1. **Read the kit:** load the architecture, safety boundaries, templates, and manifest rules.
2. **Read-only discovery:** identify applicable agent rules, existing roots, Git repositories, sync-provider boundaries, conflicts, reparse points or symlinks, and sensitive material without modifying anything.
3. **Proposal:** present the intended control-plane root, local clone root, project classifications, exclusions, and migration strategy for user approval.
4. **Checkpoint:** inventory and hash in-scope source material before migration or replacement.
5. **Control-plane creation:** instantiate root rules, routing tables, domain contexts, project leaves, and the registry using operator-approved names.
6. **Code-project reconciliation:** adopt or clone repositories only after identity, remote, branch, cleanliness, and path checks. Never overwrite a dirty or ambiguous worktree.
7. **Loader or entry-point setup:** configure the AI tool to start at the synchronized root using the least invasive supported mechanism.
8. **Verification:** validate files, links, registry mappings, encoding, secret absence, routing scenarios, and multi-computer bootstrap behavior.
9. **Handoff:** report exact changes, tests, preserved data, blocked items, and actions that still require authorization.

The prompt must tell the agent to stop when identity, ownership, sensitivity, destination, or authorization is unclear.

## Manifest contract

The template manifest uses versioned JSON with a dynamic `projects` array. Each project has:

- a stable ID,
- a credential-free repository identity and clone URL for code projects,
- a portable local directory segment,
- aliases unique across the complete manifest,
- one project context path,
- zero or more domain context paths,
- an optional migration archive path that is `null` when no real archive exists.

Paths are relative to their declared roots. Validators reject absolute paths, traversal, empty or dot segments, unsafe Windows names, case-insensitive collisions, duplicate canonical paths, credential-bearing URLs, and unknown properties.

The public example must include at least one code project and one non-code project while using only fictional identities.

## Validator design

The validator is a Python 3.11+ standard-library package with a single entry point:

```bash
python -m validator
```

It returns exit code `0` for a valid kit and non-zero for validation failure. Human-readable diagnostics go to stderr and never echo matched secret values.

Validation modules have separate responsibilities:

- repository structure and required-file checks,
- UTF-8-without-BOM checks for controlled text files,
- JSON parsing and manifest semantic validation,
- relative Markdown-link resolution,
- template placeholder consistency,
- fictional-example isolation,
- secret-pattern and private-key detection with redacted diagnostics,
- user-specific absolute-path detection for Windows and POSIX forms,
- prohibited active `.git` directories inside the example control plane,
- unfinished-marker checks for `TODO`, `TBD`, and placeholder prose not declared by the template contract.

The validator does not follow symlinks outside the repository and does not contact a network service.

## Safety and privacy model

- Build public content from the approved design, never by copying a private workspace tree.
- Use invented organizations, projects, users, domains, and repository names.
- Do not include source inventories, file hashes, screenshots, logs, email addresses, hostnames, account IDs, access tokens, SSH material, environment files, or private URLs.
- Keep credentials outside templates. Document environment-variable names only when required.
- Treat migrations as additive until the operator explicitly approves retirement of a source.
- Require explicit approval for repository creation, visibility changes, initial publication, later pushes, deployments, deletions, force operations, and irreversible migrations.
- Preserve partial state after interruption and produce recovery instructions instead of deleting evidence automatically.

## Error handling

The implementation guide classifies outcomes as:

- **Ready:** preflight succeeded and the proposed operation is safe.
- **Blocked:** user data or an ambiguous state was preserved; user action is required.
- **Configuration error:** paths, manifests, identities, or templates are invalid.
- **Operation failed:** an authorized external or filesystem operation failed after preflight.

Guidance must distinguish these states and must not treat a preservation block as a generic failure. Diagnostics describe the category and safe next action without exposing sensitive values.

## Testing and CI

Tests use `unittest` and temporary directories. They cover:

- valid fictional repository and manifest,
- duplicate aliases and canonical paths,
- nullable archive paths,
- absolute paths and traversal on Windows and POSIX,
- unsafe repository URLs and credential-bearing URLs,
- broken and escaping Markdown links,
- BOM and invalid UTF-8,
- secret fixtures whose values are generated inside temporary test directories,
- forbidden personal paths,
- `.git` leakage into a synchronized example,
- unknown JSON fields and unsupported versions,
- redaction of validation diagnostics.

GitHub Actions runs the validator and tests on current Windows and Ubuntu runners with a supported Python version. CI has read-only repository permissions and uses no secrets.

## Documentation experience

`README.md` leads with the problem, the three-plane model, a small architecture diagram, safety boundaries, and a five-minute path for both humans and agents. `IMPLEMENT_WITH_AI.md` is copy/paste ready and references repository-relative files rather than duplicating them. `QUICKSTART.de.md` is a concise German orientation page that links back to the canonical English documentation.

The documentation explains that an AI agent remains subject to the capabilities and permissions of its host product. The kit cannot grant filesystem, GitHub, browser, or operating-system access.

## Licensing and contribution policy

The project uses the MIT License. Contributions must use fictional data, pass validation, and avoid adding vendor-specific behavior to the core architecture. Provider-specific notes may be isolated in clearly labeled documentation when they do not weaken the portable contract.

## Publication workflow

The implementation is built and tested in a machine-local Git worktree. Before publication:

1. inspect every tracked file and the complete staged diff,
2. run tests and the validator,
3. scan Git history and tracked files for personal data and secrets,
4. verify the remote repository identity, visibility, default branch, and current head,
5. when the remote is empty, create the final `README.md` through the approved GitHub connector to bootstrap `main`, then publish the complete verified tree as one non-force child commit; otherwise publish one non-force child commit from the verified remote head,
6. fetch the resulting remote commit through the connector and compare its tree with the locally verified tree.

## Acceptance criteria

- The repository contains every documented public-kit component and no undeclared generated artifacts.
- A fresh reader can identify the control plane, local data plane, and remote history plane from the README.
- An AI agent can follow `IMPLEMENT_WITH_AI.md` without access to any private reference workspace.
- Templates and the fictional example agree with the manifest contract.
- `python -m validator` exits `0` on the repository.
- `python -m unittest discover -s tests -v` passes.
- CI is syntactically valid and uses no secrets or write permissions.
- All internal links resolve.
- No personal data, real private project identifiers, user-specific absolute paths, credentials, or active synced `.git` directories are present.
- The published `main` tree matches the locally verified tree and the repository remains public.
