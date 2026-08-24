# Project Memory

## Last Verified

2026-08-24 - The public README was rewritten as the Agentic Folders V2 entry point with a direct product definition, V2 capability summary, daily code/non-code/Skill flows, reliability rationale, storage model, and task-oriented onboarding. The normal-host full suite ran 517 tests: 494 executed and passed, with 23 precisely classified platform or filesystem-capability skips; focused documentation tests, `python -m validator`, diff checks, and private-data scans passed.

## Project Overview

Agentic Folders is a provider-neutral reference kit for a selective, file-backed Codex project coordinator. It combines synchronized routing and durable context, machine-local Git and runtime state, verified remote Git history, and a synchronized library of reviewed native Codex Skills without introducing a database, daemon, watcher, or hosted service.

## Current State

- The approved V2 contract is `docs/superpowers/specs/2026-08-20-agentic-folders-v2-design.md`; its implementation plan is `docs/superpowers/plans/2026-08-20-agentic-folders-v2.md`.
- Registry V1 remains readable and usable without migration. Registry V2 adds exact code/non-code contracts, deterministic lookup, limited project relations, lifecycle status, Default Branch, and integration mode.
- `agentic_folders` implements strict duplicate-rejecting JSON boundaries, contained project creation, task/review state, read-only Git evidence, exact typed non-force plans, secure machine-local locks, and revisioned Skill operations with Python standard-library tooling.
- Windows owner-only lock and cleanup descriptors are created centrally and verified from opened handles as structured owner, DACL, ACL, and ACE facts; harmless auto-inheritance control markers do not affect identity, while every additional or unknown ACE fails closed.
- Windows containment accepts long-name and 8.3 spellings only when an existing plain alias prefix proves the same Root identity and its divergent route contains no reparse point. Results remain canonical resolved paths; external junction/symlink routes still fail closed.
- `IMPLEMENT_WITH_AI.md` owns installation, migration, and bootstrap. `OPERATE_WITH_AI.md` owns daily scope, work, verification, approval, integration, and cleanup.
- `README.md` is the public V2 entry point and explains what the system is, what V2 adds, how daily work runs, why the boundaries are reliable, and which canonical guide owns each detailed workflow.
- Machine configuration has exactly five Root IDs: `sync-projects`, `local-clones`, `local-tasks`, `local-runtime`, and `local-skills`. Every local Root is explicit, mutually distinct, and outside synchronized roots.
- The V2 Registry example and Fictional Workspace Registry are semantically equal and contain exactly six projects: two registered code projects, two ordinary non-code projects, one `local-only` code project, and the single synchronized `skill-library` system project.
- The Fictional Skill Library has one valid active `source-checking` Skill at immutable revision `20260822-42efce256102`; its tree, source, and forward-test digests match the reviewed artifacts, and no review pointer remains active.
- Ordinary manually authored Skill revisions require only `SKILL.md`; research-to-Skill Drafts still require validated `references/sources.md`. An absent optional source file binds SHA-256(empty) as activation evidence.
- Automatic Skill CLI candidates require an explicit validated Policy and its effective implicit-invocation permission. Exact explicit ID or display-name resolution remains read-only without Policy and grants no action authorization.
- The offline validator covers 91 required public files plus shared Registry, Policy, machine, task-state, managed-marker, Skill metadata, Skill revision, controlled-content, Markdown, CI, and synchronized-history contracts.
- The read-only CI contract remains Python 3.11 on Ubuntu and Windows with no secrets or external-write capability.
- The final required-file contract includes `.github/workflows/validate.yml`.

## Architecture and Key Paths

- `agentic_folders/models.py`: shared immutable records, result envelope, and project-key normalization.
- `agentic_folders/jsonio.py`: the single recursive duplicate-rejecting, redacted standard-library JSON decoder for runtime and validator boundaries.
- `agentic_folders/windows_security.py`: shared protected owner-only Windows descriptor creation, handle-based fact extraction, and the platform-independent strict fact predicate.
- `agentic_folders/locks.py`: per-user owner-only persistent machine-local advisory locks with POSIX owner/mode checks and protected Windows owner DACLs.
- `agentic_folders/registry.py`: strict V1/V2 runtime, deterministic resolution, limited relations, and additive migration/promotion safeguards.
- `agentic_folders/policy.py`: inactive-by-default Workspace Policy and exact five-Root machine mapping.
- `agentic_folders/projects.py`: component-aware containment with guarded Windows same-identity alias fallback, collision checks, staged skeleton validation, exclusive unroutable final-directory reservation/population, atomic Registry activation, and preservation-first recovery.
- `agentic_folders/tasks.py`: deterministic task identity, explicit lifecycle transitions, frozen review/approval evidence, and machine-local state persistence.
- `agentic_folders/git_preflight.py`: sanitized read-only Git probes, review fingerprints, post-fetch equivalence gates, exact typed parameter allowlists, exact force-option/refspec rejection, remote verification, and guarded cleanup plans.
- `agentic_folders/skills.py`: exact Skill metadata/frontmatter, content-derived immutable revisions, Draft and activation compare-and-swap, deterministic resolution, and managed local materialization/rollback.
- `agentic_folders/cli.py` and `agentic_folders/__main__.py`: preview-first Registry, Policy, project, task, Git, and Skill commands. They expose no push, merge, deployment, release, publication, research, watcher, Script-execution, or authorization command.
- `validator/`: read-only repository validation that reuses shared Registry, Policy, machine, managed-marker, and Skill runtime contracts.
- `templates/registry/`, `templates/root/`, `templates/local/`, `templates/project/`, and `templates/skills/`: strict V1/V2, Policy, five-Root, task-state, managed-installation, context, memory, and native Skill public contracts.
- `examples/fictional-workspace/`: six-project V2 example with scenarios A-J and the canonical `projects/skill-library/skills/<skill-id>/revisions/<revision-id>/` layout.
- `docs/task-lifecycle.md`, `docs/code-project-workflow.md`, and `docs/skill-library.md`: canonical focused lifecycle contracts linked from the daily operating guide.

## Commands and Verification

- Full release suite: `python -m unittest discover -s tests -v` ran 517 tests in 140.977 seconds; 494 executed and passed, 23 skipped, and none failed under normal host filesystem rights.
- The 23 skips are exact capability/platform cases: 17 Windows file/directory-link fixtures denied with WinError 1314, four POSIX-only permission-mode/ownership checks, one backslash-filename fixture unavailable on Windows, and one case-distinct filename fixture unavailable on this filesystem. Git was available; no Git suite was skipped.
- The complete Task-State and Project-Creation regression group ran 87 tests: 82 executed and passed, with four Windows link-privilege skips and one POSIX cleanup-mode skip. Explicit `GetLongPathNameW` to `GetShortPathNameW` alias directions, canonical Planner and Application mock expectations, the raw-fixture-path mock scan, mixed-alias Plan+Apply, suffix-junction rejection, direct and parent-junction rejection, and canonical Task-State read/write paths ran and passed.
- The focused Windows-security and direct lock-user group ran 217 tests in 11.164 seconds; 204 executed and passed, with 13 capability/platform skips. `tests.test_security_boundaries` now contains 14 tests, including pure fact cases plus real directory, open-file-descriptor, and short/long-path identity smoke tests.
- Focused evidence passed nested duplicate rejection and redaction, exact force forms and legitimate force substrings, hostile lock namespaces/files and contention, concurrent Registry promotion, skeleton/template parity, optional-source activation binding, research-Draft source enforcement, Policy-gated implicit resolution, and lowercase 64-hex binary SHA-256 enforcement.
- The Fictional revision fingerprint is `42efce2561021260e9bd67242acb59c2b42bd4c393e643509855ac9bb5b46ace`; the sources digest is `9f15c57f7e239944c876782c4f654b7aa6cff03aaba942e38212667392d01ad0`; the forward-test digest is `9ce92db129dd0e8a77a902cf08c4e063c39ed171e62040f342294ce58480b25a`.
- `python -m validator` passed with exit code 0 and `Agentic Folders validation passed.`; normal-host `python -m compileall -q agentic_folders validator tests` and focused `python -m py_compile` passed without output.
- `git diff --check` passed. Public-content/security scans and the validator found no tracked nested `.git`, canonical `.agentic-folders-managed.json`, private machine path, or reportable secret in the fix surface.

## Decisions

- **AF-DEC-001 — 2026-08-20 — Accepted.** Keep the four context layers and three storage planes, and add only a thin Python 3.11+ standard-library core. Rationale: deterministic safety boundaries are required without creating a service or second source of truth. Sources: `docs/superpowers/specs/2026-08-20-agentic-folders-v2-design.md`, `docs/architecture.md`.
- **AF-DEC-002 — 2026-08-20 — Accepted.** Every code task starts from the newest verified Remote Default Branch in an isolated task branch/worktree and freezes review evidence before requesting approval. Rationale: dirty, ahead, divergent, unpublished, and unrelated work must remain untouched. Sources: `docs/code-project-workflow.md`, `docs/task-lifecycle.md`.
- **AF-DEC-003 — 2026-08-20 — Accepted.** Capability, recurring Workspace Policy, and concrete Task Authorization are separate; no Remote mutation is eligible before exact reviewed approval and a post-approval identity/fetch gate. Rationale: technical access is not authorization. Sources: `OPERATE_WITH_AI.md`, `docs/security-boundaries.md`.
- **AF-DEC-004 — 2026-08-22 — Accepted.** Register one synchronized non-code project with Stable ID `skill-library`; individual Skills are immutable native revisions, not Registry projects. Rationale: reusable cross-project behavior needs one reviewable canonical source without a general entity graph. Sources: `docs/skill-library.md`, `templates/project/SKILL_LIBRARY_CONTEXT.md`.
- **AF-DEC-005 — 2026-08-22 — Accepted.** Skill activation always requires exact revision-specific approval; Policy may only materialize that already approved digest into the explicit machine-local `local-skills` Root. Rationale: activation changes future behavior, while generated installations are reconstructible per-computer data. Sources: `docs/skill-library.md`, `templates/root/WORKSPACE_POLICY.schema.json`.
- **AF-DEC-006 — 2026-08-22 — Accepted.** Managed Skill replacement is marker- and digest-bound with staged verification and rollback; unmanaged local Skills are never adopted, moved, overwritten, or deleted. Rationale: local customization and recovery safety outrank automatic repair. Sources: `agentic_folders/skills.py`, `templates/local/managed-skill.schema.json`.
- **AF-DEC-007 — 2026-08-22 — Accepted.** Registry migration remains optional, additive, preview-first, separately written, backed up, and atomically promoted; V1 files remain valid without migration. Rationale: V2 must not move or overwrite existing projects, clones, worktrees, or history. Sources: `docs/migration-safety.md`, `agentic_folders/registry.py`.
- **AF-DEC-008 — 2026-08-22 — Accepted.** Every runtime and validator JSON file/byte boundary uses one recursive duplicate-key-rejecting decoder with generic diagnostics. Rationale: last-key-wins parsing can bypass nested validation and create runtime/validator disagreement. Sources: `agentic_folders/jsonio.py`, `tests/test_security_boundaries.py`.
- **AF-DEC-009 — 2026-08-22 — Accepted.** Skill mutation and Registry promotion use secure persistent per-user machine-local advisory locks keyed by canonical operation path; Registry promotion holds the lock across final reads, backup, staging, revalidation, replace, and final verification. Rationale: predictable unchecked temporary lock files cannot establish trustworthy cooperative exclusion. Sources: `agentic_folders/locks.py`, `agentic_folders/registry.py`, `agentic_folders/skills.py`.
- **AF-DEC-010 — 2026-08-22 — Accepted.** `SKILL.md` is the only universally required revision file; research Drafts require source evidence, while an absent ordinary source file binds SHA-256(empty). Rationale: manually authored Skills need not invent sources, but activation must still bind the exact evidence state. Sources: `docs/skill-library.md`, `agentic_folders/skills.py`.
- **AF-DEC-011 — 2026-08-22 — Accepted.** Windows owner-only security is verified semantically from an opened handle rather than by exact SDDL serialization. Owner and trustee use `EqualSid`; the protected non-NULL DACL must be valid and contain exactly one flag-free `ACCESS_ALLOWED_ACE` with exact `FILE_ALL_ACCESS`; only auto-inheritance request/result control bits are representation-neutral. Rationale: Windows versions may serialize equivalent descriptors differently, while the access-control invariant must remain fail-closed. Sources: `agentic_folders/windows_security.py`, `tests/test_security_boundaries.py`.
- **AF-DEC-012 — 2026-08-22 — Accepted.** A Windows lexical containment mismatch may fall back only to an existing same-drive alias prefix that is a plain directory, matches the resolved Root by `lstat`/`samestat`, resolves to that exact Root, and has a reparse-free divergent route verified before and after identity resolution. The ordinary component walk then remains authoritative and returns canonical resolved paths. Rationale: 8.3 and long names can denote one Root on Windows Server while external junction/symlink aliases must not become containment capabilities. Sources: `agentic_folders/projects.py`, `tests/test_project_creation.py`, `tests/test_task_lifecycle.py`.

## Dependencies

- Python 3.11 or newer; production and validation code use only the standard library.
- Git is required for registered code-project evidence and Git lifecycle operations. The test suite uses local temporary normal/bare repositories and no public network.
- Owner-restricted local lock/recovery directories depend on host filesystem and operating-system security capabilities; unsupported secure locking fails closed. POSIX requires current-owner mode `0700` directories and `0600` single-link regular files; Windows requires protected current-owner-only DACLs.
- File/directory-link and exact permission-mode regressions depend on platform capabilities and are exercised only where the host permits their fixtures.
- Remote/provider tools are outside the deterministic package and may be used only after the applicable explicit approval gate.

## Important Findings

- Registry runtime, schema, public V2 example, and Fictional Registry agree; the V1 example remains preserved and valid.
- Policy runtime, schema, inactive public example, simulated fictional example, and exact five-Root machine template agree after documented placeholder substitution.
- Skill metadata runtime/schema/example fields and managed-marker runtime/schema/example fields are exact parity sets.
- Scenario H leaves a validated source-backed immutable Draft at `AWAITING_APPROVAL`; scenario I binds exact digests, activates the approved revision, and materializes it independently on two computers; scenario J keeps one-off knowledge in ordinary Project Memory and creates no Skill.
- The active Fictional Skill has two canonical revision files, no Script, no generated managed marker, and a content-derived revision ID matching its full tree digest.
- The validator accepts only its own strictly proven root Git metadata; synchronized examples and all tracked public paths contain no active `.git` entry.
- Public-content, redaction, private-path, secret, runtime-history, placeholder, Markdown-containment, text-Script, CI-write, and Required-Surface checks all passed.
- Recursive duplicate JSON keys are rejected consistently in Registry/migration, Policy/machine, project request/snapshots, task review/approval state, CLI defaults/approval, Skill metadata/managed markers, and repository validation without echoing rejected values or absolute paths.
- Registry promotion is cooperative only on one computer: one concurrent writer succeeds while the other returns a lock/change block; conflict copies and byte changes preserve canonical, candidate, and backup evidence.
- Windows descriptor diagnostics contain only booleans, counts, ACE type/flags, and mask-match facts; SID strings and private paths are never part of verifier results or test diagnostics.
- Windows Server may present the same existing Root with long-name and 8.3 spellings. Lexical mismatch alone is therefore insufficient, but filesystem identity alone is also insufficient because an external reparse route can target that Root; both identity and route facts are required.

## Known Pitfalls

- A restricted Windows sandbox may deny owner-DACL creation or cache writes. Secure locking fails closed; release verification must use normal host rights rather than weakening ownership checks. The current normal-host directory, lock-file descriptor, and available 8.3-alias smoke tests passed.
- Windows without symbolic-link privilege skips link-only fixtures. Real Windows junction and owner-only DACL tests ran and passed; the skipped symbolic-link cases remain covered on a capable Unix runner.
- Windows volumes may disable 8.3 aliases. The alias tests skip only when `GetShortPathNameW` cannot produce a distinct spelling; on the current host both directions were available and passed.
- The public machine template contains placeholders and is not an installed machine configuration. Tests substitute safe absolute roots in memory; an operator must create an explicit non-synchronized machine file.
- Skill activation is locally atomic and cooperative against the synchronized view on one computer; it is not a distributed compare-and-swap across sync clients. Conflict copies or changed bytes return `SKILL_CHANGED` and preserve revisions.
- Root `.git` is ignored only when it is the validator's exactly proven ordinary-clone directory or linked-worktree pointer. Generic, nested, mixed-case, linked, reparse, or malformed Git metadata remains invalid.
- A local Skill target is managed only when its marker and actual tree match. Removing or editing the marker makes the target unmanaged and blocks automatic replacement.

## Open Issues and Risks

- **Non-blocking validator Minor:** raw-ASCII transcript detection in a binary Skill asset may false-positive on benign binary metadata. Keep the conservative no-private-content behavior until a separately reviewed binary-aware refinement is specified and tested.
- **Non-blocking validator Minor:** exact Windows Program Files system-root tokens followed immediately by a semicolon may be classified as private paths. Keep the conservative behavior until delimiter handling is changed in a separately reviewed task.
- **Non-blocking platform debt:** macOS case-alias and case-collision behavior still needs a capable macOS filesystem run; current Windows and CI-oriented logic remains conservative.
- **Non-blocking Git debt:** real provider squash-result shapes and the full breadth of material approval invalidation remain broader than the local deterministic fixtures.
- **Non-blocking Skill debt:** semantic-depth and usefulness heuristics remain agent judgment rather than deterministic validation.
- The local release run used Python 3.12.10 on Windows and ran 517 tests without failures. The unchanged CI contract targets Python 3.11 on Ubuntu and Windows; its capable Unix runner is expected to exercise the locally unavailable symbolic-link and POSIX-mode cases.
- Every future Remote update still requires a fresh live identity, basis, diff, check, and authorization review; repository memory is not Remote-write authority.

## Recent Material Changes

- 2026-08-15: Published and independently verified the original provider-neutral public kit.
- 2026-08-20: Approved V2 and added deterministic Registry, Policy, project creation, task lifecycle, Git evidence, and preview-first CLI contracts.
- 2026-08-22: Approved and implemented the single revisioned Skill Library, fifth local Root, managed installation/rollback, native Skill CLI, schemas/templates, and scenarios H-J.
- 2026-08-22: Hardened the read-only validator and completed local release-candidate verification with 463 passing tests, 19 capability/platform skips, and a passing repository validator.
- 2026-08-22: Completed the final fix wave: strict shared JSON decoding, secure Skill/Registry locks, exact force guards, skeleton parity, optional source evidence, Policy-gated implicit resolution, 64-hex binary hashes, safe issue labels, and corrected public contracts; the normal-host suite passed 500 tests with 21 classified skips.
- 2026-08-22: Replaced representation-brittle Windows SDDL equality with shared handle-based owner/DACL/ACL/ACE verification; the normal-host suite ran 506 tests without failures and retained the same 21 classified skips.
- 2026-08-22: Added guarded long-name/8.3 Root identity fallback without accepting external reparse aliases; canonical Planner/Application mocks, mixed-alias Plan+Apply, Task-State, and suffix-junction regressions passed and the normal-host suite ran 517 tests without failures.
- 2026-08-24: Reworked the public README around the V2 daily operating model, safe Git lifecycle, synchronized Skill Library, storage planes, and concrete reliability benefits without changing implementation contracts.
