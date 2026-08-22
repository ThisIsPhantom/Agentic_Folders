from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from agentic_folders.cli import main
from agentic_folders.models import OperationResult


def _v1_registry_data() -> dict[str, object]:
    return {
        "version": 1,
        "projects": [
            {
                "id": "sample-app",
                "kind": "code",
                "aliases": ["sample application"],
                "workspaceContext": "project-registry/projects/sample-app/CONTEXT.md",
                "domainContexts": ["domains/example-labs/CONTEXT.md"],
                "archivePath": None,
                "repository": "git.example.invalid/example-labs/sample-app",
                "cloneUrl": "https://git.example.invalid/example-labs/sample-app.git",
                "localDirectory": "sample-app",
            },
            {
                "id": "field-notes",
                "kind": "non-code",
                "aliases": ["field notes project"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "archivePath": None,
                "syncedPath": "projects/field-notes",
            },
        ],
    }


def _v2_registry_data() -> dict[str, object]:
    return {
        "version": 2,
        "projects": [
            {
                "id": "sample-app",
                "name": "Sample Application",
                "kind": "code",
                "aliases": ["sample application"],
                "workspaceContext": "project-registry/projects/sample-app/CONTEXT.md",
                "domainContexts": ["domains/example-labs/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "repository": "git.example.invalid/example-labs/sample-app",
                "cloneUrl": "https://git.example.invalid/example-labs/sample-app.git",
                "localDirectory": "sample-app",
                "defaultBranch": "main",
                "integrationMode": "pull_request",
            },
            {
                "id": "field-notes",
                "name": "Field Notes",
                "kind": "non-code",
                "aliases": ["field notes project"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "syncedPath": "projects/field-notes",
            },
        ],
    }


def _v2_migration_candidate_data() -> dict[str, object]:
    return {
        "version": 2,
        "projects": [
            {
                "id": "sample-app",
                "name": "sample-app",
                "kind": "code",
                "aliases": ["sample application"],
                "workspaceContext": "project-registry/projects/sample-app/CONTEXT.md",
                "domainContexts": ["domains/example-labs/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "dependsOn": [],
                "relatedTo": [],
                "repository": "git.example.invalid/example-labs/sample-app",
                "cloneUrl": "https://git.example.invalid/example-labs/sample-app.git",
                "localDirectory": "sample-app",
                "defaultBranch": "main",
                "integrationMode": "pull_request",
            },
            {
                "id": "field-notes",
                "name": "field-notes",
                "kind": "non-code",
                "aliases": ["field notes project"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "dependsOn": [],
                "relatedTo": [],
                "syncedPath": "projects/field-notes",
            },
        ],
    }


def _policy_data() -> dict[str, object]:
    return {
        "version": 1,
        "active": True,
        "projectCreation": {
            "approvedRootIds": ["sync-projects"],
            "autoCreateInsideApprovedRoots": True,
            "requireApprovalWhenAmbiguous": True,
        },
        "git": {
            "readRegisteredRemotes": True,
            "fetchRegisteredRepositories": True,
            "cloneRegisteredRepositories": True,
            "createLocalTaskBranches": True,
            "createLocalTaskWorktrees": True,
            "commitLocalTaskBranches": True,
            "pushBeforeReviewApproval": False,
            "requireApprovalBeforeIntegration": True,
            "defaultIntegrationMode": "pull_request",
            "deleteRemoteTaskBranchAfterIntegration": False,
            "allowForceOperations": False,
        },
        "skills": {
            "canonicalProjectId": "skill-library",
            "localRootId": "local-skills",
            "autoCreateDraftsFromExplicitRequests": False,
            "autoInstallActiveRevisions": False,
            "allowImplicitInvocation": False,
            "requireApprovalBeforeActivation": True,
            "allowReviewedScripts": False,
        },
    }


def _write_json(path: Path, data: object) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _snapshot(root: Path) -> tuple[tuple[str, str, bytes], ...]:
    entries: list[tuple[str, str, bytes]] = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        entries.append((relative, "directory" if path.is_dir() else "file", b"" if path.is_dir() else path.read_bytes()))
    return tuple(entries)


class AgenticCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.registry = self.root / "workspaces.json"
        self.policy = self.root / "WORKSPACE_POLICY.json"
        self.machine = self.root / "machine.json"
        self.defaults = self.root / "defaults.json"
        self.output = self.root / "workspaces.v2.json"
        self.backups = self.root / "backups"
        self.request = self.root / "request.json"
        self.sync_root = self.root / "sync"
        self.clone_root = self.root / "clones"
        self.task_root = self.root / "tasks"
        self.runtime_root = self.root / "runtime"
        self.skill_root = self.root / "skills"
        for directory in (
            self.sync_root,
            self.clone_root,
            self.task_root,
            self.runtime_root,
            self.skill_root,
        ):
            directory.mkdir()
        _write_json(self.policy, _policy_data())
        _write_json(self.machine, {
            "version": 1,
            "roots": {
                "sync-projects": str(self.sync_root),
                "local-clones": str(self.clone_root),
                "local-tasks": str(self.task_root),
                "local-runtime": str(self.runtime_root),
                "local-skills": str(self.skill_root),
            },
        })

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def invoke(self, arguments: list[str]) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = main(arguments)
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_registry_validate_and_resolve_emit_one_redacted_json_object(self) -> None:
        _write_json(self.registry, _v2_registry_data())
        for arguments, expected_code in (
            (["registry", "validate", "--registry", str(self.registry), "--json"], "REGISTRY_VALID"),
            (["registry", "resolve", "--registry", str(self.registry), "--value", "sample application", "--json"], "PROJECT_RESOLVED"),
        ):
            with self.subTest(command=arguments[1]):
                exit_code, stdout, stderr = self.invoke(arguments)
                self.assertEqual(exit_code, 0)
                self.assertEqual(stderr, "")
                result = json.loads(stdout)
                self.assertEqual(
                    tuple(result),
                    ("status", "code", "message", "evidence", "recovery"),
                )
                self.assertEqual(result["code"], expected_code)
                self.assertNotIn(str(self.root), stdout)
                self.assertEqual(len(stdout.splitlines()), 1)

    def test_migration_preview_prints_proposal_without_writing(self) -> None:
        _write_json(self.registry, _v1_registry_data())
        _write_json(self.defaults, {"sample-app": "main"})
        registry_before = self.registry.read_bytes()
        directory_before = _snapshot(self.root)

        exit_code, stdout, stderr = self.invoke([
            "registry", "migrate",
            "--registry", str(self.registry),
            "--defaults", str(self.defaults),
            "--output", str(self.output),
            "--json",
        ])

        self.assertEqual((exit_code, stderr), (0, ""))
        result = json.loads(stdout)
        self.assertEqual(result["code"], "MIGRATION_PREVIEW_READY")
        self.assertEqual(result["evidence"]["proposal"]["version"], 2)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.registry.read_bytes(), registry_before)
        self.assertEqual(_snapshot(self.root), directory_before)

    def test_migration_requires_exact_default_branch_mapping(self) -> None:
        _write_json(self.registry, _v1_registry_data())
        _write_json(self.defaults, {})

        exit_code, stdout, stderr = self.invoke([
            "registry", "migrate",
            "--registry", str(self.registry),
            "--defaults", str(self.defaults),
            "--output", str(self.output),
            "--json",
        ])

        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(json.loads(stdout)["code"], "MIGRATION_DEFAULT_BRANCH_REQUIRED")
        self.assertFalse(self.output.exists())

    def test_migration_write_calls_the_existing_mutation_boundary(self) -> None:
        _write_json(self.registry, _v1_registry_data())
        _write_json(self.defaults, {"sample-app": "main"})
        completed = OperationResult(
            "completed", "MIGRATION_CANDIDATE_WRITTEN", "written", {}, "review"
        )
        with patch("agentic_folders.cli.write_migration_candidate", return_value=completed) as write:
            exit_code, stdout, stderr = self.invoke([
                "registry", "migrate",
                "--registry", str(self.registry),
                "--defaults", str(self.defaults),
                "--output", str(self.output),
                "--write", "--json",
            ])
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["code"], "MIGRATION_CANDIDATE_WRITTEN")
        write.assert_called_once_with(
            self.registry,
            self.output,
            default_branches={"sample-app": "main"},
        )

    def test_promotion_preview_validates_without_writing(self) -> None:
        source = _v1_registry_data()
        _write_json(self.registry, source)
        _write_json(self.output, _v2_migration_candidate_data())
        expected_hash = hashlib.sha256(self.registry.read_bytes()).hexdigest()
        before = _snapshot(self.root)

        exit_code, stdout, stderr = self.invoke([
            "registry", "promote",
            "--registry", str(self.registry),
            "--candidate", str(self.output),
            "--backup-directory", str(self.backups),
            "--expected-sha256", expected_hash.upper(),
            "--json",
        ])

        self.assertEqual((exit_code, stderr), (0, ""))
        result = json.loads(stdout)
        self.assertEqual(result["code"], "MIGRATION_PROMOTION_PREVIEW_READY")
        self.assertEqual(result["evidence"]["canonicalSha256"], expected_hash)
        self.assertIn("backupDestination", result["evidence"])
        self.assertNotIn(str(self.root), stdout)
        self.assertEqual(_snapshot(self.root), before)

    def test_promotion_rejects_invalid_sha_before_preview_or_apply(self) -> None:
        _write_json(self.registry, _v1_registry_data())
        _write_json(self.output, _v2_migration_candidate_data())
        invalid_values = ("a" * 63, "g" * 64)
        with patch("agentic_folders.cli.promote_registry_candidate") as promote:
            for invalid_sha in invalid_values:
                for apply in (False, True):
                    with self.subTest(sha=invalid_sha, apply=apply):
                        arguments = [
                            "registry", "promote",
                            "--registry", str(self.registry),
                            "--candidate", str(self.output),
                            "--backup-directory", str(self.backups),
                            "--expected-sha256", invalid_sha,
                            "--json",
                        ]
                        if apply:
                            arguments.append("--apply")
                        exit_code, stdout, stderr = self.invoke(arguments)
                        self.assertEqual((exit_code, stderr), (1, ""))
                        self.assertEqual(
                            json.loads(stdout)["code"],
                            "MIGRATION_SHA256_INVALID",
                        )
        promote.assert_not_called()

    def test_promotion_paths_are_configuration_errors_in_preview_and_apply(self) -> None:
        _write_json(self.registry, _v1_registry_data())
        _write_json(self.output, _v2_migration_candidate_data())
        expected_hash = hashlib.sha256(self.registry.read_bytes()).hexdigest()
        canonical_directory = self.root / "canonical-directory"
        candidate_directory = self.root / "candidate-directory"
        invalid_backup = self.root / "backup-file"
        canonical_directory.mkdir()
        candidate_directory.mkdir()
        invalid_backup.write_text("not a directory\n", encoding="utf-8")
        cases = (
            (self.root / "missing-registry.json", self.output, self.backups),
            (canonical_directory, self.output, self.backups),
            (self.registry, self.root / "missing-candidate.json", self.backups),
            (self.registry, candidate_directory, self.backups),
            (self.registry, self.output, invalid_backup),
        )
        with patch("agentic_folders.cli.promote_registry_candidate") as promote:
            for registry, candidate, backup in cases:
                for apply in (False, True):
                    with self.subTest(
                        registry=registry.name,
                        candidate=candidate.name,
                        backup=backup.name,
                        apply=apply,
                    ):
                        arguments = [
                            "registry", "promote",
                            "--registry", str(registry),
                            "--candidate", str(candidate),
                            "--backup-directory", str(backup),
                            "--expected-sha256", expected_hash,
                            "--json",
                        ]
                        if apply:
                            arguments.append("--apply")
                        exit_code, stdout, stderr = self.invoke(arguments)
                        self.assertEqual((exit_code, stderr), (2, ""))
                        self.assertEqual(
                            json.loads(stdout)["code"],
                            "CONFIGURATION_PATH_ERROR",
                        )
        promote.assert_not_called()

    def test_promotion_apply_delegates_once_with_resolved_paths_and_lowercase_sha(self) -> None:
        _write_json(self.registry, _v1_registry_data())
        _write_json(self.output, _v2_migration_candidate_data())
        nested = self.root / "nested"
        nested.mkdir()
        registry_argument = nested / ".." / self.registry.name
        candidate_argument = nested / ".." / self.output.name
        backup_argument = nested / ".." / self.backups.name
        expected_hash = hashlib.sha256(self.registry.read_bytes()).hexdigest()
        completed = OperationResult(
            "completed", "MIGRATION_PROMOTED", "promoted", {}, "retain backup"
        )

        with patch(
            "agentic_folders.cli.promote_registry_candidate",
            return_value=completed,
        ) as promote:
            exit_code, stdout, stderr = self.invoke([
                "registry", "promote",
                "--registry", str(registry_argument),
                "--candidate", str(candidate_argument),
                "--backup-directory", str(backup_argument),
                "--expected-sha256", expected_hash.upper(),
                "--apply", "--json",
            ])

        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["code"], "MIGRATION_PROMOTED")
        promote.assert_called_once_with(
            self.registry.resolve(),
            self.output.resolve(),
            self.backups.resolve(strict=False),
            expected_canonical_sha256=expected_hash,
        )

    def test_promotion_preview_rejects_path_conflicts_before_any_write(self) -> None:
        _write_json(self.registry, _v1_registry_data())
        expected_hash = hashlib.sha256(self.registry.read_bytes()).hexdigest()

        exit_code, stdout, stderr = self.invoke([
            "registry", "promote",
            "--registry", str(self.registry),
            "--candidate", str(self.registry),
            "--backup-directory", str(self.backups),
            "--expected-sha256", expected_hash,
            "--json",
        ])

        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(json.loads(stdout)["code"], "MIGRATION_PATH_CONFLICT")
        self.assertFalse(self.backups.exists())

    def test_policy_validate_checks_machine_mapping_without_serializing_paths(self) -> None:
        exit_code, stdout, stderr = self.invoke([
            "policy", "validate",
            "--policy", str(self.policy),
            "--machine-config", str(self.machine),
            "--json",
        ])
        self.assertEqual((exit_code, stderr), (0, ""))
        result = json.loads(stdout)
        self.assertEqual(result["code"], "POLICY_VALID")
        self.assertEqual(
            result["evidence"]["mappedRootIds"],
            [
                "local-clones",
                "local-runtime",
                "local-skills",
                "local-tasks",
                "sync-projects",
            ],
        )
        self.assertNotIn(str(self.root), stdout)

    def test_project_preview_is_byte_identical_and_apply_uses_tested_boundary(self) -> None:
        registry = self.sync_root / "workspaces.json"
        _write_json(registry, _v2_registry_data())
        _write_json(self.request, {
            "id": "new-notes",
            "name": "New Notes",
            "kind": "non-code",
            "aliases": ["new notes project"],
            "workspaceContext": "projects/new-notes/CONTEXT.md",
            "domainContexts": ["domains/new-notes/CONTEXT.md"],
            "controlRootId": "sync-projects",
            "projectRelativePath": "projects/new-notes",
            "localDirectory": None,
            "defaultBranch": None,
            "integrationMode": None,
            "durable": True,
            "ambiguous": False,
            "sensitiveDataResolved": True,
        })
        registry_before = registry.read_bytes()
        before = _snapshot(self.root)
        base_arguments = [
            "project", "create",
            "--request", str(self.request),
            "--registry", str(registry),
            "--policy", str(self.policy),
            "--machine-config", str(self.machine),
        ]

        exit_code, stdout, stderr = self.invoke([*base_arguments, "--json"])

        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["code"], "PROJECT_CREATION_PREVIEW_READY")
        self.assertEqual(registry.read_bytes(), registry_before)
        self.assertEqual(_snapshot(self.root), before)
        completed = OperationResult(
            "completed", "PROJECT_CREATED", "created", {}, "continue"
        )
        with patch("agentic_folders.cli.apply_project_creation", return_value=completed) as apply:
            exit_code, stdout, stderr = self.invoke([*base_arguments, "--apply", "--json"])
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["code"], "PROJECT_CREATED")
        self.assertEqual(apply.call_count, 1)
        self.assertEqual(apply.call_args.args[1], registry)

    def test_cli_rejects_duplicate_project_request_and_migration_default_keys(self) -> None:
        _write_json(self.registry, _v2_registry_data())
        request_data = {
            "id": "new-notes",
            "name": "New Notes",
            "kind": "non-code",
            "aliases": ["new notes project"],
            "workspaceContext": "projects/new-notes/CONTEXT.md",
            "domainContexts": ["domains/personal/CONTEXT.md"],
            "controlRootId": "sync-projects",
            "projectRelativePath": "projects/new-notes",
            "localDirectory": None,
            "defaultBranch": None,
            "integrationMode": None,
            "durable": True,
            "ambiguous": False,
            "sensitiveDataResolved": True,
        }
        request_text = json.dumps(request_data, indent=2)
        rejected = "private duplicate project id"
        self.request.write_text(
            request_text.replace(
                '"id": "new-notes",',
                '"id": "new-notes",\n'
                f'  "id": "{rejected}",',
                1,
            ),
            encoding="utf-8",
        )
        request_code, request_stdout, request_stderr = self.invoke([
            "project", "create",
            "--request", str(self.request),
            "--registry", str(self.registry),
            "--policy", str(self.policy),
            "--machine-config", str(self.machine),
            "--json",
        ])
        self.assertEqual((request_code, request_stderr), (1, ""))
        self.assertEqual(json.loads(request_stdout)["code"], "PROJECT_REQUEST_JSON")
        self.assertNotIn(rejected, request_stdout)

        _write_json(self.registry, _v1_registry_data())
        self.defaults.write_text(
            '{"sample-app":"main","sample-app":"private duplicate default"}',
            encoding="utf-8",
        )
        defaults_code, defaults_stdout, defaults_stderr = self.invoke([
            "registry", "migrate",
            "--registry", str(self.registry),
            "--defaults", str(self.defaults),
            "--output", str(self.output),
            "--json",
        ])
        self.assertEqual((defaults_code, defaults_stderr), (1, ""))
        self.assertEqual(
            json.loads(defaults_stdout)["code"],
            "MIGRATION_DEFAULTS_JSON",
        )
        self.assertNotIn("private duplicate default", defaults_stdout)

    def test_git_preflight_is_read_only_and_redacts_private_paths(self) -> None:
        _write_json(self.registry, _v2_registry_data())
        evidence = SimpleNamespace(
            repository="git.example.invalid/example-labs/sample-app",
            default_branch="main",
            remote_ref="origin/main",
            remote_sha="a" * 40,
            clean=False,
            worktrees=(SimpleNamespace(path=self.root / "private-worktree"),),
            primary_branch="main",
            tracking_ref="origin/main",
            ahead_count=1,
            behind_count=0,
            diverged=False,
            sync_plane_excluded=True,
            recommendation="separate_worktree",
        )
        with patch("agentic_folders.cli.inspect_registered_clone", return_value=evidence):
            exit_code, stdout, stderr = self.invoke([
                "git", "preflight",
                "--project-id", "sample-app",
                "--registry", str(self.registry),
                "--machine-config", str(self.machine),
                "--json",
            ])
        self.assertEqual((exit_code, stderr), (0, ""))
        result = json.loads(stdout)
        self.assertEqual(result["code"], "GIT_PREFLIGHT_READY")
        self.assertEqual(result["evidence"]["worktreeCount"], 1)
        self.assertNotIn(str(self.root), stdout)

    def test_integration_plan_never_turns_raw_sha_into_provenance(self) -> None:
        state = self.runtime_root / "tasks" / "20260820-aaaaaaaa" / "state.json"
        state.parent.mkdir(parents=True)
        state.write_text("{}\n", encoding="utf-8")
        with patch("agentic_folders.cli.load_task_state", return_value=SimpleNamespace(
            task_id="20260820-aaaaaaaa",
            project_id="sample-app",
        )):
            exit_code, stdout, stderr = self.invoke([
                "task", "integration-plan",
                "--state", str(state),
                "--remote-sha", "a" * 40,
                "--json",
            ])
        self.assertEqual((exit_code, stderr), (1, ""))
        result = json.loads(stdout)
        self.assertEqual(result["code"], "POST_APPROVAL_FETCH_REQUIRED")
        self.assertEqual(result["evidence"]["actions"], [])
        self.assertNotIn(str(self.root), stdout)

    def test_usage_and_configuration_path_errors_are_exit_two_and_redacted(self) -> None:
        marker = "PRIVATE-CONTENT-MUST-NOT-ECHO"
        invalid = self.root / "invalid.json"
        invalid.write_text(f"{{not-json: '{marker}'}}", encoding="utf-8")
        exit_code, stdout, stderr = self.invoke([
            "registry", "validate", "--registry", str(invalid)
        ])
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertNotIn(marker, stderr)
        self.assertNotIn(str(self.root), stderr)

        exit_code, stdout, stderr = self.invoke([
            "registry", "validate", "--registry", str(self.root / "missing.json")
        ])
        self.assertEqual((exit_code, stdout), (2, ""))
        self.assertIn("CONFIGURATION_PATH_ERROR", stderr)
        self.assertNotIn(str(self.root), stderr)

    def test_human_output_has_outcome_code_evidence_and_recovery(self) -> None:
        _write_json(self.registry, _v2_registry_data())
        exit_code, stdout, stderr = self.invoke([
            "registry", "validate", "--registry", str(self.registry)
        ])
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertIn("Outcome: ready", stdout)
        self.assertIn("Code: REGISTRY_VALID", stdout)
        self.assertIn("Evidence:", stdout)
        self.assertIn("Recovery:", stdout)
        self.assertNotIn(str(self.root), stdout)

    def test_main_none_uses_sys_argv_to_render_usage_errors_as_one_json_object(self) -> None:
        cases = (
            ["agentic-folders", "registry", "validate", "--json"],
            ["agentic-folders", "unknown-command", "--json"],
        )
        for process_argv in cases:
            with self.subTest(argv=process_argv[1:]):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch.object(sys, "argv", process_argv):
                    with redirect_stdout(stdout), redirect_stderr(stderr):
                        exit_code = main(None)
                self.assertEqual((exit_code, stderr.getvalue()), (2, ""))
                output = stdout.getvalue()
                self.assertEqual(len(output.splitlines()), 1)
                self.assertEqual(json.loads(output)["code"], "CLI_USAGE")
                self.assertNotIn("Outcome:", output)

    def test_forbidden_remote_or_provider_commands_do_not_exist(self) -> None:
        forbidden = (
            "push",
            "merge",
            "deploy",
            "release",
            "publish",
            "create-repository",
            "research",
            "watch",
            "remote",
            "authorize",
        )
        for command in forbidden:
            with self.subTest(command=command):
                exit_code, stdout, stderr = self.invoke([command])
                self.assertEqual((exit_code, stdout), (2, ""))
                self.assertIn("CLI_USAGE", stderr)


if __name__ == "__main__":
    unittest.main()
