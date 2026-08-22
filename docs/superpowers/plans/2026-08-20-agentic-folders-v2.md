# Agentic Folders v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend Agentic Folders into a backward-compatible filesystem-native daily project coordinator with deterministic Registry, Policy, project-creation, task-review, Git-preflight, and synchronized reviewed Skill-Library safeguards.

**Architecture:** Preserve the existing four context layers and three storage planes. Add a small Python 3.11 standard-library package for deterministic validation, filesystem/Git evidence, and revisioned Skill activation/materialization while keeping Codex responsible for semantic routing, research, Skill authoring, implementation, review judgment, and explicitly approved operations. Keep `validator` read-only and make it consume the shared V1/V2 and Skill contracts without changing its command-line entry point.

**Tech Stack:** Python 3.11+ standard library, `unittest`, subprocess Git with temporary normal and bare repositories, Markdown, JSON, JSON Schema Draft 2020-12, GitHub Actions on Windows and Ubuntu.

**Spec:** `docs/superpowers/specs/2026-08-20-agentic-folders-v2-design.md`

## Global Constraints

- Registry V1 remains readable, valid, and usable without migration.
- Python implementation uses Python 3.11+ and only the standard library.
- Windows, macOS, and Linux remain supported.
- Active Git metadata never exists in the synchronized control plane.
- The synchronized `skill-library` project is canonical; machine-local native Skill installations are generated managed copies.
- Individual Skills are not Registry projects and add no general relation or entity model.
- Draft, retired, invalid, or digest-mismatched Skills are never installed or implicitly invoked.
- Skill activation requires exact revision-specific review approval; Policy may only auto-install that already approved revision on another computer.
- Skills and Skill scripts remain subordinate to host instructions, Workspace Policy, project rules, and concrete Task Authorization.
- Unmanaged local Skills are never overwritten, moved, or deleted.
- The package does not research autonomously, crawl sources, run a background synchronizer, or infer Skill activation approval.
- The package does not push, merge, create pull requests, deploy, release, publish, create repositories, or manage credentials.
- No remote action plan is eligible before a concrete approved review fingerprint and a post-approval fetch record.
- Force push, force-with-lease, history rewrite, destructive migration, and hidden cleanup are prohibited.
- Public content uses fictional identities and portable placeholders and contains no secrets or private machine paths.
- English remains the primary repository language; `QUICKSTART.de.md` remains the concise German orientation.
- Tests use `unittest`, temporary directories, and local Git fixtures and require no public network.
- Git tests skip only when Git is genuinely unavailable; symlink tests skip only when the host denies fixture creation.
- Every production-code task follows Red → Green → Refactor and ends with a focused local commit.
- No push, pull request, merge into `main`, deployment, release, or publication is part of plan execution.

---

## Planned file structure

### New deterministic package

- `agentic_folders/__init__.py` — supported public imports and package version.
- `agentic_folders/__main__.py` — `python -m agentic_folders` entry point.
- `agentic_folders/models.py` — shared enums, immutable records, issues, and structured operation results.
- `agentic_folders/registry.py` — strict V1/V2 parsing, canonical lookup keys, resolution, relations, and V1 migration candidate generation.
- `agentic_folders/policy.py` — Workspace Policy and machine-root mapping validation and discovery.
- `agentic_folders/projects.py` — contained path resolution, duplicate inspection, creation planning, locking, staging, compare-and-swap activation, and recovery evidence.
- `agentic_folders/tasks.py` — deterministic Task IDs, lifecycle transitions, task-state persistence, review records, and task-specific approval records.
- `agentic_folders/git_preflight.py` — fixed read-only Git probes, review fingerprints, post-fetch equivalence checks, integration action planning, and remote verification.
- `agentic_folders/skills.py` — native Skill validation, immutable revision fingerprints, activation CAS, resolution, and managed local materialization.
- `agentic_folders/cli.py` — human-readable and JSON CLI over the deterministic package.

### New tests

- `tests/test_agentic_models.py`
- `tests/test_registry_v2.py`
- `tests/test_policy_v2.py`
- `tests/test_project_creation.py`
- `tests/test_task_lifecycle.py`
- `tests/test_git_lifecycle_v2.py`
- `tests/test_agentic_cli.py`
- `tests/test_skill_library.py`
- `tests/test_skill_cli.py`

### New canonical documentation and templates

- `OPERATE_WITH_AI.md`
- `docs/task-lifecycle.md`
- `docs/code-project-workflow.md`
- `docs/skill-library.md`
- `templates/registry/workspaces-v2.example.json`
- `templates/root/WORKSPACE_POLICY.json`
- `templates/root/WORKSPACE_POLICY.schema.json`
- `templates/local/machine.example.json`
- `templates/local/machine.schema.json`
- `templates/local/task-state.example.json`
- `templates/local/task-state.schema.json`
- `templates/local/managed-skill.example.json`
- `templates/local/managed-skill.schema.json`
- `templates/project/NON_CODE_PROJECT_MEMORY.md`
- `templates/project/SKILL_LIBRARY_CONTEXT.md`
- `templates/skills/skill.example.json`
- `templates/skills/skill.schema.json`
- `templates/skills/revision/SKILL.md`
- `templates/skills/revision/references/sources.md`
- `templates/skills/SKILL_REVIEW_REPORT.md`
- `examples/fictional-workspace/WORKSPACE_POLICY.json`
- `examples/fictional-workspace/SCENARIOS.md`

### Existing surfaces to update

- `validator/manifest.py`, `validator/repository.py`
- `tests/test_manifest.py`, `tests/test_repository.py`, `tests/test_templates.py`, `tests/test_documentation.py`, `tests/test_fictional_workspace.py`, `tests/test_workflow.py`
- `templates/registry/workspaces.schema.json`, all Root/Domain/Project templates, and the existing repository memory template
- `examples/fictional-workspace/` Registry, routers, memories, and project leaves
- `README.md`, `QUICKSTART.de.md`, `IMPLEMENT_WITH_AI.md`, all existing `docs/*.md`, and `PROJECT_MEMORY.md`
- `.github/workflows/validate.yml` only if the unchanged test commands do not already cover the new suite

---

### Task 1: Shared records and canonical project keys

**Files:**
- Create: `agentic_folders/__init__.py`
- Create: `agentic_folders/models.py`
- Create: `tests/test_agentic_models.py`

**Interfaces:**
- Produces: `ProjectKind`, `ProjectStatus`, `IntegrationMode`, `Issue`, `OperationResult`, `canonical_project_id(value: str) -> str`, and `canonical_lookup_key(value: str) -> str`.
- Consumes: Python `dataclasses`, `enum`, `re`, and `unicodedata` only.

- [ ] **Step 1: Write failing model and normalization tests**

```python
from agentic_folders.models import (
    IntegrationMode,
    OperationResult,
    canonical_lookup_key,
    canonical_project_id,
)


def test_lookup_key_normalizes_prefix_unicode_case_and_separators() -> None:
    assert canonical_lookup_key("  project:Sample_App  ") == "sample app"
    assert canonical_lookup_key("ＳＡＭＰＬＥ－ＡＰＰ") == "sample app"


def test_project_id_is_lowercase_kebab_case() -> None:
    assert canonical_project_id("Sample App") == "sample-app"
    assert canonical_project_id("sample.app") == "sample-app"


def test_operation_result_serializes_without_secret_payloads() -> None:
    result = OperationResult.blocked(
        code="AMBIGUOUS_PROJECT",
        message="project resolution is ambiguous",
        recovery="name one Stable ID",
        evidence={"candidateIds": ["alpha", "beta"]},
    )
    assert result.to_dict() == {
        "status": "blocked",
        "code": "AMBIGUOUS_PROJECT",
        "message": "project resolution is ambiguous",
        "evidence": {"candidateIds": ["alpha", "beta"]},
        "recovery": "name one Stable ID",
    }
    assert IntegrationMode.PULL_REQUEST.value == "pull_request"
```

- [ ] **Step 2: Run the focused tests and confirm the import failure**

Run: `python -m unittest tests.test_agentic_models -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'agentic_folders'`.

- [ ] **Step 3: Implement immutable shared records and normalization**

Use these exact public shapes:

```python
class ProjectKind(str, Enum):
    CODE = "code"
    NON_CODE = "non-code"


class ProjectStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"
    LOCAL_ONLY = "local-only"


class IntegrationMode(str, Enum):
    PULL_REQUEST = "pull_request"
    DIRECT_MERGE = "direct_merge"


@dataclass(frozen=True, order=True)
class Issue:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class OperationResult:
    status: str
    code: str
    message: str
    evidence: Mapping[str, object]
    recovery: str

    def to_dict(self) -> dict[str, object]: ...

    @classmethod
    def blocked(cls, *, code: str, message: str,
                recovery: str, evidence: Mapping[str, object]) -> "OperationResult": ...
```

`canonical_lookup_key` must apply NFKC normalization, strip one case-insensitive `project:` prefix, case-fold, convert runs of whitespace, dot, underscore, and hyphen to one ASCII space, and trim the result. `canonical_project_id` must use that key and join its non-empty tokens with `-`; it rejects an empty result and any control character.

- [ ] **Step 4: Run focused tests and the existing path tests**

Run: `python -m unittest tests.test_agentic_models tests.test_paths -v`

Expected: PASS.

- [ ] **Step 5: Commit the shared kernel**

```bash
git add agentic_folders/__init__.py agentic_folders/models.py tests/test_agentic_models.py
git commit -m "feat: add agentic folders core models"
```

---

### Task 2: Strict Registry V1/V2 parsing and backward compatibility

**Files:**
- Create: `agentic_folders/registry.py`
- Create: `tests/test_registry_v2.py`
- Modify: `validator/manifest.py`
- Modify: `tests/test_manifest.py`

**Interfaces:**
- Consumes: Task 1 records and existing `validator.paths.normalize_relative_path` semantics.
- Produces: `ProjectRecord`, `Registry`, `RegistryError`, `validate_registry_data(data: object, source: str = "<memory>") -> tuple[Issue, ...]`, `parse_registry_data(data: object, source: str = "<memory>") -> Registry`, and `load_registry(path: Path) -> Registry`.
- Preserves: `validator.manifest.validate_manifest_data` and `validate_manifest_file` returning sorted `Finding` objects with redacted input.

- [ ] **Step 1: Add V1 compatibility and valid V2 tests**

Create helpers `valid_v1_registry()` and `valid_v2_registry()` in `tests/test_registry_v2.py`. The V2 fixture must include one active code project with `defaultBranch: "main"`, `integrationMode: "pull_request"`, and one non-code project with `syncedPath`.

```python
def test_v1_parses_without_disk_migration() -> None:
    source = valid_v1_registry()
    registry = parse_registry_data(source)
    assert registry.source_version == 1
    assert registry.projects[0].name == registry.projects[0].id
    assert registry.projects[0].status is ProjectStatus.ACTIVE
    assert source == valid_v1_registry()


def test_v2_parses_exact_code_and_non_code_contracts() -> None:
    registry = parse_registry_data(valid_v2_registry())
    assert registry.source_version == 2
    assert registry.by_id("sample-app").default_branch == "main"
    assert registry.by_id("field-notes").synced_path == "projects/field-notes"
```

- [ ] **Step 2: Run tests and confirm missing Registry interfaces**

Run: `python -m unittest tests.test_registry_v2 -v`

Expected: FAIL because `agentic_folders.registry` does not exist.

- [ ] **Step 3: Implement exact version dispatch and immutable records**

Use these public records:

```python
@dataclass(frozen=True)
class ProjectRecord:
    id: str
    name: str
    kind: ProjectKind
    aliases: tuple[str, ...]
    workspace_context: str
    domain_contexts: tuple[str, ...]
    status: ProjectStatus
    archive_path: str | None
    repository: str | None = None
    clone_url: str | None = None
    local_directory: str | None = None
    default_branch: str | None = None
    integration_mode: IntegrationMode | None = None
    synced_path: str | None = None
    depends_on: tuple[str, ...] = ()
    related_to: tuple[str, ...] = ()


@dataclass(frozen=True)
class Registry:
    source_version: int
    projects: tuple[ProjectRecord, ...]

    def by_id(self, project_id: str) -> ProjectRecord: ...
```

Dispatch version `1` through the unchanged exact V1 field contract and version `2` through the spec's exact shared/code/non-code contracts. V1 runtime defaults are `name=id`, `status=active`, empty relations, unresolved Default Branch, and `pull_request` integration unless active Policy later overrides it. Reject mixed fields, unknown properties, invalid statuses, and `local-only` on non-code entries.

- [ ] **Step 4: Add failing strictness and redaction tests**

Add individual tests for unknown V2 root/project fields, code fields on non-code, `syncedPath` on code, absent Remote identity on active code, allowed absent Remote identity on `local-only`, unsafe Default Branch values, unsupported integration mode, invalid UTF-8, and invalid JSON whose rejected text is absent from errors.

- [ ] **Step 5: Implement strict semantic validation and safe file loading**

Reuse the existing credential-free Repository/clone URL checks and portable path contract. Add a Git-ref validator that rejects empty names, whitespace/control characters, `..`, `@{`, backslash, leading/trailing slash, trailing dot, and the exact name `@`. Keep diagnostics generic and never include rejected values.

- [ ] **Step 6: Bridge the existing validator API to shared validation**

Keep the existing function names and convert each `Issue` to `Finding`:

```python
def validate_manifest_data(data: object, source: str = "<memory>") -> list[Finding]:
    return [
        Finding(issue.code, issue.path, issue.message)
        for issue in validate_registry_data(data, source)
    ]
```

Preserve all existing V1 finding expectations or update only tests whose wording must now describe both supported versions.

- [ ] **Step 7: Run Registry and legacy manifest suites**

Run: `python -m unittest tests.test_registry_v2 tests.test_manifest -v`

Expected: PASS, including every original V1 case.

- [ ] **Step 8: Commit Registry compatibility**

```bash
git add agentic_folders/registry.py validator/manifest.py tests/test_registry_v2.py tests/test_manifest.py
git commit -m "feat: support registry v2 with v1 compatibility"
```

---

### Task 3: Exact resolution, collision guards, relations, and reversible migration

**Files:**
- Modify: `agentic_folders/registry.py`
- Modify: `tests/test_registry_v2.py`

**Interfaces:**
- Produces: `resolve_exact(registry: Registry, value: str) -> ProjectRecord | None`, `resolve_non_code_path(registry: Registry, *, sync_root: Path, current_path: Path) -> ProjectRecord | None`, `project_relation_ids(registry: Registry, project_id: str, relevant_ids: Collection[str]) -> tuple[str, ...]`, `propose_v2_data(registry: Registry, *, default_branches: Mapping[str, str], default_integration_mode: IntegrationMode = IntegrationMode.PULL_REQUEST) -> dict[str, object]`, `write_migration_candidate(source: Path, destination: Path, *, default_branches: Mapping[str, str]) -> OperationResult`, and `promote_registry_candidate(canonical: Path, candidate: Path, backup_directory: Path, *, expected_canonical_sha256: str) -> OperationResult`.

- [ ] **Step 1: Write failing exact-resolution and duplicate-owner tests**

```python
def test_exact_resolution_accepts_id_prefix_name_alias_and_repository() -> None:
    registry = parse_registry_data(valid_v2_registry())
    assert resolve_exact(registry, "project:sample-app").id == "sample-app"
    assert resolve_exact(registry, "Sample Application").id == "sample-app"
    assert resolve_exact(registry, "demo_application").id == "sample-app"
    assert resolve_exact(registry, "git.example.invalid/example-labs/sample-app").id == "sample-app"


def test_one_lookup_key_may_not_belong_to_two_projects() -> None:
    data = valid_v2_registry()
    data["projects"][1]["aliases"].append("sample_app")
    assert "REGISTRY_DUPLICATE_LOOKUP" in issue_codes(data)
```

- [ ] **Step 2: Run the failing resolution tests**

Run: `python -m unittest tests.test_registry_v2.RegistryResolutionTests -v`

Expected: FAIL because resolution and cross-project ownership are not implemented.

- [ ] **Step 3: Implement one canonical lookup-owner index**

Build an index from each project's ID, name, aliases, and Repository identity. Repeated keys inside one project are harmless; the same key owned by two projects is `REGISTRY_DUPLICATE_LOOKUP`. `resolve_exact` strips `project:` only through `canonical_lookup_key`, returns one owner, and never performs fuzzy matching.

Add `resolve_non_code_path` tests and implementation in the same Red-Green cycle. It resolves real paths, considers only non-code `syncedPath` values below the supplied sync root, returns the longest containing project path, returns `None` outside all projects, and raises `RegistryError` for equal ambiguous canonical paths. It never considers a code project's synchronized pointer to be an active code worktree.

- [ ] **Step 4: Add failing relation-integrity tests**

Add exact tests for missing references, self-dependency, multi-project dependency cycle, self-related project, symmetric `relatedTo` lookup, and selective loading where an undeclared `relevant_ids` value is excluded.

- [ ] **Step 5: Implement relation validation and selective relation lookup**

Use deterministic depth-first cycle detection with sorted project IDs. `project_relation_ids` returns only declared dependencies or symmetric related projects that also appear in `relevant_ids`; it never returns the complete graph by default.

- [ ] **Step 6: Add failing migration-preview and no-overwrite tests**

```python
def test_v1_migration_candidate_is_additive_and_valid_v2() -> None:
    registry = parse_registry_data(valid_v1_registry())
    candidate = propose_v2_data(
        registry,
        default_branches={"sample-app": "main"},
    )
    assert candidate["version"] == 2
    assert validate_registry_data(candidate) == ()


def test_candidate_write_refuses_existing_destination() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        source = root / "workspaces.json"
        destination = root / "workspaces.v2.json"
        source.write_text(json.dumps(valid_v1_registry()), encoding="utf-8")
        destination.write_text("preserve", encoding="utf-8")
        result = write_migration_candidate(
            source,
            destination,
            default_branches={"sample-app": "main"},
        )
        assert result.code == "MIGRATION_DESTINATION_EXISTS"
        assert destination.read_text(encoding="utf-8") == "preserve"
```

Express the temporary-directory cases with `unittest.TestCase` and `tempfile.TemporaryDirectory`; the assertions above define the behavior.

- [ ] **Step 7: Implement deterministic migration candidate generation**

V1 migration must preserve IDs, aliases, contexts, archive path, Repository identity, clone URL, local directory, and synced path. It adds `name=id`, `status=active`, empty relation arrays, explicitly supplied verified Default Branch data, and `pull_request` integration. Every V1 code-project ID must exist in `default_branches`; a missing value returns `MIGRATION_DEFAULT_BRANCH_REQUIRED` rather than guessing `main`. Candidate writing uses exclusive creation and never modifies the source.

- [ ] **Step 8: Write and implement explicit promotion tests**

Test preview with no writes, invalid candidate rejection, canonical fingerprint mismatch, timestamped byte-identical V1 backup, candidate and canonical revalidation immediately before promotion, atomic canonical replacement, and preservation of canonical/candidate/backup after injected `os.replace` failure. `promote_registry_candidate` is the only mutation boundary; it never moves project folders or Git data.

- [ ] **Step 9: Run Registry suite and commit**

Run: `python -m unittest tests.test_registry_v2 -v`

Expected: PASS.

```bash
git add agentic_folders/registry.py tests/test_registry_v2.py
git commit -m "feat: add deterministic project resolution"
```

---

### Task 4: Workspace Policy and machine-local root mapping

**Files:**
- Create: `agentic_folders/policy.py`
- Create: `tests/test_policy_v2.py`

**Interfaces:**
- Consumes: `Issue`, `IntegrationMode`, and portable root identifiers.
- Produces: `WorkspacePolicy`, `MachineConfig`, `validate_policy_data`, `parse_policy_data`, `validate_machine_data`, `parse_machine_data`, `load_policy`, `load_machine_config`, `locate_machine_config(explicit: Path | None, environ: Mapping[str, str], host_path: Path | None) -> Path`, and `resolve_root(config: MachineConfig, root_id: str) -> Path`.

- [ ] **Step 1: Write failing inactive-template and operator-mode tests**

```python
def test_inactive_policy_grants_no_standing_authorization() -> None:
    policy = parse_policy_data(inactive_policy())
    assert policy.active is False
    assert policy.can_auto_create is False
    assert policy.can_fetch_registered is False


def test_operator_mode_allows_safe_local_work_but_not_remote_or_force() -> None:
    policy = parse_policy_data(operator_policy())
    assert policy.can_auto_create is True
    assert policy.can_fetch_registered is True
    assert policy.can_commit_local_task is True
    assert policy.push_before_review_approval is False
    assert policy.require_approval_before_integration is True
    assert policy.allow_force_operations is False
```

- [ ] **Step 2: Run tests and confirm the missing module failure**

Run: `python -m unittest tests.test_policy_v2 -v`

Expected: FAIL with missing `agentic_folders.policy`.

- [ ] **Step 3: Implement strict Policy records and safety constants**

Reject unknown fields and non-boolean authorization values. Even an active document is invalid unless:

```python
push_before_review_approval is False
require_approval_before_integration is True
allow_force_operations is False
```

An inactive Policy exposes all optional recurring capabilities as false regardless of stored true values, while still reporting invalid safety invariants.

- [ ] **Step 4: Write failing machine-discovery and path tests**

Cover explicit CLI path precedence, `AGENTIC_FOLDERS_MACHINE_CONFIG` second, verified host path third, no inferred home fallback, missing root ID, relative machine path rejection, equal sync/clone root rejection, and clone/task/runtime roots nested under sync rejection. Add two valid machine configurations with the same synchronized root and different local clone/task/runtime roots; both must resolve the same Registry project to independent local paths.

- [ ] **Step 5: Implement strict machine mapping and discovery**

Require exactly `sync-projects`, `local-clones`, `local-tasks`, and `local-runtime`. Resolve absolute paths with `Path.resolve(strict=False)`. Ensure all three local data roots are outside `sync-projects` and distinct from one another. A missing configuration produces `MACHINE_CONFIG_MISSING`, not a guessed path.

- [ ] **Step 6: Run focused tests and commit**

Run: `python -m unittest tests.test_policy_v2 tests.test_paths -v`

Expected: PASS.

```bash
git add agentic_folders/policy.py tests/test_policy_v2.py
git commit -m "feat: validate workspace policy and machine roots"
```

---

### Task 5: Contained project preparation and atomic Registry activation

**Files:**
- Create: `agentic_folders/projects.py`
- Create: `tests/test_project_creation.py`

**Interfaces:**
- Consumes: `Registry`, `WorkspacePolicy`, `MachineConfig`, project records, and Registry validation.
- Produces: `ProjectCreationRequest`, `ProjectCreationPlan`, `resolve_contained_path(root: Path, candidate: Path) -> Path`, `plan_project_creation(...) -> ProjectCreationPlan`, and `apply_project_creation(plan: ProjectCreationPlan, registry_path: Path) -> OperationResult`.

- [ ] **Step 1: Write failing real-path containment tests**

Test an ordinary contained path, `..` escape, prefix-sibling escape, an existing symlink/junction escaping the root, a link resolving inside the root, and a missing final leaf whose nearest existing parent is contained. Use `self.skipTest` only when the platform rejects creation of the link fixture and include the caught OS error.

- [ ] **Step 2: Run the containment tests and confirm failure**

Run: `python -m unittest tests.test_project_creation.PathContainmentTests -v`

Expected: FAIL because `resolve_contained_path` is missing.

- [ ] **Step 3: Implement component-aware real-path containment**

Resolve the root strictly. Walk every existing candidate component with `lstat`; when a symlink or Windows reparse attribute is present, resolve it and prove it remains under the root with `Path.is_relative_to`. Resolve the nearest existing parent for missing leaves and append only validated portable segments. Never use string-prefix containment.

- [ ] **Step 4: Write failing creation-plan collision tests**

Cover inactive Policy, unapproved Root ID, existing Stable ID, cross-project name/alias key, existing same-kind final folder, Repository collision, local-directory collision, ambiguous prepared folder, sensitive/ambiguous request flags, code path inside sync, and a valid non-code and `local-only` code plan.

Use this immutable request interface:

```python
@dataclass(frozen=True)
class ProjectCreationRequest:
    id: str
    name: str
    kind: ProjectKind
    aliases: tuple[str, ...]
    workspace_context: str
    domain_contexts: tuple[str, ...]
    control_root_id: str
    project_relative_path: str
    local_directory: str | None
    default_branch: str | None
    integration_mode: IntegrationMode | None
    durable: bool
    ambiguous: bool
    sensitive_data_resolved: bool
```

- [ ] **Step 5: Implement pure creation planning**

`plan_project_creation` performs all validation without writing. It returns final control and optional local-code paths, the complete V2 Registry record, the expected Registry SHA-256 fingerprint, and the exact files to stage. A non-code control-plane skeleton contains `CONTEXT.md` and `PROJECT_MEMORY.md`. A code control-plane pointer contains `CONTEXT.md`; its machine-local code skeleton contains `AGENTS.md`, `PROJECT_MEMORY.md`, `README.md`, and `.gitignore`. The helper creates no `.git` directory; Codex performs the documented local Git initialization after the skeleton transaction. The planner blocks a non-durable, ambiguous, or unresolved-sensitive request.

- [ ] **Step 6: Write failing atomic success and injected-failure tests**

Patch `os.replace` and the Registry re-read boundary to test:

- validated staging, exclusive unroutable final-directory reservation/population, and no claimed atomic directory rename;
- Registry activation as the only routable activation point;
- concurrent Registry content change returning `REGISTRY_CHANGED`;
- Registry replace failure preserving the final unregistered directory;
- skeleton validation failure leaving Registry byte-identical;
- an existing target never being overwritten;
- no `.git` anywhere below the synchronized skeleton;
- code Project Memory existing only in the machine-local code skeleton;
- lock contention returning `PROJECT_CREATION_LOCKED`.

- [ ] **Step 7: Implement lock, stage, validate, rename, compare-and-swap, and recovery**

Use exclusive lock-file creation under the machine-local runtime root, a UUID-named sibling staging directory, UTF-8 LF JSON/Markdown writes, `os.replace` for same-volume directory promotion and Registry replacement, and `try/finally` only to release the lock. Do not remove a promoted directory after Registry failure. Return its root-relative recovery identifier, not a private absolute path, in synchronized/public output.

- [ ] **Step 8: Run project creation and Registry tests**

Run: `python -m unittest tests.test_project_creation tests.test_registry_v2 tests.test_policy_v2 -v`

Expected: PASS, with only capability-based link skips.

- [ ] **Step 9: Commit project creation**

```bash
git add agentic_folders/projects.py tests/test_project_creation.py
git commit -m "feat: activate contained project skeletons safely"
```

---

### Task 6: Task identity, lifecycle, review, and approval state

**Files:**
- Create: `agentic_folders/tasks.py`
- Create: `tests/test_task_lifecycle.py`

**Interfaces:**
- Produces: `TaskStatus`, `TaskIdentity`, `CheckRecord`, `ReviewEvidence`, `ApprovalEvidence`, `TaskState`, `make_task_identity`, `transition_task`, `record_review`, `record_approval`, `load_task_state`, and `write_task_state_atomic`.

- [ ] **Step 1: Write failing deterministic Task ID and branch tests**

```python
def test_task_identity_is_deterministic_and_git_portable() -> None:
    first = make_task_identity(
        project_id="sample-app",
        title="Add audit report",
        base_sha="a" * 40,
        date=date(2026, 8, 20),
    )
    second = make_task_identity(
        project_id="sample-app",
        title="  Add   audit_report ",
        base_sha="a" * 40,
        date=date(2026, 8, 20),
    )
    assert first == second
    assert first.task_id.startswith("20260820-")
    assert first.branch.startswith(f"codex/{first.task_id}-")
    assert len(first.task_id.rsplit("-", 1)[1]) == 8
```

- [ ] **Step 2: Run focused test and implement identity generation**

Run: `python -m unittest tests.test_task_lifecycle.TaskIdentityTests -v`

Expected: FAIL before implementation, then PASS after using SHA-256 over NUL-separated canonical Project ID, normalized title, and lowercase basis SHA. Bound the ASCII slug to 48 characters and validate the final ref.

- [ ] **Step 3: Write failing lifecycle transition tests**

Test the complete main path, `RESOLVED` versus `NEW_PROJECT`, non-code `VERIFIED → COMPLETED`, mandatory code `VERIFIED → AWAITING_APPROVAL`, and rejection of `WORKING → INTEGRATING`, `AWAITING_APPROVAL → COMPLETED`, and every transition out of `COMPLETED`.

- [ ] **Step 4: Implement the explicit transition table**

Use a frozen mapping keyed by `TaskStatus`; do not infer transitions by enum order. Side states preserve evidence and may return to the exact documented recovery state only through an explicit function argument recording the recovery reason.

- [ ] **Step 5: Write failing review and approval-scope tests**

Test that review requires a clean worktree, committed head, non-empty checks list, basis/head/tree SHA values, changed paths/modes, stable patch ID, binary hashes, and zero prior remote actions. Test that approval must match Repository identity, Task ID, task branch, original review fingerprint, and planned integration mode exactly.

- [ ] **Step 6: Implement immutable review and approval records**

`record_review` transitions a code task from `VERIFIED` to `AWAITING_APPROVAL` and freezes the review evidence. `record_approval` does not transition to `INTEGRATING`; it records exact scope so the post-fetch gate can decide eligibility. Store no free-form operator transcript.

- [ ] **Step 7: Write failing atomic state-file tests**

Cover JSON round-trip, unknown fields, schema version mismatch, private state outside `<LOCAL_RUNTIME_ROOT>`, interrupted `os.replace`, and reconstructible deletion after completion. Ensure secrets and chat text are not accepted fields.

- [ ] **Step 8: Implement strict state serialization**

Write a sibling temporary file with UTF-8 LF JSON, flush and `os.fsync`, then `os.replace`. Parse exact fields and enum values. Paths are allowed because the file is machine-local, but serialization never copies them into synchronized reports.

- [ ] **Step 9: Run lifecycle tests and commit**

Run: `python -m unittest tests.test_task_lifecycle -v`

Expected: PASS.

```bash
git add agentic_folders/tasks.py tests/test_task_lifecycle.py
git commit -m "feat: enforce task review and approval states"
```

---

### Task 7: Structured Git preflight, fingerprints, integration plans, and verification

**Files:**
- Create: `agentic_folders/git_preflight.py`
- Create: `tests/test_git_lifecycle_v2.py`

**Interfaces:**
- Consumes: Registry code records, machine roots, `TaskState`, `ReviewEvidence`, and `ApprovalEvidence`.
- Produces: `GitRepositoryEvidence`, `PostFetchEvidence`, `RemoteAction`, `IntegrationPlan`, `CleanupPlan`, `inspect_registered_clone`, `resolve_current_code_project`, `compute_review_evidence`, `evaluate_post_fetch`, `plan_integration`, `verify_remote_result`, and `plan_cleanup`.
- Does not produce: any function that executes push, merge, pull request, deployment, release, force, or repository creation.

- [ ] **Step 1: Add a local Git test harness and missing-Git guard**

In `setUpClass`, run `git --version`; call `raise unittest.SkipTest(f"git executable unavailable: {error}")` only for `FileNotFoundError` or a non-zero version probe. Test helpers must create:

1. a seed normal Repository with user name/email configured locally;
2. a bare `origin.git`;
3. an initial `main` commit pushed to origin;
4. a primary clone and optional second clone;
5. no network Remote.

- [ ] **Step 2: Write failing identity, basis, and dirty-worktree preflight tests**

Assert exact registered Remote identity, expected Default Branch, current `origin/main` SHA, clean/dirty status, existing worktrees, primary branch, sync-plane exclusion, and a recommendation of `separate_worktree` when the primary clone is dirty. Assert `IDENTITY_MISMATCH`, `REMOTE_BRANCH_MISSING`, and `PATH_OUTSIDE_ROOT` without exposing rejected URLs or absolute private paths. For a V1 code record whose Default Branch is unresolved, require one verified `refs/remotes/origin/HEAD` target and block missing or ambiguous metadata. `resolve_current_code_project` must return exactly one Registry project from canonical Remote identity and reject conflicting registered remotes.

- [ ] **Step 3: Implement fixed read-only Git probes**

Invoke only fixed argument arrays with `subprocess.run(..., shell=False, check=False, text=True, encoding="utf-8")`:

```text
git rev-parse --show-toplevel
git rev-parse --git-common-dir
git remote get-url --all origin
git status --porcelain=v1 --branch
git worktree list --porcelain
git rev-parse --verify origin/<defaultBranch>^{commit}
git symbolic-ref --quiet --short HEAD
```

Do not call `pull`, `checkout`, `reset`, `stash`, `clean`, `commit`, `push`, or a provider command.

- [ ] **Step 4: Write failing latest-Remote and dirty-isolation fixture tests**

Advance the bare Remote through the second clone, fetch in the primary clone as a test setup action, and verify preflight selects the new `origin/main` SHA rather than local `main`. Dirty the primary worktree, create a separate test worktree from `origin/main`, and assert the dirty file remains byte-identical and absent from the task worktree. Add a `local-only` fixture that initializes local `main`, creates the actual work on a separate `codex/...` branch/worktree, and has no Remote until separately authorized.

- [ ] **Step 5: Write failing review-fingerprint tests**

Create textual and binary task commits. Assert that `compute_review_evidence` records:

- stable aggregate patch ID from `git diff --binary --full-index --no-renames base head` piped to `git patch-id --stable`;
- sorted `--raw -z --no-renames` paths and modes;
- target blob SHA-256 values for binary files;
- basis, head, and tree SHAs;
- clean-worktree evidence.

Assert a working-tree edit after the commit rejects review generation.

- [ ] **Step 6: Implement deterministic review evidence**

Use subprocess pipes without `shell=True`. Treat Git output as untrusted, bound diagnostic lengths, and report only root-relative changed paths. Hash binary blob bytes with SHA-256. Do not rely on locale-dependent status prose.

- [ ] **Step 7: Write failing approval, re-fetch, and invalidation tests**

Cover:

- no Approval Evidence → `APPROVAL_REQUIRED` and empty actions;
- approval but no `PostFetchEvidence` observed after the approval timestamp → `POST_APPROVAL_FETCH_REQUIRED`;
- unchanged Remote → eligible;
- unrelated Remote commit plus conflict-free rebase with identical patch/path/mode/binary evidence and passing rerun checks → eligible;
- changed textual patch, binary hash, path set, mode, failing check, different task head without equivalence, or conflict → `APPROVAL_INVALIDATED` or `CONFLICT` with empty actions.

- [ ] **Step 8: Implement post-fetch equivalence and action planning**

`inspect_registered_clone` timestamps each observation. `PostFetchEvidence` contains the verified Repository identity, exact Remote ref, observed SHA, and observation time. `evaluate_post_fetch` rejects evidence older than approval, compares original approval evidence with candidate evidence, and requires an explicit `semantic_equivalence_confirmed: bool`. `plan_integration` emits typed actions only:

For `pull_request`:

```text
push_task_branch
create_pull_request
wait_required_checks
merge_pull_request
fetch_verify_remote
```

For `direct_merge`:

```text
push_default_branch_non_force
fetch_verify_remote
```

No action type accepts a force flag. The planner rejects `main` or the configured Default Branch as the task branch.

- [ ] **Step 9: Write failing direct-merge race and remote-verification tests**

The test harness, not production code, performs a normal `git push origin task:main` after an eligible plan. Assert success when origin is unchanged, normal non-fast-forward rejection after the second clone races ahead, no force command in captured subprocess arguments, exact SHA verification for Direct Merge, and provider-result ancestor verification for simulated PR merge/squash commits.

- [ ] **Step 10: Implement pure remote-result verification**

Use fetched refs and `git merge-base --is-ancestor` for PR results; require equality for Direct Merge. Return `REMOTE_VERIFICATION_FAILED` on mismatch. Do not clean resources.

- [ ] **Step 11: Write and implement pure cleanup-plan tests**

After verified integration, `plan_cleanup` may emit `remove_clean_task_worktree`, `delete_integrated_local_task_branch`, optional `delete_remote_task_branch`, and `fast_forward_clean_local_default`. Assert it preserves every dirty worktree, unintegrated branch, local Default Branch with unique commits, failed/unverified Remote result, and Remote task branch when Policy disables deletion. The function returns typed actions and never deletes anything itself.

- [ ] **Step 12: Run Git lifecycle and task tests**

Run: `python -m unittest tests.test_git_lifecycle_v2 tests.test_task_lifecycle -v`

Expected: PASS or one suite-level skip with exact missing-Git reason.

- [ ] **Step 13: Commit Git safety evidence**

```bash
git add agentic_folders/git_preflight.py tests/test_git_lifecycle_v2.py
git commit -m "feat: add safe git task lifecycle gates"
```

---

### Task 8: Deterministic CLI without hidden automation

**Files:**
- Create: `agentic_folders/cli.py`
- Create: `agentic_folders/__main__.py`
- Create: `tests/test_agentic_cli.py`
- Modify: `agentic_folders/__init__.py`

**Interfaces:**
- Produces: `main(argv: Sequence[str] | None = None) -> int` and `python -m agentic_folders`.
- Consumes: Registry, Policy, project planning/application, task-state, and Git-preflight interfaces from Tasks 2–7.

- [ ] **Step 1: Write failing parser, JSON, and exit-code tests**

Use `redirect_stdout`, `redirect_stderr`, and mocks to cover these exact commands:

```text
registry validate --registry PATH [--json]
registry resolve --registry PATH --value VALUE [--json]
registry migrate --registry PATH --defaults PATH --output PATH [--write] [--json]
registry promote --registry PATH --candidate PATH --backup-directory PATH --expected-sha256 SHA [--apply] [--json]
policy validate --policy PATH --machine-config PATH [--json]
project create --request PATH --registry PATH --policy PATH --machine-config PATH [--apply] [--json]
git preflight --project-id ID --registry PATH --machine-config PATH [--json]
task integration-plan --state PATH --remote-sha SHA [--json]
```

Exit `0` for ready/success, `1` for validation or blocked outcomes, and `2` for usage/configuration-path errors. JSON output is one object with stable keys; stderr never echoes invalid file content.

- [ ] **Step 2: Run CLI tests and confirm missing entry point**

Run: `python -m unittest tests.test_agentic_cli -v`

Expected: FAIL because `agentic_folders.cli` does not exist.

- [ ] **Step 3: Implement parser and read-only defaults**

Migration without `--write` prints the V2 proposal and does not create a file. The defaults file is strict JSON mapping each V1 code-project ID to a previously verified Default Branch; missing IDs block migration. Registry promotion without `--apply` validates and previews the candidate, canonical fingerprint, and backup destination without writing. Project creation without `--apply` returns a validated creation plan and does not write. Git preflight remains read-only. Integration planning returns typed planned actions but executes none.

- [ ] **Step 4: Add mutation-boundary tests**

Snapshot directories and Registry bytes before preview commands. Assert byte-identical state afterward. For `--apply`, mock the already-tested `apply_project_creation` boundary rather than duplicating filesystem transaction tests. Assert there is no CLI subcommand named `push`, `merge`, `deploy`, `release`, `publish`, or `create-repository`.

- [ ] **Step 5: Implement human rendering and strict JSON rendering**

Human output states outcome, code, redacted evidence, and recovery. JSON uses `OperationResult.to_dict()`. Usage errors go to stderr. Never serialize a private absolute path unless the invoked command explicitly operates on the machine-local state file and output remains local; synchronized report renderers use symbolic Root IDs and relative paths.

- [ ] **Step 6: Run both CLI suites and commit**

Run: `python -m unittest tests.test_agentic_cli tests.test_cli -v`

Expected: PASS and existing `python -m validator` CLI behavior unchanged.

```bash
git add agentic_folders/__init__.py agentic_folders/__main__.py agentic_folders/cli.py tests/test_agentic_cli.py
git commit -m "feat: expose deterministic workspace commands"
```

---

### Task 9: Revisioned Skill Library core, Policy, and machine roots

**Files:**
- Create: `agentic_folders/skills.py`
- Create: `tests/test_skill_library.py`
- Modify: `agentic_folders/policy.py`
- Modify: `tests/test_policy_v2.py`

**Interfaces:**
- Consumes: Task 1 issues/results/normalization, Task 4 Policy/machine records, Task 5 contained-path and safe local-lock patterns, and the approved synchronized `skill-library` project contract.
- Produces: `SkillStatus`, `SkillInvocationMode`, `SkillResolutionKind`, `SkillMetadata`, `SkillFrontmatter`, `SkillTreeFingerprint`, `SkillDraftRequest`, `SkillDraftPlan`, `SkillActivationApproval`, `SkillActivationPlan`, `SkillResolution`, strict Skill/Policy parsers, Draft/activation operations, and deterministic resolution.
- Does not produce: research, web crawling, background synchronization, script execution, automatic activation, one Registry project per Skill, or external actions.

- [ ] **Step 1: Write failing Policy and five-root machine tests**

Extend the exact Policy fixture with:

```json
"skills": {
  "canonicalProjectId": "skill-library",
  "localRootId": "local-skills",
  "autoCreateDraftsFromExplicitRequests": false,
  "autoInstallActiveRevisions": false,
  "allowImplicitInvocation": false,
  "requireApprovalBeforeActivation": true,
  "allowReviewedScripts": false
}
```

Tests must reject unknown fields, wrong types, another canonical Project ID, another local Root ID, and `requireApprovalBeforeActivation: false`. An inactive Policy exposes every optional Skill capability as false. An active operator Policy may enable Draft creation, installation, implicit invocation, and reviewed scripts while activation approval remains mandatory.

Machine configuration must require exactly five roots: `sync-projects`, `local-clones`, `local-tasks`, `local-runtime`, and `local-skills`. All four local roots are absolute, mutually distinct, and outside `sync-projects`. Two computers may share `sync-projects` while mapping four independent local roots.

- [ ] **Step 2: Run Policy tests and implement the exact extension**

Run: `python -m unittest tests.test_policy_v2 -v`

Expected before implementation: FAIL on missing `skills` semantics and `local-skills`.

Add immutable `SkillPolicy` or equivalent fields to `WorkspacePolicy` and keep configured versus effective permissions distinct. Update machine parsing without introducing a home-directory fallback.

- [ ] **Step 3: Write failing Skill metadata and frontmatter tests**

Use these exact public enums and records:

```python
class SkillStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    RETIRED = "retired"


class SkillInvocationMode(str, Enum):
    AUTOMATIC = "automatic"
    EXPLICIT_ONLY = "explicit-only"


class SkillResolutionKind(str, Enum):
    EXPLICIT_ID = "explicit-id"
    EXPLICIT_DISPLAY_NAME = "explicit-display-name"
    IMPLICIT_AUTOMATIC = "implicit-automatic"
    NONE = "none"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class SkillMetadata:
    id: str
    display_name: str
    status: SkillStatus
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    active_revision: str | None
    review_revision: str | None
```

Test exact `skill.json` fields/version, directory/ID agreement, lowercase-kebab IDs shorter than 64 characters, display name, enum/boolean types, and pointer rules:

- `draft`: no active pointer and one review pointer;
- `active`: active pointer and optional different review pointer;
- `retired`: historical pointers allowed but never resolvable/installable;
- active and review pointers may not be equal.

Test the restricted native frontmatter parser with exact `---` delimiters, scalar `name` and `description`, `name == skill-id`, focused non-empty description, body content, UTF-8 without BOM, duplicate keys, unsupported multiline/object values, and redacted invalid input.

- [ ] **Step 4: Implement strict metadata/frontmatter parsing**

Expose:

```python
def validate_skill_metadata_data(
    data: object, source: str = "<memory>"
) -> tuple[Issue, ...]: ...

def parse_skill_metadata_data(
    data: object, source: str = "<memory>"
) -> SkillMetadata: ...

def load_skill_metadata(path: Path) -> SkillMetadata: ...

def parse_skill_frontmatter(
    content: bytes, *, expected_skill_id: str, source: str
) -> SkillFrontmatter: ...
```

Use only a restricted parser for required scalar fields; do not add PyYAML or claim general YAML support.

- [ ] **Step 5: Write failing revision, source, and tree-fingerprint tests**

Every revision requires `SKILL.md`; `references/sources.md` is optional for ordinary manually authored revisions. A research-to-Skill Draft still requires `sources.md` with one deterministic Markdown table whose columns are `Source | Verified | Supports`; each row has an HTTPS URL or safe portable relative reference, ISO `YYYY-MM-DD`, and a non-empty supported statement. An absent optional file binds the lowercase SHA-256 of empty bytes as its source-evidence digest.

Permit only required files plus contained `references/**`, `scripts/**`, `assets/**`, and optional `agents/openai.yaml`. Reject links/reparse points, `.git`, traversal, broken/escaping Markdown references, Secrets, private user/project paths, transcripts, hidden reasoning markers, and unfinished scaffold prose.

For `explicit-only`, require optional native metadata to contain the supported `policy.allow_implicit_invocation: false` contract. Automatic mode must not contain a contradictory explicit-only policy. Validate only this narrow policy field plus UTF-8/containment; do not implement a general YAML parser.

Canonical entries are sorted tuples of portable relative path, normalized four-octal-digit mode, and lowercase file SHA-256. Hash the NUL/newline-delimited canonical byte stream. Revision ID is `YYYYMMDD-<first-12-hex-of-tree-digest>`.

- [ ] **Step 6: Implement immutable revision validation**

Expose:

```python
@dataclass(frozen=True)
class SkillTreeFingerprint:
    revision_id: str
    tree_digest: str
    entries: tuple[tuple[str, str, str], ...]


def fingerprint_skill_revision(
    revision_root: Path, *, revision_date: date
) -> SkillTreeFingerprint: ...

def validate_skill_revision(
    revision_root: Path, *, skill_id: str, revision_id: str
) -> tuple[Issue, ...]: ...
```

Walk without following links. Any content/mode/path change invalidates the revision ID with redacted `SKILL_REVISION_INVALID` evidence.

- [ ] **Step 7: Write failing Draft preparation tests**

Use:

```python
@dataclass(frozen=True)
class SkillDraftRequest:
    skill_id: str
    display_name: str
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    source_revision: Path
    revision_date: date
    expected_metadata_sha256: str | None


@dataclass(frozen=True)
class SkillDraftPlan:
    skill_id: str
    display_name: str
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    revision_id: str
    revision_digest: str
    source_revision: Path
    expected_metadata_sha256: str | None
    staged_files: tuple[str, ...]


def plan_skill_draft(
    library_root: Path, request: SkillDraftRequest
) -> SkillDraftPlan | OperationResult: ...

def apply_skill_draft(
    library_root: Path, plan: SkillDraftPlan
) -> OperationResult: ...
```

Tests prove planning writes nothing; Apply validates a sibling stage, creates immutable `revisions/<revision-id>`, creates a new Draft or updates only `reviewRevision` while preserving an active pointer, and never activates or installs. Reject metadata fingerprint races, revision collisions with different bytes, invalid content, changed staged source, and target changes. Preserve recoverable data and never create Registry entries or perform research.

- [ ] **Step 8: Implement Draft plan/apply with one metadata activation point**

Use a machine-local cooperative lock, same-volume sibling staging, exclusive immutable-revision creation, metadata re-read/fingerprint compare, exact post-write validation, and atomic `skill.json` replacement. A promoted immutable revision without matching metadata remains unreferenced and is reported, never deleted.

- [ ] **Step 9: Write failing activation approval and CAS tests**

Use:

```python
@dataclass(frozen=True)
class SkillActivationApproval:
    approval_id: str
    skill_id: str
    review_revision: str
    revision_digest: str
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    replaced_active_revision: str | None
    sources_digest: str
    forward_test_digest: str | None


@dataclass(frozen=True)
class SkillActivationPlan:
    skill_id: str
    expected_metadata_sha256: str
    approval: SkillActivationApproval
    validated_revision_digest: str
    validated_sources_digest: str


def plan_skill_activation(
    library_root: Path,
    *,
    approval: SkillActivationApproval,
    expected_metadata_sha256: str,
) -> SkillActivationPlan | OperationResult: ...

def apply_skill_activation(
    library_root: Path, plan: SkillActivationPlan
) -> OperationResult: ...
```

Every approval field must match current metadata, sources digest, immutable review revision, invocation mode, Script flag, and expected active pointer. Activation revalidates under lock immediately before atomic metadata replacement, sets active to reviewed revision, clears review, preserves every revision, and returns `SKILL_APPROVAL_REQUIRED` or `SKILL_CHANGED` without mutation on mismatch.

`SkillActivationApproval` is a revision-specific caller record created after the human review. The helper does not infer human authorization from Policy or files and stores no transcript.

Activation is a locally atomic, cooperative single-writer operation against the synchronized files visible on that computer. It checks synchronization-conflict copies and exact metadata/revision bytes before Apply, but it does not claim distributed compare-and-swap across OneDrive clients. A later conflicting synchronized copy is `SKILL_CHANGED` and requires operator reconciliation; no revision is deleted.

- [ ] **Step 10: Write failing explicit/implicit resolution tests**

Expose:

```python
@dataclass(frozen=True)
class SkillResolution:
    kind: SkillResolutionKind
    code: str
    skill_id: str | None
    revision_id: str | None
    canonical_skill_md: str | None
    candidates: tuple[str, ...]


def resolve_skill(
    library_root: Path,
    *,
    explicit_reference: str | None,
    implicit_candidate_ids: Collection[str],
    allow_implicit_invocation: bool,
    native_catalog_ids: Collection[str] = (),
) -> SkillResolution: ...
```

Test `$skill-id`/exact ID, exact display name, one unique Codex-supplied automatic candidate, no match, explicit and implicit ambiguity, Draft/retired/invalid/digest-mismatched filtering, and `explicit-only`. Missing native catalog entry returns a canonical revision-relative `SKILL.md` fallback for this session; it never claims native discovery before local materialization/catalog refresh.

- [ ] **Step 11: Implement pure deterministic resolution**

Enumerate direct Skill children in sorted order, validate metadata and active revisions, and filter Codex-supplied candidate IDs. Do not implement semantic matching. Return only IDs and canonical root-relative paths, never private absolute paths or authorization.

- [ ] **Step 12: Run focused and regression suites**

Run:

```text
python -m unittest tests.test_skill_library tests.test_policy_v2 -v
python -m unittest tests.test_registry_v2 tests.test_project_creation -v
python -m unittest discover -s tests -v
python -m validator
git diff --check
```

Expected: PASS; link tests skip only with exact capability reason.

- [ ] **Step 13: Commit the Skill core**

```bash
git add agentic_folders/skills.py agentic_folders/policy.py tests/test_skill_library.py tests/test_policy_v2.py
git commit -m "feat: add revisioned skill library core"
```

---

### Task 10: Managed Skill materialization and preview-first Skill CLI

**Files:**
- Modify: `agentic_folders/skills.py`
- Modify: `agentic_folders/cli.py`
- Modify: `agentic_folders/__init__.py`
- Create: `tests/test_skill_cli.py`
- Modify: `tests/test_skill_library.py`
- Modify: `tests/test_agentic_cli.py`

**Interfaces:**
- Consumes: Task 9 active immutable revisions, Policy capabilities and `local-skills` mapping; Task 8 rendering/exit conventions.
- Produces: `ManagedSkillMarker`, `SkillMaterializationPlan`, pure materialization planning/apply, and `skill validate|prepare|activate|sync|resolve` CLI commands.
- Preserves: Task 7 process-provenance boundaries and Task 8 diagnostic-only integration-plan Ruling.

- [ ] **Step 1: Write failing managed-marker and planning tests**

The exact machine-local marker is `.agentic-folders-managed.json`:

```json
{
  "version": 1,
  "manager": "agentic-folders",
  "skillId": "example-skill",
  "canonicalRevision": "20260822-0123456789ab",
  "treeDigest": "<64-lowercase-hex>",
  "previousManagedDigest": null
}
```

Use:

```python
@dataclass(frozen=True)
class ManagedSkillMarker:
    version: int
    manager: str
    skill_id: str
    canonical_revision: str
    tree_digest: str
    previous_managed_digest: str | None


@dataclass(frozen=True)
class SkillMaterializationPlan:
    skill_id: str
    revision_id: str
    tree_digest: str
    local_root_id: str
    target_name: str
    previous_managed_digest: str | None
    expected_target_fingerprint: str | None


def plan_skill_materialization(
    library_root: Path,
    *,
    skill_id: str,
    policy: WorkspacePolicy,
    machine_config: MachineConfig,
) -> SkillMaterializationPlan | OperationResult: ...

def apply_skill_materialization(
    plan: SkillMaterializationPlan,
    *,
    library_root: Path,
    machine_config: MachineConfig,
) -> OperationResult: ...
```

Planning is read-only. Reject inactive Policy, disabled install permission, Draft/retired/invalid/digest mismatch, missing or synchronized `local-skills`, unmanaged target, changed managed target, marker mismatch, path/link escape, and target collision. Idempotent same-digest installation returns ready/no-op.

- [ ] **Step 2: Implement strict managed marker and pure planning**

Load exact UTF-8 JSON with unknown-field rejection. Resolve `local-skills/<skill-id>` component-wise outside synchronized roots. A target is managed only when marker ID/revision/digest and the actual installed tree agree. Never repair or adopt an unmanaged directory automatically.

- [ ] **Step 3: Write failing local transaction and rollback tests**

Cover:

- sibling local staging copy of revision contents, not revision parent;
- exact modes/content plus new marker;
- revalidation of canonical revision and current managed target under local lock;
- old verified managed target moved to a unique recovery backup;
- stage installed, then tree/marker verified;
- operation-owned backup removed only after verification;
- injected failure before/after backup move, install move and verification;
- successful restoration of old verified target;
- preserved staging/backup with symbolic Root ID and basenames when restoration fails;
- concurrent canonical/target change;
- two machine configs sharing canonical source and using independent `local-skills` roots;
- no mutation of canonical source, unmanaged targets, another local Skill, or a native catalog outside the managed root.

- [ ] **Step 4: Implement safe managed materialization**

Use a persistent cooperative local lock, contained sibling staging/backup paths, final fingerprint verification, and no recursive deletion of unverified resources. Materialization grants no Script execution permission. Existing managed installation replacement is recoverable; unmanaged state always returns `SKILL_UNMANAGED_TARGET` byte-identical.

- [ ] **Step 5: Write failing Skill CLI surface tests**

Add exact commands:

```text
skill validate --skill-library PATH [--json]
skill prepare --skill-library PATH --skill-id ID --source-revision PATH --revision-date YYYY-MM-DD [--apply] [--json]
skill activate --skill-library PATH --skill-id ID --approval PATH --expected-metadata-sha256 SHA [--apply] [--json]
skill sync --skill-library PATH --policy PATH --machine-config PATH [--skill-id ID] [--apply] [--json]
skill resolve --skill-library PATH [--explicit VALUE] [--automatic-candidate-id ID ... --policy PATH] [--native-catalog-id ID ...] [--json]
```

The approval file contains the exact `SkillActivationApproval` record and is operator-provided after the review; its presence does not let the CLI infer or broaden approval.

Tests require:

- validate/resolve are always read-only; automatic candidates require a validated Policy whose effective `can_invoke_skills_implicitly` capability is true, while exact explicit ID/name resolution needs no Policy;
- prepare/activate/sync preview leaves all bytes/directories unchanged;
- `--apply` delegates exactly once to the already-tested boundary;
- missing approval fields, mismatched revision/digest/mode/script/active pointer, or missing configuration paths fail closed;
- sync applies only active verified revisions under effective Policy and never activates;
- optional Skill ID restricts, never broadens, the sync set;
- current-session canonical fallback is reported accurately;
- JSON is exactly one redacted object; human output contains no private absolute paths;
- exit 0 ready/completed, 1 blocked/invalid, 2 usage/configuration path;
- no run-script, research, watcher, Remote, deployment, publication, or authorization subcommand exists.

- [ ] **Step 6: Implement Skill CLI and public exports**

Reuse Task 8 parser/rendering/redaction helpers. Keep `skill prepare`, `skill activate`, and `skill sync` preview-first. Do not serialize private process provenance, infer review approval, execute Skill scripts, or update the native catalog in the current process.

- [ ] **Step 7: Run focused, CLI, and full regression suites**

Run:

```text
python -m unittest tests.test_skill_library tests.test_skill_cli tests.test_policy_v2 -v
python -m unittest tests.test_agentic_cli tests.test_cli -v
python -m unittest discover -s tests -v
python -m validator
git diff --check
```

Expected: PASS with only precise platform capability skips.

- [ ] **Step 8: Commit managed Skills and CLI**

```bash
git add agentic_folders/skills.py agentic_folders/cli.py agentic_folders/__init__.py tests/test_skill_library.py tests/test_skill_cli.py tests/test_agentic_cli.py
git commit -m "feat: materialize reviewed skills safely"
```

---

### Task 11: Registry, Policy, machine, task-state, Skill, Context, and Memory templates

**Files:**
- Modify: `templates/registry/workspaces.schema.json`
- Preserve: `templates/registry/workspaces.example.json` as V1
- Create: `templates/registry/workspaces-v2.example.json`
- Create: `templates/root/WORKSPACE_POLICY.json`
- Create: `templates/root/WORKSPACE_POLICY.schema.json`
- Create: `templates/local/machine.example.json`
- Create: `templates/local/machine.schema.json`
- Create: `templates/local/task-state.example.json`
- Create: `templates/local/task-state.schema.json`
- Create: `templates/local/managed-skill.example.json`
- Create: `templates/local/managed-skill.schema.json`
- Modify: `templates/root/AGENTS.md`
- Modify: `templates/root/CONTEXT.md`
- Modify: `templates/root/PROJECT_MEMORY.md`
- Modify: `templates/domain/CONTEXT.md`
- Modify: `templates/project/CODE_CONTEXT.md`
- Modify: `templates/project/NON_CODE_CONTEXT.md`
- Modify: `templates/project/AGENTS.md`
- Modify: `templates/project/PROJECT_MEMORY.md`
- Create: `templates/project/NON_CODE_PROJECT_MEMORY.md`
- Create: `templates/project/SKILL_LIBRARY_CONTEXT.md`
- Create: `templates/skills/skill.example.json`
- Create: `templates/skills/skill.schema.json`
- Create: `templates/skills/revision/SKILL.md`
- Create: `templates/skills/revision/references/sources.md`
- Create: `templates/skills/SKILL_REVIEW_REPORT.md`
- Modify: `tests/test_manifest.py`
- Modify: `tests/test_templates.py`

**Interfaces:**
- Consumes: the exact runtime field contracts from Tasks 2, 6, 9, and 10.
- Produces: public inactive Policy, portable Registry/Policy/machine/task/managed-Skill schemas and examples, full code/non-code/Skill operating templates, and standardized durable memory headings.

- [ ] **Step 1: Write failing schema parity tests**

Test that the combined Registry schema has exact `oneOf` V1/V2 roots, the original V1 example remains valid through semantic validation, the V2 example equals its Fictional Workspace counterpart later, and code/non-code/local-only branches match runtime allowed fields and enums. The V2 example has exactly one `skill-library` non-code system project and no individual Skill entries.

- [ ] **Step 2: Add failing Policy and local-schema tests**

Assert public Policy `active` is false, all optional recurring permissions including Skill Draft/install/invocation/scripts are false, activation approval is fixed true, and safety invariants are fixed to safe values. Machine example contains only declared placeholders and requires exactly five Root IDs including absolute `local-skills` outside sync and distinct from the other local roots. Task-state and managed-Skill schemas reject unknown fields and transcript/log fields. Registry, Policy, and Skill metadata examples pass runtime parsers directly. Machine, task-state, managed-Skill, and revision templates pass after tests substitute platform-specific temporary roots and content-derived fictional revision values.

- [ ] **Step 3: Implement strict schemas and examples**

Keep Draft 2020-12, `additionalProperties: false`, exact version constants, and shared definitions for portable paths and IDs. Do not add a JSON Schema runtime dependency; schema files document and test parity with Python semantics.

The exact managed marker includes `version`, `manager`, `skillId`, `canonicalRevision`, `treeDigest`, and `previousManagedDigest`. Skill metadata schema mirrors Task 9 exactly. `SKILL_REVIEW_REPORT.md` contains Skill ID, review revision/digest, current active revision, invocation mode, reviewed Script flag, sources, behavior tests, risks, planned activation, and the exact approval question.

- [ ] **Step 4: Write failing template operating-contract tests**

Assert:

- Root rules distinguish Capability, Policy, and Task Authorization;
- Root Router gives current-project precedence and consults Registry dynamically;
- Domain Router never auto-loads every project;
- Code Context includes resolve → fetch → isolate → edit → verify → review → approval → re-fetch → integrate → verify remote → cleanup;
- Non-Code Context includes sync-conflict check, ordinary task authorization, verification, and durable memory update;
- Repository rules prohibit work on Default Branch and pre-approval Remote mutation;
- code and non-code memory templates include every approved heading and exclude transcripts, temporary branches, and reasoning traces.
- durable Decision entries require Decision ID, date, status, decision, rationale, and repo-relative or public source references.
- Skill Library Context routes research/revision/activation tasks to one system project and never turns individual Skills into Registry projects;
- Skill templates express immutable revision layout, traceable source table, automatic versus explicit-only invocation, Draft isolation, review-gated activation, Script Task Authorization, and managed local copies;
- public Skill and Policy templates never pretend activation or Script-execution permission.

- [ ] **Step 5: Update templates with concise canonical links and variables**

Declare every template variable exactly once and use only declared variables. Keep long lifecycle prose in canonical docs and use short enforceable steps plus relative links in templates.

- [ ] **Step 6: Run template and manifest suites**

Run: `python -m unittest tests.test_manifest tests.test_templates tests.test_registry_v2 tests.test_policy_v2 tests.test_skill_library -v`

Expected: PASS.

- [ ] **Step 7: Commit schemas and templates**

```bash
git add templates tests/test_manifest.py tests/test_templates.py
git commit -m "feat: add v2 workspace templates and schemas"
```

---

### Task 12: Canonical daily operating, task lifecycle, and Skill Library documentation

**Files:**
- Create: `OPERATE_WITH_AI.md`
- Create: `docs/task-lifecycle.md`
- Create: `docs/code-project-workflow.md`
- Create: `docs/skill-library.md`
- Modify: `tests/test_documentation.py`

**Interfaces:**
- Consumes: the approved Spec and exact runtime/template terms.
- Produces: one daily canonical contract plus focused Task-state, Git, and Skill Library guides.

- [ ] **Step 1: Write failing ownership and lifecycle documentation tests**

Assert that:

- `IMPLEMENT_WITH_AI.md` owns installation/migration wording;
- `OPERATE_WITH_AI.md` owns all eight daily phases and links all three focused guides;
- exactly one canonical document defines each long lifecycle paragraph;
- the exact state sequence and side states appear in `docs/task-lifecycle.md`;
- `AWAITING_APPROVAL`, report fields, approval scope, invalidation rules, and final approval question are complete;
- the code guide contains identity, fetch-not-pull, dirty protection, branch naming, both integration modes, remote verification, and guarded cleanup;
- the Skill guide exclusively owns `project:skill-library`, immutable revisions, source evidence, Draft→Review→Activation, invocation precedence, Script boundaries, managed materialization, current-session fallback, multi-computer installation, retirement, and rollback;
- ordinary project operation may load an active Skill without switching scope, while Skill creation always resolves to the Skill Library project;
- no guide promises host capability or implicit Remote authorization.

- [ ] **Step 2: Run documentation tests and confirm missing-file failures**

Run: `python -m unittest tests.test_documentation -v`

Expected: FAIL for the four missing V2 documents.

- [ ] **Step 3: Write `OPERATE_WITH_AI.md` as the daily machine contract**

Use imperative ordered phases:

```text
1. Receive and resolve one scope
2. Use or create one project
3. Prepare non-code or code work
4. Work with selective context
5. Verify
6. Stop at the applicable approval gate
7. Re-check and integrate only after concrete approval
8. Verify remote state, clean safely, and report
```

Include exact `BLOCKED`, `CONFLICT`, `FAILED`, and `APPROVAL_INVALIDATED` stop behavior and no hidden cleanup.

- [ ] **Step 4: Write the focused task and Git guides**

Keep task-state semantics in `docs/task-lifecycle.md`. Keep command-oriented preparation, PR/Direct Merge, and cleanup in `docs/code-project-workflow.md`. Keep all durable Skill workflow semantics in `docs/skill-library.md`. `OPERATE_WITH_AI.md` names the routing/invocation step and links the canonical detail. Cross-link instead of duplicating paragraphs.

- [ ] **Step 5: Run documentation and Markdown tests**

Run: `python -m unittest tests.test_documentation tests.test_markdown -v`

Expected: PASS.

- [ ] **Step 6: Commit canonical operating docs**

```bash
git add OPERATE_WITH_AI.md docs/task-lifecycle.md docs/code-project-workflow.md docs/skill-library.md tests/test_documentation.py
git commit -m "docs: add daily operating and skill contracts"
```

---

### Task 13: Update installation, architecture, routing, security, and troubleshooting docs

**Files:**
- Modify: `README.md`
- Modify: `QUICKSTART.de.md`
- Modify: `IMPLEMENT_WITH_AI.md`
- Modify: `docs/architecture.md`
- Modify: `docs/implementation-guide.md`
- Modify: `docs/routing-and-context.md`
- Modify: `docs/multi-computer-workflow.md`
- Modify: `docs/migration-safety.md`
- Modify: `docs/security-boundaries.md`
- Modify: `docs/troubleshooting.md`
- Modify: `tests/test_documentation.py`

**Interfaces:**
- Consumes: canonical V2 operating docs; does not redefine their long contracts.
- Produces: complete human orientation and installation/migration guidance consistent with V2.

- [ ] **Step 1: Extend documentation-surface tests before prose changes**

Add exact assertions that README distinguishes install/use/non-code/code/new project/integration/Skill Library, Quickstart remains German and below its adjusted compactness threshold, implementation contract links rather than embeds daily/Skill flows, architecture retains four layers and three planes while adding synchronized Skill revisions and generated local copies, routing states the five-step precedence plus the single `skill-library` project scope, multi-computer docs exclude task-state and installed-Skill sync, migration is additive/reversible, security distinguishes the three authorization layers and Skill activation, and troubleshooting maps each stable Git/Skill error code to safe recovery.

- [ ] **Step 2: Run the new tests and record the expected failures**

Run: `python -m unittest tests.test_documentation -v`

Expected: FAIL on missing V2 sections and links.

- [ ] **Step 3: Update README and German Quickstart**

README leads with the daily contract and links installation separately. It introduces OneDrive-canonical reviewed Skills and generated local installations without duplicating `docs/skill-library.md`. `QUICKSTART.de.md` uses Swiss-compatible German spelling, summarizes OneDrive control-plane versus local Git/Skill data-plane behavior, and links canonical English detail.

- [ ] **Step 4: Narrow `IMPLEMENT_WITH_AI.md` to install/migrate/bootstrap**

Retain read-only discovery, proposal, approval, checkpoint, creation, reconciliation, verification, and handoff. Bootstrap includes the registered Skill Library project, fifth `local-skills` Root, inactive public Policy, and managed-native install location. Replace daily and Skill workflow duplication with direct relative links to `OPERATE_WITH_AI.md` and `docs/skill-library.md`.

- [ ] **Step 5: Update the seven focused guides**

Add only their owned V2 material:

- architecture: package boundary, Policy, five-root machine config, synchronized immutable Skill revisions versus generated managed copies, planes;
- implementation: instantiating V2 files/helpers, Skill Library project, local Skill root, and safe initial materialization;
- routing: precedence, current project, duplicates, selective relations, active Skill supplementation without scope switch;
- multi-computer: synchronized plane plus independent local clone/task/runtime/Skill mappings and same-approved-revision installation;
- migration: V1 adapter, candidate, explicit atomic promotion, additive Skill Library introduction, rollback without deleting unmanaged Skills;
- security: Capability/Policy/Task Authorization, revision-specific Skill activation, subordinate Skill instructions, and Script execution boundary;
- troubleshooting: stable Git/Skill error codes, dirty worktree, stale approval, Skill digest/pointer conflicts, unmanaged target, failed verification and recovery.

- [ ] **Step 6: Run docs, links, and content tests**

Run: `python -m unittest tests.test_documentation tests.test_markdown tests.test_content -v`

Expected: PASS.

- [ ] **Step 7: Commit consistent documentation**

```bash
git add README.md QUICKSTART.de.md IMPLEMENT_WITH_AI.md docs tests/test_documentation.py
git commit -m "docs: document agentic folders v2 workflows"
```

---

### Task 14: Expand the Fictional Workspace through scenarios A–J

**Files:**
- Create: `examples/fictional-workspace/WORKSPACE_POLICY.json`
- Create: `examples/fictional-workspace/SCENARIOS.md`
- Modify: `examples/fictional-workspace/AGENTS.md`
- Modify: `examples/fictional-workspace/CONTEXT.md`
- Modify: `examples/fictional-workspace/PROJECT_MEMORY.md`
- Modify: `examples/fictional-workspace/project-registry/workspaces.json`
- Modify: `examples/fictional-workspace/domains/example-labs/CONTEXT.md`
- Modify: `examples/fictional-workspace/domains/personal/CONTEXT.md`
- Modify: `examples/fictional-workspace/projects/field-notes/CONTEXT.md`
- Create: `examples/fictional-workspace/projects/field-notes/PROJECT_MEMORY.md`
- Create: `examples/fictional-workspace/projects/travel-notes/CONTEXT.md`
- Create: `examples/fictional-workspace/projects/travel-notes/PROJECT_MEMORY.md`
- Modify: `examples/fictional-workspace/project-registry/projects/sample-app/CONTEXT.md`
- Create: `examples/fictional-workspace/project-registry/projects/shared-api/CONTEXT.md`
- Create: `examples/fictional-workspace/project-registry/projects/pocket-tool/CONTEXT.md`
- Create: `examples/fictional-workspace/projects/skill-library/CONTEXT.md`
- Create: `examples/fictional-workspace/projects/skill-library/PROJECT_MEMORY.md`
- Create: `examples/fictional-workspace/projects/skill-library/skills/source-checking/skill.json`
- Create: `examples/fictional-workspace/projects/skill-library/skills/source-checking/revisions/<content-derived-revision-id>/SKILL.md`
- Create: `examples/fictional-workspace/projects/skill-library/skills/source-checking/revisions/<content-derived-revision-id>/references/sources.md`
- Create: `examples/fictional-workspace/projects/skill-library/skills/source-checking/SKILL_REVIEW_REPORT.md`
- Modify: `tests/test_fictional_workspace.py`

`<content-derived-revision-id>` is not an unfinished placeholder: the implementer writes the two exact fixture files, computes their Task-9 canonical fingerprint, names the committed directory with the resulting `YYYYMMDD-12HEX` value, and writes that same exact value into `skill.json` and the review report before staging the commit.

**Interfaces:**
- Consumes: V2 Registry/Policy/templates and canonical scenario semantics.
- Produces: one internally consistent synchronized V2 workspace without active Git metadata or real external identity.

- [ ] **Step 1: Write failing V2 fixture and scenario coverage tests**

Assert that the Fictional Registry is semantically equal to `workspaces-v2.example.json`, its active Policy is explicitly labelled simulated, every context exists, every relation resolves, no unrelated project is loaded by a scenario, and headings A through J each contain request, resolution, permitted action, stop state, and preserved resources.

- [ ] **Step 2: Add failing path, identity, and no-Git assertions**

Assert every path is fictional and relative, Repository identities use `.invalid`, no machine path or secret appears, no `.git` exists below the example, code contexts use symbolic local roots, `local-only` scenario G has no Remote identity, and the Skill fixture has valid metadata/frontmatter/sources/content-derived revision digest without a managed local marker.

- [ ] **Step 3: Build the V2 Fictional Registry and routers**

Use exactly six projects: Sample App and Shared API as registered code projects, Field Notes and Travel Notes as ordinary synchronized non-code projects, Pocket Tool as a `local-only` code project, and Skill Library as the single synchronized non-code system project. Sample App declares `dependsOn: ["shared-api"]` and `relatedTo: ["field-notes"]`. No individual Skill appears in Registry projects. Scenario B creates Travel Notes. Scenario E uses a semantic request that plausibly matches Field Notes and Travel Notes but matches neither exact alias, so it asks one question and creates nothing. Pocket Tool supplies scenario G. No scenario loads a relation unless its concrete interface or routing purpose requires it.

- [ ] **Step 4: Write scenario guide A–J**

Each scenario shows before-state facts, exact resolution step, selected project, Policy decision, filesystem/Git/Skill action boundary, verification, resulting lifecycle state, and actions deliberately not performed. Scenario D stops short of a real provider call and documents simulated evidence.

Scenario H routes an explicit research request to `project:skill-library`, records fictional authoritative sources, prepares a valid immutable `source-checking` review revision, runs a documented behavior test, reaches `AWAITING_APPROVAL`, and changes neither active pointer nor local installation.

Scenario I applies exact revision approval, activates the reviewed pointer, demonstrates explicit/automatic resolution, materializes the same digest into two independent symbolic `local-skills` roots without a second activation approval, preserves unmanaged targets, and records safe rollback evidence.

Scenario J keeps a useful one-off fact in the selected ordinary Project Memory and creates no Skill Draft or scope switch.

- [ ] **Step 5: Update fictional memories with durable facts only**

Use approved headings. Record architecture and decisions, not a synthetic task log. Do not add transient branch inventories to Project Memory.

- [ ] **Step 6: Run Fictional Workspace, Registry, Policy, and content tests**

Run: `python -m unittest tests.test_fictional_workspace tests.test_registry_v2 tests.test_policy_v2 tests.test_skill_library tests.test_content -v`

Expected: PASS.

- [ ] **Step 7: Commit the end-to-end example**

```bash
git add examples/fictional-workspace tests/test_fictional_workspace.py
git commit -m "docs: demonstrate v2 end-to-end scenarios"
```

---

### Task 15: Repository validator, required surface, security scans, and CI contract

**Files:**
- Modify: `validator/manifest.py`
- Modify: `validator/content.py`
- Modify: `validator/repository.py`
- Modify: `tests/test_content.py`
- Modify: `tests/test_repository.py`
- Modify: `tests/test_public_metadata.py`
- Modify: `tests/test_workflow.py`
- Modify: `.github/workflows/validate.yml` only if needed to retain the exact full-suite commands

**Interfaces:**
- Consumes: every V2 required file and shared Registry/Policy/Skill validation from Tasks 2, 9, and 10.
- Produces: one offline read-only repository validation result and unchanged command `python -m validator`.

- [ ] **Step 1: Write failing required-surface tests**

Add every new canonical document, Skill template/schema, deterministic package module, test surface, and Fictional Workspace Skill file to the expected required-file set. Assert the repository validator reports each missing file independently and validates V1/V2 Registries, public/Fictional Policies, machine/managed markers, and canonical Skill metadata/revisions through the shared runtime contracts.

- [ ] **Step 2: Implement required files and additional document validators**

Extend `REQUIRED_FILES` and Registry/Policy/Skill input lists. Reuse shared validation and convert issues to redacted `Finding` records; do not implement a second Skill parser. Keep repository validation read-only and deterministically sorted.

- [ ] **Step 3: Add security-regression tests**

Generate temporary fixtures proving detection of:

- nested `.git` under a simulated sync root;
- credential-bearing Repository URLs;
- private Windows/POSIX user paths in public files;
- secret values in JSON and Markdown;
- active public Policy pretending automatic Remote authorization;
- Policy allowing force operations;
- task-state transcript/log fields in synchronized templates;
- Draft pretending to be active, revision digest mismatch, activation pointer mismatch, and unmanaged marker leakage into synchronized Skill source;
- Secrets, private project paths, transcripts, unfinished scaffold content, broken links, or escaping resources under Skill revisions;
- unsafe text-based Skill scripts using `.sh`, `.ps1`, `.bat`, or `.cmd` to bypass controlled-content scanning;
- broken links and unlisted placeholder variables.

Diagnostics must not reproduce matched values.

- [ ] **Step 4: Confirm CI stays read-only and runs all discovered tests**

The existing `python -m unittest discover -s tests -v` command automatically includes new suites. Keep Python 3.11 on Ubuntu and Windows, read-only permissions, no secrets, and `python -m validator`. Modify the workflow only if an assertion proves the existing file does not meet this contract.

- [ ] **Step 5: Run repository, metadata, workflow, and CLI tests**

Run: `python -m unittest tests.test_repository tests.test_content tests.test_public_metadata tests.test_workflow tests.test_cli tests.test_agentic_cli tests.test_skill_cli -v`

Expected: PASS.

- [ ] **Step 6: Run the repository validator**

Run: `python -m validator`

Expected: `Agentic Folders validation passed.` and exit code 0.

- [ ] **Step 7: Commit validation coverage**

```bash
git add validator tests/test_content.py tests/test_repository.py tests/test_public_metadata.py tests/test_workflow.py .github/workflows/validate.yml
git commit -m "test: validate the complete v2 product surface"
```

If `.github/workflows/validate.yml` is byte-identical, omit it from `git add`.

---

### Task 16: Durable Project Memory and complete release-candidate verification

**Files:**
- Modify: `PROJECT_MEMORY.md`
- Modify: no other file unless a verification failure identifies a specific defect covered by an earlier task.

**Interfaces:**
- Consumes: the complete implemented tree and actual verification evidence.
- Produces: durable verified V2 project memory and the local `AWAITING_APPROVAL` release candidate.

- [ ] **Step 1: Run the complete test suite from a clean task worktree**

Run: `python -m unittest discover -s tests -v`

Expected: all tests PASS; only exact missing-Git, denied-symlink, or unavailable platform security capability skips permitted by the Spec are acceptable and must be copied accurately into the review report. Explicitly report `test_skill_library`, `test_skill_cli`, and the two-computer managed-installation result.

- [ ] **Step 2: Run the complete repository validator**

Run: `python -m validator`

Expected: `Agentic Folders validation passed.` and exit code 0.

- [ ] **Step 3: Run diff and repository-state checks**

Run:

```text
git diff --check origin/main...HEAD
git status --short --branch
git diff --stat origin/main...HEAD
git diff --name-status origin/main...HEAD
```

Expected: no whitespace errors; only intended V2 files; no untracked generated files, Secrets, private machine paths, synchronized `.git` directories, managed-install markers in canonical revisions, or unreviewed active Skill pointers.

- [ ] **Step 4: Review every changed file and public artifact**

Inspect the complete `origin/main...HEAD` diff. Cross-check every acceptance criterion in the Spec against at least one implementation, test, template, or canonical document. Confirm Registry runtime/schema/example parity, Policy runtime/schema/example parity, five-root machine parity, exact `skill-library` Registry entry, Skill metadata/schema/template parity, revision digest validation, managed-marker parity, scenarios H–J, and Required-Surface coverage.

- [ ] **Step 5: Update `PROJECT_MEMORY.md` with verified durable V2 facts**

Update, rather than append duplicates to, Last Verified, Current State, Architecture and Key Paths, Commands and Verification, Decisions, Dependencies, Known Pitfalls, Open Issues and Risks, and Recent Material Changes. Record the verified single Skill Library project, immutable native revisions, approval boundary, fifth local Root, managed-only materialization/rollback, two-computer behavior, and exact Skill/full-suite results. Do not record temporary paths, branch inventories, chat history, or unverified Skill behavior.

- [ ] **Step 6: Re-run memory-sensitive validation**

Run:

```text
python -m unittest tests.test_repository tests.test_documentation tests.test_public_metadata tests.test_skill_library tests.test_skill_cli -v
python -m validator
git diff --check
```

Expected: PASS and validator exit code 0.

- [ ] **Step 7: Commit final verified memory**

```bash
git add PROJECT_MEMORY.md
git commit -m "docs: record verified agentic folders v2 state"
```

- [ ] **Step 8: Freeze local review evidence and stop**

Record:

- Project and Repository identity;
- branch `codex/20260820-agentic-folders-v2`;
- basis commit `af342541f43206ceca48f633865515399a1710e2`;
- final task commit and tree SHA;
- changed files and diff statistics;
- exact test and validator results;
- skipped or unavailable checks;
- Skill Library active/draft revision evidence, multi-computer managed-install result, and Script tests;
- risks, limitations, rollback, and planned `pull_request` integration actions.

Transition to `AWAITING_APPROVAL`. Do not push, create a pull request, merge, deploy, release, publish, delete a Remote branch, or clean the task worktree. End the review report with:

```text
Freigabe zum Integrieren von Agentic Folders v2 nach main?
```
