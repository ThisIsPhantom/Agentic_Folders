"""Offline Git lifecycle tests for Agentic Folders v2."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, fields, replace
from datetime import datetime, timedelta, timezone
import hashlib
import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agentic_folders import git_preflight as git_preflight_module
from agentic_folders.git_preflight import (
    CheckReceipt,
    GitPreflightError,
    CleanupAction,
    CleanupPlan,
    IntegrationPlan,
    PostFetchEvidence,
    RemoteAction,
    RemoteVerificationEvidence,
    compute_review_evidence,
    evaluate_post_fetch,
    inspect_registered_clone,
    observe_post_fetch,
    plan_cleanup,
    plan_integration,
    resolve_current_code_project,
    record_check_receipt,
    verify_remote_result,
)
from agentic_folders.models import (
    IntegrationMode,
    OperationResult,
    ProjectKind,
    ProjectStatus,
)
from agentic_folders.policy import MachineConfig, parse_policy_data
from agentic_folders.registry import ProjectRecord, Registry
from agentic_folders.tasks import (
    ApprovalEvidence,
    CheckRecord,
    ReviewEvidence,
    TaskState,
    TaskStatus,
    record_approval,
    record_review,
    transition_task,
)


class LocalGitFixture(unittest.TestCase):
    """A seed, bare origin, and two clones with no network remote."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            probe = subprocess.run(
                ["git", "--version"],
                shell=False,
                check=False,
                text=True,
                encoding="utf-8",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except FileNotFoundError as error:
            raise unittest.SkipTest(f"git executable unavailable: {error}") from error
        if probe.returncode != 0:
            error = probe.stderr.strip() or f"exit code {probe.returncode}"
            raise unittest.SkipTest(f"git executable unavailable: {error}")

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.sync_root = self.root / "sync"
        self.clone_root = self.root / "clones"
        self.task_root = self.root / "tasks"
        self.runtime_root = self.root / "runtime"
        self.skill_root = self.root / "skills"
        self.fixture_root = self.root / "fixtures"
        for path in (
            self.sync_root,
            self.clone_root,
            self.task_root,
            self.runtime_root,
            self.skill_root,
            self.fixture_root,
        ):
            path.mkdir()

        self.seed = self.fixture_root / "seed"
        self.origin = self.fixture_root / "origin.git"
        self.primary = self.clone_root / "sample-app"
        self.second = self.fixture_root / "second"
        self.git(self.fixture_root, "init", "-b", "main", str(self.seed))
        self.configure_repository(self.seed)
        (self.seed / "README.md").write_text("initial\n", encoding="utf-8")
        self.git(self.seed, "add", "README.md")
        self.git(self.seed, "commit", "-m", "initial")
        self.git(self.fixture_root, "init", "--bare", str(self.origin))
        self.git(self.seed, "remote", "add", "origin", str(self.origin))
        self.git(self.seed, "push", "-u", "origin", "main")
        self.git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        self.git(self.fixture_root, "clone", str(self.origin), str(self.primary))
        self.git(self.fixture_root, "clone", str(self.origin), str(self.second))
        self.configure_repository(self.primary)
        self.configure_repository(self.second)

        self.machine = MachineConfig(
            {
                "sync-projects": self.sync_root.resolve(),
                "local-clones": self.clone_root.resolve(),
                "local-tasks": self.task_root.resolve(),
                "local-runtime": self.runtime_root.resolve(),
                "local-skills": self.skill_root.resolve(),
            }
        )
        self.project = ProjectRecord(
            id="sample-app",
            name="Sample Application",
            kind=ProjectKind.CODE,
            aliases=("sample app",),
            workspace_context="project-registry/projects/sample-app/CONTEXT.md",
            domain_contexts=("domains/example-labs/CONTEXT.md",),
            status=ProjectStatus.ACTIVE,
            archive_path=None,
            repository="git.example.invalid/example-labs/sample-app",
            clone_url=str(self.origin.resolve()),
            local_directory="sample-app",
            default_branch="main",
            integration_mode=IntegrationMode.PULL_REQUEST,
        )
        self.observed_at = datetime(2026, 8, 21, 9, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def git(
        self,
        cwd: Path,
        *arguments: str,
        check: bool = True,
        input_text: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=cwd,
            shell=False,
            check=False,
            text=True,
            encoding="utf-8",
            input=input_text,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if check and completed.returncode != 0:
            self.fail(
                f"fixture git command failed ({completed.returncode}): "
                f"git {' '.join(arguments)}\n{completed.stdout}{completed.stderr}"
            )
        return completed

    def configure_repository(self, repository: Path) -> None:
        self.git(repository, "config", "user.name", "Fixture User")
        self.git(repository, "config", "user.email", "fixture@example.invalid")
        self.git(repository, "config", "commit.gpgSign", "false")
        self.git(repository, "config", "core.autocrlf", "false")

    def sha(self, repository: Path, revision: str) -> str:
        return self.git(repository, "rev-parse", revision).stdout.strip()


class GitPreflightTests(LocalGitFixture):
    def test_registered_clone_reports_exact_identity_basis_and_worktrees(self) -> None:
        before = datetime.now(timezone.utc)
        evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )
        after = datetime.now(timezone.utc)

        self.assertEqual(evidence.repository, self.project.repository)
        self.assertEqual(evidence.default_branch, "main")
        self.assertEqual(evidence.remote_ref, "origin/main")
        self.assertEqual(evidence.remote_sha, self.sha(self.primary, "origin/main"))
        self.assertTrue(evidence.clean)
        self.assertEqual(evidence.primary_branch, "main")
        self.assertEqual(evidence.tracking_ref, "origin/main")
        self.assertEqual(evidence.ahead_count, 0)
        self.assertEqual(evidence.behind_count, 0)
        self.assertFalse(evidence.diverged)
        self.assertTrue(evidence.sync_plane_excluded)
        self.assertEqual(evidence.recommendation, "create_task_worktree")
        self.assertLessEqual(before, evidence.observed_at)
        self.assertLessEqual(evidence.observed_at, after)
        self.assertEqual(
            tuple(worktree.path for worktree in evidence.worktrees),
            (self.primary.resolve(),),
        )
        post_fetch = observe_post_fetch(
            self.project,
            machine_config=self.machine,
        )
        self.assertEqual(post_fetch.repository, self.project.repository)
        self.assertEqual(post_fetch.observed_sha, evidence.remote_sha)

    def test_preflight_rejects_identity_branch_and_root_without_private_values(self) -> None:
        cases: list[tuple[str, ProjectRecord, Path]] = [
            (
                "IDENTITY_MISMATCH",
                replace(
                    self.project,
                    clone_url="https://credential@example.invalid/private.git",
                ),
                self.primary,
            ),
            (
                "REMOTE_BRANCH_MISSING",
                replace(self.project, default_branch="trunk"),
                self.primary,
            ),
        ]
        synced_clone = self.sync_root / "sample-app"
        self.git(self.sync_root, "clone", str(self.origin), str(synced_clone))
        cases.append(("PATH_OUTSIDE_ROOT", self.project, synced_clone))

        for code, project, clone_path in cases:
            with self.subTest(code=code):
                with self.assertRaises(GitPreflightError) as raised:
                    inspect_registered_clone(
                        project,
                        machine_config=self.machine,
                        clone_path=clone_path,
                    )
                self.assertEqual(raised.exception.code, code)
                diagnostic = str(raised.exception)
                self.assertNotIn("credential", diagnostic)
                self.assertNotIn(str(self.root), diagnostic)

    def test_v1_default_branch_requires_one_verified_remote_head_target(self) -> None:
        v1_project = replace(self.project, default_branch=None)
        evidence = inspect_registered_clone(
            v1_project,
            machine_config=self.machine,
        )
        self.assertEqual(evidence.default_branch, "main")

        self.git(
            self.primary,
            "symbolic-ref",
            "--delete",
            "refs/remotes/origin/HEAD",
        )
        with self.assertRaises(GitPreflightError) as missing:
            inspect_registered_clone(
                v1_project,
                machine_config=self.machine,
            )
        self.assertEqual(missing.exception.code, "REMOTE_BRANCH_MISSING")

    def test_v1_default_branch_rejects_ambiguous_remote_head_metadata(self) -> None:
        common = Path(self.git(self.primary, "rev-parse", "--git-common-dir").stdout.strip())
        if not common.is_absolute():
            common = self.primary / common
        remote_head = common.resolve() / "refs" / "remotes" / "origin" / "HEAD"
        remote_head.write_text(
            "ref: refs/remotes/origin/main\nref: refs/remotes/origin/trunk\n",
            encoding="utf-8",
        )

        with self.assertRaises(GitPreflightError) as raised:
            inspect_registered_clone(
                replace(self.project, default_branch=None),
                machine_config=self.machine,
            )
        self.assertEqual(raised.exception.code, "AMBIGUOUS_DEFAULT_BRANCH")

    def test_current_code_project_resolves_one_canonical_remote_identity(self) -> None:
        registry = Registry(source_version=2, projects=(self.project,))
        resolved = resolve_current_code_project(
            registry,
            current_path=self.primary,
            machine_config=self.machine,
        )
        self.assertEqual(resolved.id, "sample-app")

    def test_current_code_project_rejects_conflicting_registered_origin_urls(self) -> None:
        other_origin = self.fixture_root / "other.git"
        self.git(self.fixture_root, "init", "--bare", str(other_origin))
        self.git(self.primary, "remote", "set-url", "--add", "origin", str(other_origin))
        other = replace(
            self.project,
            id="other-app",
            name="Other Application",
            aliases=("other app",),
            repository="git.example.invalid/example-labs/other-app",
            clone_url=str(other_origin.resolve()),
            local_directory="other-app",
        )

        with self.assertRaises(GitPreflightError) as raised:
            resolve_current_code_project(
                Registry(source_version=2, projects=(self.project, other)),
                current_path=self.primary,
                machine_config=self.machine,
            )
        self.assertEqual(raised.exception.code, "IDENTITY_MISMATCH")
        self.assertNotIn(str(other_origin), str(raised.exception))

    def test_preflight_uses_latest_fetched_remote_sha_not_local_main(self) -> None:
        local_main = self.sha(self.primary, "main")
        (self.second / "upstream.txt").write_text("advanced\n", encoding="utf-8")
        self.git(self.second, "add", "upstream.txt")
        self.git(self.second, "commit", "-m", "advance origin")
        self.git(self.second, "push", "origin", "main")
        self.git(self.primary, "fetch", "origin")

        evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )
        self.assertNotEqual(evidence.remote_sha, local_main)
        self.assertEqual(evidence.remote_sha, self.sha(self.primary, "origin/main"))

    def test_clean_ahead_primary_is_preserved_for_a_separate_worktree(self) -> None:
        (self.primary / "ahead.txt").write_text(
            "local unique commit\n",
            encoding="utf-8",
            newline="\n",
        )
        self.git(self.primary, "add", "ahead.txt")
        self.git(self.primary, "commit", "-m", "local ahead")

        evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )
        self.assertTrue(evidence.clean)
        self.assertEqual(evidence.tracking_ref, "origin/main")
        self.assertEqual((evidence.ahead_count, evidence.behind_count), (1, 0))
        self.assertFalse(evidence.diverged)
        self.assertEqual(evidence.recommendation, "separate_worktree")

    def test_clean_behind_primary_reports_remote_distance(self) -> None:
        (self.second / "behind.txt").write_text(
            "remote advance\n",
            encoding="utf-8",
            newline="\n",
        )
        self.git(self.second, "add", "behind.txt")
        self.git(self.second, "commit", "-m", "remote ahead")
        self.git(self.second, "push", "origin", "main")
        self.git(self.primary, "fetch", "origin")

        evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )
        self.assertTrue(evidence.clean)
        self.assertEqual((evidence.ahead_count, evidence.behind_count), (0, 1))
        self.assertFalse(evidence.diverged)
        self.assertEqual(evidence.recommendation, "create_task_worktree")

    def test_clean_diverged_primary_reports_both_sides_and_preservation(self) -> None:
        (self.primary / "local.txt").write_text(
            "local commit\n",
            encoding="utf-8",
            newline="\n",
        )
        self.git(self.primary, "add", "local.txt")
        self.git(self.primary, "commit", "-m", "local diverged commit")
        (self.second / "remote.txt").write_text(
            "remote commit\n",
            encoding="utf-8",
            newline="\n",
        )
        self.git(self.second, "add", "remote.txt")
        self.git(self.second, "commit", "-m", "remote diverged commit")
        self.git(self.second, "push", "origin", "main")
        self.git(self.primary, "fetch", "origin")

        evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )
        self.assertTrue(evidence.clean)
        self.assertEqual((evidence.ahead_count, evidence.behind_count), (1, 1))
        self.assertTrue(evidence.diverged)
        self.assertEqual(evidence.recommendation, "separate_worktree")

    def test_preflight_rejects_any_registered_worktree_inside_sync_plane(self) -> None:
        synced_worktree = self.sync_root / "unsafe-task"
        self.git(
            self.primary,
            "worktree",
            "add",
            "-b",
            "codex/20260821-bad0cafe-unsafe",
            str(synced_worktree),
            "origin/main",
        )

        with self.assertRaises(GitPreflightError) as raised:
            inspect_registered_clone(
                self.project,
                machine_config=self.machine,
            )
        self.assertEqual(raised.exception.code, "PATH_OUTSIDE_ROOT")
        self.assertNotIn(str(synced_worktree), str(raised.exception))

    def test_dirty_primary_is_preserved_when_fixture_creates_isolated_worktree(self) -> None:
        dirty_file = self.primary / "private-notes.txt"
        original_bytes = b"unrelated local work\x00preserve\n"
        dirty_file.write_bytes(original_bytes)
        evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )
        self.assertFalse(evidence.clean)
        self.assertEqual(evidence.recommendation, "separate_worktree")

        task_worktree = self.task_root / "sample-app" / "20260821-deadbeef"
        task_worktree.parent.mkdir()
        self.git(
            self.primary,
            "worktree",
            "add",
            "-b",
            "codex/20260821-deadbeef-isolated",
            str(task_worktree),
            "origin/main",
        )
        self.assertEqual(dirty_file.read_bytes(), original_bytes)
        self.assertFalse((task_worktree / dirty_file.name).exists())

    def test_local_only_fixture_keeps_main_idle_and_has_no_remote(self) -> None:
        local = self.clone_root / "pocket-tool"
        task = self.task_root / "pocket-tool" / "20260821-feedface"
        self.git(self.clone_root, "init", "-b", "main", str(local))
        self.configure_repository(local)
        (local / "README.md").write_text("local only\n", encoding="utf-8")
        self.git(local, "add", "README.md")
        self.git(local, "commit", "-m", "local basis")
        task.parent.mkdir()
        self.git(
            local,
            "worktree",
            "add",
            "-b",
            "codex/20260821-feedface-first-task",
            str(task),
            "main",
        )

        self.assertEqual(self.git(local, "remote").stdout, "")
        self.assertEqual(self.git(local, "branch", "--show-current").stdout.strip(), "main")
        self.assertEqual(
            self.git(task, "branch", "--show-current").stdout.strip(),
            "codex/20260821-feedface-first-task",
        )

    def test_read_only_runner_sanitizes_hostile_git_environment(self) -> None:
        global_config = self.fixture_root / "hostile-global.gitconfig"
        system_config = self.fixture_root / "hostile-system.gitconfig"
        global_config.write_text(
            "[core]\n\tbare = true\n[status]\n\tshowUntrackedFiles = no\n",
            encoding="utf-8",
            newline="\n",
        )
        system_config.write_text(
            "[core]\n\tworktree = nowhere\n",
            encoding="utf-8",
            newline="\n",
        )
        shallow_file = self.fixture_root / "hostile-shallow"
        shallow_file.write_text("", encoding="utf-8", newline="\n")
        trace_file = self.fixture_root / "git-trace.txt"
        trace2_file = self.fixture_root / "git-trace2.json"
        expected_ref = self.sha(self.primary, "origin/main")
        hostile = {
            "GIT_DIR": str(self.origin),
            "GIT_WORK_TREE": str(self.sync_root),
            "GIT_INDEX_FILE": str(self.fixture_root / "hostile-index"),
            "GIT_OBJECT_DIRECTORY": str(self.fixture_root / "objects"),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(self.fixture_root / "alternate"),
            "GIT_COMMON_DIR": str(self.origin),
            "GIT_EXTERNAL_DIFF": "hostile-external-diff",
            "GIT_DIFF_OPTS": "--stat",
            "GIT_CONFIG_PARAMETERS": "'core.bare=true'",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.bare",
            "GIT_CONFIG_VALUE_0": "true",
            "GIT_CONFIG_KEY_77": "diff.external",
            "GIT_CONFIG_VALUE_77": "hostile-helper",
            "GIT_CONFIG_GLOBAL": str(global_config),
            "GIT_CONFIG_SYSTEM": str(system_config),
            "GIT_SHALLOW_FILE": str(shallow_file),
            "GIT_NAMESPACE": "hostile-namespace",
            "GIT_TRACE": str(trace_file),
            "GIT_TRACE2_EVENT": str(trace2_file),
            "UNLISTED_HOSTILE": "must-not-be-inherited",
        }
        with patch.dict(os.environ, hostile, clear=False), patch(
            "agentic_folders.git_preflight.subprocess.run",
            wraps=subprocess.run,
        ) as captured:
            evidence = inspect_registered_clone(
                self.project,
                machine_config=self.machine,
            )

        self.assertEqual(evidence.repository, self.project.repository)
        self.assertEqual(evidence.remote_sha, expected_ref)
        self.assertEqual(self.sha(self.primary, "origin/main"), expected_ref)
        self.assertFalse(trace_file.exists())
        self.assertFalse(trace2_file.exists())
        self.assertTrue(captured.call_args_list)
        allowed = {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
            "TEMP",
            "TMP",
            "TMPDIR",
            "GIT_OPTIONAL_LOCKS",
            "GIT_TERMINAL_PROMPT",
            "GIT_CONFIG_NOSYSTEM",
            "GIT_CONFIG_GLOBAL",
            "GIT_CONFIG_SYSTEM",
            "GIT_ATTR_NOSYSTEM",
            "LC_ALL",
            "LANG",
        }
        for call in captured.call_args_list:
            environment = call.kwargs["env"]
            self.assertTrue({key.upper() for key in environment}.issubset(allowed))
            self.assertNotIn("UNLISTED_HOSTILE", environment)
            self.assertEqual(environment["GIT_OPTIONAL_LOCKS"], "0")
            self.assertEqual(environment["GIT_TERMINAL_PROMPT"], "0")
            self.assertEqual(environment["GIT_CONFIG_NOSYSTEM"], "1")
            self.assertEqual(environment["GIT_CONFIG_GLOBAL"], os.devnull)
            self.assertEqual(environment["GIT_CONFIG_SYSTEM"], os.devnull)
            self.assertEqual(environment["GIT_ATTR_NOSYSTEM"], "1")
            self.assertEqual(environment["LC_ALL"], "C")
            self.assertEqual(environment["LANG"], "C")
            command = call.args[0]
            self.assertEqual(
                command[:3],
                ["git", "--no-pager", "--no-replace-objects"],
            )
            if "status" in command:
                self.assertIn("status.showUntrackedFiles=all", command)
                self.assertIn("core.fsmonitor=false", command)
                self.assertIn("--untracked-files=all", command)

    def test_read_only_preflight_does_not_refresh_index_metadata(self) -> None:
        index_path = self.primary / ".git" / "index"
        original_bytes = index_path.read_bytes()
        old_timestamp = 946684800
        os.utime(index_path, (old_timestamp, old_timestamp))
        before = index_path.stat().st_mtime_ns

        inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )

        self.assertEqual(index_path.read_bytes(), original_bytes)
        self.assertEqual(index_path.stat().st_mtime_ns, before)

    def test_status_overrides_local_hidden_untracked_configuration(self) -> None:
        self.git(self.primary, "config", "status.showUntrackedFiles", "no")
        hidden = self.primary / "must-remain-visible.txt"
        hidden.write_text(
            "untracked local work\n",
            encoding="utf-8",
            newline="\n",
        )

        evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
        )

        self.assertFalse(evidence.clean)
        self.assertEqual(evidence.recommendation, "separate_worktree")
        self.assertEqual(hidden.read_text(encoding="utf-8"), "untracked local work\n")


class ReviewFingerprintTests(LocalGitFixture):
    def setUp(self) -> None:
        super().setUp()
        self.basis_sha = self.sha(self.primary, "origin/main")
        self.task_branch = "codex/20260821-12345678-review-evidence"
        self.task_worktree = self.task_root / "sample-app" / "20260821-12345678"
        self.task_worktree.parent.mkdir()
        self.git(
            self.primary,
            "worktree",
            "add",
            "-b",
            self.task_branch,
            str(self.task_worktree),
            "origin/main",
        )
        self.binary_bytes = b"\x89PNG\r\n\x1a\n\x00fixture-binary\xff"
        (self.task_worktree / "README.md").write_text(
            "initial\nreviewed task\n",
            encoding="utf-8",
            newline="\n",
        )
        (self.task_worktree / "assets.bin").write_bytes(self.binary_bytes)
        self.git(self.task_worktree, "add", "README.md", "assets.bin")
        self.git(self.task_worktree, "commit", "-m", "task change")
        self.head_sha = self.sha(self.task_worktree, "HEAD")
        initial_check = self.git(
            self.task_worktree,
            "diff",
            "--check",
            self.basis_sha,
            self.head_sha,
        )
        self.assertEqual(initial_check.returncode, 0)
        self.checks = (CheckRecord("git-diff-check", "passed"),)
        self.reviewed_at = datetime(2026, 8, 21, 10, 0, tzinfo=timezone.utc)

    def task_state(self, *, basis_sha: str | None = None) -> TaskState:
        return TaskState(
            task_id="20260821-12345678",
            project_id="sample-app",
            project_kind=ProjectKind.CODE,
            status=TaskStatus.VERIFIED,
            repository=self.project.repository,
            default_branch="main",
            integration_mode=IntegrationMode.PULL_REQUEST,
            task_branch=self.task_branch,
            worktree_path=self.task_worktree,
            basis_ref="origin/main",
            basis_sha=basis_sha or self.basis_sha,
            checks=self.checks,
        )

    def test_review_records_stable_patch_paths_modes_binary_hashes_and_git_ids(self) -> None:
        diff = self.git(
            self.task_worktree,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--binary",
            "--full-index",
            "--no-renames",
            self.basis_sha,
            self.head_sha,
        ).stdout
        expected_patch_id = self.git(
            self.task_worktree,
            "patch-id",
            "--stable",
            input_text=diff,
        ).stdout.split()[0]

        evidence = compute_review_evidence(
            self.task_worktree,
            state=self.task_state(),
            reviewed_at=self.reviewed_at,
        )

        self.assertEqual(evidence.basis_sha, self.basis_sha)
        self.assertEqual(evidence.head_sha, self.head_sha)
        self.assertEqual(evidence.tree_sha, self.sha(self.task_worktree, "HEAD^{tree}"))
        self.assertEqual(
            evidence.changed_files,
            (("README.md", "100644"), ("assets.bin", "100644")),
        )
        self.assertEqual(evidence.stable_patch_id, expected_patch_id)
        self.assertEqual(
            evidence.binary_hashes,
            (("assets.bin", hashlib.sha256(self.binary_bytes).hexdigest()),),
        )
        self.assertTrue(evidence.worktree_clean)
        self.assertTrue(evidence.head_committed)
        self.assertEqual(evidence.remote_actions, ())
        self.assertEqual(evidence.checks, self.checks)

    def test_review_uses_no_rename_detection_for_paths_and_target_modes(self) -> None:
        self.git(self.task_worktree, "mv", "README.md", "guide.md")
        self.git(self.task_worktree, "commit", "-m", "rename guide")

        evidence = compute_review_evidence(
            self.task_worktree,
            state=self.task_state(),
            reviewed_at=self.reviewed_at,
        )
        self.assertEqual(
            evidence.changed_files,
            (
                ("README.md", "000000"),
                ("assets.bin", "100644"),
                ("guide.md", "100644"),
            ),
        )

    def test_review_rejects_a_working_tree_edit_after_commit(self) -> None:
        private_text = "unreviewed private edit"
        (self.task_worktree / "README.md").write_text(private_text, encoding="utf-8")

        with self.assertRaises(GitPreflightError) as raised:
            compute_review_evidence(
                self.task_worktree,
                state=self.task_state(),
                reviewed_at=self.reviewed_at,
            )
        self.assertEqual(raised.exception.code, "DIRTY_WORKTREE_BLOCKED")
        self.assertNotIn(private_text, str(raised.exception))

    def test_review_rejects_failed_checks(self) -> None:
        state = replace(
            self.task_state(),
            checks=(CheckRecord("unit", "failed"),),
        )
        with self.assertRaises(GitPreflightError) as raised:
            compute_review_evidence(
                self.task_worktree,
                state=state,
                reviewed_at=self.reviewed_at,
            )
        self.assertEqual(raised.exception.code, "CHECKS_FAILED")

    def test_review_rejects_a_non_remote_basis_ref(self) -> None:
        with self.assertRaises(GitPreflightError) as raised:
            compute_review_evidence(
                self.task_worktree,
                state=replace(self.task_state(), basis_ref="main"),
                reviewed_at=self.reviewed_at,
            )
        self.assertEqual(raised.exception.code, "TASK_SCOPE_MISMATCH")

    def test_review_requires_basis_ref_to_equal_the_supplied_basis_sha(self) -> None:
        with self.assertRaises(GitPreflightError) as raised:
            compute_review_evidence(
                self.task_worktree,
                state=replace(self.task_state(), basis_sha=self.head_sha),
                reviewed_at=self.reviewed_at,
            )
        self.assertEqual(raised.exception.code, "TASK_SCOPE_MISMATCH")

    def test_review_rejects_head_change_during_snapshot(self) -> None:
        original_run_git = git_preflight_module._run_git
        changed = False

        def mutate_after_head(repository, arguments, **kwargs):
            nonlocal changed
            result = original_run_git(repository, arguments, **kwargs)
            if arguments == ("rev-parse", "--verify", "HEAD^{commit}") and not changed:
                changed = True
                (self.task_worktree / "late-head.txt").write_text(
                    "late head\n",
                    encoding="utf-8",
                    newline="\n",
                )
                self.git(self.task_worktree, "add", "late-head.txt")
                self.git(self.task_worktree, "commit", "-m", "late head change")
            return result

        with patch.object(
            git_preflight_module,
            "_run_git",
            side_effect=mutate_after_head,
        ):
            with self.assertRaises(GitPreflightError) as raised:
                compute_review_evidence(
                    self.task_worktree,
                    state=self.task_state(),
                    reviewed_at=self.reviewed_at,
                )
        self.assertEqual(raised.exception.code, "GIT_SNAPSHOT_CHANGED")

    def test_review_rejects_basis_ref_change_during_snapshot(self) -> None:
        original_run_git = git_preflight_module._run_git
        changed = False

        def mutate_after_diffs(repository, arguments, **kwargs):
            nonlocal changed
            result = original_run_git(repository, arguments, **kwargs)
            if arguments[:1] == ("diff",) and "--numstat" in arguments and not changed:
                changed = True
                self.git(
                    self.task_worktree,
                    "update-ref",
                    "refs/remotes/origin/main",
                    self.head_sha,
                )
            return result

        with patch.object(
            git_preflight_module,
            "_run_git",
            side_effect=mutate_after_diffs,
        ):
            with self.assertRaises(GitPreflightError) as raised:
                compute_review_evidence(
                    self.task_worktree,
                    state=self.task_state(),
                    reviewed_at=self.reviewed_at,
                )
        self.assertEqual(raised.exception.code, "GIT_SNAPSHOT_CHANGED")

    def test_review_rejects_status_change_during_snapshot(self) -> None:
        original_run_git = git_preflight_module._run_git
        changed = False

        def dirty_after_diffs(repository, arguments, **kwargs):
            nonlocal changed
            result = original_run_git(repository, arguments, **kwargs)
            if arguments[:1] == ("diff",) and "--numstat" in arguments and not changed:
                changed = True
                (self.task_worktree / "late-status.txt").write_text(
                    "uncommitted late change\n",
                    encoding="utf-8",
                    newline="\n",
                )
            return result

        with patch.object(
            git_preflight_module,
            "_run_git",
            side_effect=dirty_after_diffs,
        ):
            with self.assertRaises(GitPreflightError) as raised:
                compute_review_evidence(
                    self.task_worktree,
                    state=self.task_state(),
                    reviewed_at=self.reviewed_at,
                )
        self.assertEqual(raised.exception.code, "GIT_SNAPSHOT_CHANGED")

    def test_review_disables_external_diff_and_textconv_helpers(self) -> None:
        external_marker = self.fixture_root / "external-called.txt"
        textconv_marker = self.fixture_root / "textconv-called.txt"
        external_helper = self.fixture_root / "external-helper.py"
        textconv_helper = self.fixture_root / "textconv-helper.py"
        external_helper.write_text(
            "from pathlib import Path\n"
            f"Path({str(external_marker)!r}).write_text('called', encoding='utf-8')\n",
            encoding="utf-8",
            newline="\n",
        )
        textconv_helper.write_text(
            "from pathlib import Path\n"
            f"Path({str(textconv_marker)!r}).write_text('called', encoding='utf-8')\n"
            "print('converted')\n",
            encoding="utf-8",
            newline="\n",
        )
        external_command = f'"{sys.executable}" "{external_helper}"'
        textconv_command = f'"{sys.executable}" "{textconv_helper}"'
        self.git(self.task_worktree, "config", "diff.external", external_command)
        self.git(
            self.task_worktree,
            "config",
            "diff.hostile.textconv",
            textconv_command,
        )
        (self.task_worktree / ".gitattributes").write_text(
            "README.md diff=hostile\n",
            encoding="utf-8",
            newline="\n",
        )
        self.git(self.task_worktree, "add", ".gitattributes")
        self.git(self.task_worktree, "commit", "-m", "configure hostile diff driver")
        hostile_environment = {
            "GIT_EXTERNAL_DIFF": external_command,
            "GIT_DIFF_OPTS": "--stat",
        }

        with patch.dict(os.environ, hostile_environment, clear=False):
            evidence = compute_review_evidence(
                self.task_worktree,
                state=self.task_state(),
                reviewed_at=self.reviewed_at,
            )

        self.assertEqual(evidence.head_sha, self.sha(self.task_worktree, "HEAD"))
        self.assertFalse(external_marker.exists())
        self.assertFalse(textconv_marker.exists())


class ApprovalAndIntegrationPlanTests(ReviewFingerprintTests):
    def reviewed_state(
        self,
        mode: IntegrationMode = IntegrationMode.PULL_REQUEST,
    ) -> TaskState:
        verified = replace(self.task_state(), integration_mode=mode)
        review = compute_review_evidence(
            self.task_worktree,
            state=verified,
            reviewed_at=self.reviewed_at,
        )
        return record_review(verified, review)

    def approved_state(
        self,
        mode: IntegrationMode = IntegrationMode.PULL_REQUEST,
    ) -> TaskState:
        reviewed = self.reviewed_state(mode)
        assert reviewed.review is not None
        return record_approval(
            reviewed,
            ApprovalEvidence(
                approved_at=self.reviewed_at + timedelta(minutes=5),
                repository=reviewed.repository or "",
                task_id=reviewed.task_id,
                task_branch=reviewed.task_branch or "",
                review_fingerprint=reviewed.review.fingerprint,
                integration_mode=mode,
            ),
        )

    def post_fetch(
        self,
        state: TaskState,
        *,
        clock: datetime | None = None,
    ) -> PostFetchEvidence:
        assert state.approval is not None
        observed_at = clock or state.approval.approved_at + timedelta(minutes=1)
        with patch(
            "agentic_folders.git_preflight._utc_now",
            return_value=observed_at,
        ):
            return observe_post_fetch(
                self.project,
                machine_config=self.machine,
                clone_path=self.primary,
            )

    def check_receipt(
        self,
        state: TaskState,
        post_fetch: PostFetchEvidence,
        candidate,
        *,
        clock: datetime | None = None,
        repository: str | None = None,
        remote_ref: str | None = None,
        basis_sha: str | None = None,
        candidate_head_sha: str | None = None,
        review_fingerprint: str | None = None,
        check_name: str | None = None,
        outcome: str = "passed",
    ) -> CheckReceipt:
        assert state.approval is not None
        executed_at = clock or post_fetch.observed_at + timedelta(minutes=2)
        with patch(
            "agentic_folders.git_preflight._utc_now",
            return_value=executed_at,
        ):
            return record_check_receipt(
                repository=repository or state.repository or "",
                remote_ref=remote_ref or post_fetch.remote_ref,
                basis_sha=basis_sha or candidate.basis_sha,
                candidate_head_sha=candidate_head_sha or candidate.head_sha,
                review_fingerprint=review_fingerprint or candidate.fingerprint,
                check_name=check_name or candidate.checks[0].name,
                outcome=outcome,
            )

    def fresh_candidate(
        self,
        state: TaskState,
        *,
        basis_sha: str | None = None,
        reviewed_at: datetime | None = None,
    ):
        candidate_state = self.task_state(basis_sha=basis_sha)
        return compute_review_evidence(
            self.task_worktree,
            state=candidate_state,
            reviewed_at=reviewed_at
            or self.reviewed_at + timedelta(minutes=7),
        )

    def test_no_approval_or_post_approval_fetch_emits_no_remote_actions(self) -> None:
        reviewed = self.reviewed_state()
        assert reviewed.review is not None
        no_approval = plan_integration(
            reviewed,
            post_fetch=None,
            candidate_review=reviewed.review,
            semantic_equivalence_confirmed=True,
        )
        self.assertEqual(no_approval.code, "APPROVAL_REQUIRED")
        self.assertEqual(no_approval.actions, ())

        approved = self.approved_state()
        assert approved.approval is not None
        candidate = self.fresh_candidate(approved)
        missing = plan_integration(
            approved,
            post_fetch=None,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )
        stale = plan_integration(
            approved,
            post_fetch=self.post_fetch(
                approved,
                clock=approved.approval.approved_at,
            ),
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )
        for plan in (missing, stale):
            self.assertEqual(plan.code, "POST_APPROVAL_FETCH_REQUIRED")
            self.assertEqual(plan.actions, ())

    def test_unchanged_remote_produces_exact_pull_request_action_plan(self) -> None:
        approved = self.approved_state()
        post_fetch = self.post_fetch(approved)
        candidate = self.fresh_candidate(
            approved,
            reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
        )

        with patch(
            "agentic_folders.git_preflight.subprocess.run",
            side_effect=AssertionError("planning must be pure"),
        ):
            decision = evaluate_post_fetch(
                approved,
                post_fetch=post_fetch,
                candidate_review=candidate,
                semantic_equivalence_confirmed=True,
            )
            plan = plan_integration(
                approved,
                post_fetch=post_fetch,
                candidate_review=candidate,
                semantic_equivalence_confirmed=True,
            )

        self.assertEqual((decision.status, decision.code), ("eligible", "POST_FETCH_ELIGIBLE"))
        self.assertIsInstance(plan, IntegrationPlan)
        self.assertTrue(plan.eligible)
        self.assertEqual(plan.repository, approved.repository)
        self.assertEqual(plan.task_id, approved.task_id)
        self.assertEqual(plan.task_branch, approved.task_branch)
        self.assertEqual(plan.mode, approved.integration_mode)
        self.assertEqual(plan.approved_fingerprint, approved.review.fingerprint)  # type: ignore[union-attr]
        self.assertEqual(plan.candidate_fingerprint, candidate.fingerprint)
        self.assertEqual(plan.expected_head, candidate.head_sha)
        self.assertEqual(plan.remote_ref, "origin/main")
        self.assertEqual(
            tuple(action.name for action in plan.actions),
            (
                "push_task_branch",
                "create_pull_request",
                "wait_required_checks",
                "merge_pull_request",
                "fetch_verify_remote",
            ),
        )
        self.assertTrue(all(isinstance(action, RemoteAction) for action in plan.actions))
        self.assertNotIn("force", {field.name for field in fields(RemoteAction)})
        with self.assertRaises(TypeError):
            RemoteAction(
                "push_task_branch",
                (("option", "--force-with-lease"),),
            )

    def test_unrelated_remote_advance_retains_approval_after_equivalent_rebase(self) -> None:
        approved = self.approved_state()
        assert approved.approval is not None
        (self.second / "unrelated.txt").write_text("remote-only\n", encoding="utf-8")
        self.git(self.second, "add", "unrelated.txt")
        self.git(self.second, "commit", "-m", "unrelated remote advance")
        self.git(self.second, "push", "origin", "main")
        self.git(self.primary, "fetch", "origin")
        self.git(self.task_worktree, "rebase", "origin/main")
        new_basis = self.sha(self.primary, "origin/main")
        post_fetch = self.post_fetch(
            approved,
            clock=approved.approval.approved_at + timedelta(minutes=2),
        )
        candidate = self.fresh_candidate(
            approved,
            basis_sha=new_basis,
            reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
        )
        check = self.git(
            self.task_worktree,
            "diff",
            "--check",
            new_basis,
            candidate.head_sha,
        )
        self.assertEqual(check.returncode, 0)
        receipt = self.check_receipt(approved, post_fetch, candidate)

        decision = evaluate_post_fetch(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
            check_receipts=(receipt,),
        )
        plan = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
            check_receipts=(receipt,),
        )
        self.assertEqual((decision.status, decision.code), ("eligible", "POST_FETCH_ELIGIBLE"))
        self.assertTrue(plan.eligible)
        assert approved.review is not None
        self.assertNotEqual(candidate.head_sha, approved.review.head_sha)
        self.assertEqual(candidate.stable_patch_id, approved.review.stable_patch_id)
        self.assertEqual(candidate.changed_files, approved.review.changed_files)
        self.assertEqual(candidate.binary_hashes, approved.review.binary_hashes)

        mismatches = (
            self.check_receipt(
                approved,
                post_fetch,
                candidate,
                repository="git.example.invalid/example-labs/other-app",
            ),
            self.check_receipt(
                approved,
                post_fetch,
                candidate,
                remote_ref="origin/trunk",
            ),
            self.check_receipt(
                approved,
                post_fetch,
                candidate,
                basis_sha="e" * 40,
            ),
            self.check_receipt(
                approved,
                post_fetch,
                candidate,
                candidate_head_sha="e" * 40,
            ),
            self.check_receipt(
                approved,
                post_fetch,
                candidate,
                review_fingerprint="e" * 64,
            ),
            self.check_receipt(
                approved,
                post_fetch,
                candidate,
                outcome="failed",
            ),
            self.check_receipt(
                approved,
                post_fetch,
                candidate,
                clock=post_fetch.observed_at,
            ),
        )
        for mismatched in mismatches:
            with self.subTest(receipt=mismatched):
                rejected = evaluate_post_fetch(
                    approved,
                    post_fetch=post_fetch,
                    candidate_review=candidate,
                    semantic_equivalence_confirmed=True,
                    check_receipts=(mismatched,),
                )
                self.assertEqual(rejected.code, "APPROVAL_INVALIDATED")

    def test_post_fetch_and_check_receipts_are_factory_created_and_immutable(self) -> None:
        approved = self.approved_state()
        post_fetch = self.post_fetch(approved)
        candidate = self.fresh_candidate(
            approved,
            reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
        )
        receipt = self.check_receipt(approved, post_fetch, candidate)

        self.assertEqual(post_fetch.observed_sha, self.sha(self.primary, "origin/main"))
        self.assertGreater(post_fetch.observed_at, approved.approval.approved_at)  # type: ignore[union-attr]
        self.assertGreater(receipt.executed_at, post_fetch.observed_at)
        with self.assertRaises(FrozenInstanceError):
            post_fetch.observed_sha = "e" * 40  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            receipt.outcome = "failed"  # type: ignore[misc]
        with self.assertRaises(TypeError):
            PostFetchEvidence(
                repository=approved.repository or "",
                remote_ref="origin/main",
                observed_sha=self.basis_sha,
                observed_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
            )
        with self.assertRaises(TypeError):
            CheckReceipt(
                repository=approved.repository or "",
                remote_ref="origin/main",
                basis_sha=self.basis_sha,
                candidate_head_sha=candidate.head_sha,
                review_fingerprint=candidate.fingerprint,
                check_name="git-diff-check",
                outcome="passed",
                executed_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
            )
        with self.assertRaises(TypeError):
            record_check_receipt(
                repository=approved.repository or "",
                remote_ref="origin/main",
                basis_sha=self.basis_sha,
                candidate_head_sha=candidate.head_sha,
                review_fingerprint=candidate.fingerprint,
                check_name="git-diff-check",
                outcome="passed",
                executed_at=datetime(2099, 1, 1, tzinfo=timezone.utc),  # type: ignore[call-arg]
            )

    def test_post_fetch_and_check_receipt_provenance_rejects_duck_and_copy_forgery(self) -> None:
        approved = self.approved_state()
        post_fetch = self.post_fetch(approved)
        candidate = self.fresh_candidate(
            approved,
            reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
        )
        receipt = self.check_receipt(approved, post_fetch, candidate)
        with self.assertRaises(TypeError):
            copy.copy(post_fetch)
        with self.assertRaises(TypeError):
            copy.copy(receipt)

        duck_post_fetch = SimpleNamespace(
            repository=post_fetch.repository,
            remote_ref=post_fetch.remote_ref,
            observed_sha=post_fetch.observed_sha,
            observed_at=post_fetch.observed_at,
        )
        caller_repository_evidence = inspect_registered_clone(
            self.project,
            machine_config=self.machine,
            clone_path=self.primary,
        )
        self.assertFalse(hasattr(type(caller_repository_evidence), "post_fetch"))
        for forged in (duck_post_fetch, caller_repository_evidence):
            with self.subTest(forged=type(forged).__name__):
                with self.assertRaises(TypeError):
                    evaluate_post_fetch(
                        approved,
                        post_fetch=forged,  # type: ignore[arg-type]
                        candidate_review=candidate,
                        semantic_equivalence_confirmed=True,
                    )

        raw_post_fetch = object.__new__(PostFetchEvidence)
        for name in ("repository", "remote_ref", "observed_sha", "observed_at"):
            object.__setattr__(raw_post_fetch, name, getattr(post_fetch, name))
        with self.assertRaises(TypeError):
            evaluate_post_fetch(
                approved,
                post_fetch=raw_post_fetch,
                candidate_review=candidate,
                semantic_equivalence_confirmed=True,
            )

        raw_receipt = object.__new__(CheckReceipt)
        for name in (
            "repository",
            "remote_ref",
            "basis_sha",
            "candidate_head_sha",
            "review_fingerprint",
            "check_name",
            "outcome",
            "executed_at",
        ):
            object.__setattr__(raw_receipt, name, getattr(receipt, name))
        with self.assertRaises(TypeError):
            evaluate_post_fetch(
                approved,
                post_fetch=post_fetch,
                candidate_review=candidate,
                semantic_equivalence_confirmed=True,
                check_receipts=(raw_receipt,),
            )

    def test_material_change_failed_check_unconfirmed_equivalence_or_conflict_blocks(self) -> None:
        approved = self.approved_state()
        post_fetch = self.post_fetch(approved)
        candidate = self.fresh_candidate(
            approved,
            reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
        )
        mutations = {
            "text patch": replace(candidate, stable_patch_id="e" * 40),
            "binary hash": replace(
                candidate,
                binary_hashes=(("assets.bin", "e" * 64),),
            ),
            "path set": replace(
                candidate,
                changed_files=candidate.changed_files
                + (("new-scope.txt", "100644"),),
            ),
            "mode": replace(
                candidate,
                changed_files=(
                    (candidate.changed_files[0][0], "100755"),
                    *candidate.changed_files[1:],
                ),
            ),
            "failed check": replace(
                candidate,
                checks=(CheckRecord("unit", "failed"),),
            ),
            "different check": replace(
                candidate,
                checks=(CheckRecord("unreviewed-smoke", "passed"),),
            ),
            "different head": replace(candidate, head_sha="e" * 40),
        }
        for label, changed in mutations.items():
            with self.subTest(label=label):
                decision = evaluate_post_fetch(
                    approved,
                    post_fetch=post_fetch,
                    candidate_review=changed,
                    semantic_equivalence_confirmed=True,
                )
                plan = plan_integration(
                    approved,
                    post_fetch=post_fetch,
                    candidate_review=changed,
                    semantic_equivalence_confirmed=True,
                )
                self.assertEqual(decision.code, "APPROVAL_INVALIDATED")
                self.assertEqual(plan.actions, ())

        unconfirmed = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=False,
        )
        conflict = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
            conflict=True,
        )
        self.assertEqual((unconfirmed.code, unconfirmed.actions), ("APPROVAL_INVALIDATED", ()))
        self.assertEqual((conflict.code, conflict.actions), ("CONFLICT", ()))

    def test_completed_task_cannot_receive_a_second_integration_plan(self) -> None:
        approved = self.approved_state()
        completed = transition_task(
            transition_task(approved, TaskStatus.INTEGRATING),
            TaskStatus.COMPLETED,
        )
        post_fetch = self.post_fetch(completed)
        candidate = self.fresh_candidate(
            completed,
            reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
        )
        plan = plan_integration(
            completed,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )
        self.assertEqual(plan.code, "TASK_STATE_INVALID")
        self.assertEqual(plan.actions, ())

    def test_malformed_approval_time_is_invalidated_without_comparison_error(self) -> None:
        approved = self.approved_state()
        assert approved.approval is not None
        object.__setattr__(
            approved,
            "approval",
            replace(
                approved.approval,
                approved_at=datetime(2026, 8, 21, 10, 5),
            ),
        )
        post_fetch = self.post_fetch(
            approved,
            clock=datetime(2026, 8, 21, 10, 6, tzinfo=timezone.utc),
        )
        candidate = self.fresh_candidate(
            approved,
            reviewed_at=datetime(2026, 8, 21, 10, 7, tzinfo=timezone.utc),
        )
        plan = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )
        self.assertEqual(plan.code, "APPROVAL_INVALIDATED")
        self.assertEqual(plan.actions, ())

    def test_direct_merge_plan_is_non_force_and_rejects_default_task_branch(self) -> None:
        approved = self.approved_state(IntegrationMode.DIRECT_MERGE)
        post_fetch = self.post_fetch(approved)
        candidate = self.fresh_candidate(
            approved,
            reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
        )
        plan = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )
        self.assertEqual(
            tuple(action.name for action in plan.actions),
            ("push_default_branch_non_force", "fetch_verify_remote"),
        )
        self.assertTrue(all("force" not in action.parameters for action in plan.actions))

        object.__setattr__(approved, "task_branch", "main")
        rejected = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )
        self.assertEqual(rejected.code, "DEFAULT_BRANCH_TASK_FORBIDDEN")
        self.assertEqual(rejected.actions, ())

    def test_force_substrings_in_typed_identifiers_remain_legitimate(self) -> None:
        approved = self.approved_state()
        assert approved.review is not None
        assert approved.approval is not None
        repository = "example.invalid/workforce/reinforced-repository"
        task_branch = "codex/20260821-87654321-reinforce-validation"
        review = replace(
            approved.review,
            repository=repository,
            task_branch=task_branch,
        )
        approval = replace(
            approved.approval,
            repository=repository,
            task_branch=task_branch,
            review_fingerprint=review.fingerprint,
        )
        object.__setattr__(approved, "repository", repository)
        object.__setattr__(approved, "task_branch", task_branch)
        object.__setattr__(approved, "review", review)
        object.__setattr__(approved, "approval", approval)
        post_fetch = self.post_fetch(approved)
        object.__setattr__(post_fetch, "repository", repository)
        candidate = replace(
            self.fresh_candidate(
                approved,
                reviewed_at=post_fetch.observed_at + timedelta(minutes=1),
            ),
            repository=repository,
            task_branch=task_branch,
        )

        plan = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )

        self.assertEqual((plan.status, plan.code), ("eligible", "INTEGRATION_PLANNED"))
        self.assertTrue(plan.actions)

    def test_exact_force_options_refspecs_and_keys_return_a_blocked_plan(self) -> None:
        approved = self.approved_state()
        assert approved.review is not None
        invalid_values = (
            "--force",
            "-f",
            "--force-with-lease",
            "--force-with-lease=refs/heads/main",
            "+refs/heads/task:refs/heads/main",
        )
        for invalid in invalid_values:
            with self.subTest(invalid=invalid):
                malformed = self.approved_state()
                object.__setattr__(malformed, "task_branch", invalid)
                result = plan_integration(
                    malformed,
                    post_fetch=None,
                    candidate_review=approved.review,
                    semantic_equivalence_confirmed=True,
                )
                self.assertEqual(result.code, "FORCE_OPERATION_FORBIDDEN")
                self.assertEqual(result.actions, ())

        with self.assertRaises(ValueError):
            git_preflight_module._remote_action(
                "push_task_branch",
                repository="example.invalid/example/repository",
                taskBranch="codex/task",
                defaultBranch="main",
                expectedHead="a" * 40,
                force="true",
            )

    def test_typed_action_parameter_allowlists_reject_unknown_keys(self) -> None:
        legitimate = git_preflight_module._remote_action(
            "push_task_branch",
            repository="example.invalid/workforce/repository",
            taskBranch="codex/reinforce-workflow",
            defaultBranch="main",
            expectedHead="a" * 40,
        )
        self.assertEqual(legitimate.name, "push_task_branch")
        with self.assertRaises(ValueError):
            git_preflight_module._remote_action(
                "fetch_verify_remote",
                repository="example.invalid/example/repository",
                defaultBranch="main",
                expectedHead="a" * 40,
                unexpected="value",
            )


class IntegratedTaskFixture(LocalGitFixture):
    def setUp(self) -> None:
        super().setUp()
        self.basis_sha = self.sha(self.primary, "origin/main")
        self.task_id = "20260821-87654321"
        self.task_branch = f"codex/{self.task_id}-remote-verification"
        self.task_worktree = self.task_root / "sample-app" / self.task_id
        self.task_worktree.parent.mkdir()
        self.git(
            self.primary,
            "worktree",
            "add",
            "-b",
            self.task_branch,
            str(self.task_worktree),
            "origin/main",
        )
        (self.task_worktree / "task.txt").write_text("integrate me\n", encoding="utf-8")
        self.git(self.task_worktree, "add", "task.txt")
        self.git(self.task_worktree, "commit", "-m", "task for integration")
        self.task_head = self.sha(self.task_worktree, "HEAD")
        self.reviewed_at = datetime(2026, 8, 21, 11, 0, tzinfo=timezone.utc)

    def approved_plan(
        self,
        mode: IntegrationMode = IntegrationMode.DIRECT_MERGE,
    ) -> tuple[TaskState, IntegrationPlan]:
        self.project = replace(self.project, integration_mode=mode)
        verified = TaskState(
            task_id=self.task_id,
            project_id="sample-app",
            project_kind=ProjectKind.CODE,
            status=TaskStatus.VERIFIED,
            repository=self.project.repository,
            default_branch="main",
            integration_mode=mode,
            task_branch=self.task_branch,
            worktree_path=self.task_worktree,
            basis_ref="origin/main",
            basis_sha=self.basis_sha,
            checks=(CheckRecord("unit", "passed"),),
        )
        review = compute_review_evidence(
            self.task_worktree,
            state=verified,
            reviewed_at=self.reviewed_at,
        )
        reviewed = record_review(verified, review)
        approved = record_approval(
            reviewed,
            ApprovalEvidence(
                approved_at=self.reviewed_at + timedelta(minutes=1),
                repository=self.project.repository or "",
                task_id=self.task_id,
                task_branch=self.task_branch,
                review_fingerprint=review.fingerprint,
                integration_mode=mode,
            ),
        )
        with patch(
            "agentic_folders.git_preflight._utc_now",
            return_value=self.reviewed_at + timedelta(minutes=2),
        ):
            post_fetch = observe_post_fetch(
                self.project,
                machine_config=self.machine,
                clone_path=self.primary,
            )
        candidate = compute_review_evidence(
            self.task_worktree,
            state=verified,
            reviewed_at=self.reviewed_at + timedelta(minutes=3),
        )
        plan = plan_integration(
            approved,
            post_fetch=post_fetch,
            candidate_review=candidate,
            semantic_equivalence_confirmed=True,
        )
        return approved, plan


class RemoteVerificationTests(IntegratedTaskFixture):
    def test_direct_merge_normal_push_and_exact_remote_sha_verification(self) -> None:
        approved, plan = self.approved_plan()
        self.assertTrue(plan.eligible)
        push_arguments = ("push", "origin", f"{self.task_branch}:main")
        pushed = self.git(self.task_worktree, *push_arguments)
        self.assertEqual(pushed.returncode, 0)
        self.assertNotIn("--force", push_arguments)
        self.git(self.primary, "fetch", "origin")

        with patch(
            "agentic_folders.git_preflight.subprocess.run",
            wraps=subprocess.run,
        ) as captured:
            verification = verify_remote_result(
                self.primary,
                project=self.project,
                machine_config=self.machine,
                state=transition_task(approved, TaskStatus.INTEGRATING),
                plan=plan,
            )
        self.assertIsInstance(verification, RemoteVerificationEvidence)
        assert isinstance(verification, RemoteVerificationEvidence)
        self.assertEqual(verification.remote_sha, self.task_head)
        self.assertEqual(verification.repository, self.project.repository)
        self.assertEqual(verification.task_id, self.task_id)
        self.assertEqual(verification.task_branch, self.task_branch)
        self.assertEqual(verification.mode, IntegrationMode.DIRECT_MERGE)
        self.assertEqual(verification.approved_fingerprint, approved.review.fingerprint)  # type: ignore[union-attr]
        self.assertEqual(verification.expected_head, self.task_head)
        self.assertIsNone(verification.provider_result_sha)
        with self.assertRaises(TypeError):
            copy.copy(verification)
        commands = [call.args[0] for call in captured.call_args_list]
        self.assertTrue(all("push" not in command for command in commands))
        self.assertTrue(all("force" not in " ".join(command) for command in commands))
        self.assertTrue(
            all(call.kwargs.get("shell") is False for call in captured.call_args_list)
        )

    def test_direct_merge_normal_push_rejects_a_second_clone_race(self) -> None:
        _, plan = self.approved_plan()
        self.assertTrue(plan.eligible)
        (self.second / "race.txt").write_text("won by second clone\n", encoding="utf-8")
        self.git(self.second, "add", "race.txt")
        self.git(self.second, "commit", "-m", "race ahead")
        self.git(self.second, "push", "origin", "main")

        push_arguments = ("push", "origin", f"{self.task_branch}:main")
        rejected = self.git(
            self.task_worktree,
            *push_arguments,
            check=False,
        )
        self.assertNotEqual(rejected.returncode, 0)
        self.assertNotIn("--force", push_arguments)

    def test_direct_merge_verification_fails_when_fetched_ref_differs(self) -> None:
        approved, plan = self.approved_plan()
        verification = verify_remote_result(
            self.primary,
            project=self.project,
            machine_config=self.machine,
            state=transition_task(approved, TaskStatus.INTEGRATING),
            plan=plan,
        )
        self.assertIsInstance(verification, OperationResult)
        assert isinstance(verification, OperationResult)
        self.assertEqual(verification.code, "REMOTE_VERIFICATION_FAILED")

    def test_pull_request_result_must_be_ancestor_of_fetched_default_branch(self) -> None:
        approved, plan = self.approved_plan(IntegrationMode.PULL_REQUEST)
        self.git(
            self.task_worktree,
            "push",
            "origin",
            f"{self.task_branch}:{self.task_branch}",
        )
        self.git(self.second, "fetch", "origin")
        self.git(
            self.second,
            "merge",
            "--no-ff",
            f"origin/{self.task_branch}",
            "-m",
            "provider merge result",
        )
        provider_result = self.sha(self.second, "HEAD")
        self.git(self.second, "push", "origin", "main")
        (self.second / "after.txt").write_text("after merge\n", encoding="utf-8")
        self.git(self.second, "add", "after.txt")
        self.git(self.second, "commit", "-m", "after provider result")
        self.git(self.second, "push", "origin", "main")
        unrelated_result = self.git(
            self.second,
            "commit-tree",
            self.sha(self.second, "HEAD^{tree}"),
            "-m",
            "unrelated provider result",
        ).stdout.strip()
        self.git(
            self.second,
            "push",
            "origin",
            f"{unrelated_result}:refs/heads/unrelated-provider-result",
        )
        self.git(self.primary, "fetch", "origin")

        verified = verify_remote_result(
            self.primary,
            project=self.project,
            machine_config=self.machine,
            state=transition_task(approved, TaskStatus.INTEGRATING),
            plan=plan,
            provider_result_sha=provider_result,
        )
        rejected = verify_remote_result(
            self.primary,
            project=self.project,
            machine_config=self.machine,
            state=transition_task(approved, TaskStatus.INTEGRATING),
            plan=plan,
            provider_result_sha=unrelated_result,
        )
        self.assertIsInstance(verified, RemoteVerificationEvidence)
        assert isinstance(verified, RemoteVerificationEvidence)
        self.assertEqual(verified.provider_result_sha, provider_result)
        self.assertEqual(verified.mode, IntegrationMode.PULL_REQUEST)
        self.assertIsInstance(rejected, OperationResult)
        assert isinstance(rejected, OperationResult)
        self.assertEqual(rejected.code, "REMOTE_VERIFICATION_FAILED")

    def test_remote_verification_evidence_cannot_be_caller_constructed(self) -> None:
        with self.assertRaises(TypeError):
            RemoteVerificationEvidence(
                repository=self.project.repository or "",
                task_id=self.task_id,
                task_branch=self.task_branch,
                mode=IntegrationMode.DIRECT_MERGE,
                approved_fingerprint="a" * 64,
                expected_head=self.task_head,
                provider_result_sha=None,
                remote_ref="origin/main",
                remote_sha=self.task_head,
                observed_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
            )

    def test_v1_project_uses_the_verified_state_default_branch_scope(self) -> None:
        approved, plan = self.approved_plan()
        self.git(self.task_worktree, "push", "origin", f"{self.task_branch}:main")
        self.git(self.primary, "fetch", "origin")
        v1_project = replace(self.project, default_branch=None)

        verification = verify_remote_result(
            self.primary,
            project=v1_project,
            machine_config=self.machine,
            state=transition_task(approved, TaskStatus.INTEGRATING),
            plan=plan,
        )
        self.assertIsInstance(verification, RemoteVerificationEvidence)

    def test_manual_copy_and_duck_plan_reconstruction_is_rejected(self) -> None:
        approved, plan = self.approved_plan()
        self.git(self.task_worktree, "push", "origin", f"{self.task_branch}:main")
        self.git(self.primary, "fetch", "origin")
        integrating = transition_task(approved, TaskStatus.INTEGRATING)
        first = plan.actions[0]
        with self.assertRaises(TypeError):
            RemoteAction(first.name, first.parameters)
        with self.assertRaises(TypeError):
            IntegrationPlan(
                status=plan.status,
                code=plan.code,
                actions=plan.actions,
                message=plan.message,
                recovery=plan.recovery,
                evidence=dict(plan.evidence),
            )
        with self.assertRaises(TypeError):
            copy.copy(first)
        with self.assertRaises(TypeError):
            copy.copy(plan)
        with self.assertRaises(TypeError):
            replace(
                first,
                parameters=(
                    ("taskBranch", "codex/20260821-deadbeef-other-task"),
                ),
            )

        duck_plan = SimpleNamespace(
            status=plan.status,
            code=plan.code,
            actions=plan.actions,
            message=plan.message,
            recovery=plan.recovery,
        )
        with self.assertRaises(TypeError):
            verify_remote_result(
                self.primary,
                project=self.project,
                machine_config=self.machine,
                state=integrating,
                plan=duck_plan,  # type: ignore[arg-type]
            )

        raw_plan = object.__new__(IntegrationPlan)
        for plan_field in fields(IntegrationPlan):
            if not plan_field.name.startswith("_"):
                object.__setattr__(
                    raw_plan,
                    plan_field.name,
                    getattr(plan, plan_field.name),
                )
        with self.assertRaises(TypeError):
            verify_remote_result(
                self.primary,
                project=self.project,
                machine_config=self.machine,
                state=integrating,
                plan=raw_plan,
            )

    def test_copy_forged_remote_verification_cannot_unlock_cleanup(self) -> None:
        approved, plan = self.approved_plan()
        self.git(self.task_worktree, "push", "origin", f"{self.task_branch}:main")
        self.git(self.primary, "fetch", "origin")
        integrating = transition_task(approved, TaskStatus.INTEGRATING)
        verification = verify_remote_result(
            self.primary,
            project=self.project,
            machine_config=self.machine,
            state=integrating,
            plan=plan,
        )
        self.assertIsInstance(verification, RemoteVerificationEvidence)
        with self.assertRaises(TypeError):
            copy.copy(verification)


class CleanupPlanTests(IntegratedTaskFixture):
    def setUp(self) -> None:
        super().setUp()
        approved, plan = self.approved_plan()
        self.git(self.task_worktree, "push", "origin", f"{self.task_branch}:main")
        self.git(self.primary, "fetch", "origin")
        self.integrating = transition_task(approved, TaskStatus.INTEGRATING)
        self.integration_plan = plan
        verified = verify_remote_result(
            self.primary,
            project=self.project,
            machine_config=self.machine,
            state=self.integrating,
            plan=plan,
        )
        self.assertIsInstance(verified, RemoteVerificationEvidence)
        assert isinstance(verified, RemoteVerificationEvidence)
        self.remote_verification = verified

    def policy(self, *, delete_remote: bool):
        return parse_policy_data(
            {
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
                    "deleteRemoteTaskBranchAfterIntegration": delete_remote,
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
        )

    def plan(self, **changes: object) -> CleanupPlan:
        arguments: dict[str, object] = {
            "state": self.integrating,
            "plan": self.integration_plan,
            "remote_verification": self.remote_verification,
            "policy": self.policy(delete_remote=True),
            "task_worktree_exists": True,
            "task_worktree_clean": True,
            "local_task_branch_exists": True,
            "task_branch_integrated": True,
            "remote_task_branch_exists": True,
            "local_default_exists": True,
            "local_default_clean": True,
            "local_default_has_unique_commits": False,
            "local_default_can_fast_forward": True,
        }
        arguments.update(changes)
        return plan_cleanup(**arguments)  # type: ignore[arg-type]

    def test_verified_integration_emits_only_guarded_typed_cleanup_actions(self) -> None:
        with patch(
            "agentic_folders.git_preflight.subprocess.run",
            side_effect=AssertionError("cleanup planning must be pure"),
        ):
            plan = self.plan()
        self.assertEqual((plan.status, plan.code), ("planned", "CLEANUP_PLANNED"))
        self.assertEqual(
            tuple(action.name for action in plan.actions),
            (
                "remove_clean_task_worktree",
                "delete_integrated_local_task_branch",
                "delete_remote_task_branch",
                "fast_forward_clean_local_default",
            ),
        )
        self.assertTrue(all(isinstance(action, CleanupAction) for action in plan.actions))
        self.assertNotIn("force", {field.name for field in fields(CleanupAction)})
        with self.assertRaises(ValueError):
            CleanupAction(
                "delete_remote_task_branch",
                (("option", "--force"),),
            )
        self.assertEqual(plan.preserved_resources, ())

    def test_dirty_worktree_unintegrated_branch_and_unique_default_are_preserved(self) -> None:
        dirty = self.plan(
            task_worktree_clean=False,
            local_default_has_unique_commits=True,
            local_default_can_fast_forward=False,
        )
        self.assertNotIn(
            "remove_clean_task_worktree",
            {action.name for action in dirty.actions},
        )
        self.assertNotIn(
            "delete_integrated_local_task_branch",
            {action.name for action in dirty.actions},
        )
        self.assertIn("dirty_task_worktree", dirty.preserved_resources)
        self.assertIn("local_default_unique_commits", dirty.preserved_resources)

        unintegrated = self.plan(task_branch_integrated=False)
        self.assertNotIn(
            "delete_integrated_local_task_branch",
            {action.name for action in unintegrated.actions},
        )
        self.assertNotIn(
            "delete_remote_task_branch",
            {action.name for action in unintegrated.actions},
        )
        self.assertIn("unintegrated_local_task_branch", unintegrated.preserved_resources)

    def test_failed_remote_verification_preserves_every_existing_resource(self) -> None:
        plan = self.plan(remote_verification=None)
        self.assertEqual(plan.code, "REMOTE_VERIFICATION_REQUIRED")
        self.assertEqual(plan.actions, ())
        self.assertEqual(
            set(plan.preserved_resources),
            {
                "task_worktree",
                "local_task_branch",
                "remote_task_branch",
                "local_default_branch",
            },
        )

    def test_verified_result_for_another_remote_ref_preserves_everything(self) -> None:
        state = copy.copy(self.integrating)
        object.__setattr__(state, "default_branch", "trunk")
        plan = self.plan(state=state)
        self.assertEqual(plan.code, "REMOTE_VERIFICATION_REQUIRED")
        self.assertEqual(plan.actions, ())

    def test_generic_result_and_cross_scope_verification_never_unlock_cleanup(self) -> None:
        generic = OperationResult(
            status="completed",
            code="REMOTE_VERIFIED",
            message="forged generic result",
            evidence={"remoteRef": "origin/main", "remoteSha": self.task_head},
            recovery="none",
        )
        with self.assertRaises(TypeError):
            self.plan(remote_verification=generic)

        raw_verification = object.__new__(RemoteVerificationEvidence)
        for evidence_field in fields(RemoteVerificationEvidence):
            if not evidence_field.name.startswith("_"):
                object.__setattr__(
                    raw_verification,
                    evidence_field.name,
                    getattr(self.remote_verification, evidence_field.name),
                )
        with self.assertRaises(TypeError):
            self.plan(remote_verification=raw_verification)
        with self.assertRaises(TypeError):
            self.plan(
                remote_verification=SimpleNamespace(
                    repository=self.remote_verification.repository,
                    task_id=self.remote_verification.task_id,
                )
            )

        mutations = (
            ("repository", "git.example.invalid/example-labs/other-app"),
            ("task_id", "20260821-deadbeef"),
            ("task_branch", "codex/20260821-deadbeef-other-task"),
            ("integration_mode", IntegrationMode.PULL_REQUEST),
        )
        for field_name, value in mutations:
            with self.subTest(field=field_name):
                state = copy.copy(self.integrating)
                object.__setattr__(state, field_name, value)
                rejected = self.plan(state=state)
                self.assertEqual(rejected.code, "REMOTE_VERIFICATION_REQUIRED")
                self.assertEqual(rejected.actions, ())

        fingerprint_state = copy.copy(self.integrating)
        assert fingerprint_state.approval is not None
        object.__setattr__(
            fingerprint_state,
            "approval",
            replace(fingerprint_state.approval, review_fingerprint="e" * 64),
        )
        rejected = self.plan(state=fingerprint_state)
        self.assertEqual(rejected.code, "REMOTE_VERIFICATION_REQUIRED")
        self.assertEqual(rejected.actions, ())

    def test_policy_disabled_remote_deletion_preserves_remote_task_branch(self) -> None:
        plan = self.plan(policy=self.policy(delete_remote=False))
        self.assertNotIn(
            "delete_remote_task_branch",
            {action.name for action in plan.actions},
        )
        self.assertIn("remote_task_branch_policy_disabled", plan.preserved_resources)
