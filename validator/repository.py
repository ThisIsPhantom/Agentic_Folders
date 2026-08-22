from __future__ import annotations

from pathlib import Path

from .content import is_contained_plain_path, validate_content
from .findings import Finding
from .manifest import (
    validate_json_template_pair,
    validate_machine_template_file,
    validate_managed_skill_marker_template_file,
    validate_manifest_file,
    validate_no_runtime_history_file,
    validate_policy_file,
    validate_skill_library_path,
    validate_skill_metadata_file,
)
from .markdown import validate_markdown_links


REQUIRED_FILES = (
    ".github/workflows/validate.yml",
    "README.md",
    "QUICKSTART.de.md",
    "IMPLEMENT_WITH_AI.md",
    "OPERATE_WITH_AI.md",
    "AGENTS.md",
    "PROJECT_MEMORY.md",
    "LICENSE",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "agentic_folders/__init__.py",
    "agentic_folders/__main__.py",
    "agentic_folders/cli.py",
    "agentic_folders/git_preflight.py",
    "agentic_folders/jsonio.py",
    "agentic_folders/locks.py",
    "agentic_folders/models.py",
    "agentic_folders/policy.py",
    "agentic_folders/projects.py",
    "agentic_folders/registry.py",
    "agentic_folders/skills.py",
    "agentic_folders/tasks.py",
    "docs/architecture.md",
    "docs/code-project-workflow.md",
    "docs/implementation-guide.md",
    "docs/routing-and-context.md",
    "docs/multi-computer-workflow.md",
    "docs/migration-safety.md",
    "docs/security-boundaries.md",
    "docs/skill-library.md",
    "docs/superpowers/plans/2026-08-20-agentic-folders-v2.md",
    "docs/superpowers/specs/2026-08-20-agentic-folders-v2-design.md",
    "docs/task-lifecycle.md",
    "docs/troubleshooting.md",
    "templates/root/AGENTS.md",
    "templates/root/CONTEXT.md",
    "templates/root/PROJECT_MEMORY.md",
    "templates/root/WORKSPACE_POLICY.json",
    "templates/root/WORKSPACE_POLICY.schema.json",
    "templates/domain/CONTEXT.md",
    "templates/project/CODE_CONTEXT.md",
    "templates/project/NON_CODE_CONTEXT.md",
    "templates/project/AGENTS.md",
    "templates/project/PROJECT_MEMORY.md",
    "templates/project/NON_CODE_PROJECT_MEMORY.md",
    "templates/project/SKILL_LIBRARY_CONTEXT.md",
    "templates/local/machine.example.json",
    "templates/local/machine.schema.json",
    "templates/local/managed-skill.example.json",
    "templates/local/managed-skill.schema.json",
    "templates/local/task-state.example.json",
    "templates/local/task-state.schema.json",
    "templates/registry/workspaces.example.json",
    "templates/registry/workspaces-v2.example.json",
    "templates/registry/workspaces.schema.json",
    "templates/skills/SKILL_REVIEW_REPORT.md",
    "templates/skills/revision/SKILL.md",
    "templates/skills/revision/references/sources.md",
    "templates/skills/skill.example.json",
    "templates/skills/skill.schema.json",
    "examples/fictional-workspace/AGENTS.md",
    "examples/fictional-workspace/CONTEXT.md",
    "examples/fictional-workspace/PROJECT_MEMORY.md",
    "examples/fictional-workspace/SCENARIOS.md",
    "examples/fictional-workspace/WORKSPACE_POLICY.json",
    "examples/fictional-workspace/domains/example-labs/CONTEXT.md",
    "examples/fictional-workspace/domains/personal/CONTEXT.md",
    "examples/fictional-workspace/project-registry/projects/pocket-tool/CONTEXT.md",
    "examples/fictional-workspace/projects/field-notes/CONTEXT.md",
    "examples/fictional-workspace/projects/field-notes/PROJECT_MEMORY.md",
    "examples/fictional-workspace/project-registry/projects/sample-app/CONTEXT.md",
    "examples/fictional-workspace/project-registry/projects/shared-api/CONTEXT.md",
    "examples/fictional-workspace/project-registry/workspaces.json",
    "examples/fictional-workspace/projects/skill-library/CONTEXT.md",
    "examples/fictional-workspace/projects/skill-library/PROJECT_MEMORY.md",
    "examples/fictional-workspace/projects/skill-library/reviews/source-checking/20260822-42efce256102.md",
    "examples/fictional-workspace/projects/skill-library/skills/source-checking/skill.json",
    "examples/fictional-workspace/projects/skill-library/skills/source-checking/revisions/20260822-42efce256102/SKILL.md",
    "examples/fictional-workspace/projects/skill-library/skills/source-checking/revisions/20260822-42efce256102/references/sources.md",
    "examples/fictional-workspace/projects/travel-notes/CONTEXT.md",
    "examples/fictional-workspace/projects/travel-notes/PROJECT_MEMORY.md",
    "tests/test_agentic_cli.py",
    "tests/test_agentic_models.py",
    "tests/test_git_lifecycle_v2.py",
    "tests/test_policy_v2.py",
    "tests/test_project_creation.py",
    "tests/test_registry_v2.py",
    "tests/test_security_boundaries.py",
    "tests/test_skill_cli.py",
    "tests/test_skill_library.py",
    "tests/test_task_lifecycle.py",
)

_MANIFESTS = (
    "templates/registry/workspaces.example.json",
    "templates/registry/workspaces-v2.example.json",
    "examples/fictional-workspace/project-registry/workspaces.json",
)
_POLICIES = (
    ("templates/root/WORKSPACE_POLICY.json", True),
    ("examples/fictional-workspace/WORKSPACE_POLICY.json", False),
)
_MACHINE_TEMPLATES = ("templates/local/machine.example.json",)
_MANAGED_SKILL_MARKER_TEMPLATES = (
    "templates/local/managed-skill.example.json",
)
_SKILL_METADATA_FILES = (
    "templates/skills/skill.example.json",
    "examples/fictional-workspace/projects/skill-library/skills/source-checking/skill.json",
)
_SKILL_LIBRARIES = (
    "examples/fictional-workspace/projects/skill-library/skills",
)
_NO_RUNTIME_HISTORY_FILES = (
    "templates/local/task-state.example.json",
    "templates/local/task-state.schema.json",
)
_JSON_TEMPLATE_PAIRS = (
    (
        "templates/local/machine.example.json",
        "templates/local/machine.schema.json",
    ),
    (
        "templates/local/task-state.example.json",
        "templates/local/task-state.schema.json",
    ),
    (
        "templates/local/managed-skill.example.json",
        "templates/local/managed-skill.schema.json",
    ),
    (
        "templates/root/WORKSPACE_POLICY.json",
        "templates/root/WORKSPACE_POLICY.schema.json",
    ),
    (
        "templates/skills/skill.example.json",
        "templates/skills/skill.schema.json",
    ),
)


def _contained(
    findings: set[Finding],
    root: Path,
    candidate: Path,
    *,
    expected: str,
    relative: str,
) -> bool:
    try:
        return is_contained_plain_path(root, candidate, expected=expected)
    except (OSError, RuntimeError, ValueError):
        findings.add(
            Finding(
                "REPO_PATH_IO",
                relative,
                "repository path could not be inspected safely",
            )
        )
        return False


def validate_repository(root: Path) -> list[Finding]:
    findings: set[Finding] = set()
    for relative in REQUIRED_FILES:
        if not _contained(
            findings,
            root,
            root / relative,
            expected="file",
            relative=relative,
        ):
            findings.add(
                Finding(
                    "REPO_REQUIRED_FILE",
                    relative,
                    "required repository file is missing",
                )
            )

    root_is_plain = _contained(
        findings, root, root, expected="directory", relative="."
    )
    findings.update(validate_content(root, allow_root_git=True))
    if root_is_plain:
        findings.update(validate_markdown_links(root))
    for relative in _MANIFESTS:
        path = root / relative
        if _contained(
            findings, root, path, expected="file", relative=relative
        ):
            findings.update(validate_manifest_file(path, source=relative))
    for relative, require_inactive in _POLICIES:
        path = root / relative
        if _contained(
            findings, root, path, expected="file", relative=relative
        ):
            findings.update(
                validate_policy_file(
                    path,
                    source=relative,
                    require_inactive=require_inactive,
                )
            )
    for relative in _MACHINE_TEMPLATES:
        path = root / relative
        if _contained(
            findings, root, path, expected="file", relative=relative
        ):
            findings.update(validate_machine_template_file(path, source=relative))
    for relative in _MANAGED_SKILL_MARKER_TEMPLATES:
        path = root / relative
        if _contained(
            findings, root, path, expected="file", relative=relative
        ):
            findings.update(
                validate_managed_skill_marker_template_file(path, source=relative)
            )
    for relative in _SKILL_METADATA_FILES:
        path = root / relative
        if _contained(
            findings, root, path, expected="file", relative=relative
        ):
            findings.update(validate_skill_metadata_file(path, source=relative))
    for relative in _SKILL_LIBRARIES:
        path = root / relative
        if _contained(
            findings, root, path, expected="directory", relative=relative
        ):
            findings.update(validate_skill_library_path(path, source=relative))
    for relative in _NO_RUNTIME_HISTORY_FILES:
        path = root / relative
        if _contained(
            findings, root, path, expected="file", relative=relative
        ):
            findings.update(validate_no_runtime_history_file(path, source=relative))
    for example_relative, schema_relative in _JSON_TEMPLATE_PAIRS:
        example = root / example_relative
        schema = root / schema_relative
        example_is_plain = _contained(
            findings,
            root,
            example,
            expected="file",
            relative=example_relative,
        )
        schema_is_plain = _contained(
            findings,
            root,
            schema,
            expected="file",
            relative=schema_relative,
        )
        if example_is_plain and schema_is_plain:
            findings.update(
                validate_json_template_pair(
                    example,
                    schema,
                    example_source=example_relative,
                    schema_source=schema_relative,
                )
            )

    return sorted(findings, key=lambda finding: (finding.path, finding.code, finding.message))
