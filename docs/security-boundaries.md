# Security Boundaries

Agentic Folders organizes context; it is not an access-control system, secret manager, backup product, or authorization grant. This guide owns the security boundary. Migration evidence is covered separately in [migration safety](migration-safety.md).

## Credentials and privacy

Never store passwords, access tokens, private keys, OAuth secrets, credential-bearing URLs, private account identifiers, customer records, or sensitive machine paths in routing, templates, manifests, examples, or memory. Record environment-variable names only when a project genuinely needs them, never their values.

Use the minimum context required for a request and keep unsuitable content out of synchronized storage. Public examples must remain fictional. The [content scanner](../validator/content.py) checks controlled files with redacted diagnostics.

## Capability

Capability is what the host can technically do: read or write a path, run a command, contact a provider, or expose a native Skill. It is never authorization. Missing capability blocks an otherwise authorized action; broad capability never enlarges Policy or the current Task Authorization.

## Tool permissions

The host product decides which filesystem, browser, shell, Git, sync-provider, and operating-system capabilities an agent has. This repository cannot add those capabilities. A visible or writable resource does not establish ownership, sensitivity, destination, or permission to act.

Request only the access needed for an approved step. When capability is missing, report a blocked outcome and a precise manual next action instead of claiming completion.

## Workspace Policy

Active Workspace Policy defines standing local boundaries such as approved roots, permitted registered-repository reads or fetches, local task resources, managed Skill installation, and whether reviewed Scripts may be considered. The public Policy template is inactive and grants nothing. Policy cannot approve a particular remote integration, Skill activation, Script execution, destructive action, deployment, or publication.

## Task Authorization

Task Authorization is the operator's concrete approval for the current action and evidence. Code integration approval binds one Repository, task branch, reviewed fingerprint, integration mode, and task. Other risky writes bind their exact source, destination, and effect. A prior task, general access, standing Policy, or a successful command is not a substitute.

## Git-hosting authorization

Adopting an existing local worktree does not authorize remote use. Cloning, fetching private content, creating a repository, changing visibility, publishing an initial branch, later pushing, opening a pull request, or editing remote settings requires authorization that names the repository and operation.

A standing authorization applies only to its stated repositories, operations, branches, and duration. Verify remote identity and current state immediately before every authorized mutation. The [code context template](../templates/project/CODE_CONTEXT.md) defines the local safety checks but grants no hosting permission.

## Skill activation and Script execution

Skill activation is a separate revision-specific approval bound to the Skill ID, review revision and digest, invocation mode, Script flag, exact source-evidence state, tests, and active pointer being replaced. An ordinary revision without `references/sources.md` binds SHA-256(empty), so later source addition or removal invalidates that approval. Skill instructions remain subordinate to host and system rules, Workspace Policy, applicable `AGENTS.md`, project context, security boundaries, and Task Authorization.

Activation or managed installation does not authorize Script execution. Before running a reviewed Script, inspect its exact installed bytes, inputs, outputs, dependencies, and side effects, then obtain any filesystem, external, destructive, or other Task Authorization required by that execution. An active Skill cannot bypass a host limitation, expand project scope, or weaken another security boundary. The full review contract remains in [skill-library.md](skill-library.md).

## Symlinks and reparse points

Treat symbolic links, junctions, mount points, aliases, and reparse points as boundaries until their resolved target and intended traversal are known. Do not follow them during broad inventory or validation when doing so could leave the approved root.

The [Markdown validator](../validator/markdown.py) resolves targets and verifies containment; the content walker reports symlinks rather than traversing them.

## Prohibited operations

Without explicit scoped authorization, do not delete or overwrite user data, initialize or create repositories, change repository visibility, publish or push, deploy, rotate secrets, force-update history, perform irreversible migrations, or weaken access controls. Never infer approval from full control, tool availability, urgency, or a previous unrelated request.

When authorization or identity is ambiguous, preserve state and stop. Classify the result with the [troubleshooting table](troubleshooting.md) and name the decision required from the operator.
