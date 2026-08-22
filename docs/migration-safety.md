# Migration Safety

Migration remains additive until source and destination have been verified and the operator separately approves retirement. This guide owns evidence and data-preservation steps; [security boundaries](security-boundaries.md) covers authority and sensitive material.

## Inventory and classification

Inventory in-scope files, folders, repositories, context documents, sync boundaries, ownership, and access limits without changing them. Classify each item as code, non-code, generated, cached, secret, duplicate, ambiguous, or excluded. Record unreadable and link-like paths as blocked rather than guessing.

Agree on source, destination, project kind, canonical identity, and desired retention before preparing a write proposal.

## V1 compatibility and V2 promotion

A valid Registry V1 remains usable through the V1 adapter and requires no on-disk migration. When V2 fields are wanted, generate a separate V2 candidate from the unchanged V1 bytes and explicit defaults. Validate and review it as an exact conservative extension before any write to the canonical path.

Promotion is a separate authorised action: acquire the secure owner-only persistent machine-local promotion lock keyed by the canonical Registry path; under that lock re-read both files, reject conflict copies, compare the expected V1 and candidate fingerprints, create a timestamped byte-identical backup of the original V1 document, stage and revalidate exact bytes and identities, perform explicit atomic promotion by replacing the Registry, and verify promoted bytes before release. Keep the candidate and backup. This is cooperative single-computer locking, not a distributed OneDrive compare-and-swap claim. `REGISTRY_CHANGED`, lock contention, invalid data, or replacement failure preserves all available evidence and blocks automatic retry.

## Exclusions and hashing

Exclude credentials, private keys, dependency trees, caches, locks, logs, active Git metadata, and content unsuitable for the selected sync provider. Use hashes or equivalent stable comparisons for the approved source set and retain the inventory separately from files being transformed.

Do not publish raw inventory details when they contain private names or paths. The [content validator](../validator/content.py) demonstrates generic, redacted findings for public-kit material.

## Additive copy and verification

Copy approved data to a new destination without deleting or moving the source. Verify file counts, sizes or hashes, encoding, permissions relevant to use, internal links, manifest mappings, and representative opens. For repositories, compare identity and history through Git-aware checks instead of copying `.git` through synchronization.

Treat partial copies as preserved evidence. Resume from verified state or choose a new destination; do not erase the partial result automatically.

## Additive Skill Library introduction

Introduce the single `skill-library` project, Policy fields, `local-skills` mapping, and canonical revision folders additively. Do not convert individual Skills into Registry projects, activate a Draft during migration, or treat an existing native Skill installation as canonical source.

This additive Skill Library change does not require Registry migration when a compatible V2 Registry already exists.

Initial materialization may replace only a previously verified managed installation after staging, backup, and final digest checks. Existing unmanaged local Skills remain byte-identical: never overwrite, move, adopt, merge, or delete them. A target collision is a preservation block, not permission to clean the local Skill root.

## Rollback evidence and retirement

Keep the source inventory, comparison results, source location, destination location, unresolved variants, and exact commands needed to reverse routing changes. Repointing a route is separate from retiring old data.

Deletion, archive disposal, source replacement, and irreversible cleanup require explicit approval after verification. Until that approval, retain the source and describe the migration as copied or routed, not completed retirement. Registry rollback atomically restores the verified V1 backup; Skill rollback changes an active pointer only after review and never removes immutable revisions or unmanaged installations. The [root rules template](../templates/root/AGENTS.md) makes preservation and explicit authorization permanent operating rules.
