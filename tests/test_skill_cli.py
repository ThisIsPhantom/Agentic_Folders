from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import date
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

from agentic_folders.cli import main
from agentic_folders.models import OperationResult
from agentic_folders.skills import SkillInvocationMode, fingerprint_skill_revision
from tests.test_skill_library import (
    metadata_data,
    write_skill_metadata,
    write_source_revision,
)


REVISION_DATE = date(2026, 8, 22)


def write_json(path: Path, data: object) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def snapshot(root: Path) -> tuple[tuple[str, str, bytes], ...]:
    if not root.exists():
        return ()
    entries: list[tuple[str, str, bytes]] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        entries.append((
            path.relative_to(root).as_posix(),
            "directory" if path.is_dir() else "file",
            b"" if path.is_dir() else path.read_bytes(),
        ))
    return tuple(entries)


class SkillCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.sync_root = self.root / "sync"
        self.library = self.sync_root / "projects" / "skill-library" / "skills"
        self.local_skills = self.root / "local-skills"
        self.policy = self.root / "WORKSPACE_POLICY.json"
        self.machine = self.root / "machine.json"
        self.library.mkdir(parents=True)
        self.local_skills.mkdir()
        for name in ("clones", "tasks", "runtime"):
            (self.root / name).mkdir()
        write_json(self.policy, self.policy_data())
        write_json(self.machine, {
            "version": 1,
            "roots": {
                "sync-projects": str(self.sync_root),
                "local-clones": str(self.root / "clones"),
                "local-tasks": str(self.root / "tasks"),
                "local-runtime": str(self.root / "runtime"),
                "local-skills": str(self.local_skills),
            },
        })

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def policy_data(self) -> dict[str, object]:
        return {
            "version": 1,
            "active": True,
            "projectCreation": {
                "approvedRootIds": ["sync-projects"],
                "autoCreateInsideApprovedRoots": False,
                "requireApprovalWhenAmbiguous": True,
            },
            "git": {
                "readRegisteredRemotes": False,
                "fetchRegisteredRepositories": False,
                "cloneRegisteredRepositories": False,
                "createLocalTaskBranches": False,
                "createLocalTaskWorktrees": False,
                "commitLocalTaskBranches": False,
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
                "autoInstallActiveRevisions": True,
                "allowImplicitInvocation": True,
                "requireApprovalBeforeActivation": True,
                "allowReviewedScripts": False,
            },
        }

    def invoke(self, arguments: list[str]) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = main(arguments)
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def create_directory_link(self, link: Path, target: Path) -> None:
        if os.name == "nt":
            command = subprocess.run(
                ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if command.returncode != 0:
                detail = command.stderr.strip() or command.stdout.strip() or "no output"
                self.skipTest(
                    f"approval parent junction fixture unavailable "
                    f"(exit {command.returncode}): {detail}"
                )
            return
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"approval parent symlink fixture unavailable: {error}")

    def create_skill(
        self,
        skill_id: str,
        *,
        active: bool,
        display_name: str | None = None,
        invocation_mode: SkillInvocationMode = SkillInvocationMode.AUTOMATIC,
    ) -> tuple[str, str, str]:
        source = self.root / f"source-{skill_id}"
        write_source_revision(
            source,
            skill_id=skill_id,
            invocation_mode=invocation_mode,
        )
        fingerprint = fingerprint_skill_revision(source, revision_date=REVISION_DATE)
        skill_root = self.library / skill_id
        revision_root = skill_root / "revisions" / fingerprint.revision_id
        revision_root.parent.mkdir(parents=True)
        os.rename(source, revision_root)
        metadata_sha = write_skill_metadata(skill_root, metadata_data(
            skill_id=skill_id,
            display_name=display_name or skill_id.replace("-", " ").title(),
            status="active" if active else "draft",
            invocation_mode=invocation_mode.value,
            active_revision=fingerprint.revision_id if active else None,
            review_revision=None if active else fingerprint.revision_id,
        ))
        return fingerprint.revision_id, fingerprint.tree_digest, metadata_sha

    def activation_fixture(
        self,
        skill_id: str = "review-skill",
    ) -> tuple[Path, dict[str, object], list[str]]:
        revision_id, digest, metadata_sha = self.create_skill(skill_id, active=False)
        sources = (
            self.library / skill_id / "revisions" / revision_id
            / "references" / "sources.md"
        )
        approval = self.root / f"{skill_id}-approval.json"
        approval_data = {
            "approvalId": f"approval-20260822-{skill_id}",
            "skillId": skill_id,
            "reviewRevision": revision_id,
            "revisionDigest": digest,
            "invocationMode": "automatic",
            "allowReviewedScripts": False,
            "replacedActiveRevision": None,
            "sourcesDigest": hashlib.sha256(sources.read_bytes()).hexdigest(),
            "forwardTestDigest": None,
        }
        write_json(approval, approval_data)
        arguments = [
            "skill", "activate",
            "--skill-library", str(self.library),
            "--skill-id", skill_id,
            "--approval", str(approval),
            "--expected-metadata-sha256", metadata_sha,
            "--json",
        ]
        return approval, approval_data, arguments

    def test_validate_and_resolve_are_read_only_and_report_current_session_fallback(self) -> None:
        revision_id, _digest, _metadata_sha = self.create_skill("sample-skill", active=True)
        before = snapshot(self.root)
        exit_code, stdout, stderr = self.invoke([
            "skill", "validate", "--skill-library", str(self.library), "--json",
        ])
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["code"], "SKILL_LIBRARY_VALID")
        self.assertEqual(snapshot(self.root), before)

        exit_code, stdout, stderr = self.invoke([
            "skill", "resolve",
            "--skill-library", str(self.library),
            "--explicit", "$sample-skill",
            "--json",
        ])
        self.assertEqual((exit_code, stderr), (0, ""))
        result = json.loads(stdout)
        self.assertEqual(
            result["evidence"]["canonicalSkillMd"],
            f"sample-skill/revisions/{revision_id}/SKILL.md",
        )
        self.assertTrue(result["evidence"]["currentSessionCanonicalFallback"])
        self.assertEqual(snapshot(self.root), before)

        native_code, native_stdout, _ = self.invoke([
            "skill", "resolve",
            "--skill-library", str(self.library),
            "--explicit", "sample-skill",
            "--native-catalog-id", "sample-skill",
            "--json",
        ])
        native = json.loads(native_stdout)
        self.assertEqual(native_code, 0)
        self.assertIsNone(native["evidence"]["canonicalSkillMd"])
        self.assertFalse(native["evidence"]["currentSessionCanonicalFallback"])

    def test_automatic_resolution_requires_effective_validated_policy(self) -> None:
        self.create_skill("sample-skill", active=True)
        automatic = [
            "skill", "resolve",
            "--skill-library", str(self.library),
            "--automatic-candidate-id", "sample-skill",
            "--json",
        ]

        missing_code, missing_stdout, missing_stderr = self.invoke(automatic)
        self.assertEqual((missing_code, missing_stderr), (2, ""))
        self.assertEqual(json.loads(missing_stdout)["code"], "CLI_USAGE")

        inactive = self.policy_data()
        inactive["active"] = False
        write_json(self.policy, inactive)
        inactive_code, inactive_stdout, inactive_stderr = self.invoke(
            automatic[:-1] + ["--policy", str(self.policy), "--json"]
        )
        self.assertEqual((inactive_code, inactive_stderr), (0, ""))
        self.assertEqual(json.loads(inactive_stdout)["code"], "SKILL_NONE")

        disabled = self.policy_data()
        skills = disabled["skills"]
        assert isinstance(skills, dict)
        skills["allowImplicitInvocation"] = False
        write_json(self.policy, disabled)
        disabled_code, disabled_stdout, disabled_stderr = self.invoke(
            automatic[:-1] + ["--policy", str(self.policy), "--json"]
        )
        self.assertEqual((disabled_code, disabled_stderr), (0, ""))
        self.assertEqual(json.loads(disabled_stdout)["code"], "SKILL_NONE")

        write_json(self.policy, self.policy_data())
        active_code, active_stdout, active_stderr = self.invoke(
            automatic[:-1] + ["--policy", str(self.policy), "--json"]
        )
        self.assertEqual((active_code, active_stderr), (0, ""))
        self.assertEqual(
            json.loads(active_stdout)["code"],
            "SKILL_IMPLICIT_AUTOMATIC",
        )

        absent_policy = self.root / "missing-policy.json"
        path_code, path_stdout, path_stderr = self.invoke(
            automatic[:-1] + ["--policy", str(absent_policy), "--json"]
        )
        self.assertEqual((path_code, path_stderr), (2, ""))
        self.assertEqual(
            json.loads(path_stdout)["code"],
            "CONFIGURATION_PATH_ERROR",
        )

    def test_policy_gated_automatic_resolution_excludes_explicit_only_and_blocks_ambiguity(self) -> None:
        self.create_skill(
            "explicit-skill",
            active=True,
            invocation_mode=SkillInvocationMode.EXPLICIT_ONLY,
        )
        automatic_code, automatic_stdout, automatic_stderr = self.invoke([
            "skill", "resolve",
            "--skill-library", str(self.library),
            "--automatic-candidate-id", "explicit-skill",
            "--policy", str(self.policy),
            "--json",
        ])
        self.assertEqual((automatic_code, automatic_stderr), (0, ""))
        self.assertEqual(json.loads(automatic_stdout)["code"], "SKILL_NONE")

        explicit_code, explicit_stdout, explicit_stderr = self.invoke([
            "skill", "resolve",
            "--skill-library", str(self.library),
            "--explicit", "explicit-skill",
            "--json",
        ])
        self.assertEqual((explicit_code, explicit_stderr), (0, ""))
        self.assertEqual(json.loads(explicit_stdout)["code"], "SKILL_EXPLICIT_ID")

        self.create_skill("alpha-skill", active=True)
        self.create_skill("beta-skill", active=True)
        ambiguous_code, ambiguous_stdout, ambiguous_stderr = self.invoke([
            "skill", "resolve",
            "--skill-library", str(self.library),
            "--automatic-candidate-id", "alpha-skill",
            "--automatic-candidate-id", "beta-skill",
            "--policy", str(self.policy),
            "--json",
        ])
        self.assertEqual((ambiguous_code, ambiguous_stderr), (1, ""))
        self.assertEqual(json.loads(ambiguous_stdout)["code"], "SKILL_AMBIGUOUS")

    def test_prepare_preview_is_pure_and_apply_delegates_once(self) -> None:
        source = self.root / "draft-source"
        write_source_revision(source, skill_id="draft-skill")
        before = snapshot(self.root)
        base = [
            "skill", "prepare",
            "--skill-library", str(self.library),
            "--skill-id", "draft-skill",
            "--source-revision", str(source),
            "--revision-date", "2026-08-22",
            "--json",
        ]
        exit_code, stdout, stderr = self.invoke(base)
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["code"], "SKILL_PREPARE_PREVIEW_READY")
        self.assertEqual(snapshot(self.root), before)

        completed = OperationResult(
            "completed", "SKILL_DRAFT_CREATED", "created", {}, "review"
        )
        with patch("agentic_folders.cli.apply_skill_draft", return_value=completed) as apply:
            apply_code, apply_stdout, apply_stderr = self.invoke([*base[:-1], "--apply", "--json"])
        self.assertEqual((apply_code, apply_stderr), (0, ""))
        self.assertEqual(json.loads(apply_stdout)["code"], "SKILL_DRAFT_CREATED")
        apply.assert_called_once()

    def test_activate_requires_exact_approval_and_apply_delegates_once(self) -> None:
        approval, approval_data, base = self.activation_fixture()
        before = snapshot(self.root)
        exit_code, stdout, stderr = self.invoke(base)
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["code"], "SKILL_ACTIVATION_PREVIEW_READY")
        self.assertEqual(snapshot(self.root), before)

        completed = OperationResult(
            "completed", "SKILL_ACTIVATED", "activated", {}, "sync"
        )
        with patch("agentic_folders.cli.apply_skill_activation", return_value=completed) as apply:
            apply_code, apply_stdout, apply_stderr = self.invoke([*base[:-1], "--apply", "--json"])
        self.assertEqual((apply_code, apply_stderr), (0, ""))
        self.assertEqual(json.loads(apply_stdout)["code"], "SKILL_ACTIVATED")
        apply.assert_called_once()

        write_json(approval, {key: value for key, value in approval_data.items() if key != "sourcesDigest"})
        missing_code, missing_stdout, missing_stderr = self.invoke(base)
        self.assertEqual((missing_code, missing_stderr), (1, ""))
        self.assertEqual(json.loads(missing_stdout)["code"], "SKILL_APPROVAL_INVALID")

    def test_activation_cli_accepts_sha256_empty_for_absent_optional_sources(self) -> None:
        skill_id = "manual-skill"
        source = self.root / "manual-source"
        write_source_revision(source, skill_id=skill_id)
        (source / "references" / "sources.md").unlink()
        (source / "references").rmdir()
        fingerprint = fingerprint_skill_revision(source, revision_date=REVISION_DATE)
        skill_root = self.library / skill_id
        revision_root = skill_root / "revisions" / fingerprint.revision_id
        revision_root.parent.mkdir(parents=True)
        os.rename(source, revision_root)
        metadata_sha = write_skill_metadata(
            skill_root,
            metadata_data(
                skill_id=skill_id,
                display_name="Manual Skill",
                review_revision=fingerprint.revision_id,
            ),
        )
        approval = self.root / "manual-skill-approval.json"
        write_json(approval, {
            "approvalId": "approval-20260822-manual-skill",
            "skillId": skill_id,
            "reviewRevision": fingerprint.revision_id,
            "revisionDigest": fingerprint.tree_digest,
            "invocationMode": "automatic",
            "allowReviewedScripts": False,
            "replacedActiveRevision": None,
            "sourcesDigest": hashlib.sha256(b"").hexdigest(),
            "forwardTestDigest": None,
        })

        exit_code, stdout, stderr = self.invoke([
            "skill", "activate",
            "--skill-library", str(self.library),
            "--skill-id", skill_id,
            "--approval", str(approval),
            "--expected-metadata-sha256", metadata_sha,
            "--json",
        ])

        self.assertEqual((exit_code, stderr), (0, ""))
        result = json.loads(stdout)
        self.assertEqual(result["code"], "SKILL_ACTIVATION_PREVIEW_READY")
        self.assertEqual(
            result["evidence"]["sourcesDigest"],
            hashlib.sha256(b"").hexdigest(),
        )

    def test_sync_preview_is_pure_apply_materializes_and_skill_id_only_restricts(self) -> None:
        self.create_skill("alpha-skill", active=True)
        self.create_skill("beta-skill", active=True)
        before = snapshot(self.root)
        base = [
            "skill", "sync",
            "--skill-library", str(self.library),
            "--policy", str(self.policy),
            "--machine-config", str(self.machine),
            "--skill-id", "alpha-skill",
            "--json",
        ]
        exit_code, stdout, stderr = self.invoke(base)
        self.assertEqual((exit_code, stderr), (0, ""))
        preview = json.loads(stdout)
        self.assertEqual(preview["code"], "SKILL_SYNC_PREVIEW_READY")
        self.assertEqual(preview["evidence"]["skillIds"], ["alpha-skill"])
        self.assertEqual(snapshot(self.root), before)

        with patch("agentic_folders.cli.apply_skill_activation") as activate:
            apply_code, apply_stdout, apply_stderr = self.invoke([*base[:-1], "--apply", "--json"])
        self.assertEqual((apply_code, apply_stderr), (0, ""))
        self.assertEqual(json.loads(apply_stdout)["code"], "SKILL_SYNC_COMPLETED")
        activate.assert_not_called()
        self.assertTrue((self.local_skills / "alpha-skill" / "SKILL.md").is_file())
        self.assertFalse((self.local_skills / "beta-skill").exists())

    def test_sync_reports_partial_application_when_a_later_skill_fails(self) -> None:
        for skill_id in ("alpha-skill", "beta-skill", "gamma-skill"):
            self.create_skill(skill_id, active=True)
        completed = OperationResult(
            "completed", "SKILL_MATERIALIZED", "installed", {}, "refresh"
        )
        failed = OperationResult(
            "blocked", "SKILL_CHANGED", "changed", {}, "re-plan"
        )
        arguments = [
            "skill", "sync",
            "--skill-library", str(self.library),
            "--policy", str(self.policy),
            "--machine-config", str(self.machine),
            "--apply",
            "--json",
        ]
        with patch(
            "agentic_folders.cli.apply_skill_materialization",
            side_effect=(completed, failed),
        ) as apply:
            exit_code, stdout, stderr = self.invoke(arguments)
        self.assertEqual((exit_code, stderr), (1, ""))
        result = json.loads(stdout)
        self.assertEqual(result["code"], "SKILL_CHANGED")
        self.assertTrue(result["evidence"]["partialApplied"])
        self.assertEqual(result["evidence"]["materializedSkillIds"], ["alpha-skill"])
        self.assertEqual(result["evidence"]["failingSkillId"], "beta-skill")
        self.assertEqual(apply.call_count, 2)

        with patch(
            "agentic_folders.cli.apply_skill_materialization",
            side_effect=(completed, OSError("private filesystem race")),
        ):
            io_code, io_stdout, io_stderr = self.invoke(arguments)
        self.assertEqual((io_code, io_stderr), (1, ""))
        io_result = json.loads(io_stdout)
        self.assertEqual(io_result["code"], "OPERATION_IO_FAILED")
        self.assertTrue(io_result["evidence"]["partialApplied"])
        self.assertEqual(io_result["evidence"]["materializedSkillIds"], ["alpha-skill"])
        self.assertEqual(io_result["evidence"]["failingSkillId"], "beta-skill")
        self.assertNotIn("private filesystem race", io_stdout)

    def test_handler_os_errors_are_one_redacted_result_for_explicit_and_process_argv(self) -> None:
        self.create_skill("sample-skill", active=True)
        private_path = str(self.root / "private-race")
        with (
            patch("agentic_folders.cli.validate_skill_library", return_value=()),
            patch.object(Path, "iterdir", side_effect=PermissionError(private_path)),
        ):
            exit_code, stdout, stderr = self.invoke([
                "skill", "validate", "--skill-library", str(self.library), "--json",
            ])
        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(len(stdout.splitlines()), 1)
        self.assertEqual(json.loads(stdout)["code"], "OPERATION_IO_FAILED")
        self.assertNotIn(private_path, stdout)
        self.assertNotIn("Traceback", stdout)

        process_argv = [
            "agentic-folders", "skill", "validate",
            "--skill-library", str(self.library), "--json",
        ]
        process_stdout, process_stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", process_argv),
            patch("agentic_folders.cli.validate_skill_library", return_value=()),
            patch.object(Path, "iterdir", side_effect=FileNotFoundError(private_path)),
            redirect_stdout(process_stdout),
            redirect_stderr(process_stderr),
        ):
            process_code = main(None)
        self.assertEqual((process_code, process_stderr.getvalue()), (1, ""))
        self.assertEqual(json.loads(process_stdout.getvalue())["code"], "OPERATION_IO_FAILED")
        self.assertNotIn(private_path, process_stdout.getvalue())

        with (
            patch("agentic_folders.cli.validate_skill_library", return_value=()),
            patch.object(Path, "iterdir", side_effect=OSError(private_path)),
        ):
            human_code, human_stdout, human_stderr = self.invoke([
                "skill", "validate", "--skill-library", str(self.library),
            ])
        self.assertEqual((human_code, human_stdout), (1, ""))
        self.assertIn("OPERATION_IO_FAILED", human_stderr)
        self.assertNotIn(private_path, human_stderr)
        self.assertNotIn("Traceback", human_stderr)

    def test_activation_approval_rejects_duplicate_json_keys_redacted(self) -> None:
        approval, approval_data, arguments = self.activation_fixture()
        rejected = "private duplicate approval id"
        original_field = (
            f'"approvalId": "{approval_data["approvalId"]}",'
        )
        duplicate = approval.read_text(encoding="utf-8").replace(
            original_field,
            original_field + "\n"
            f'  "approvalId": "{rejected}",',
            1,
        )
        approval.write_text(duplicate, encoding="utf-8")

        exit_code, stdout, stderr = self.invoke(arguments)

        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(json.loads(stdout)["code"], "SKILL_APPROVAL_JSON")
        self.assertNotIn(rejected, stdout)
        self.assertNotIn(str(self.root), stdout)

    def test_approval_read_rejects_hardlinks_oversize_and_path_replacement(self) -> None:
        approval, approval_data, arguments = self.activation_fixture()
        hardlink = self.root / "approval-hardlink.json"
        os.link(approval, hardlink)
        hardlink_code, hardlink_stdout, hardlink_stderr = self.invoke(arguments)
        self.assertEqual((hardlink_code, hardlink_stderr), (1, ""))
        self.assertEqual(json.loads(hardlink_stdout)["code"], "SKILL_APPROVAL_UNSAFE")
        hardlink.unlink()

        approval.write_bytes(b"{" + b"x" * 70000 + b"}")
        oversized_code, oversized_stdout, oversized_stderr = self.invoke(arguments)
        self.assertEqual((oversized_code, oversized_stderr), (1, ""))
        self.assertEqual(
            json.loads(oversized_stdout)["code"],
            "SKILL_APPROVAL_TOO_LARGE",
        )
        write_json(approval, approval_data)

        preserved = self.root / "preserved-approval.json"

        def replace_after_lstat(_path: Path) -> None:
            os.replace(approval, preserved)
            write_json(approval, approval_data)

        with patch(
            "agentic_folders.cli._stable_input_after_lstat",
            side_effect=replace_after_lstat,
        ):
            replaced_code, replaced_stdout, replaced_stderr = self.invoke(arguments)
        self.assertEqual((replaced_code, replaced_stderr), (1, ""))
        self.assertEqual(json.loads(replaced_stdout)["code"], "OPERATION_IO_FAILED")
        self.assertNotIn(str(self.root), replaced_stdout)

        write_json(approval, approval_data)

        def change_same_file_after_lstat(_path: Path) -> None:
            with approval.open("ab") as handle:
                handle.write(b" ")

        with patch(
            "agentic_folders.cli._stable_input_after_lstat",
            side_effect=change_same_file_after_lstat,
        ):
            changed_code, changed_stdout, changed_stderr = self.invoke(arguments)
        self.assertEqual((changed_code, changed_stderr), (1, ""))
        self.assertEqual(json.loads(changed_stdout)["code"], "OPERATION_IO_FAILED")
        self.assertNotIn(str(self.root), changed_stdout)

    def test_approval_read_detects_change_during_single_descriptor_read(self) -> None:
        approval, _approval_data, arguments = self.activation_fixture()

        def change_after_read(_descriptor: int, _path: Path) -> None:
            with approval.open("ab") as handle:
                handle.write(b" ")

        with patch(
            "agentic_folders.cli._stable_input_after_read",
            side_effect=change_after_read,
        ):
            exit_code, stdout, stderr = self.invoke(arguments)
        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(json.loads(stdout)["code"], "OPERATION_IO_FAILED")
        self.assertNotIn(str(self.root), stdout)

    def test_approval_read_rejects_final_and_parent_symlinks_when_supported(self) -> None:
        approval, _approval_data, arguments = self.activation_fixture()
        final_link = self.root / "approval-link.json"
        try:
            final_link.symlink_to(approval)
        except OSError as error:
            self.skipTest(f"approval symlink fixtures unavailable: {error}")
        final_arguments = list(arguments)
        final_arguments[final_arguments.index("--approval") + 1] = str(final_link)
        final_code, final_stdout, final_stderr = self.invoke(final_arguments)
        self.assertEqual((final_code, final_stderr), (1, ""))
        self.assertEqual(json.loads(final_stdout)["code"], "SKILL_APPROVAL_UNSAFE")

        real_parent = self.root / "real-approval-parent"
        real_parent.mkdir()
        parent_approval = real_parent / "approval.json"
        parent_approval.write_bytes(approval.read_bytes())
        linked_parent = self.root / "linked-approval-parent"
        linked_parent.symlink_to(real_parent, target_is_directory=True)
        parent_arguments = list(arguments)
        parent_arguments[parent_arguments.index("--approval") + 1] = str(
            linked_parent / "approval.json"
        )
        parent_code, parent_stdout, parent_stderr = self.invoke(parent_arguments)
        self.assertEqual((parent_code, parent_stderr), (1, ""))
        self.assertEqual(json.loads(parent_stdout)["code"], "SKILL_APPROVAL_UNSAFE")

    def test_approval_read_rejects_parent_rebinding_to_renamed_original(self) -> None:
        approval, _approval_data, arguments = self.activation_fixture()
        parent = self.root / "approval-rebind-parent"
        parent.mkdir()
        rebound_approval = parent / "approval.json"
        rebound_approval.write_bytes(approval.read_bytes())
        rebound_arguments = list(arguments)
        rebound_arguments[rebound_arguments.index("--approval") + 1] = str(
            rebound_approval
        )
        preserved_parent = self.root / "approval-rebind-parent-preserved"

        def rebind_parent(*_args: object) -> None:
            os.rename(parent, preserved_parent)
            self.create_directory_link(parent, preserved_parent)

        with patch(
            "agentic_folders.cli._stable_input_after_lstat",
            side_effect=rebind_parent,
        ):
            exit_code, stdout, stderr = self.invoke(rebound_arguments)
        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(json.loads(stdout)["code"], "SKILL_APPROVAL_UNSAFE")
        self.assertNotIn(str(self.root), stdout)
        self.assertEqual(
            (preserved_parent / "approval.json").read_bytes(),
            approval.read_bytes(),
        )

    def test_approval_read_rejects_final_link_to_renamed_original_when_supported(self) -> None:
        approval, _approval_data, arguments = self.activation_fixture()
        final_path = self.root / "approval-final-rebind.json"
        final_path.write_bytes(approval.read_bytes())
        final_arguments = list(arguments)
        final_arguments[final_arguments.index("--approval") + 1] = str(final_path)
        preserved_final = self.root / "approval-final-rebind-preserved.json"

        def rebind_final(*_args: object) -> None:
            os.rename(final_path, preserved_final)
            try:
                final_path.symlink_to(preserved_final)
            except OSError as error:
                self.skipTest(f"approval final-link fixture unavailable: {error}")

        with patch(
            "agentic_folders.cli._stable_input_after_lstat",
            side_effect=rebind_final,
        ):
            exit_code, stdout, stderr = self.invoke(final_arguments)
        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(json.loads(stdout)["code"], "SKILL_APPROVAL_UNSAFE")
        self.assertNotIn(str(self.root), stdout)
        self.assertEqual(preserved_final.read_bytes(), approval.read_bytes())

    def test_posix_parent_open_closes_new_and_retained_descriptors_on_fstat_error(self) -> None:
        _approval, _approval_data, arguments = self.activation_fixture()
        directory_stat = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755)

        def fstat(descriptor: int):
            if descriptor == 101:
                return directory_stat
            raise OSError("intermediate parent fstat failure")

        with (
            patch("agentic_folders.cli._approval_uses_posix_dirfds", return_value=True),
            patch("agentic_folders.cli.os.open", side_effect=(101, 102)),
            patch("agentic_folders.cli.os.fstat", side_effect=fstat),
            patch("agentic_folders.cli.os.close") as close,
        ):
            exit_code, stdout, stderr = self.invoke(arguments)
        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(len(stdout.splitlines()), 1)
        self.assertEqual(json.loads(stdout)["code"], "OPERATION_IO_FAILED")
        self.assertNotIn(str(self.root), stdout)
        self.assertEqual(close.call_args_list, [call(102), call(101)])

    def test_posix_final_open_closes_file_and_all_parent_descriptors_on_fstat_error(self) -> None:
        _approval, _approval_data, arguments = self.activation_fixture()
        with (
            patch("agentic_folders.cli._approval_uses_posix_dirfds", return_value=True),
            patch(
                "agentic_folders.cli._posix_approval_parent_chain",
                return_value=[201, 202],
            ),
            patch("agentic_folders.cli._posix_approval_chain_matches", return_value=True),
            patch("agentic_folders.cli.os.open", return_value=203),
            patch(
                "agentic_folders.cli.os.fstat",
                side_effect=OSError("final approval fstat failure"),
            ),
            patch("agentic_folders.cli.os.close") as close,
        ):
            exit_code, stdout, stderr = self.invoke(arguments)
        self.assertEqual((exit_code, stderr), (1, ""))
        self.assertEqual(len(stdout.splitlines()), 1)
        self.assertEqual(json.loads(stdout)["code"], "OPERATION_IO_FAILED")
        self.assertNotIn(str(self.root), stdout)
        self.assertEqual(close.call_args_list, [call(203), call(202), call(201)])

    def test_json_is_one_redacted_object_and_missing_configuration_paths_exit_two(self) -> None:
        self.create_skill("sample-skill", active=True)
        exit_code, stdout, stderr = self.invoke([
            "skill", "resolve",
            "--skill-library", str(self.library),
            "--automatic-candidate-id", "sample-skill",
            "--policy", str(self.policy),
            "--json",
        ])
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(len(stdout.splitlines()), 1)
        self.assertEqual(
            tuple(json.loads(stdout)),
            ("status", "code", "message", "evidence", "recovery"),
        )
        self.assertNotIn(str(self.root), stdout)

        missing_code, missing_stdout, missing_stderr = self.invoke([
            "skill", "validate",
            "--skill-library", str(self.root / "missing-library"),
            "--json",
        ])
        self.assertEqual((missing_code, missing_stderr), (2, ""))
        self.assertEqual(json.loads(missing_stdout)["code"], "CONFIGURATION_PATH_ERROR")
        self.assertNotIn(str(self.root), missing_stdout)

    def test_no_forbidden_skill_command_exists(self) -> None:
        forbidden = (
            "run-script",
            "research",
            "watch",
            "remote",
            "deploy",
            "publish",
            "authorize",
        )
        for command in forbidden:
            with self.subTest(command=command):
                exit_code, stdout, stderr = self.invoke(["skill", command])
                self.assertEqual((exit_code, stdout), (2, ""))
                self.assertIn("CLI_USAGE", stderr)


if __name__ == "__main__":
    unittest.main()
