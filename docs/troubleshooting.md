# Troubleshooting

Use outcomes that describe the actual state and the safest next action. This guide owns operational classification; validation mechanics are defined by the [repository validator](../validator/repository.py).

## Outcome decision table

| Outcome | Evidence | Safe next action |
|---|---|---|
| Ready | Required preflight passed, destination and identity match, and the next operation is approved | Perform only that approved operation, then verify |
| Blocked | Existing data, ambiguous identity, missing access, conflict, dirty worktree, or unresolved sensitivity was preserved | Report the preserved state and request one precise decision or permission |
| Configuration error | A manifest, path, route, template, link, encoding, or repository identity violates the documented contract | Correct the configuration without mutating unrelated data, then rerun validation |
| Operation failed | An approved filesystem or external operation failed after successful preflight | Preserve partial state, capture generic evidence, and provide recovery or retry instructions |

Do not relabel a preservation block as an operation failure. Do not report Ready merely because a command exited successfully; verify the intended postcondition.

## Common diagnoses

- **Required file finding:** create the documented component from its template, then rerun the validator.
- **Broken Markdown link:** correct the repository-relative target or normalized heading fragment; never replace it with a machine-local absolute path.
- **Manifest finding:** compare the entry with the [manifest schema](../templates/registry/workspaces.schema.json) and keep credentials out of clone URLs.
- **Nested Git metadata:** move or recreate the active worktree in the machine-local data plane only after inventory and approval.
- **Dirty or divergent worktree:** preserve changes and commits, verify remote identity, and ask for a repository-specific reconciliation choice.
- **Missing tool permission:** describe the unavailable capability and the smallest manual or authorized step needed.

## Diagnostic handling

Run `python -m validator` from the kit root. Exit code `0` means no repository findings, `1` means validation findings, and `2` means the requested root is invalid. Diagnostics identify a rule and repository-relative path without echoing matched secrets.

After a correction, rerun the affected check and the complete validator. Record commands actually executed, remaining findings, preserved evidence, and any action still awaiting authorization. The [CLI implementation](../validator/cli.py) defines output and exit-code behavior.
