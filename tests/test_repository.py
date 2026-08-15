from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from validator.findings import Finding
from validator.repository import REQUIRED_FILES, validate_repository


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_REQUIRED_FILES = (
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


class RepositoryValidationTests(unittest.TestCase):
    def test_project_memory_records_workflow_as_a_final_required_file(self) -> None:
        text = (ROOT / "PROJECT_MEMORY.md").read_text(encoding="utf-8")
        self.assertIn(
            "The final required-file contract includes "
            "`.github/workflows/validate.yml`.",
            text,
        )
        self.assertNotIn("exclude the Task 6 workflow", text)

    def test_required_files_cover_complete_public_product_surface(self) -> None:
        self.assertEqual(EXPECTED_REQUIRED_FILES, REQUIRED_FILES)
        self.assertIn(".github/workflows/validate.yml", REQUIRED_FILES)

    def test_reports_every_missing_required_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("validator.repository.validate_content", return_value=[]), patch(
                "validator.repository.validate_markdown_links", return_value=[]
            ), patch(
                "validator.repository.validate_manifest_file", return_value=[]
            ) as manifest:
                findings = validate_repository(root)

        self.assertEqual(
            sorted(EXPECTED_REQUIRED_FILES),
            [finding.path for finding in findings],
        )
        self.assertEqual(
            {"REPO_REQUIRED_FILE"},
            {finding.code for finding in findings},
        )
        manifest.assert_not_called()

    def test_aggregates_deduplicates_and_sorts_findings_by_path_code_message(
        self,
    ) -> None:
        duplicate = Finding("Z_CODE", "z.md", "same")
        content_findings = [
            duplicate,
            Finding("B_CODE", "a.md", "second"),
        ]
        link_findings = [
            duplicate,
            Finding("A_CODE", "a.md", "first"),
        ]
        manifest_finding = Finding("M_CODE", "m.json", "manifest")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in REQUIRED_FILES:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}", encoding="utf-8")
            with patch(
                "validator.repository.validate_content",
                return_value=content_findings,
            ), patch(
                "validator.repository.validate_markdown_links",
                return_value=link_findings,
            ), patch(
                "validator.repository.validate_manifest_file",
                return_value=[manifest_finding],
            ):
                findings = validate_repository(root)

        self.assertEqual(
            [
                Finding("A_CODE", "a.md", "first"),
                Finding("B_CODE", "a.md", "second"),
                manifest_finding,
                duplicate,
            ],
            findings,
        )


if __name__ == "__main__":
    unittest.main()
