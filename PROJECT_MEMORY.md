# Project Memory

## Last Verified

2026-08-15 - The complete public kit was verified locally with 80 tests and published through the GitHub connector to the public `main` branch.

## Project Overview

Agentic Folders is a provider-neutral reference kit that teaches AI agents how to build a selective, file-backed context system with a synced control plane, local Git worktrees, and remote Git history.

## Current State

- The approved design is documented in `docs/superpowers/specs/2026-08-15-agentic-folders-public-kit-design.md`.
- Repository metadata and public contribution boundaries are implemented.
- Manifest version 1, portable relative-path validation, strict code/non-code project semantics, and redacted findings are implemented with Python standard-library tooling.
- `templates/registry/workspaces.example.json` passes semantic validation against the implemented contract; `workspaces.schema.json` records the Draft 2020-12 structural contract.
- The complete neutral root, domain, code, non-code, repository-rule, and repository-memory template set is implemented.
- `examples/fictional-workspace/` provides self-consistent Example Labs routing for the Sample App code project and Field Notes non-code project.
- The offline validator checks the complete public product surface, controlled text, contained Markdown links, both workspace manifests, and the required CI workflow through a read-only CLI.
- `README.md`, `IMPLEMENT_WITH_AI.md`, `QUICKSTART.de.md`, and seven focused English guides provide the complete human and agent documentation surface.
- `.github/workflows/validate.yml` runs the test suite and validator with Python 3.11 on current Ubuntu and Windows runners using read-only repository permissions and no secrets.
- The implementation plan is `docs/superpowers/plans/2026-08-15-agentic-folders-public-kit.md`.
- The kit is published at [ThisIsPhantom/Agentic_Folders](https://github.com/ThisIsPhantom/Agentic_Folders); connector verification confirmed that the repository is public, unarchived, and uses `main` as its default branch.
- All 59 remote file blob SHAs matched the locally verified files, and no private workspace files or personal project data were published.

## Architecture and Key Paths

- `AGENTS.md`: permanent public-repository contribution and safety rules.
- `docs/superpowers/specs/`: approved design contracts.
- `docs/superpowers/plans/`: implementation plans created after design approval.
- `validator/findings.py`: immutable, sortable, redacted diagnostic records.
- `validator/paths.py`: cross-platform relative-path normalization and rejection rules.
- `validator/manifest.py`: strict manifest semantic and file validation.
- `validator/content.py`: non-following repository walk, controlled UTF-8 content checks, redacted secret and user-path checks, and nested Git detection.
- `validator/markdown.py`: offline relative-link, fragment, absolute-path, escape, and symlink-containment checks.
- `validator/repository.py`: final required-file policy, including the CI workflow, and deterministic finding aggregation.
- `validator/cli.py` and `validator/__main__.py`: read-only command-line entry point with exit codes 0, 1, and 2.
- `templates/registry/`: version 1 example manifest and Draft 2020-12 schema.
- `templates/root/`, `templates/domain/`, and `templates/project/`: neutral control-plane and repository-local templates with declared variables.
- `examples/fictional-workspace/`: complete fictional routing tree whose manifest is semantically equal to the registry example.
- `README.md` and `QUICKSTART.de.md`: human orientation, architecture summary, and concise German start path.
- `IMPLEMENT_WITH_AI.md`: provider-neutral, copy/paste implementation contract with read-only discovery, approval, nine phases, exact project outcomes, and safe-stop rules.
- `docs/*.md`: canonical architecture, implementation, routing, multi-computer, migration, security, and troubleshooting guides.
- `.github/workflows/validate.yml`: read-only Ubuntu and Windows verification with Python 3.11.
- `tests/test_workflow.py`: CI trigger, matrix, command, permission, secret, and external-write policy checks.

## Commands and Verification

- Git status: `git status -sb`.
- Validation entry point: `python -m validator`.
- Test entry point: `python -m unittest discover -s tests -v`.
- 2026-08-15: `python -m unittest discover -s tests -v` passed 80 tests with 2 symlink tests skipped because Windows did not grant symlink creation rights.
- 2026-08-15: `validate_content` and `validate_markdown_links` returned zero findings for `templates/` and `examples/fictional-workspace/`.
- 2026-08-15: `python -m validator` passed the complete repository with exit code 0.
- 2026-08-15: the tracked-file release scan returned zero UTF-8, BOM, link, secret, private-key, user-path, real-email, nested-Git, or unfinished-prose findings.
- 2026-08-15: GitHub connector verification confirmed the public, unarchived repository with default branch `main`; all 59 remote file blob SHAs matched the locally verified files.

## Decisions

- English is the primary repository language.
- The repository will be an AI implementation kit, not a machine-specific automatic installer.
- It will include documentation, templates, a fictional example, a standard-library validator, tests, and CI.
- The license will be MIT.
- Manifest validation uses only the Python standard library, returns sorted findings for invalid user input, and never embeds rejected values in diagnostic messages.
- Manifest paths are compared after slash normalization and case folding; IDs and aliases are globally compared case-insensitively.
- Code and non-code project entries have distinct exact field contracts, and code repository identities must match credential-free HTTPS or SSH clone URLs ending in `.git`.
- Clone URLs may use a syntactically valid explicit port, but their path must contain exactly one leading slash followed by the owner and repository segments.
- Repository-local ignored tool and cache roots are excluded from content scanning; nested `.git` directories in normal content are findings, and symlinks are reported rather than traversed.
- Markdown fence scanning tracks delimiter character and opening length; only a matching delimiter of at least that length with no trailing content closes the fence.
- Unmatched work routes to a read-only new-project proposal and requires approval before creating folders or context.
- Code projects combine synchronized routing with machine-local worktrees and explicitly authorized remote use; non-code projects use synchronized context with no Git by default.
- The context architecture has four layers: permanent rules, root routing, domain/project routing, and repository-local truth.
- Storage is split into a synchronized control plane, machine-local data plane, and remote history plane; active Git metadata never belongs in the synchronized plane.
- CI has read-only repository permissions, uses no secrets, and performs no deployment, release, package publication, or upload.
- The final required-file contract includes `.github/workflows/validate.yml`.
- For an authorized publication to an empty remote, the connector must first create a minimal parent commit before constructing and non-force publishing the complete verified tree; remote identity and state must be reverified at each boundary.
- The repository is published on public `main`; every later publication still requires local validation, explicit authorization, and remote tree verification.

## Known Pitfalls

- Sanitization must cover content, paths, examples, Git history, generated files, and documentation metadata.
- A cloud-synced Git worktree is not part of the supported architecture.
- The implementation prompt must require an environment audit and user approval before risky or external actions.
- Registry paths that differ only by slash direction or case collide by design; Windows device names and trailing dots or spaces are non-portable.
- Symlink-specific tests may skip on Windows hosts where the process lacks symlink creation rights; the validator still uses resolved containment rather than string-prefix checks.
- Local verification alone is not proof of publication; this repository is published and was independently connector-verified, while future releases still require remote state and tree verification.

## Open Issues and Risks

- No release-blocking issue is recorded; later publication changes require explicit authorization and repeated connector verification.

## Recent Material Changes

- 2026-08-15: Initial public-kit design and repository rules created locally.
- 2026-08-15: Written specification approved for implementation.
- 2026-08-15: Added public repository metadata, contribution boundaries, and metadata tests.
- 2026-08-15: Added manifest version 1 semantics, portable path validation, registry schema and example, and 22 focused tests.
- 2026-08-15: Corrected clone URL identity handling for valid explicit ports and doubled leading path separators.
- 2026-08-15: Added the standard-library offline repository validator, CLI, and focused content, Markdown, CLI, and aggregation tests.
- 2026-08-15: Corrected fenced-block handling so shorter illustrative fences do not expose unfinished prose or links.
- 2026-08-15: Added neutral templates and the self-consistent Example Labs fictional workspace.
- 2026-08-15: Added canonical documentation, the German quickstart, and the provider-neutral AI implementation contract.
- 2026-08-15: Added read-only cross-platform CI and completed local release-candidate verification.
- 2026-08-15: Published the complete kit through the GitHub connector to the public `main` branch and verified all 59 remote file blobs against the local files without publishing private workspace or project data.
