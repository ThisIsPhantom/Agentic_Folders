# Migration Safety

Migration remains additive until source and destination have been verified and the operator separately approves retirement. This guide owns evidence and data-preservation steps; [security boundaries](security-boundaries.md) covers authority and sensitive material.

## Inventory and classification

Inventory in-scope files, folders, repositories, context documents, sync boundaries, ownership, and access limits without changing them. Classify each item as code, non-code, generated, cached, secret, duplicate, ambiguous, or excluded. Record unreadable and link-like paths as blocked rather than guessing.

Agree on source, destination, project kind, canonical identity, and desired retention before preparing a write proposal.

## Exclusions and hashing

Exclude credentials, private keys, dependency trees, caches, locks, logs, active Git metadata, and content unsuitable for the selected sync provider. Use hashes or equivalent stable comparisons for the approved source set and retain the inventory separately from files being transformed.

Do not publish raw inventory details when they contain private names or paths. The [content validator](../validator/content.py) demonstrates generic, redacted findings for public-kit material.

## Additive copy and verification

Copy approved data to a new destination without deleting or moving the source. Verify file counts, sizes or hashes, encoding, permissions relevant to use, internal links, manifest mappings, and representative opens. For repositories, compare identity and history through Git-aware checks instead of copying `.git` through synchronization.

Treat partial copies as preserved evidence. Resume from verified state or choose a new destination; do not erase the partial result automatically.

## Rollback evidence and retirement

Keep the source inventory, comparison results, source location, destination location, unresolved variants, and exact commands needed to reverse routing changes. Repointing a route is separate from retiring old data.

Deletion, archive disposal, source replacement, and irreversible cleanup require explicit approval after verification. Until that approval, retain the source and describe the migration as copied or routed, not completed retirement. The [root rules template](../templates/root/AGENTS.md) makes preservation and explicit authorization permanent operating rules.
