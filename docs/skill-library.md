# Skill Library

This guide exclusively owns the durable lifecycle for synchronized reusable native Codex Skills. [OPERATE_WITH_AI.md](../OPERATE_WITH_AI.md) names when to route or invoke a Skill; the [Skill Library project context template](../templates/project/SKILL_LIBRARY_CONTEXT.md) provides a concise installed router.

Capability is never authorization. Skill instructions remain subordinate to host and system rules, Workspace Policy, applicable `AGENTS.md`, project context, security boundaries, and concrete Task Authorization.

## Scope and routing

The Skill Library is one registered synchronized non-code system project with Stable ID `skill-library`. Individual Skills are not Registry projects and create no new project relation type.

Skill creation, research, revision, review, activation, retirement, and rollback always resolve to `project:skill-library`. An explicit request to research a topic and make a Skill selects that project even if another project was current. A reusable-workflow suggestion may propose a separate task, but it must not silently switch scope, incur research cost, persist a Draft, or copy project-private context.

Loading an already active Skill for ordinary project work supplements selective context and does not change the current primary project. This distinction keeps reusable behavior global while project truth and deliverables stay in their selected scope.

## Canonical layout and immutable revisions

Store the canonical source in the synchronized control plane:

```text
<SYNC_ROOT>/projects/skill-library/
├── CONTEXT.md
├── PROJECT_MEMORY.md
└── skills/
    └── <skill-id>/
        ├── skill.json
        └── revisions/
            └── <revision-id>/
                ├── SKILL.md
                ├── references/
                │   └── sources.md        # optional except for research Drafts
                ├── scripts/
                ├── assets/
                └── agents/
                    └── openai.yaml
```

Only `SKILL.md` is required; optional resources exist only when the Skill needs them. A Skill ID uses lowercase letters, digits, and hyphens, is shorter than 64 characters, and equals its directory and frontmatter `name`.

For an ordinary manually authored revision, `references/sources.md` is optional. When it is absent, activation binds the lowercase SHA-256 of empty bytes, `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`, as the exact source-evidence state. Adding, removing, or changing the file therefore requires a fresh activation plan and approval. The research-to-Skill workflow below is intentionally stricter and always requires the validated source table.

A revision ID is `YYYYMMDD-<12-hex-content-digest>`. Its digest comes from the canonical sorted tree of relative paths, modes, and SHA-256 file hashes. Revision directories become immutable when metadata references them. Changed bytes invalidate the ID and block activation or installation; create a new revision instead of editing one in place.

Each exact `skill.json` owns one Skill's metadata. Status is `draft`, `active`, or `retired`; invocation mode is `automatic` or `explicit-only`; `allowReviewedScripts` is boolean; and `activeRevision` and `reviewRevision` follow the [metadata template](../templates/skills/skill.example.json). There is no separate central Skill Registry.

## Research sources and Draft creation

The exact research-to-Skill lifecycle is:

```text
RESEARCH_REQUESTED
→ SOURCES_COLLECTED
→ DRAFT
→ VALIDATED
→ AWAITING_APPROVAL
→ ACTIVE
```

An explicit Skill-research request authorizes research and Draft creation within the approved Skill Library root when host capability and effective Policy permit it. It does not authorize activation.

1. Define recurring requests, trigger wording, exclusions, and intended observable behavior.
2. Gather authoritative or primary sources appropriate to the subject. Codex performs this research; the deterministic package is not a crawler or autonomous research service.
3. Record each credential-free source URL, `YYYY-MM-DD` verification date, and narrowly supported statement in `references/sources.md` using the [source template](../templates/skills/revision/references/sources.md).
4. Write the smallest useful native revision. Exclude generic advice, copied manuals, one-off facts, transcripts, hidden reasoning, secrets, credentials, private project data, and speculative rules.
5. Validate metadata, naming, frontmatter, immutable digest, contained links and resources, sources, scripts, secrets, and unfinished content.
6. Run observable behavior checks appropriate to risk and an independent forward test for complex or security-sensitive behavior when that capability is available and authorized.
7. Persist the revision as a Draft only through the preview-first compare-and-swap flow. Draft preparation neither activates nor installs it.

A new Draft has no active revision and exactly one review revision. An active Skill may retain its current immutable active revision while another review revision awaits approval.

## Review and activation

Present the exact review revision and digest, current active revision, invocation mode, reviewed Script flag, source support, behavior tests, risks, and planned pointer and installation effects. Use [SKILL_REVIEW_REPORT.md](../templates/skills/SKILL_REVIEW_REPORT.md) and stop at `AWAITING_APPROVAL` with its exact final question: `Approval to activate this Skill revision?`

Activation approval must name the Skill ID, exact review revision and tree digest, invocation mode, reviewed-Script choice, source and forward-test evidence, and active revision being replaced. General Policy, Draft permission, earlier approval, or permission to edit the library is not activation approval.

Before applying approval, inspect conflict copies and exact bytes, then re-read `skill.json` and the immutable review revision, validate the digest, compare the expected active pointer, and repeat collision and content checks. Replacement of `skill.json` is locally atomic under a secure owner-only persistent machine-local cooperative single-writer lock keyed by the canonical operation path. Agentic Folders does not claim distributed CAS across OneDrive or other synchronization clients.

Activation moves `reviewRevision` to `activeRevision`, clears `reviewRevision`, and sets status to `active`. Changed immutable revision bytes return `SKILL_CHANGED`, preserve every revision and active-pointer evidence, block activation and installation, and require operator reconciliation. Other concurrent metadata, inventory, revision, or conflict-copy changes also return `SKILL_CHANGED`; a later conflicting synchronized copy follows the same blocked path before a fresh preview and Apply.

Activation affects future selection but does not authorize Script execution, external actions, destructive actions, deployment, publication, or any other task. Those remain separate Task Authorization decisions.

## Invocation and precedence

Resolve valid active Skills in this order:

1. explicit `$skill-name` or exact Skill ID;
2. exact active Skill display name;
3. one unique active `automatic` description match selected by Codex when Policy permits implicit invocation;
4. no Skill.

Draft, retired, invalid, digest-mismatched, and `explicit-only` Skills never participate in implicit matching. An exact explicit request may select an active Skill regardless of implicit mode. Ambiguous automatic matches load none and may require one precise question.

`SKILL.md` uses concise YAML frontmatter with exact `name` and focused `description`, followed by instructions. Automatic is the default native mode. An `explicit-only` revision uses the supported false implicit-invocation policy in optional `agents/openai.yaml`; an automatic revision must not contradict automatic selection.

## Script boundaries

Deterministic repeated mechanics may live in `scripts/`; detailed guidance belongs in `references/`, and generated-output inputs belong in `assets/`. Keep each Script's inputs, outputs, dependencies, side effects, and verification observable and documented.

Scripts are accepted only when Skill metadata sets `allowReviewedScripts: true`, the revision was reviewed with those exact bytes, and active Workspace Policy permits reviewed Scripts. Activation or installation does not authorize Script execution. Inspect the Script for the current task and obtain whatever host, filesystem, external, destructive, or other concrete Task Authorization its execution needs.

Never embed credentials or private project context in a Script. Do not use a Script to bypass Policy, approval, containment, or host limitations.

## Managed installation

Materialize an approved active revision under `<LOCAL_CODEX_SKILL_ROOT>/<skill-id>/` only when active Policy permits `autoInstallActiveRevisions`. The local directory is generated machine-local data, never canonical source. Its `.agentic-folders-managed.json` marker records manager, Skill ID, canonical revision, tree digest, and previous managed digest as shown by the [managed marker template](../templates/local/managed-skill.example.json).

The preview-first managed materialization validates canonical bytes and machine roots, acquires the same secure machine-local lock boundary, prepares and validates a sibling stage, rejects any existing target without a matching managed marker, verifies the old managed digest, moves the old installation to an operation-owned recovery backup, installs the stage, verifies the new tree and marker, and only then removes its verified backup.

If replacement fails, restore the previous verified managed copy when ownership remains provable. Otherwise preserve stage and backup resources with exact recovery evidence. Never overwrite, move, adopt, or delete an unmanaged local Skill, even when its bytes happen to match.

The supported CLI surface is `skill validate`, `skill prepare`, `skill activate`, `skill sync`, and `skill resolve`. Mutation commands are preview-first and require explicit apply flags. `skill resolve` requires `--policy` whenever automatic candidate IDs are supplied and uses only the effective validated implicit-invocation capability; absent, inactive, or disabled Policy selects no implicit Skill. Exact explicit ID or display-name resolution needs no Policy and grants no action authorization. The CLI validates evidence; it never infers activation or Script permission from file presence.

## Current-session fallback

The current native Skill catalog may predate a newly activated canonical revision. For the current task, Codex may directly read the validated canonical `SKILL.md` returned by exact Skill resolution. This fallback does not install the Skill, broaden invocation, or change authorization.

Native automatic discovery is guaranteed only after successful managed materialization and a new session/catalog refresh. If the host cannot refresh or expose its native catalog, report that limitation rather than promising discovery.

## Multiple computers

Canonical metadata and immutable revisions synchronize through the control plane. Each computer separately configures its non-synchronized `local-skills` root, validates synchronized state, and materializes approved active revisions into its own managed installation area.

Synchronization is exchange, not a distributed lock. Before any activation or installation on each computer, wait for synchronization to settle and inspect the canonical metadata, revision bytes, and conflict-copy inventory. Never select a winner or merge pointer files automatically when synchronized copies disagree.

Once the exact revision digest is approved, materializing it on another configured computer needs no new activation approval when Policy permits installation there. It still requires valid local machine mapping, host filesystem capability, matching canonical bytes, and safe managed-target checks. Task state, locks, stages, backups, installed copies, caches, and native catalogs never synchronize.

## Retirement and rollback

Retirement sets status to `retired`, disables resolution and installation, and preserves metadata and every immutable revision. It is not deletion and does not silently remove managed installations from any computer.

Rollback is an explicit reviewed pointer change to a previously valid revision, not an edit to history. Revalidate that revision and its sources, behavior, invocation mode, Script flag, digest, and expected active pointer; obtain concrete activation approval; then atomically update metadata and materialize the now-active digest where Policy permits.

If activation or local replacement races or fails, keep the last verified active pointer or managed installation whenever possible and preserve exact recovery resources otherwise. No rollback path requires deleting revisions, overwriting unmanaged Skills, force operations, or history rewrite.
