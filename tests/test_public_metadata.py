from __future__ import annotations

import copy
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from validator.manifest import (
    validate_json_template_pair,
    validate_machine_template_file,
    validate_managed_skill_marker_template_file,
    validate_manifest_data,
    validate_manifest_file,
    validate_no_runtime_history_file,
    validate_policy_file,
    validate_skill_library_path,
    validate_skill_metadata_file,
)


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_POLICY = ROOT / "templates" / "root" / "WORKSPACE_POLICY.json"
FICTIONAL_POLICY = ROOT / "examples" / "fictional-workspace" / "WORKSPACE_POLICY.json"
MACHINE_EXAMPLE = ROOT / "templates" / "local" / "machine.example.json"
MACHINE_SCHEMA = ROOT / "templates" / "local" / "machine.schema.json"
MANAGED_EXAMPLE = ROOT / "templates" / "local" / "managed-skill.example.json"
TASK_EXAMPLE = ROOT / "templates" / "local" / "task-state.example.json"
SKILL_EXAMPLE = ROOT / "templates" / "skills" / "skill.example.json"
FICTIONAL_SKILL = (
    ROOT
    / "examples"
    / "fictional-workspace"
    / "projects"
    / "skill-library"
    / "skills"
    / "source-checking"
    / "skill.json"
)
FICTIONAL_LIBRARY = FICTIONAL_SKILL.parents[1]


class PublicMetadataTests(unittest.TestCase):
    def assert_values_redacted(
        self, findings, *rejected_values: str
    ) -> None:
        for finding in findings:
            for surface in (finding.path, finding.message, finding.render()):
                for value in rejected_values:
                    with self.subTest(code=finding.code, value=value, surface=surface):
                        self.assertNotIn(value, surface)

    def test_required_public_metadata_exists(self) -> None:
        for relative in (
            ".gitattributes",
            ".gitignore",
            "LICENSE",
            "SECURITY.md",
            "CONTRIBUTING.md",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_mit_license_is_explicit(self) -> None:
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", text)
        self.assertIn("Copyright (c) 2026 ThisIsPhantom", text)

    def test_tracked_text_policy_is_lf(self) -> None:
        text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^\* text=auto eol=lf$")

    def test_public_documents_contain_no_contact_secret(self) -> None:
        combined = "\n".join(
            (ROOT / name).read_text(encoding="utf-8")
            for name in ("SECURITY.md", "CONTRIBUTING.md")
        )
        self.assertIsNone(re.search(r"(?i)(password|token|private key)\s*[:=]", combined))

    def test_all_repository_runtime_documents_pass_the_shared_contracts(self) -> None:
        for relative in (
            "templates/registry/workspaces.example.json",
            "templates/registry/workspaces-v2.example.json",
            "examples/fictional-workspace/project-registry/workspaces.json",
        ):
            with self.subTest(registry=relative):
                self.assertEqual(
                    [],
                    validate_manifest_file(ROOT / relative, source=relative),
                )

        self.assertEqual(
            [],
            validate_policy_file(
                PUBLIC_POLICY,
                source="templates/root/WORKSPACE_POLICY.json",
                require_inactive=True,
            ),
        )
        self.assertEqual(
            [],
            validate_policy_file(
                FICTIONAL_POLICY,
                source="examples/fictional-workspace/WORKSPACE_POLICY.json",
            ),
        )
        self.assertEqual(
            [],
            validate_machine_template_file(
                MACHINE_EXAMPLE, source="templates/local/machine.example.json"
            ),
        )
        self.assertEqual(
            [],
            validate_managed_skill_marker_template_file(
                MANAGED_EXAMPLE,
                source="templates/local/managed-skill.example.json",
            ),
        )
        for path, source in (
            (SKILL_EXAMPLE, "templates/skills/skill.example.json"),
            (
                FICTIONAL_SKILL,
                "examples/fictional-workspace/projects/skill-library/skills/source-checking/skill.json",
            ),
        ):
            with self.subTest(skill_metadata=source):
                self.assertEqual(
                    [], validate_skill_metadata_file(path, source=source)
                )
        self.assertEqual(
            [],
            validate_skill_library_path(
                FICTIONAL_LIBRARY,
                source="examples/fictional-workspace/projects/skill-library/skills",
            ),
        )

    def test_registry_credentials_are_rejected_without_rendering_them(self) -> None:
        data = json.loads(
            (ROOT / "templates" / "registry" / "workspaces-v2.example.json").read_text(
                encoding="utf-8"
            )
        )
        projects = data["projects"]
        assert isinstance(projects, list)
        project = next(item for item in projects if item["kind"] == "code")
        credential = "synthetic-" + "F" * 24
        project["cloneUrl"] = (
            "https://example-user:" + credential + "@git.example.invalid/example/repository.git"
        )

        findings = validate_manifest_data(data, "registry.json")

        rendered = "\n".join(finding.render() for finding in findings)
        self.assertIn("MANIFEST_CLONE_URL", {finding.code for finding in findings})
        self.assertNotIn(credential, rendered)
        self.assertNotIn("example-user", rendered)
        self.assert_values_redacted(findings, credential, "example-user")

    def test_public_policy_cannot_be_active_or_relax_force_safety(self) -> None:
        base = json.loads(PUBLIC_POLICY.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.json"

            active = copy.deepcopy(base)
            active["active"] = True
            active["git"]["readRegisteredRemotes"] = True
            path.write_text(json.dumps(active), encoding="utf-8")
            active_findings = validate_policy_file(
                path, source="public-policy.json", require_inactive=True
            )

            force = copy.deepcopy(base)
            force["git"]["allowForceOperations"] = True
            path.write_text(json.dumps(force), encoding="utf-8")
            force_findings = validate_policy_file(
                path, source="public-policy.json", require_inactive=True
            )

        self.assertIn(
            "POLICY_PUBLIC_AUTHORIZATION",
            {finding.code for finding in active_findings},
        )
        self.assertIn(
            "POLICY_SAFETY_INVARIANT", {finding.code for finding in force_findings}
        )

    def test_runtime_history_fields_and_unlisted_json_variables_are_rejected(
        self,
    ) -> None:
        sensitive = "synthetic-history-" + "G" * 24
        task = json.loads(TASK_EXAMPLE.read_text(encoding="utf-8"))
        task["transcript"] = sensitive
        task["taskLog"] = [sensitive]
        machine = json.loads(MACHINE_EXAMPLE.read_text(encoding="utf-8"))
        machine["roots"]["local-runtime"] = "<UNLISTED_ROOT>"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            task_path = root / "task-state.example.json"
            example_path = root / "machine.example.json"
            schema_path = root / "machine.schema.json"
            task_path.write_text(json.dumps(task), encoding="utf-8")
            example_path.write_text(json.dumps(machine), encoding="utf-8")
            shutil.copyfile(MACHINE_SCHEMA, schema_path)

            history_findings = validate_no_runtime_history_file(
                task_path, source="templates/local/task-state.example.json"
            )
            variable_findings = validate_json_template_pair(
                example_path,
                schema_path,
                example_source="templates/local/machine.example.json",
                schema_source="templates/local/machine.schema.json",
            )

        history_rendered = "\n".join(
            finding.render() for finding in history_findings
        )
        variables_rendered = "\n".join(
            finding.render() for finding in variable_findings
        )
        self.assertIn(
            "DOCUMENT_RUNTIME_HISTORY",
            {finding.code for finding in history_findings},
        )
        self.assertIn(
            "DOCUMENT_TEMPLATE_VARIABLES",
            {finding.code for finding in variable_findings},
        )
        self.assertNotIn(sensitive, history_rendered)
        self.assertNotIn("UNLISTED_ROOT", variables_rendered)
        self.assert_values_redacted(history_findings, sensitive)
        self.assert_values_redacted(variable_findings, "UNLISTED_ROOT")

    def test_runtime_history_rejects_all_semantic_key_variants(self) -> None:
        variants = (
            "transcript",
            "Transcripts",
            "conversation",
            "conversations",
            "message",
            "messages",
            "messageHistory",
            "message_histories",
            "chat-history",
            "chatHistories",
            "eventLog",
            "event_logs",
            "eventHistory",
            "event_histories",
            "operationLog",
            "operation_logs",
            "operationHistory",
            "operation_histories",
            "executionLog",
            "execution_logs",
            "executionHistory",
            "execution_histories",
            "runtimeLog",
            "runtime_logs",
            "runtimeHistory",
            "runtime_histories",
            "taskLog",
            "task_logs",
            "taskHistory",
            "task_histories",
        )
        sensitive = "synthetic-runtime-history-" + "K" * 24
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "task-state.example.json"
            for field in variants:
                with self.subTest(field=field):
                    path.write_text(
                        json.dumps({"version": 1, field: sensitive}),
                        encoding="utf-8",
                    )
                    findings = validate_no_runtime_history_file(
                        path, source="templates/local/task-state.example.json"
                    )
                    self.assertIn(
                        "DOCUMENT_RUNTIME_HISTORY",
                        {finding.code for finding in findings},
                    )
                    self.assert_values_redacted(findings, sensitive)

            path.write_text(
                json.dumps(
                    {
                        "Recent Material Changes": "durable summary",
                        "eventLog": sensitive,
                        "messageHistory": sensitive,
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(
                [],
                validate_no_runtime_history_file(
                    path, source="outside-state/project-memory.json"
                ),
            )

    def test_json_template_variable_discovery_includes_object_keys(self) -> None:
        machine = json.loads(MACHINE_EXAMPLE.read_text(encoding="utf-8"))
        machine["roots"]["<UNDECLARED_KEY>"] = "portable"
        with tempfile.TemporaryDirectory() as directory:
            example = Path(directory) / "machine.example.json"
            schema = Path(directory) / "machine.schema.json"
            example.write_text(json.dumps(machine), encoding="utf-8")
            shutil.copyfile(MACHINE_SCHEMA, schema)

            findings = validate_json_template_pair(
                example,
                schema,
                example_source="templates/local/machine.example.json",
                schema_source="templates/local/machine.schema.json",
            )

        self.assertIn(
            "DOCUMENT_TEMPLATE_VARIABLES", {finding.code for finding in findings}
        )
        self.assert_values_redacted(findings, "UNDECLARED_KEY")

    def test_skill_library_rejects_invalid_pointers_and_managed_marker_leakage(
        self,
    ) -> None:
        missing_pointer = "20260822-000000000000"
        mutations = (
            (
                "draft-active",
                lambda metadata, skill_root: metadata.update(
                    {"status": "draft", "reviewRevision": None}
                ),
                ("20260822-42efce256102",),
            ),
            (
                "missing-active",
                lambda metadata, skill_root: metadata.update(
                    {"activeRevision": missing_pointer}
                ),
                (missing_pointer,),
            ),
            (
                "managed-marker",
                lambda metadata, skill_root: (
                    skill_root / ".agentic-folders-managed.json"
                ).write_text("{}\n", encoding="utf-8"),
                (),
            ),
        )
        for label, mutate, rejected_values in mutations:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                library = Path(directory) / "skills"
                shutil.copytree(FICTIONAL_LIBRARY, library)
                skill_root = library / "source-checking"
                metadata_path = skill_root / "skill.json"
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                mutate(metadata, skill_root)
                metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

                findings = validate_skill_library_path(
                    library, source="fictional/skill-library/skills"
                )

            self.assertTrue(findings)
            if label == "draft-active":
                self.assertIn("SKILL_POINTERS", {item.code for item in findings})
            else:
                self.assertIn("SKILL_REVISION_INVALID", {item.code for item in findings})
            self.assert_values_redacted(findings, *rejected_values)

    def test_skill_revision_rejects_digest_content_and_resource_failures_redacted(
        self,
    ) -> None:
        secret = "gh" + "p_" + "H" * 36
        operator = "sensitive-operator"
        private_path = "C:" + "\\Projects\\" + operator + "\\internal"
        with tempfile.TemporaryDirectory() as directory:
            library = Path(directory) / "skills"
            shutil.copytree(FICTIONAL_LIBRARY, library)
            revision = next((library / "source-checking" / "revisions").iterdir())
            skill_md = revision / "SKILL.md"
            skill_md.write_text(
                skill_md.read_text(encoding="utf-8")
                + "\n".join(
                    (
                        secret,
                        private_path,
                        "user" + ": copied request",
                        "TO" + "DO: unfinished scaffold",
                        "[Missing](missing.md)",
                        "[Escape](../../../../../../outside.md)",
                    )
                )
                + "\n",
                encoding="utf-8",
            )

            findings = validate_skill_library_path(
                library, source="fictional/skill-library/skills"
            )

        rendered = "\n".join(finding.render() for finding in findings)
        messages = "\n".join(finding.message.casefold() for finding in findings)
        self.assertIn("SKILL_REVISION_INVALID", {item.code for item in findings})
        for expected in ("immutable revision id", "secret", "private", "transcript", "unfinished", "link"):
            with self.subTest(expected=expected):
                self.assertIn(expected, messages)
        self.assertNotIn(secret, rendered)
        self.assertNotIn(operator, rendered)
        self.assert_values_redacted(
            findings,
            secret,
            private_path,
            operator,
            "user: copied request",
            "TODO: unfinished scaffold",
            "missing.md",
            "../../../../../../outside.md",
        )
