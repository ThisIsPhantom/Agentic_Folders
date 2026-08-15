from __future__ import annotations

from pathlib import Path

from .content import validate_content
from .findings import Finding
from .manifest import validate_manifest_file
from .markdown import validate_markdown_links


REQUIRED_FILES = (
    ".github/workflows/validate.yml",
    "README.md",
    "QUICKSTART.de.md",
    "IMPLEMENT_WITH_AI.md",
    "AGENTS.md",
    "PROJECT_MEMORY.md",
    "LICENSE",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "docs/architecture.md",
    "docs/implementation-guide.md",
    "docs/routing-and-context.md",
    "docs/multi-computer-workflow.md",
    "docs/migration-safety.md",
    "docs/security-boundaries.md",
    "docs/troubleshooting.md",
    "templates/root/AGENTS.md",
    "templates/root/CONTEXT.md",
    "templates/root/PROJECT_MEMORY.md",
    "templates/domain/CONTEXT.md",
    "templates/project/CODE_CONTEXT.md",
    "templates/project/NON_CODE_CONTEXT.md",
    "templates/project/AGENTS.md",
    "templates/project/PROJECT_MEMORY.md",
    "templates/registry/workspaces.example.json",
    "templates/registry/workspaces.schema.json",
    "examples/fictional-workspace/AGENTS.md",
    "examples/fictional-workspace/CONTEXT.md",
    "examples/fictional-workspace/PROJECT_MEMORY.md",
    "examples/fictional-workspace/domains/example-labs/CONTEXT.md",
    "examples/fictional-workspace/domains/personal/CONTEXT.md",
    "examples/fictional-workspace/projects/field-notes/CONTEXT.md",
    "examples/fictional-workspace/project-registry/projects/sample-app/CONTEXT.md",
    "examples/fictional-workspace/project-registry/workspaces.json",
)

_MANIFESTS = (
    "templates/registry/workspaces.example.json",
    "examples/fictional-workspace/project-registry/workspaces.json",
)


def validate_repository(root: Path) -> list[Finding]:
    findings: set[Finding] = set()
    for relative in REQUIRED_FILES:
        if not (root / relative).is_file():
            findings.add(
                Finding(
                    "REPO_REQUIRED_FILE",
                    relative,
                    "required repository file is missing",
                )
            )

    findings.update(validate_content(root))
    findings.update(validate_markdown_links(root))
    for relative in _MANIFESTS:
        path = root / relative
        if path.is_file():
            findings.update(validate_manifest_file(path))

    return sorted(findings, key=lambda finding: (finding.path, finding.code, finding.message))
