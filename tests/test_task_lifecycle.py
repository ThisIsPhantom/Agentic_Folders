from dataclasses import replace
from datetime import date, datetime, timezone
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agentic_folders.models import IntegrationMode, ProjectKind
from agentic_folders.tasks import (
    ApprovalEvidence,
    CheckRecord,
    ReviewEvidence,
    TaskState,
    TaskStatus,
    make_task_identity,
    load_task_state,
    record_approval,
    record_review,
    transition_task,
    write_task_state_atomic,
)


class TaskIdentityTests(unittest.TestCase):
    def test_task_identity_is_deterministic_and_git_portable(self) -> None:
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

        self.assertEqual(first, second)
        self.assertTrue(first.task_id.startswith("20260820-"))
        self.assertTrue(first.branch.startswith(f"codex/{first.task_id}-"))
        self.assertEqual(len(first.task_id.rsplit("-", 1)[1]), 8)
        self.assertLessEqual(len(first.slug), 48)


class TaskTransitionTests(unittest.TestCase):
    def state(
        self,
        status: TaskStatus = TaskStatus.RECEIVED,
        project_kind: ProjectKind = ProjectKind.CODE,
    ) -> TaskState:
        is_code = project_kind is ProjectKind.CODE
        return TaskState(
            task_id="20260820-12345678",
            project_id="sample-app",
            project_kind=project_kind,
            status=status,
            repository=(
                "git.example.invalid/example-labs/sample-app" if is_code else None
            ),
            default_branch="main" if is_code else None,
            integration_mode=IntegrationMode.PULL_REQUEST if is_code else None,
            task_branch=(
                "codex/20260820-12345678-audit-report" if is_code else None
            ),
            basis_ref="origin/main" if is_code else None,
            checks=(CheckRecord("unit", "passed"),),
        )

    def review_evidence(self, state: TaskState) -> ReviewEvidence:
        return ReviewEvidence(
            repository=state.repository,
            task_id=state.task_id,
            task_branch=state.task_branch or "",
            reviewed_at=datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc),
            worktree_clean=True,
            head_committed=True,
            basis_sha="a" * 40,
            head_sha="b" * 40,
            tree_sha="c" * 40,
            changed_files=(("agentic_folders/tasks.py", "100644"),),
            stable_patch_id="d" * 40,
            binary_hashes=(),
            checks=state.checks,
            remote_actions=(),
        )

    def reviewed_state(self) -> TaskState:
        state = self.state(TaskStatus.VERIFIED)
        return record_review(state, self.review_evidence(state))

    def approved_state(self) -> TaskState:
        state = self.reviewed_state()
        assert state.review is not None
        return record_approval(state, ApprovalEvidence(
            approved_at=datetime(2026, 8, 20, 12, 5, tzinfo=timezone.utc),
            repository=state.repository or "",
            task_id=state.task_id,
            task_branch=state.task_branch or "",
            review_fingerprint=state.review.fingerprint,
            integration_mode=IntegrationMode.PULL_REQUEST,
        ))

    def completed_state(self) -> TaskState:
        state = transition_task(self.approved_state(), TaskStatus.INTEGRATING)
        return transition_task(state, TaskStatus.COMPLETED)

    def test_complete_code_main_path_uses_explicit_transitions(self) -> None:
        state = self.state()
        for target in (
            TaskStatus.RESOLVED,
            TaskStatus.PREPARED,
            TaskStatus.WORKING,
            TaskStatus.VERIFIED,
        ):
            state = transition_task(state, target)
        review = self.review_evidence(state)
        state = record_review(state, review)
        state = record_approval(state, ApprovalEvidence(
            approved_at=datetime(2026, 8, 20, 12, 5, tzinfo=timezone.utc),
            repository=state.repository or "",
            task_id=state.task_id,
            task_branch=state.task_branch or "",
            review_fingerprint=review.fingerprint,
            integration_mode=IntegrationMode.PULL_REQUEST,
        ))
        state = transition_task(state, TaskStatus.INTEGRATING)
        state = transition_task(state, TaskStatus.COMPLETED)
        self.assertEqual(state.status, TaskStatus.COMPLETED)

    def test_new_project_is_an_alternative_to_resolved(self) -> None:
        state = transition_task(self.state(), TaskStatus.NEW_PROJECT)
        self.assertEqual(
            transition_task(state, TaskStatus.PREPARED).status,
            TaskStatus.PREPARED,
        )
        with self.assertRaises(ValueError):
            transition_task(self.state(TaskStatus.RESOLVED), TaskStatus.NEW_PROJECT)

    def test_non_code_verified_task_can_complete_without_approval(self) -> None:
        completed = transition_task(
            self.state(TaskStatus.VERIFIED, ProjectKind.NON_CODE),
            TaskStatus.COMPLETED,
        )
        self.assertEqual(completed.status, TaskStatus.COMPLETED)

    def test_code_kind_cannot_be_bypassed_for_remote_or_local_only_task(self) -> None:
        with self.assertRaises(ValueError):
            transition_task(
                self.state(TaskStatus.VERIFIED),
                TaskStatus.COMPLETED,
            )
        with self.assertRaises(ValueError):
            transition_task(
                replace(
                    self.state(TaskStatus.VERIFIED),
                    repository=None,
                ),
                TaskStatus.COMPLETED,
            )
        with self.assertRaises(TypeError):
            transition_task(  # type: ignore[call-arg]
                self.state(TaskStatus.VERIFIED),
                TaskStatus.COMPLETED,
                is_code=False,
            )

    def test_forbidden_shortcuts_and_completed_transitions_are_rejected(self) -> None:
        cases = (
            (self.state(TaskStatus.WORKING), TaskStatus.INTEGRATING),
            (self.reviewed_state(), TaskStatus.COMPLETED),
        )
        for source, target in cases:
            with self.subTest(source=source.status, target=target):
                with self.assertRaises(ValueError):
                    transition_task(source, target)
        completed = self.completed_state()
        for target in TaskStatus:
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    transition_task(completed, target)

    def test_side_state_preserves_evidence_and_requires_a_recovery_reason(self) -> None:
        original = self.state(TaskStatus.WORKING)
        with self.assertRaises(ValueError):
            transition_task(original, TaskStatus.BLOCKED)
        blocked = transition_task(
            original,
            TaskStatus.BLOCKED,
            recovery_reason="prerequisite missing",
        )
        self.assertEqual(blocked.checks, original.checks)
        self.assertEqual(blocked.recovery_target, TaskStatus.WORKING)
        self.assertEqual(blocked.recovery_reason, "prerequisite missing")
        tainted = self.state(TaskStatus.WORKING)
        object.__setattr__(tainted, "recovery_target", TaskStatus.RECEIVED)
        object.__setattr__(tainted, "recovery_reason", "old reason")
        with self.assertRaises(ValueError):
            transition_task(
                tainted,
                TaskStatus.BLOCKED,
                recovery_reason="new reason",
            )
        stale_tainted = self.state(TaskStatus.PREPARED)
        evidence_state = self.state(TaskStatus.VERIFIED)
        object.__setattr__(
            stale_tainted,
            "stale_review",
            self.review_evidence(evidence_state),
        )
        with self.assertRaises(ValueError):
            transition_task(stale_tainted, TaskStatus.WORKING)
        with self.assertRaises(ValueError):
            transition_task(
                blocked,
                TaskStatus.FAILED,
                recovery_reason="side-to-side is forbidden",
            )
        with self.assertRaises(ValueError):
            transition_task(blocked, TaskStatus.PREPARED)
        recovered = transition_task(blocked, TaskStatus.WORKING)
        self.assertEqual(recovered.status, TaskStatus.WORKING)
        self.assertIsNone(recovered.recovery_target)
        self.assertIsNone(recovered.recovery_reason)


class ReviewAndApprovalTests(unittest.TestCase):
    def verified_state(self, **changes: object) -> TaskState:
        state = TaskState(
            task_id="20260820-12345678",
            project_id="sample-app",
            project_kind=ProjectKind.CODE,
            status=TaskStatus.VERIFIED,
            repository="git.example.invalid/example-labs/sample-app",
            default_branch="main",
            task_branch="codex/20260820-12345678-audit-report",
            basis_ref="origin/main",
            integration_mode=IntegrationMode.PULL_REQUEST,
        )
        return replace(state, **changes)

    def review_evidence(self, **changes: object) -> ReviewEvidence:
        evidence = ReviewEvidence(
            repository="git.example.invalid/example-labs/sample-app",
            task_id="20260820-12345678",
            task_branch="codex/20260820-12345678-audit-report",
            reviewed_at=datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc),
            worktree_clean=True,
            head_committed=True,
            basis_sha="a" * 40,
            head_sha="b" * 40,
            tree_sha="c" * 40,
            changed_files=(("agentic_folders/tasks.py", "100644"),),
            stable_patch_id="d" * 40,
            binary_hashes=(("assets/diagram.png", "e" * 64),),
            checks=(CheckRecord("unit", "passed"),),
            remote_actions=(),
        )
        return replace(evidence, **changes)

    def reviewed_state(self) -> TaskState:
        return record_review(self.verified_state(), self.review_evidence())

    def approval_evidence(self, state: TaskState, **changes: object) -> ApprovalEvidence:
        assert state.review is not None
        evidence = ApprovalEvidence(
            approved_at=datetime(2026, 8, 20, 12, 5, tzinfo=timezone.utc),
            repository=state.repository or "",
            task_id=state.task_id,
            task_branch=state.task_branch or "",
            review_fingerprint=state.review.fingerprint,
            integration_mode=IntegrationMode.PULL_REQUEST,
        )
        return replace(evidence, **changes)

    def test_review_freezes_clean_committed_exact_evidence(self) -> None:
        evidence = self.review_evidence()
        reviewed = record_review(self.verified_state(), evidence)

        self.assertEqual(reviewed.status, TaskStatus.AWAITING_APPROVAL)
        self.assertEqual(reviewed.review, evidence)
        self.assertEqual(reviewed.basis_sha, "a" * 40)
        self.assertEqual(reviewed.head_sha, "b" * 40)
        self.assertEqual(reviewed.tree_sha, "c" * 40)
        self.assertEqual(reviewed.changed_paths, ("agentic_folders/tasks.py",))
        self.assertEqual(reviewed.file_modes, evidence.changed_files)
        self.assertEqual(reviewed.stable_patch_id, "d" * 40)
        self.assertEqual(reviewed.binary_hashes, evidence.binary_hashes)
        self.assertEqual(reviewed.checks, evidence.checks)
        self.assertEqual(len(evidence.fingerprint), 64)

    def test_review_fingerprint_uses_the_documented_diff_and_head_evidence(self) -> None:
        evidence = self.review_evidence()
        self.assertEqual(evidence.fingerprint, replace(evidence).fingerprint)
        for changed in (
            replace(evidence, repository="git.example.invalid/example-labs/other"),
            replace(evidence, task_id="20260820-87654321"),
            replace(evidence, task_branch="codex/20260820-12345678-other"),
            replace(
                evidence,
                reviewed_at=datetime(2026, 8, 20, 12, 1, tzinfo=timezone.utc),
            ),
            replace(evidence, worktree_clean=False),
            replace(evidence, head_committed=False),
            replace(evidence, basis_sha="f" * 40),
            replace(evidence, head_sha="f" * 40),
            replace(evidence, tree_sha="f" * 40),
            replace(evidence, stable_patch_id="f" * 40),
            replace(evidence, changed_files=(("tests/test_task_lifecycle.py", "100644"),)),
            replace(evidence, binary_hashes=(("assets/diagram.png", "f" * 64),)),
            replace(evidence, checks=(CheckRecord("unit", "skipped"),)),
            replace(evidence, remote_actions=("push",)),
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual(evidence.fingerprint, changed.fingerprint)

    def test_review_rejects_incomplete_or_remote_mutated_evidence(self) -> None:
        invalid_evidence = (
            self.review_evidence(worktree_clean=False),
            self.review_evidence(head_committed=False),
            self.review_evidence(basis_sha=""),
            self.review_evidence(head_sha=""),
            self.review_evidence(tree_sha=""),
            self.review_evidence(changed_files=()),
            self.review_evidence(stable_patch_id=""),
            self.review_evidence(binary_hashes=None),  # type: ignore[arg-type]
            self.review_evidence(binary_hashes=(("assets/diagram.png", "f" * 40),)),
            self.review_evidence(binary_hashes=(("assets/diagram.png", "F" * 64),)),
            self.review_evidence(checks=()),
            self.review_evidence(remote_actions=("push",)),
        )
        for evidence in invalid_evidence:
            with self.subTest(evidence=evidence):
                with self.assertRaises(ValueError):
                    record_review(self.verified_state(), evidence)
        with self.assertRaises(ValueError):
            record_review(
                self.verified_state(remote_actions=("pull-request",)),
                self.review_evidence(),
            )

    def test_review_requires_exact_task_branch_contract(self) -> None:
        invalid_branches = (
            "main",
            "codex/20260820-87654321-audit-report",
            "codex/20260820-12345678-",
            "codex/20260820-12345678-Audit-Report",
            "codex/20260820-12345678-audit..report",
        )
        for branch in invalid_branches:
            with self.subTest(branch=branch):
                with self.assertRaises(ValueError):
                    record_review(
                        self.verified_state(task_branch=branch),
                        self.review_evidence(),
                    )

    def test_approval_scope_must_match_the_original_review_exactly(self) -> None:
        reviewed = self.reviewed_state()
        approval = self.approval_evidence(reviewed)
        approved = record_approval(reviewed, approval)

        self.assertEqual(approved.status, TaskStatus.AWAITING_APPROVAL)
        self.assertEqual(approved.approval, approval)

        mismatches = (
            replace(approval, repository="git.example.invalid/example-labs/other"),
            replace(approval, task_id="20260820-87654321"),
            replace(approval, task_branch="codex/other-task"),
            replace(approval, review_fingerprint="f" * 64),
            replace(approval, integration_mode=IntegrationMode.DIRECT_MERGE),
        )
        for mismatch in mismatches:
            with self.subTest(mismatch=mismatch):
                with self.assertRaises(ValueError):
                    record_approval(reviewed, mismatch)

    def test_integrating_requires_recorded_approval_but_recording_does_not_transition(self) -> None:
        reviewed = self.reviewed_state()
        with self.assertRaises(ValueError):
            transition_task(reviewed, TaskStatus.INTEGRATING)

        approved = record_approval(reviewed, self.approval_evidence(reviewed))
        self.assertEqual(approved.status, TaskStatus.AWAITING_APPROVAL)
        integrating = transition_task(approved, TaskStatus.INTEGRATING)
        self.assertEqual(integrating.status, TaskStatus.INTEGRATING)

    def test_invalidation_requires_recovery_and_entirely_new_review_approval(self) -> None:
        reviewed = self.reviewed_state()
        old_review = reviewed.review
        assert old_review is not None
        old_approval = self.approval_evidence(reviewed)
        approved = record_approval(reviewed, old_approval)

        invalidated = transition_task(
            approved,
            TaskStatus.APPROVAL_INVALIDATED,
            recovery_reason="remote basis changed",
        )

        self.assertEqual(invalidated.status, TaskStatus.APPROVAL_INVALIDATED)
        self.assertIsNone(invalidated.approval)
        self.assertIsNone(invalidated.review)
        self.assertEqual(invalidated.stale_review, old_review)
        self.assertEqual(invalidated.recovery_target, TaskStatus.VERIFIED)
        self.assertEqual(invalidated.recovery_reason, "remote basis changed")
        with self.assertRaises(ValueError):
            transition_task(invalidated, TaskStatus.AWAITING_APPROVAL)

        recovered = transition_task(invalidated, TaskStatus.VERIFIED)
        self.assertIsNone(recovered.recovery_target)
        self.assertIsNone(recovered.recovery_reason)
        self.assertEqual(recovered.stale_review, old_review)

        new_evidence = self.review_evidence(
            reviewed_at=datetime(2026, 8, 20, 12, 10, tzinfo=timezone.utc),
            head_sha="f" * 40,
            tree_sha="1" * 40,
            stable_patch_id="2" * 40,
        )
        newly_reviewed = record_review(recovered, new_evidence)
        assert newly_reviewed.review is not None
        self.assertIsNone(newly_reviewed.stale_review)
        self.assertNotEqual(old_review.fingerprint, newly_reviewed.review.fingerprint)
        with self.assertRaises(ValueError):
            record_approval(newly_reviewed, old_approval)

        new_approval = self.approval_evidence(
            newly_reviewed,
            approved_at=datetime(2026, 8, 20, 12, 15, tzinfo=timezone.utc),
        )
        newly_approved = record_approval(newly_reviewed, new_approval)
        self.assertEqual(
            transition_task(newly_approved, TaskStatus.INTEGRATING).status,
            TaskStatus.INTEGRATING,
        )

    def test_recovered_invalidation_rejects_identical_review_fingerprint(self) -> None:
        reviewed = self.reviewed_state()
        approved = record_approval(reviewed, self.approval_evidence(reviewed))
        invalidated = transition_task(
            approved,
            TaskStatus.APPROVAL_INVALIDATED,
            recovery_reason="remote basis changed",
        )
        recovered = transition_task(invalidated, TaskStatus.VERIFIED)
        assert recovered.stale_review is not None

        with self.assertRaises(ValueError):
            record_review(recovered, recovered.stale_review)

    def test_changed_check_basis_or_patch_creates_a_fresh_review(self) -> None:
        changes = (
            {"checks": (CheckRecord("unit", "skipped"),)},
            {"basis_sha": "f" * 40},
            {"stable_patch_id": "f" * 40},
        )
        for change in changes:
            with self.subTest(change=change):
                reviewed = self.reviewed_state()
                old_approval = self.approval_evidence(reviewed)
                approved = record_approval(reviewed, old_approval)
                invalidated = transition_task(
                    approved,
                    TaskStatus.APPROVAL_INVALIDATED,
                    recovery_reason="review evidence changed",
                )
                recovered = transition_task(invalidated, TaskStatus.VERIFIED)
                assert recovered.stale_review is not None
                candidate = replace(recovered.stale_review, **change)

                fresh = record_review(recovered, candidate)

                self.assertEqual(fresh.status, TaskStatus.AWAITING_APPROVAL)
                self.assertIsNone(fresh.stale_review)
                with self.assertRaises(ValueError):
                    record_approval(fresh, old_approval)
                self.assertIsNone(fresh.approval)

    def test_integrating_blocked_and_failed_retain_approval_and_recover(self) -> None:
        reviewed = self.reviewed_state()
        approved = record_approval(reviewed, self.approval_evidence(reviewed))
        integrating = transition_task(approved, TaskStatus.INTEGRATING)

        for side_status in (TaskStatus.BLOCKED, TaskStatus.FAILED):
            with self.subTest(side_status=side_status):
                side = transition_task(
                    integrating,
                    side_status,
                    recovery_reason="integration prerequisite unavailable",
                )
                self.assertEqual(side.review, integrating.review)
                self.assertEqual(side.approval, integrating.approval)
                self.assertIsNone(side.stale_review)
                self.assertEqual(side.recovery_target, TaskStatus.INTEGRATING)
                self.assertEqual(
                    side.recovery_reason,
                    "integration prerequisite unavailable",
                )

                recovered = transition_task(side, TaskStatus.INTEGRATING)

                self.assertEqual(recovered.review, integrating.review)
                self.assertEqual(recovered.approval, integrating.approval)
                self.assertIsNone(recovered.recovery_target)
                self.assertIsNone(recovered.recovery_reason)

    def test_integrating_conflict_requires_new_work_review_and_approval(self) -> None:
        reviewed = self.reviewed_state()
        old_review = reviewed.review
        assert old_review is not None
        old_approval = self.approval_evidence(reviewed)
        approved = record_approval(reviewed, old_approval)
        integrating = transition_task(approved, TaskStatus.INTEGRATING)

        conflict = transition_task(
            integrating,
            TaskStatus.CONFLICT,
            recovery_reason="manual conflict resolution required",
        )

        self.assertEqual(conflict.recovery_target, TaskStatus.WORKING)
        self.assertEqual(conflict.stale_review, old_review)
        self.assertIsNone(conflict.review)
        self.assertIsNone(conflict.approval)
        working = transition_task(conflict, TaskStatus.WORKING)
        self.assertEqual(working.stale_review, old_review)
        verified = transition_task(working, TaskStatus.VERIFIED)
        self.assertEqual(verified.stale_review, old_review)
        with self.assertRaises(ValueError):
            record_review(verified, old_review)

        fresh_evidence = self.review_evidence(
            reviewed_at=datetime(2026, 8, 20, 12, 10, tzinfo=timezone.utc),
            head_sha="f" * 40,
            tree_sha="1" * 40,
            stable_patch_id="2" * 40,
        )
        fresh = record_review(verified, fresh_evidence)
        with self.assertRaises(ValueError):
            record_approval(fresh, old_approval)
        new_approval = self.approval_evidence(
            fresh,
            approved_at=datetime(2026, 8, 20, 12, 15, tzinfo=timezone.utc),
        )
        newly_integrating = transition_task(
            record_approval(fresh, new_approval),
            TaskStatus.INTEGRATING,
        )
        self.assertEqual(newly_integrating.status, TaskStatus.INTEGRATING)

    def test_invalidated_stale_review_survives_verified_blocked_and_failed(self) -> None:
        reviewed = self.reviewed_state()
        approved = record_approval(reviewed, self.approval_evidence(reviewed))
        invalidated = transition_task(
            approved,
            TaskStatus.APPROVAL_INVALIDATED,
            recovery_reason="review no longer current",
        )
        verified = transition_task(invalidated, TaskStatus.VERIFIED)
        stale = verified.stale_review
        assert stale is not None

        for side_status in (TaskStatus.BLOCKED, TaskStatus.FAILED):
            with self.subTest(side_status=side_status):
                side = transition_task(
                    verified,
                    side_status,
                    recovery_reason="temporary prerequisite unavailable",
                )
                self.assertEqual(side.stale_review, stale)
                self.assertIsNone(side.review)
                self.assertIsNone(side.approval)
                self.assertEqual(side.recovery_target, TaskStatus.VERIFIED)
                recovered = transition_task(side, TaskStatus.VERIFIED)
                self.assertEqual(recovered.stale_review, stale)
                with self.assertRaises(ValueError):
                    record_review(recovered, stale)
                changed = replace(stale, stable_patch_id="f" * 40)
                self.assertEqual(
                    record_review(recovered, changed).status,
                    TaskStatus.AWAITING_APPROVAL,
                )


class TaskStatePersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.runtime_root = self.base / "runtime"
        self.runtime_root.mkdir()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def windows_path_aliases(self, path: Path) -> tuple[Path, Path]:
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL(
                "kernel32",
                use_last_error=True,
            )
            get_long_path = kernel32.GetLongPathNameW
            get_long_path.argtypes = [
                wintypes.LPCWSTR,
                wintypes.LPWSTR,
                wintypes.DWORD,
            ]
            get_long_path.restype = wintypes.DWORD
            get_short_path = kernel32.GetShortPathNameW
            get_short_path.argtypes = [
                wintypes.LPCWSTR,
                wintypes.LPWSTR,
                wintypes.DWORD,
            ]
            get_short_path.restype = wintypes.DWORD
        except (AttributeError, ImportError, OSError):
            self.skipTest("Windows path-alias APIs unavailable")

        long_buffer = ctypes.create_unicode_buffer(32768)
        long_result = get_long_path(str(path), long_buffer, len(long_buffer))
        if long_result == 0 or long_result >= len(long_buffer):
            self.skipTest("Windows long-path form unavailable")
        long_path = Path(long_buffer.value)

        short_buffer = ctypes.create_unicode_buffer(32768)
        short_result = get_short_path(
            str(long_path),
            short_buffer,
            len(short_buffer),
        )
        if short_result == 0 or short_result >= len(short_buffer):
            self.skipTest("Windows short-path alias unavailable")
        short_path = Path(short_buffer.value)
        if os.path.normcase(str(short_path)) == os.path.normcase(str(long_path)):
            self.skipTest("Windows short-path alias unavailable")
        return long_path, short_path

    def approved_state(self, **changes: object) -> TaskState:
        review = ReviewEvidence(
            repository="git.example.invalid/example-labs/sample-app",
            task_id="20260820-12345678",
            task_branch="codex/20260820-12345678-audit-report",
            reviewed_at=datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc),
            worktree_clean=True,
            head_committed=True,
            basis_sha="a" * 40,
            head_sha="b" * 40,
            tree_sha="c" * 40,
            changed_files=(("agentic_folders/tasks.py", "100644"),),
            stable_patch_id="d" * 40,
            binary_hashes=(),
            checks=(CheckRecord("unit", "passed"),),
            remote_actions=(),
        )
        approval = ApprovalEvidence(
            approved_at=datetime(2026, 8, 20, 12, 5, tzinfo=timezone.utc),
            repository="git.example.invalid/example-labs/sample-app",
            task_id="20260820-12345678",
            task_branch="codex/20260820-12345678-audit-report",
            review_fingerprint=review.fingerprint,
            integration_mode=IntegrationMode.PULL_REQUEST,
        )
        state = TaskState(
            task_id="20260820-12345678",
            project_id="sample-app",
            project_kind=ProjectKind.CODE,
            status=TaskStatus.AWAITING_APPROVAL,
            repository=approval.repository,
            default_branch="main",
            integration_mode=IntegrationMode.PULL_REQUEST,
            task_branch=approval.task_branch,
            worktree_path=self.base / "tasks" / "sample-app" / approval.task_id,
            basis_ref="origin/main",
            basis_sha=review.basis_sha,
            head_sha=review.head_sha,
            tree_sha=review.tree_sha,
            changed_paths=("agentic_folders/tasks.py",),
            file_modes=review.changed_files,
            stable_patch_id=review.stable_patch_id,
            binary_hashes=review.binary_hashes,
            checks=review.checks,
            review=review,
            approval=approval,
        )
        return replace(state, **changes)

    def state_path(self) -> Path:
        return self.runtime_root / "tasks" / "20260820-12345678" / "state.json"

    def test_state_json_round_trip_is_exact_private_and_lf_terminated(self) -> None:
        state = self.approved_state()
        path = self.state_path()

        write_task_state_atomic(path, state, local_runtime_root=self.runtime_root)

        self.assertEqual(
            load_task_state(path, local_runtime_root=self.runtime_root),
            state,
        )
        content = path.read_bytes()
        self.assertTrue(content.endswith(b"\n"))
        self.assertNotIn(b"\r\n", content)
        self.assertNotIn(b"transcript", content.lower())
        self.assertNotIn(b"reasoning", content.lower())

    @unittest.skipUnless(os.name == "nt", "Windows short-path task state")
    def test_long_runtime_root_accepts_short_task_state_path(self) -> None:
        state = self.approved_state()
        long_root, short_root = self.windows_path_aliases(self.runtime_root)
        suffix = Path("tasks") / state.task_id / "state.json"

        write_task_state_atomic(
            short_root / suffix,
            state,
            local_runtime_root=long_root,
        )

        self.assertTrue((long_root / suffix).is_file())
        self.assertTrue(
            load_task_state(
                short_root / suffix,
                local_runtime_root=long_root,
            )
            == state
        )

    @unittest.skipUnless(os.name == "nt", "Windows short-path task state")
    def test_short_runtime_root_accepts_long_task_state_path(self) -> None:
        state = self.approved_state()
        long_root, short_root = self.windows_path_aliases(self.runtime_root)
        long_path = long_root / "tasks" / state.task_id / "state.json"

        write_task_state_atomic(
            long_path,
            state,
            local_runtime_root=short_root,
        )

        self.assertTrue(long_path.is_file())
        self.assertTrue(
            load_task_state(long_path, local_runtime_root=short_root) == state
        )

    def test_load_rejects_unknown_secret_chat_and_schema_fields(self) -> None:
        path = self.state_path()
        write_task_state_atomic(
            path,
            self.approved_state(),
            local_runtime_root=self.runtime_root,
        )
        original = json.loads(path.read_text(encoding="utf-8"))
        cases = (
            ("unknown", "value"),
            ("secret", "not-stored"),
            ("chatText", "not-stored"),
            ("transcript", []),
        )
        for field, value in cases:
            with self.subTest(field=field):
                data = dict(original)
                data[field] = value
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_task_state(path, local_runtime_root=self.runtime_root)
        data = dict(original)
        data["version"] = 2
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            load_task_state(path, local_runtime_root=self.runtime_root)

    def test_load_rejects_duplicate_keys_inside_review_and_approval(self) -> None:
        path = self.state_path()
        write_task_state_atomic(
            path,
            self.approved_state(),
            local_runtime_root=self.runtime_root,
        )
        original = path.read_text(encoding="utf-8")
        rejected = "private duplicate repository"
        for object_name in ("review", "approval"):
            with self.subTest(object_name=object_name):
                object_start = original.index(f'"{object_name}": {{')
                repository_start = original.index(
                    '    "repository": ',
                    object_start,
                )
                duplicate = (
                    original[:repository_start]
                    + f'    "repository": "{rejected}",\n'
                    + original[repository_start:]
                )
                path.write_text(duplicate, encoding="utf-8")
                with self.assertRaises(ValueError) as caught:
                    load_task_state(path, local_runtime_root=self.runtime_root)
                self.assertNotIn(rejected, str(caught.exception))
                self.assertNotIn(str(self.base), str(caught.exception))

    def test_construction_rejects_impossible_lifecycle_and_approval_combinations(self) -> None:
        state = self.approved_state()
        assert state.review is not None
        assert state.approval is not None
        invalid_states = (
            {"review": None, "approval": None},
            {"status": TaskStatus.INTEGRATING, "approval": None},
            {
                "status": TaskStatus.COMPLETED,
                "review": None,
                "approval": None,
            },
            {"status": TaskStatus.VERIFIED},
            {"status": TaskStatus.VERIFIED, "approval": None},
            {
                "status": TaskStatus.WORKING,
                "review": None,
                "approval": None,
                "recovery_target": TaskStatus.WORKING,
                "recovery_reason": "not allowed on a normal state",
            },
            {
                "status": TaskStatus.PREPARED,
                "review": None,
                "approval": None,
                "stale_review": state.review,
            },
            {
                "status": TaskStatus.BLOCKED,
                "review": None,
                "approval": None,
                "stale_review": state.review,
                "recovery_target": TaskStatus.WORKING,
                "recovery_reason": "unrelated stale review",
            },
            {
                "status": TaskStatus.CONFLICT,
                "review": None,
                "approval": None,
                "stale_review": state.review,
                "recovery_target": TaskStatus.AWAITING_APPROVAL,
                "recovery_reason": "unrelated stale review",
            },
            {
                "status": TaskStatus.BLOCKED,
                "approval": None,
                "recovery_target": TaskStatus.INTEGRATING,
                "recovery_reason": "arbitrary future target",
            },
            {
                "status": TaskStatus.BLOCKED,
                "approval": None,
                "recovery_target": TaskStatus.COMPLETED,
                "recovery_reason": "completed target",
            },
            {
                "status": TaskStatus.BLOCKED,
                "approval": None,
                "recovery_target": TaskStatus.FAILED,
                "recovery_reason": "side target",
            },
            {
                "status": TaskStatus.BLOCKED,
                "approval": None,
                "recovery_target": TaskStatus.AWAITING_APPROVAL,
                "recovery_reason": "",
            },
            {"remote_actions": ("push",)},
            {
                "review": replace(state.review, remote_actions=("push",)),
                "approval": None,
            },
            {
                "approval": replace(
                    state.approval,
                    review_fingerprint="f" * 64,
                ),
            },
            {
                "approval": replace(
                    state.approval,
                    repository="git.example.invalid/example-labs/other",
                ),
            },
            {
                "approval": replace(
                    state.approval,
                    task_id="20260820-87654321",
                ),
            },
            {
                "approval": replace(
                    state.approval,
                    task_branch="codex/20260820-87654321-other",
                ),
            },
            {
                "approval": replace(
                    state.approval,
                    integration_mode=IntegrationMode.DIRECT_MERGE,
                ),
            },
            {
                "task_branch": "main",
                "review": replace(state.review, task_branch="main"),
                "approval": None,
            },
        )
        for changes in invalid_states:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    replace(state, **changes)

    def test_integration_rechecks_that_no_remote_action_preceded_the_gate(self) -> None:
        approved = self.approved_state()
        with self.assertRaises(ValueError):
            replace(approved, remote_actions=("push",))

        object.__setattr__(approved, "remote_actions", ("push",))
        with self.assertRaises(ValueError):
            transition_task(approved, TaskStatus.INTEGRATING)

        clean_approved = self.approved_state()
        integrating = transition_task(clean_approved, TaskStatus.INTEGRATING)
        integrating = replace(integrating, remote_actions=("push",))
        completed = transition_task(integrating, TaskStatus.COMPLETED)
        self.assertEqual(completed.remote_actions, ("push",))

    def test_recoverable_side_states_round_trip_through_strict_json(self) -> None:
        approved = self.approved_state()
        integrating = transition_task(approved, TaskStatus.INTEGRATING)
        invalidated = transition_task(
            approved,
            TaskStatus.APPROVAL_INVALIDATED,
            recovery_reason="review changed",
        )
        verified_stale = transition_task(invalidated, TaskStatus.VERIFIED)
        states = (
            transition_task(
                integrating,
                TaskStatus.BLOCKED,
                recovery_reason="integration blocked",
            ),
            transition_task(
                integrating,
                TaskStatus.FAILED,
                recovery_reason="integration failed",
            ),
            transition_task(
                integrating,
                TaskStatus.CONFLICT,
                recovery_reason="integration conflict",
            ),
            transition_task(
                verified_stale,
                TaskStatus.BLOCKED,
                recovery_reason="verification blocked",
            ),
            transition_task(
                verified_stale,
                TaskStatus.FAILED,
                recovery_reason="verification failed",
            ),
        )
        path = self.state_path()
        for state in states:
            with self.subTest(status=state.status, target=state.recovery_target):
                write_task_state_atomic(
                    path,
                    state,
                    local_runtime_root=self.runtime_root,
                )
                self.assertEqual(
                    load_task_state(path, local_runtime_root=self.runtime_root),
                    state,
                )

    def test_load_rejects_malformed_lifecycle_and_approval_bypasses(self) -> None:
        path = self.state_path()
        write_task_state_atomic(
            path,
            self.approved_state(),
            local_runtime_root=self.runtime_root,
        )
        original = json.loads(path.read_text(encoding="utf-8"))

        def without_review(data: dict[str, object]) -> None:
            data["review"] = None
            data["approval"] = None

        def integrating_without_approval(data: dict[str, object]) -> None:
            data["status"] = "INTEGRATING"
            data["approval"] = None

        def code_completed_without_integration(data: dict[str, object]) -> None:
            data["status"] = "COMPLETED"
            data["review"] = None
            data["approval"] = None

        def active_approval_in_verified(data: dict[str, object]) -> None:
            data["status"] = "VERIFIED"

        def review_in_verified(data: dict[str, object]) -> None:
            data["status"] = "VERIFIED"
            data["approval"] = None

        def recovery_metadata_on_normal_state(data: dict[str, object]) -> None:
            data["status"] = "WORKING"
            data["review"] = None
            data["approval"] = None
            data["recoveryTarget"] = "WORKING"
            data["recoveryReason"] = "not allowed"

        def stale_review_on_prepared(data: dict[str, object]) -> None:
            data["status"] = "PREPARED"
            data["review"] = None
            data["approval"] = None
            data["staleReview"] = copy.deepcopy(original["review"])

        def unrelated_stale_side(status: str, target: str):
            def mutate(data: dict[str, object]) -> None:
                data["status"] = status
                data["review"] = None
                data["approval"] = None
                data["staleReview"] = copy.deepcopy(original["review"])
                data["recoveryTarget"] = target
                data["recoveryReason"] = "unrelated stale review"
            return mutate

        def side_recovery(target: str, reason: str):
            def mutate(data: dict[str, object]) -> None:
                data["status"] = "BLOCKED"
                data["approval"] = None
                data["recoveryTarget"] = target
                data["recoveryReason"] = reason
            return mutate

        def task_remote_action_before_gate(data: dict[str, object]) -> None:
            data["remoteActions"] = ["push"]

        def review_remote_action_before_gate(data: dict[str, object]) -> None:
            review = data["review"]
            assert isinstance(review, dict)
            review["remoteActions"] = ["push"]

        def approval_field(field: str, value: object):
            def mutate(data: dict[str, object]) -> None:
                approval = data["approval"]
                assert isinstance(approval, dict)
                approval[field] = value
            return mutate

        def invalid_task_branch(data: dict[str, object]) -> None:
            data["taskBranch"] = "main"
            approval = data["approval"]
            assert isinstance(approval, dict)
            approval["taskBranch"] = "main"

        cases = (
            ("awaiting-without-review", without_review),
            ("integrating-without-approval", integrating_without_approval),
            ("code-completed-without-integration", code_completed_without_integration),
            ("approval-in-verified", active_approval_in_verified),
            ("review-in-verified", review_in_verified),
            ("normal-recovery-metadata", recovery_metadata_on_normal_state),
            ("stale-review-on-prepared", stale_review_on_prepared),
            (
                "stale-blocked-wrong-target",
                unrelated_stale_side("BLOCKED", "WORKING"),
            ),
            (
                "stale-conflict-wrong-target",
                unrelated_stale_side("CONFLICT", "AWAITING_APPROVAL"),
            ),
            (
                "side-future-recovery",
                side_recovery("INTEGRATING", "arbitrary future target"),
            ),
            (
                "side-completed-recovery",
                side_recovery("COMPLETED", "completed target"),
            ),
            ("side-to-side-recovery", side_recovery("FAILED", "side target")),
            ("side-empty-reason", side_recovery("AWAITING_APPROVAL", "")),
            ("task-remote-action-before-gate", task_remote_action_before_gate),
            ("review-remote-action-before-gate", review_remote_action_before_gate),
            ("approval-fingerprint", approval_field("reviewFingerprint", "f" * 64)),
            (
                "approval-repository",
                approval_field("repository", "git.example.invalid/example-labs/other"),
            ),
            ("approval-task", approval_field("taskId", "20260820-87654321")),
            (
                "approval-branch",
                approval_field("taskBranch", "codex/20260820-87654321-other"),
            ),
            ("approval-mode", approval_field("integrationMode", "direct_merge")),
            ("invalid-task-branch", invalid_task_branch),
        )
        for name, mutate in cases:
            with self.subTest(name=name):
                candidate = copy.deepcopy(original)
                mutate(candidate)
                path.write_text(json.dumps(candidate), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_task_state(path, local_runtime_root=self.runtime_root)

    def test_read_and_write_reject_state_outside_local_runtime_root(self) -> None:
        outside = self.base / "outside" / "tasks" / "20260820-12345678" / "state.json"
        outside.parent.mkdir(parents=True)
        with self.assertRaises(ValueError):
            write_task_state_atomic(
                outside,
                self.approved_state(),
                local_runtime_root=self.runtime_root,
            )
        outside.write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_task_state(outside, local_runtime_root=self.runtime_root)

    def test_interrupted_replace_preserves_previous_state_and_removes_temp_file(self) -> None:
        path = self.state_path()
        original = self.approved_state()
        write_task_state_atomic(path, original, local_runtime_root=self.runtime_root)
        original_bytes = path.read_bytes()

        with patch("agentic_folders.tasks.os.replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                write_task_state_atomic(
                    path,
                    replace(original, status=TaskStatus.INTEGRATING),
                    local_runtime_root=self.runtime_root,
                )

        self.assertEqual(path.read_bytes(), original_bytes)
        self.assertEqual(list(path.parent.glob(".state.json.*.tmp")), [])

    def test_completed_state_file_can_be_deleted_and_reconstructed(self) -> None:
        completed = self.approved_state(status=TaskStatus.COMPLETED)
        path = self.state_path()
        write_task_state_atomic(path, completed, local_runtime_root=self.runtime_root)
        self.assertEqual(
            load_task_state(path, local_runtime_root=self.runtime_root),
            completed,
        )

        path.unlink()

        self.assertFalse(path.exists())
        self.assertEqual(self.approved_state(status=TaskStatus.COMPLETED), completed)


if __name__ == "__main__":
    unittest.main()
