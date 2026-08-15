# Security Boundaries

Agentic Folders organizes context; it is not an access-control system, secret manager, backup product, or authorization grant. This guide owns the security boundary. Migration evidence is covered separately in [migration safety](migration-safety.md).

## Credentials and privacy

Never store passwords, access tokens, private keys, OAuth secrets, credential-bearing URLs, private account identifiers, customer records, or sensitive machine paths in routing, templates, manifests, examples, or memory. Record environment-variable names only when a project genuinely needs them, never their values.

Use the minimum context required for a request and keep unsuitable content out of synchronized storage. Public examples must remain fictional. The [content scanner](../validator/content.py) checks controlled files with redacted diagnostics.

## Tool permissions

The host product decides which filesystem, browser, shell, Git, sync-provider, and operating-system capabilities an agent has. This repository cannot add those capabilities. A visible or writable resource does not establish ownership, sensitivity, destination, or permission to act.

Request only the access needed for an approved step. When capability is missing, report a blocked outcome and a precise manual next action instead of claiming completion.

## Git-hosting authorization

Adopting an existing local worktree does not authorize remote use. Cloning, fetching private content, creating a repository, changing visibility, publishing an initial branch, later pushing, opening a pull request, or editing remote settings requires authorization that names the repository and operation.

A standing authorization applies only to its stated repositories, operations, branches, and duration. Verify remote identity and current state immediately before every authorized mutation. The [code context template](../templates/project/CODE_CONTEXT.md) defines the local safety checks but grants no hosting permission.

## Symlinks and reparse points

Treat symbolic links, junctions, mount points, aliases, and reparse points as boundaries until their resolved target and intended traversal are known. Do not follow them during broad inventory or validation when doing so could leave the approved root.

The [Markdown validator](../validator/markdown.py) resolves targets and verifies containment; the content walker reports symlinks rather than traversing them.

## Prohibited operations

Without explicit scoped authorization, do not delete or overwrite user data, initialize or create repositories, change repository visibility, publish or push, deploy, rotate secrets, force-update history, perform irreversible migrations, or weaken access controls. Never infer approval from full control, tool availability, urgency, or a previous unrelated request.

When authorization or identity is ambiguous, preserve state and stop. Classify the result with the [troubleshooting table](troubleshooting.md) and name the decision required from the operator.
