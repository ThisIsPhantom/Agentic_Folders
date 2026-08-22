from __future__ import annotations

from contextlib import ExitStack
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import validator.repository as repository_module
from validator.content import is_contained_plain_path, validate_content
from validator.findings import Finding
from validator.repository import REQUIRED_FILES, validate_repository


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_REQUIRED_FILES = (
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


class RepositoryValidationTests(unittest.TestCase):
    def assert_values_redacted(
        self, findings, *rejected_values: str
    ) -> None:
        for finding in findings:
            for surface in (finding.path, finding.message, finding.render()):
                for value in rejected_values:
                    with self.subTest(code=finding.code, value=value, surface=surface):
                        self.assertNotIn(value, surface)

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
            ), patch(
                "validator.repository.validate_policy_file", return_value=[]
            ), patch(
                "validator.repository.validate_machine_template_file", return_value=[]
            ), patch(
                "validator.repository.validate_managed_skill_marker_template_file",
                return_value=[],
            ), patch(
                "validator.repository.validate_skill_metadata_file", return_value=[]
            ), patch(
                "validator.repository.validate_skill_library_path", return_value=[]
            ), patch(
                "validator.repository.validate_no_runtime_history_file", return_value=[]
            ), patch(
                "validator.repository.validate_json_template_pair", return_value=[]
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

    def test_aggregates_every_shared_structured_document_validator(self) -> None:
        expected = {
            "validate_manifest_file": Finding("REGISTRY", "registry.json", "registry"),
            "validate_policy_file": Finding("POLICY", "policy.json", "policy"),
            "validate_machine_template_file": Finding("MACHINE", "machine.json", "machine"),
            "validate_managed_skill_marker_template_file": Finding(
                "MARKER", "marker.json", "marker"
            ),
            "validate_skill_metadata_file": Finding(
                "SKILL_METADATA", "skill.json", "metadata"
            ),
            "validate_skill_library_path": Finding(
                "SKILL_LIBRARY", "skills", "library"
            ),
            "validate_no_runtime_history_file": Finding(
                "RUNTIME_HISTORY", "state.json", "history"
            ),
            "validate_json_template_pair": Finding(
                "TEMPLATE_PAIR", "example.json", "variables"
            ),
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in REQUIRED_FILES:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}", encoding="utf-8")
            with ExitStack() as stack:
                stack.enter_context(
                    patch("validator.repository.validate_content", return_value=[])
                )
                stack.enter_context(
                    patch("validator.repository.validate_markdown_links", return_value=[])
                )
                mocks = {
                    name: stack.enter_context(
                        patch(
                            f"validator.repository.{name}",
                            return_value=[finding],
                        )
                    )
                    for name, finding in expected.items()
                }
                findings = validate_repository(root)

        self.assertEqual(set(expected.values()), set(findings))
        for name, mocked in mocks.items():
            with self.subTest(validator=name):
                self.assertGreater(mocked.call_count, 0)

    def test_structured_validators_never_follow_a_required_file_symlink(self) -> None:
        linked_relative = "templates/registry/workspaces-v2.example.json"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repository"
            outside = Path(directory) / "outside.json"
            root.mkdir()
            outside.write_text('{"outside": true}\n', encoding="utf-8")
            for relative in REQUIRED_FILES:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}", encoding="utf-8")
            linked = root / linked_relative
            linked.unlink()
            try:
                os.symlink(outside, linked)
            except OSError as error:
                self.skipTest(f"file symlink creation unavailable: {error}")

            with patch(
                "validator.repository.validate_content", return_value=[]
            ), patch(
                "validator.repository.validate_markdown_links", return_value=[]
            ), patch(
                "validator.repository.validate_manifest_file", return_value=[]
            ) as manifest:
                findings = validate_repository(root)

        self.assertIn(
            Finding(
                "REPO_REQUIRED_FILE",
                linked_relative,
                "required repository file is missing",
            ),
            findings,
        )
        self.assertEqual(2, manifest.call_count)
        self.assertNotIn(
            linked,
            [call.args[0] for call in manifest.call_args_list],
        )

    def test_componentwise_containment_accepts_only_plain_contained_targets(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repository"
            sibling = base / "repository-prefix-sibling"
            inside = root / "nested"
            root.mkdir()
            sibling.mkdir()
            inside.mkdir()
            plain_file = inside / "document.json"
            plain_file.write_text("{}\n", encoding="utf-8")
            sibling_file = sibling / "outside.json"
            sibling_file.write_text("{}\n", encoding="utf-8")

            self.assertTrue(
                is_contained_plain_path(root, plain_file, expected="file")
            )
            self.assertTrue(
                is_contained_plain_path(root, inside, expected="directory")
            )
            self.assertFalse(
                is_contained_plain_path(root, sibling_file, expected="file")
            )
            self.assertFalse(
                is_contained_plain_path(root, plain_file, expected="directory")
            )

    def test_required_containment_oserror_is_a_redacted_finding(self) -> None:
        secret = "syn" + "thetic-containment-error-" + "O" * 24
        target_relative = "templates/registry/workspaces-v2.example.json"
        structured_validators = (
            "validate_manifest_file",
            "validate_policy_file",
            "validate_machine_template_file",
            "validate_managed_skill_marker_template_file",
            "validate_skill_metadata_file",
            "validate_skill_library_path",
            "validate_no_runtime_history_file",
            "validate_json_template_pair",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in REQUIRED_FILES:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}", encoding="utf-8")
            target = root / target_relative
            original = repository_module.is_contained_plain_path

            def failing_containment(root_path, candidate, *, expected):
                if candidate == target:
                    raise OSError(secret)
                return original(root_path, candidate, expected=expected)

            with ExitStack() as stack:
                stack.enter_context(
                    patch("validator.repository.validate_content", return_value=[])
                )
                stack.enter_context(
                    patch("validator.repository.validate_markdown_links", return_value=[])
                )
                for name in structured_validators:
                    stack.enter_context(
                        patch(f"validator.repository.{name}", return_value=[])
                    )
                stack.enter_context(
                    patch(
                        "validator.repository.is_contained_plain_path",
                        side_effect=failing_containment,
                    )
                )
                findings = validate_repository(root)

        self.assertIn(
            ("REPO_PATH_IO", target_relative),
            {(finding.code, finding.path) for finding in findings},
        )
        self.assert_values_redacted(findings, secret)

    def test_componentwise_containment_rejects_final_and_ancestor_links(
        self,
    ) -> None:
        secret = "gh" + "p_" + "L" * 36
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repository"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            outside_file = outside / "private.json"
            outside_file.write_text(secret, encoding="utf-8")
            inside_target = root / "inside-target"
            inside_target.mkdir()
            (inside_target / "document.json").write_text("{}\n", encoding="utf-8")
            final_link = root / "final.json"
            inside_link = root / "inside-link"
            outside_link = root / "outside-link"
            try:
                os.symlink(outside_file, final_link)
                os.symlink(inside_target, inside_link, target_is_directory=True)
                os.symlink(outside, outside_link, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"symlink creation unavailable: {error}")

            self.assertFalse(
                is_contained_plain_path(root, final_link, expected="file")
            )
            self.assertFalse(
                is_contained_plain_path(
                    root, inside_link / "document.json", expected="file"
                )
            )
            self.assertFalse(
                is_contained_plain_path(
                    root, outside_link / "private.json", expected="file"
                )
            )
            findings = validate_content(root)

        self.assertNotIn("CONTENT_SECRET", {finding.code for finding in findings})
        self.assert_values_redacted(findings, secret)

    @unittest.skipUnless(os.name == "nt", "Windows junction fixture")
    def test_componentwise_containment_rejects_inside_and_outside_junctions(
        self,
    ) -> None:
        secret = "gh" + "p_" + "M" * 36
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repository"
            outside = base / "outside"
            inside_target = root / "inside-target"
            root.mkdir()
            outside.mkdir()
            inside_target.mkdir()
            (outside / "private.txt").write_text(secret, encoding="utf-8")
            junctions = (
                (root / "inside-junction", inside_target),
                (root / ".git", outside),
            )
            for link, target in junctions:
                completed = subprocess.run(
                    ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if completed.returncode != 0:
                    detail = completed.stderr.strip() or completed.stdout.strip()
                    self.skipTest(f"junction creation unavailable: {detail}")

            for link, _target in junctions:
                with self.subTest(link=link.name):
                    self.assertFalse(
                        is_contained_plain_path(root, link, expected="directory")
                    )
            findings = validate_content(root, allow_root_git=True)

        link_findings = [
            finding for finding in findings if finding.code == "CONTENT_SYMLINK"
        ]
        self.assertEqual(1, len(link_findings))
        self.assertIn("CONTENT_GIT_DIR", {finding.code for finding in findings})
        self.assert_values_redacted(findings, secret)


if __name__ == "__main__":
    unittest.main()
