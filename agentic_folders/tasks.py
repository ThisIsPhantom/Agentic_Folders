"""Deterministic task identity and lifecycle records."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date as Date, datetime
from enum import Enum
import hashlib
import json
import os
import re
from types import MappingProxyType
import tempfile
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Mapping

from .jsonio import JsonDocumentError, loads_strict_json
from .models import (
    IntegrationMode,
    ProjectKind,
    canonical_lookup_key,
    canonical_project_id,
)
from .projects import resolve_contained_path


_OBJECT_ID = re.compile(r"^[0-9a-f]{40}$")
_GIT_HASH = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REVIEW_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
_FILE_MODE = re.compile(r"^[0-7]{6}$")
_TASK_ID = re.compile(r"^[0-9]{8}-[0-9a-f]{8}$")
_TASK_BRANCH = re.compile(
    r"^codex/(?P<task_id>[0-9]{8}-[0-9a-f]{8})-"
    r"(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*)$"
)
_ACTION_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")

_STATE_FIELDS = frozenset({
    "version",
    "taskId",
    "projectId",
    "projectKind",
    "status",
    "repository",
    "defaultBranch",
    "integrationMode",
    "taskBranch",
    "worktreePath",
    "basisRef",
    "basisSha",
    "headSha",
    "treeSha",
    "changedPaths",
    "fileModes",
    "stablePatchId",
    "binaryHashes",
    "checks",
    "review",
    "staleReview",
    "approval",
    "remoteActions",
    "recoveryTarget",
    "recoveryReason",
})
_CHECK_FIELDS = frozenset({"name", "outcome"})
_PATH_MODE_FIELDS = frozenset({"path", "mode"})
_PATH_HASH_FIELDS = frozenset({"path", "hash"})
_REVIEW_FIELDS = frozenset({
    "repository",
    "taskId",
    "taskBranch",
    "reviewedAt",
    "worktreeClean",
    "headCommitted",
    "basisSha",
    "headSha",
    "treeSha",
    "changedFiles",
    "stablePatchId",
    "binaryHashes",
    "checks",
    "remoteActions",
    "fingerprint",
})
_APPROVAL_FIELDS = frozenset({
    "approvedAt",
    "repository",
    "taskId",
    "taskBranch",
    "reviewFingerprint",
    "integrationMode",
})
_SLUG_SEPARATOR = re.compile(r"[^a-z0-9]+")
_INVALID_REF_CHARACTER = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]")


@dataclass(frozen=True)
class TaskIdentity:
    """Stable identity for one project task and its isolated Git branch."""

    task_id: str
    project_id: str
    normalized_title: str
    base_sha: str
    slug: str
    branch: str


class TaskStatus(str, Enum):
    RECEIVED = "RECEIVED"
    RESOLVED = "RESOLVED"
    NEW_PROJECT = "NEW_PROJECT"
    PREPARED = "PREPARED"
    WORKING = "WORKING"
    VERIFIED = "VERIFIED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    INTEGRATING = "INTEGRATING"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    CONFLICT = "CONFLICT"
    FAILED = "FAILED"
    APPROVAL_INVALIDATED = "APPROVAL_INVALIDATED"


_CHECK_OUTCOMES = frozenset({"passed", "failed", "skipped", "unavailable"})


@dataclass(frozen=True)
class CheckRecord:
    """One named verification and its exact operational outcome."""

    name: str
    outcome: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("check name cannot be empty")
        if self.outcome not in _CHECK_OUTCOMES:
            raise ValueError("check outcome must be passed, failed, skipped, or unavailable")


@dataclass(frozen=True)
class TaskState:
    """Machine-local, reconstructible state for one task."""

    task_id: str
    project_id: str
    project_kind: ProjectKind
    status: TaskStatus
    schema_version: int = 1
    repository: str | None = None
    default_branch: str | None = None
    integration_mode: IntegrationMode | None = None
    task_branch: str | None = None
    worktree_path: Path | None = None
    basis_ref: str | None = None
    basis_sha: str | None = None
    head_sha: str | None = None
    tree_sha: str | None = None
    changed_paths: tuple[str, ...] = ()
    file_modes: tuple[tuple[str, str], ...] = ()
    stable_patch_id: str | None = None
    binary_hashes: tuple[tuple[str, str], ...] = ()
    checks: tuple[CheckRecord, ...] = ()
    review: ReviewEvidence | None = None
    stale_review: ReviewEvidence | None = None
    approval: ApprovalEvidence | None = None
    remote_actions: tuple[str, ...] = ()
    recovery_target: TaskStatus | None = None
    recovery_reason: str | None = None

    def __post_init__(self) -> None:
        validate_task_state_invariants(self)


@dataclass(frozen=True)
class ReviewEvidence:
    """Frozen basis-to-head evidence presented at the review gate."""

    repository: str | None
    task_id: str
    task_branch: str
    reviewed_at: datetime
    worktree_clean: bool
    head_committed: bool
    basis_sha: str
    head_sha: str
    tree_sha: str
    changed_files: tuple[tuple[str, str], ...]
    stable_patch_id: str
    binary_hashes: tuple[tuple[str, str], ...]
    checks: tuple[CheckRecord, ...]
    remote_actions: tuple[str, ...]

    @property
    def fingerprint(self) -> str:
        payload = {
            "repository": self.repository,
            "taskId": self.task_id,
            "taskBranch": self.task_branch,
            "reviewedAt": self.reviewed_at.isoformat(),
            "worktreeClean": self.worktree_clean,
            "headCommitted": self.head_committed,
            "basisSha": self.basis_sha,
            "headSha": self.head_sha,
            "treeSha": self.tree_sha,
            "changedFiles": [
                {"path": path, "mode": mode}
                for path, mode in self.changed_files
            ],
            "stablePatchId": self.stable_patch_id,
            "binaryHashes": [
                {"path": path, "hash": blob_hash}
                for path, blob_hash in self.binary_hashes
            ],
            "checks": [
                {"name": check.name, "outcome": check.outcome}
                for check in self.checks
            ],
            "remoteActions": list(self.remote_actions),
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ApprovalEvidence:
    """Task-specific operator approval without transcript or reasoning text."""

    approved_at: datetime
    repository: str
    task_id: str
    task_branch: str
    review_fingerprint: str
    integration_mode: IntegrationMode


_SIDE_STATES = frozenset({
    TaskStatus.BLOCKED,
    TaskStatus.CONFLICT,
    TaskStatus.FAILED,
    TaskStatus.APPROVAL_INVALIDATED,
})

_SIDE_RECOVERY_TARGETS: Mapping[TaskStatus, frozenset[TaskStatus]] = MappingProxyType({
    TaskStatus.BLOCKED: frozenset({
        TaskStatus.RECEIVED,
        TaskStatus.RESOLVED,
        TaskStatus.NEW_PROJECT,
        TaskStatus.PREPARED,
        TaskStatus.WORKING,
        TaskStatus.VERIFIED,
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.INTEGRATING,
    }),
    TaskStatus.CONFLICT: frozenset({
        TaskStatus.WORKING,
        TaskStatus.AWAITING_APPROVAL,
    }),
    TaskStatus.FAILED: frozenset({
        TaskStatus.RECEIVED,
        TaskStatus.RESOLVED,
        TaskStatus.NEW_PROJECT,
        TaskStatus.PREPARED,
        TaskStatus.WORKING,
        TaskStatus.VERIFIED,
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.INTEGRATING,
    }),
    TaskStatus.APPROVAL_INVALIDATED: frozenset({TaskStatus.VERIFIED}),
})

_TRANSITIONS: Mapping[TaskStatus, frozenset[TaskStatus]] = MappingProxyType({
    TaskStatus.RECEIVED: frozenset({
        TaskStatus.RESOLVED,
        TaskStatus.NEW_PROJECT,
        TaskStatus.BLOCKED,
        TaskStatus.FAILED,
    }),
    TaskStatus.RESOLVED: frozenset({
        TaskStatus.PREPARED,
        TaskStatus.BLOCKED,
        TaskStatus.FAILED,
    }),
    TaskStatus.NEW_PROJECT: frozenset({
        TaskStatus.PREPARED,
        TaskStatus.BLOCKED,
        TaskStatus.FAILED,
    }),
    TaskStatus.PREPARED: frozenset({
        TaskStatus.WORKING,
        TaskStatus.BLOCKED,
        TaskStatus.FAILED,
    }),
    TaskStatus.WORKING: frozenset({
        TaskStatus.VERIFIED,
        TaskStatus.BLOCKED,
        TaskStatus.CONFLICT,
        TaskStatus.FAILED,
    }),
    TaskStatus.VERIFIED: frozenset({
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.COMPLETED,
        TaskStatus.BLOCKED,
        TaskStatus.FAILED,
    }),
    TaskStatus.AWAITING_APPROVAL: frozenset({
        TaskStatus.INTEGRATING,
        TaskStatus.APPROVAL_INVALIDATED,
        TaskStatus.BLOCKED,
        TaskStatus.CONFLICT,
        TaskStatus.FAILED,
    }),
    TaskStatus.INTEGRATING: frozenset({
        TaskStatus.COMPLETED,
        TaskStatus.APPROVAL_INVALIDATED,
        TaskStatus.BLOCKED,
        TaskStatus.CONFLICT,
        TaskStatus.FAILED,
    }),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.BLOCKED: frozenset(),
    TaskStatus.CONFLICT: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.APPROVAL_INVALIDATED: frozenset(),
})


def transition_task(
    state: TaskState,
    target: TaskStatus,
    *,
    recovery_reason: str | None = None,
) -> TaskState:
    """Apply one explicitly permitted lifecycle transition."""
    if not isinstance(state, TaskState) or not isinstance(target, TaskStatus):
        raise TypeError("task transition requires TaskState and TaskStatus values")
    validate_task_state_invariants(state)

    if state.status in _SIDE_STATES:
        if (
            target in _SIDE_STATES
            or state.recovery_target is None
            or target is not state.recovery_target
            or recovery_reason is not None
        ):
            raise ValueError(
                "side-state recovery requires exactly its recorded normal target"
            )
        return replace(
            state,
            status=target,
            recovery_target=None,
            recovery_reason=None,
        )

    if target not in _TRANSITIONS[state.status]:
        raise ValueError("task lifecycle transition is not permitted")
    if state.status is TaskStatus.VERIFIED:
        if target is TaskStatus.COMPLETED and state.project_kind is ProjectKind.CODE:
            raise ValueError("code tasks require review approval before integration")
        if (
            target is TaskStatus.AWAITING_APPROVAL
            and state.project_kind is ProjectKind.NON_CODE
        ):
            raise ValueError("non-code tasks without risky work complete after verification")
    if state.status is TaskStatus.AWAITING_APPROVAL and target is TaskStatus.INTEGRATING:
        if (
            state.remote_actions != ()
            or state.review is None
            or state.review.remote_actions != ()
            or state.approval is None
            or not _approval_matches_state(state, state.approval)
        ):
            raise ValueError("integration requires exact recorded task approval")

    if target in _SIDE_STATES:
        if (
            state.recovery_target is not None
            or state.recovery_reason is not None
            or not isinstance(recovery_reason, str)
            or not recovery_reason.strip()
        ):
            raise ValueError("entering a side state requires a new non-empty reason")
        recovery_target = (
            TaskStatus.VERIFIED
            if target is TaskStatus.APPROVAL_INVALIDATED
            else state.status
        )
        if target is TaskStatus.APPROVAL_INVALIDATED:
            return replace(
                state,
                status=target,
                review=None,
                stale_review=state.review or state.stale_review,
                approval=None,
                recovery_target=recovery_target,
                recovery_reason=recovery_reason.strip(),
            )
        if (
            state.status is TaskStatus.INTEGRATING
            and target is TaskStatus.CONFLICT
        ):
            return replace(
                state,
                status=target,
                review=None,
                stale_review=state.review,
                approval=None,
                recovery_target=TaskStatus.WORKING,
                recovery_reason=recovery_reason.strip(),
            )
        return replace(
            state,
            status=target,
            approval=(
                state.approval
                if state.status is TaskStatus.INTEGRATING
                and target in {TaskStatus.BLOCKED, TaskStatus.FAILED}
                else None
            ),
            recovery_target=recovery_target,
            recovery_reason=recovery_reason.strip(),
        )
    if recovery_reason is not None:
        raise ValueError("recovery reason is accepted only when entering a side state")
    return replace(state, status=target, recovery_target=None, recovery_reason=None)


def _is_aware_datetime(value: object) -> bool:
    return (
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.utcoffset() is not None
    )


def _valid_git_hash(value: object) -> bool:
    return isinstance(value, str) and _GIT_HASH.fullmatch(value) is not None


def _valid_changed_path(value: object) -> bool:
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and all(part not in {"", ".", ".."} for part in path.parts)


def _valid_changed_files(value: object) -> bool:
    if not isinstance(value, tuple) or not value:
        return False
    if any(
        not isinstance(item, tuple)
        or len(item) != 2
        or not _valid_changed_path(item[0])
        or not isinstance(item[1], str)
        or _FILE_MODE.fullmatch(item[1]) is None
        for item in value
    ):
        return False
    return value == tuple(sorted(value)) and len({path for path, _ in value}) == len(value)


def _valid_binary_hashes(value: object) -> bool:
    if not isinstance(value, tuple):
        return False
    if any(
        not isinstance(item, tuple)
        or len(item) != 2
        or not _valid_changed_path(item[0])
        or _SHA256.fullmatch(item[1]) is None
        for item in value
    ):
        return False
    return value == tuple(sorted(value)) and len({path for path, _ in value}) == len(value)


def _validate_review_evidence(evidence: ReviewEvidence) -> None:
    if not isinstance(evidence, ReviewEvidence):
        raise TypeError("review evidence must be a ReviewEvidence record")
    if not _is_aware_datetime(evidence.reviewed_at):
        raise ValueError("review time must be timezone-aware")
    if evidence.repository is not None and (
        not isinstance(evidence.repository, str) or not evidence.repository
    ):
        raise ValueError("review Repository identity must be non-empty or null")
    if not isinstance(evidence.task_id, str) or _TASK_ID.fullmatch(evidence.task_id) is None:
        raise ValueError("review Task ID is invalid")
    _validate_task_branch(evidence.task_id, evidence.task_branch, None)
    if evidence.worktree_clean is not True:
        raise ValueError("review requires a clean task worktree")
    if evidence.head_committed is not True:
        raise ValueError("review requires a committed task head")
    if any(
        not _valid_git_hash(value)
        for value in (evidence.basis_sha, evidence.head_sha, evidence.tree_sha)
    ):
        raise ValueError("review requires exact basis, head, and tree object IDs")
    if not _valid_changed_files(evidence.changed_files):
        raise ValueError("review requires sorted unique changed paths and file modes")
    if not _valid_git_hash(evidence.stable_patch_id):
        raise ValueError("review requires a stable patch fingerprint")
    if not _valid_binary_hashes(evidence.binary_hashes):
        raise ValueError("review requires sorted binary target-blob hashes")
    if (
        not isinstance(evidence.checks, tuple)
        or not evidence.checks
        or any(not isinstance(check, CheckRecord) for check in evidence.checks)
    ):
        raise ValueError("review requires at least one exact check record")
    if evidence.remote_actions != ():
        raise ValueError("review requires zero prior task remote actions")


def _matches_existing(value: object, expected: object, *, empty: object) -> bool:
    return value == empty or value == expected


def record_review(state: TaskState, evidence: ReviewEvidence) -> TaskState:
    """Freeze exact local review evidence and enter ``AWAITING_APPROVAL``."""
    if not isinstance(state, TaskState):
        raise TypeError("review requires a TaskState record")
    if state.status is not TaskStatus.VERIFIED:
        raise ValueError("review can be recorded only for a verified task")
    _validate_task_branch(state.task_id, state.task_branch, state.default_branch)
    if state.remote_actions != ():
        raise ValueError("review requires zero prior task remote actions")
    if state.review is not None or state.approval is not None:
        raise ValueError("review evidence is already frozen")
    _validate_review_evidence(evidence)
    if (
        evidence.repository != state.repository
        or evidence.task_id != state.task_id
        or evidence.task_branch != state.task_branch
    ):
        raise ValueError("review scope does not match the current task")
    if (
        state.stale_review is not None
        and evidence.fingerprint == state.stale_review.fingerprint
    ):
        raise ValueError("replacement review must differ from stale review evidence")

    changed_paths = tuple(path for path, _ in evidence.changed_files)
    current_matches = state.stale_review is not None or (
        _matches_existing(state.basis_sha, evidence.basis_sha, empty=None)
        and _matches_existing(state.head_sha, evidence.head_sha, empty=None)
        and _matches_existing(state.tree_sha, evidence.tree_sha, empty=None)
        and _matches_existing(state.changed_paths, changed_paths, empty=())
        and _matches_existing(state.file_modes, evidence.changed_files, empty=())
        and _matches_existing(state.stable_patch_id, evidence.stable_patch_id, empty=None)
        and _matches_existing(state.binary_hashes, evidence.binary_hashes, empty=())
        and _matches_existing(state.checks, evidence.checks, empty=())
    )
    if not current_matches:
        raise ValueError("review evidence does not match the current task state")

    return replace(
        state,
        status=TaskStatus.AWAITING_APPROVAL,
        basis_sha=evidence.basis_sha.lower(),
        head_sha=evidence.head_sha.lower(),
        tree_sha=evidence.tree_sha.lower(),
        changed_paths=changed_paths,
        file_modes=evidence.changed_files,
        stable_patch_id=evidence.stable_patch_id.lower(),
        binary_hashes=tuple((path, value.lower()) for path, value in evidence.binary_hashes),
        checks=evidence.checks,
        review=evidence,
        stale_review=None,
    )


def _approval_matches_state(state: TaskState, approval: ApprovalEvidence) -> bool:
    try:
        _validate_task_branch(state.task_id, state.task_branch, state.default_branch)
    except ValueError:
        return False
    return (
        state.review is not None
        and state.repository is not None
        and state.task_branch is not None
        and state.integration_mode is not None
        and approval.repository == state.repository
        and approval.task_id == state.task_id
        and approval.task_branch == state.task_branch
        and approval.review_fingerprint == state.review.fingerprint
        and approval.integration_mode is state.integration_mode
    )


def _review_matches_current_state(state: TaskState, review: ReviewEvidence) -> bool:
    try:
        _validate_review_evidence(review)
        _validate_task_branch(state.task_id, state.task_branch, state.default_branch)
    except (TypeError, ValueError):
        return False
    return (
        review.repository == state.repository
        and review.task_id == state.task_id
        and review.task_branch == state.task_branch
        and state.basis_sha == review.basis_sha.lower()
        and state.head_sha == review.head_sha.lower()
        and state.tree_sha == review.tree_sha.lower()
        and state.changed_paths == tuple(path for path, _ in review.changed_files)
        and state.file_modes == review.changed_files
        and state.stable_patch_id == review.stable_patch_id.lower()
        and state.binary_hashes
        == tuple((path, blob.lower()) for path, blob in review.binary_hashes)
        and state.checks == review.checks
    )


def validate_task_state_invariants(state: TaskState) -> None:
    """Reject lifecycle/evidence combinations that could bypass approval gates."""
    if not isinstance(state.project_kind, ProjectKind):
        raise ValueError("task state requires an authoritative Project kind")
    if not isinstance(state.status, TaskStatus):
        raise ValueError("task state lifecycle status is invalid")
    if state.schema_version != 1:
        raise ValueError("task state schema version must be 1")
    if not isinstance(state.task_id, str) or _TASK_ID.fullmatch(state.task_id) is None:
        raise ValueError("task state Task ID is invalid")
    if (
        not isinstance(state.project_id, str)
        or canonical_project_id(state.project_id) != state.project_id
    ):
        raise ValueError("task state Project ID is invalid")

    if state.review is not None and state.stale_review is not None:
        raise ValueError("current and stale review evidence cannot both be active")
    if state.review is not None and not _review_matches_current_state(state, state.review):
        raise ValueError("task state does not match its frozen review evidence")
    if state.stale_review is not None:
        _validate_review_evidence(state.stale_review)
        stale_allowed = state.status in {
            TaskStatus.VERIFIED,
            TaskStatus.WORKING,
        } or (
            state.status is TaskStatus.APPROVAL_INVALIDATED
            and state.recovery_target is TaskStatus.VERIFIED
            and state.review is None
            and state.approval is None
        ) or (
            state.status is TaskStatus.CONFLICT
            and state.recovery_target is TaskStatus.WORKING
            and state.review is None
            and state.approval is None
        ) or (
            state.status in {TaskStatus.BLOCKED, TaskStatus.FAILED}
            and state.recovery_target is TaskStatus.VERIFIED
            and state.review is None
            and state.approval is None
        )
        if not stale_allowed:
            raise ValueError("stale review evidence is allowed only during re-review recovery")

    if state.status is TaskStatus.VERIFIED and (
        state.review is not None or state.approval is not None
    ):
        raise ValueError("VERIFIED cannot retain active review or approval evidence")

    if state.status is TaskStatus.AWAITING_APPROVAL:
        if (
            state.review is None
            or state.review.remote_actions != ()
            or state.remote_actions != ()
        ):
            raise ValueError(
                "AWAITING_APPROVAL requires review evidence before any remote action"
            )
    if state.status is TaskStatus.INTEGRATING and (
        state.review is None or state.approval is None
    ):
        raise ValueError("INTEGRATING requires matching review and approval evidence")
    if (
        state.status is TaskStatus.COMPLETED
        and state.project_kind is ProjectKind.CODE
        and (state.review is None or state.approval is None)
    ):
        raise ValueError("a completed code task requires integrated review and approval")

    if state.approval is not None:
        approval_allowed = state.status in {
            TaskStatus.AWAITING_APPROVAL,
            TaskStatus.INTEGRATING,
            TaskStatus.COMPLETED,
        } or (
            state.status in {TaskStatus.BLOCKED, TaskStatus.FAILED}
            and state.recovery_target is TaskStatus.INTEGRATING
        )
        if not approval_allowed:
            raise ValueError("active approval is not allowed in this lifecycle state")
        if state.review is None or not _approval_matches_state(state, state.approval):
            raise ValueError("task state approval does not match its frozen review")
        if state.approval.approved_at < state.review.reviewed_at:
            raise ValueError("task approval cannot predate review")

    if state.status in _SIDE_STATES:
        if (
            state.recovery_target is None
            or state.recovery_target not in _SIDE_RECOVERY_TARGETS[state.status]
            or not isinstance(state.recovery_reason, str)
            or not state.recovery_reason.strip()
        ):
            raise ValueError("side states require an exact normal recovery target and reason")
        if (
            state.status in {TaskStatus.BLOCKED, TaskStatus.FAILED}
            and state.recovery_target is TaskStatus.INTEGRATING
            and (
                state.review is None
                or state.approval is None
                or state.stale_review is not None
                or not _approval_matches_state(state, state.approval)
            )
        ):
            raise ValueError(
                "integration recovery requires its current matching review and approval"
            )
        if state.status is TaskStatus.APPROVAL_INVALIDATED:
            if (
                state.recovery_target is not TaskStatus.VERIFIED
                or state.review is not None
                or state.approval is not None
                or state.stale_review is None
            ):
                raise ValueError(
                    "APPROVAL_INVALIDATED requires stale review evidence and VERIFIED recovery"
                )
    elif state.recovery_target is not None or state.recovery_reason is not None:
        raise ValueError("normal lifecycle states cannot retain recovery metadata")


def record_approval(state: TaskState, approval: ApprovalEvidence) -> TaskState:
    """Record exact operator approval without beginning integration."""
    if not isinstance(state, TaskState) or not isinstance(approval, ApprovalEvidence):
        raise TypeError("approval requires TaskState and ApprovalEvidence records")
    if state.status is not TaskStatus.AWAITING_APPROVAL or state.review is None:
        raise ValueError("approval requires frozen review evidence")
    if not _is_aware_datetime(approval.approved_at):
        raise ValueError("approval time must be timezone-aware")
    if approval.approved_at < state.review.reviewed_at:
        raise ValueError("approval cannot predate the frozen review")
    if _REVIEW_FINGERPRINT.fullmatch(approval.review_fingerprint) is None:
        raise ValueError("approval review fingerprint must be exact SHA-256")
    if not isinstance(approval.integration_mode, IntegrationMode):
        raise ValueError("approval integration mode must be supported")
    if state.remote_actions != ():
        raise ValueError("approval scope is stale after a task remote action")
    if not _approval_matches_state(state, approval):
        raise ValueError("approval scope does not match the frozen task review")
    if state.approval is not None:
        if state.approval == approval:
            return state
        raise ValueError("a different task approval is already recorded")
    return replace(state, approval=approval)


def _datetime_text(value: datetime) -> str:
    if not _is_aware_datetime(value):
        raise ValueError("task evidence times must be timezone-aware")
    return value.isoformat()


def _check_to_data(check: CheckRecord) -> dict[str, str]:
    if not isinstance(check, CheckRecord):
        raise ValueError("task checks must be CheckRecord values")
    return {"name": check.name, "outcome": check.outcome}


def _pairs_to_data(
    values: tuple[tuple[str, str], ...],
    value_key: str,
) -> list[dict[str, str]]:
    return [
        {"path": path, value_key: value}
        for path, value in values
    ]


def _review_to_data(review: ReviewEvidence) -> dict[str, object]:
    _validate_review_evidence(review)
    return {
        "repository": review.repository,
        "taskId": review.task_id,
        "taskBranch": review.task_branch,
        "reviewedAt": _datetime_text(review.reviewed_at),
        "worktreeClean": review.worktree_clean,
        "headCommitted": review.head_committed,
        "basisSha": review.basis_sha,
        "headSha": review.head_sha,
        "treeSha": review.tree_sha,
        "changedFiles": _pairs_to_data(review.changed_files, "mode"),
        "stablePatchId": review.stable_patch_id,
        "binaryHashes": _pairs_to_data(review.binary_hashes, "hash"),
        "checks": [_check_to_data(check) for check in review.checks],
        "remoteActions": list(review.remote_actions),
        "fingerprint": review.fingerprint,
    }


def _approval_to_data(approval: ApprovalEvidence) -> dict[str, object]:
    if not isinstance(approval, ApprovalEvidence):
        raise ValueError("task approval must be an ApprovalEvidence value")
    return {
        "approvedAt": _datetime_text(approval.approved_at),
        "repository": approval.repository,
        "taskId": approval.task_id,
        "taskBranch": approval.task_branch,
        "reviewFingerprint": approval.review_fingerprint,
        "integrationMode": approval.integration_mode.value,
    }


def _state_to_data(state: TaskState) -> dict[str, object]:
    if not isinstance(state, TaskState) or state.schema_version != 1:
        raise ValueError("task state schema version must be 1")
    return {
        "version": state.schema_version,
        "taskId": state.task_id,
        "projectId": state.project_id,
        "projectKind": state.project_kind.value,
        "status": state.status.value,
        "repository": state.repository,
        "defaultBranch": state.default_branch,
        "integrationMode": (
            state.integration_mode.value if state.integration_mode is not None else None
        ),
        "taskBranch": state.task_branch,
        "worktreePath": (
            str(state.worktree_path) if state.worktree_path is not None else None
        ),
        "basisRef": state.basis_ref,
        "basisSha": state.basis_sha,
        "headSha": state.head_sha,
        "treeSha": state.tree_sha,
        "changedPaths": list(state.changed_paths),
        "fileModes": _pairs_to_data(state.file_modes, "mode"),
        "stablePatchId": state.stable_patch_id,
        "binaryHashes": _pairs_to_data(state.binary_hashes, "hash"),
        "checks": [_check_to_data(check) for check in state.checks],
        "review": _review_to_data(state.review) if state.review is not None else None,
        "staleReview": (
            _review_to_data(state.stale_review)
            if state.stale_review is not None
            else None
        ),
        "approval": (
            _approval_to_data(state.approval) if state.approval is not None else None
        ),
        "remoteActions": list(state.remote_actions),
        "recoveryTarget": (
            state.recovery_target.value if state.recovery_target is not None else None
        ),
        "recoveryReason": state.recovery_reason,
    }


def _require_exact_dict(value: object, fields: frozenset[str], label: str) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError(f"{label} must contain exactly the required fields")
    return value


def _parse_datetime(value: object, label: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be an ISO-8601 time")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{label} must be an ISO-8601 time") from None
    if not _is_aware_datetime(parsed):
        raise ValueError(f"{label} must be timezone-aware")
    return parsed


def _parse_optional_text(value: object, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be null or non-empty text")
    return value


def _parse_checks(value: object) -> tuple[CheckRecord, ...]:
    if not isinstance(value, list):
        raise ValueError("task checks must be a list")
    checks: list[CheckRecord] = []
    for item in value:
        parsed = _require_exact_dict(item, _CHECK_FIELDS, "task check")
        name = parsed["name"]
        outcome = parsed["outcome"]
        if not isinstance(name, str) or not isinstance(outcome, str):
            raise ValueError("task check fields must be text")
        checks.append(CheckRecord(name, outcome))
    return tuple(checks)


def _parse_pairs(
    value: object,
    *,
    fields: frozenset[str],
    value_key: str,
    label: str,
) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    pairs: list[tuple[str, str]] = []
    for item in value:
        parsed = _require_exact_dict(item, fields, label)
        path = parsed["path"]
        pair_value = parsed[value_key]
        if not isinstance(path, str) or not isinstance(pair_value, str):
            raise ValueError(f"{label} fields must be text")
        pairs.append((path, pair_value))
    return tuple(pairs)


def _parse_actions(value: object, label: str) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or any(not isinstance(item, str) or _ACTION_NAME.fullmatch(item) is None for item in value)
    ):
        raise ValueError(f"{label} must contain only bounded action identifiers")
    return tuple(value)


def _parse_review(value: object) -> ReviewEvidence | None:
    if value is None:
        return None
    data = _require_exact_dict(value, _REVIEW_FIELDS, "review evidence")
    changed_files = _parse_pairs(
        data["changedFiles"],
        fields=_PATH_MODE_FIELDS,
        value_key="mode",
        label="review changed file",
    )
    binary_hashes = _parse_pairs(
        data["binaryHashes"],
        fields=_PATH_HASH_FIELDS,
        value_key="hash",
        label="review binary hash",
    )
    worktree_clean = data["worktreeClean"]
    head_committed = data["headCommitted"]
    if type(worktree_clean) is not bool or type(head_committed) is not bool:
        raise ValueError("review cleanliness fields must be boolean")
    evidence = ReviewEvidence(
        repository=_parse_optional_text(data["repository"], "review repository"),
        task_id=(str(data["taskId"]) if isinstance(data["taskId"], str) else ""),
        task_branch=(
            str(data["taskBranch"])
            if isinstance(data["taskBranch"], str)
            else ""
        ),
        reviewed_at=_parse_datetime(data["reviewedAt"], "reviewedAt"),
        worktree_clean=worktree_clean,
        head_committed=head_committed,
        basis_sha=str(data["basisSha"]) if isinstance(data["basisSha"], str) else "",
        head_sha=str(data["headSha"]) if isinstance(data["headSha"], str) else "",
        tree_sha=str(data["treeSha"]) if isinstance(data["treeSha"], str) else "",
        changed_files=changed_files,
        stable_patch_id=(
            str(data["stablePatchId"])
            if isinstance(data["stablePatchId"], str)
            else ""
        ),
        binary_hashes=binary_hashes,
        checks=_parse_checks(data["checks"]),
        remote_actions=_parse_actions(
            data["remoteActions"], "review remote actions"
        ),
    )
    _validate_review_evidence(evidence)
    fingerprint = data["fingerprint"]
    if not isinstance(fingerprint, str) or fingerprint != evidence.fingerprint:
        raise ValueError("review fingerprint does not match exact review evidence")
    return evidence


def _parse_approval(value: object) -> ApprovalEvidence | None:
    if value is None:
        return None
    data = _require_exact_dict(value, _APPROVAL_FIELDS, "approval evidence")
    try:
        integration_mode = IntegrationMode(data["integrationMode"])
    except (TypeError, ValueError):
        raise ValueError("approval integration mode must be supported") from None
    text_fields = ("repository", "taskId", "taskBranch", "reviewFingerprint")
    if any(not isinstance(data[field], str) or not data[field] for field in text_fields):
        raise ValueError("approval scope fields must be non-empty text")
    return ApprovalEvidence(
        approved_at=_parse_datetime(data["approvedAt"], "approvedAt"),
        repository=data["repository"],
        task_id=data["taskId"],
        task_branch=data["taskBranch"],
        review_fingerprint=data["reviewFingerprint"],
        integration_mode=integration_mode,
    )


def _parse_task_state_data(value: object) -> TaskState:
    data = _require_exact_dict(value, _STATE_FIELDS, "task state")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("task state schema version must be 1")
    task_id = data["taskId"]
    project_id = data["projectId"]
    if not isinstance(task_id, str) or _TASK_ID.fullmatch(task_id) is None:
        raise ValueError("task state Task ID is invalid")
    if (
        not isinstance(project_id, str)
        or canonical_project_id(project_id) != project_id
    ):
        raise ValueError("task state Project ID is invalid")
    try:
        project_kind = ProjectKind(data["projectKind"])
    except (TypeError, ValueError):
        raise ValueError("task state Project kind is invalid") from None
    try:
        status = TaskStatus(data["status"])
    except (TypeError, ValueError):
        raise ValueError("task state lifecycle status is invalid") from None
    integration_value = data["integrationMode"]
    try:
        integration_mode = (
            IntegrationMode(integration_value) if integration_value is not None else None
        )
    except (TypeError, ValueError):
        raise ValueError("task state integration mode is invalid") from None
    worktree_value = data["worktreePath"]
    if worktree_value is not None and (
        not isinstance(worktree_value, str) or not Path(worktree_value).is_absolute()
    ):
        raise ValueError("task state worktree path must be absolute or null")
    changed_paths_value = data["changedPaths"]
    if (
        not isinstance(changed_paths_value, list)
        or any(not _valid_changed_path(path) for path in changed_paths_value)
        or tuple(changed_paths_value) != tuple(sorted(changed_paths_value))
        or len(set(changed_paths_value)) != len(changed_paths_value)
    ):
        raise ValueError("task changed paths must be sorted unique portable paths")
    file_modes = _parse_pairs(
        data["fileModes"],
        fields=_PATH_MODE_FIELDS,
        value_key="mode",
        label="task file mode",
    )
    binary_hashes = _parse_pairs(
        data["binaryHashes"],
        fields=_PATH_HASH_FIELDS,
        value_key="hash",
        label="task binary hash",
    )
    if file_modes and not _valid_changed_files(file_modes):
        raise ValueError("task file modes must be sorted unique valid entries")
    if not _valid_binary_hashes(binary_hashes):
        raise ValueError("task binary hashes must be sorted unique valid entries")
    checks = _parse_checks(data["checks"])
    review = _parse_review(data["review"])
    stale_review = _parse_review(data["staleReview"])
    approval = _parse_approval(data["approval"])
    recovery_value = data["recoveryTarget"]
    try:
        recovery_target = TaskStatus(recovery_value) if recovery_value is not None else None
    except (TypeError, ValueError):
        raise ValueError("task recovery status is invalid") from None
    recovery_reason = _parse_optional_text(data["recoveryReason"], "recovery reason")
    if recovery_reason is not None and len(recovery_reason) > 256:
        raise ValueError("recovery reason must be concise")

    state = TaskState(
        task_id=task_id,
        project_id=project_id,
        project_kind=project_kind,
        status=status,
        schema_version=1,
        repository=_parse_optional_text(data["repository"], "repository"),
        default_branch=_parse_optional_text(data["defaultBranch"], "default branch"),
        integration_mode=integration_mode,
        task_branch=_parse_optional_text(data["taskBranch"], "task branch"),
        worktree_path=Path(worktree_value) if isinstance(worktree_value, str) else None,
        basis_ref=_parse_optional_text(data["basisRef"], "basis ref"),
        basis_sha=_parse_optional_text(data["basisSha"], "basis SHA"),
        head_sha=_parse_optional_text(data["headSha"], "head SHA"),
        tree_sha=_parse_optional_text(data["treeSha"], "tree SHA"),
        changed_paths=tuple(changed_paths_value),
        file_modes=file_modes,
        stable_patch_id=_parse_optional_text(data["stablePatchId"], "stable patch ID"),
        binary_hashes=binary_hashes,
        checks=checks,
        review=review,
        stale_review=stale_review,
        approval=approval,
        remote_actions=_parse_actions(data["remoteActions"], "task remote actions"),
        recovery_target=recovery_target,
        recovery_reason=recovery_reason,
    )
    validate_task_state_invariants(state)
    return state


def _resolve_state_path(
    path: Path,
    local_runtime_root: Path,
    *,
    task_id: str | None,
) -> Path:
    root = resolve_contained_path(local_runtime_root, local_runtime_root)
    candidate = resolve_contained_path(root, path)
    if candidate.name != "state.json":
        raise ValueError("task state path must end in state.json")
    if task_id is not None:
        expected = resolve_contained_path(root, root / "tasks" / task_id / "state.json")
        if candidate != expected:
            raise ValueError("task state path must use the task's private runtime directory")
    return candidate


def load_task_state(path: Path, *, local_runtime_root: Path) -> TaskState:
    """Load one exact machine-local state document without accepting extensions."""
    safe_path = _resolve_state_path(path, local_runtime_root, task_id=None)
    try:
        text = safe_path.read_text(encoding="utf-8")
        data = loads_strict_json(text)
    except (OSError, UnicodeDecodeError, JsonDocumentError) as error:
        raise ValueError("task state must be readable strict UTF-8 JSON") from error
    state = _parse_task_state_data(data)
    _resolve_state_path(safe_path, local_runtime_root, task_id=state.task_id)
    return state


def write_task_state_atomic(
    path: Path,
    state: TaskState,
    *,
    local_runtime_root: Path,
) -> None:
    """Atomically replace one strict private state file with flushed LF JSON."""
    validate_task_state_invariants(state)
    data = _state_to_data(state)
    parsed = _parse_task_state_data(data)
    if parsed != state:
        raise ValueError("task state is not canonically serializable")

    safe_path = _resolve_state_path(path, local_runtime_root, task_id=state.task_id)
    safe_parent = resolve_contained_path(local_runtime_root, safe_path.parent)
    safe_parent.mkdir(parents=True, exist_ok=True)
    safe_path = _resolve_state_path(path, local_runtime_root, task_id=state.task_id)
    content = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"

    staged_path: Path | None = None
    try:
        descriptor, staged_name = tempfile.mkstemp(
            prefix=".state.json.",
            suffix=".tmp",
            dir=safe_path.parent,
        )
        staged_path = Path(staged_name)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staged_path, safe_path)
    except OSError:
        if staged_path is not None:
            try:
                staged_path.unlink()
            except OSError:
                pass
        raise


def _ascii_slug(normalized_title: str) -> str:
    ascii_title = (
        unicodedata.normalize("NFKD", normalized_title)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = _SLUG_SEPARATOR.sub("-", ascii_title).strip("-")[:48].rstrip("-")
    return slug or "task"


def _validate_git_ref(ref: str) -> None:
    if (
        not ref
        or ref.startswith("/")
        or ref.endswith(("/", "."))
        or "//" in ref
        or ".." in ref
        or "@{" in ref
        or _INVALID_REF_CHARACTER.search(ref)
        or any(
            component in {"", ".", ".."} or component.endswith(".lock")
            for component in ref.split("/")
        )
    ):
        raise ValueError("task branch must be a valid portable Git ref")


def _validate_task_branch(
    task_id: str,
    branch: str | None,
    default_branch: str | None,
) -> None:
    if not isinstance(branch, str) or not branch:
        raise ValueError("review requires an isolated task branch")
    match = _TASK_BRANCH.fullmatch(branch)
    if (
        match is None
        or match.group("task_id") != task_id
        or len(match.group("slug")) > 48
        or (default_branch is not None and branch.casefold() == default_branch.casefold())
    ):
        raise ValueError("task branch does not match its Task ID and slug contract")
    _validate_git_ref(branch)


def make_task_identity(
    *,
    project_id: str,
    title: str,
    base_sha: str,
    date: Date,
) -> TaskIdentity:
    """Build the deterministic task ID and portable branch for one basis."""
    canonical_id = canonical_project_id(project_id)
    normalized_title = canonical_lookup_key(title)
    if not normalized_title:
        raise ValueError("task title cannot be empty")
    normalized_sha = base_sha.lower()
    if _OBJECT_ID.fullmatch(normalized_sha) is None:
        raise ValueError("task basis SHA must be a 40-character hexadecimal object ID")
    if not isinstance(date, Date):
        raise TypeError("task date must be a date")

    digest_input = "\0".join((canonical_id, normalized_title, normalized_sha))
    digest = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:8]
    task_id = f"{date:%Y%m%d}-{digest}"
    slug = _ascii_slug(normalized_title)
    branch = f"codex/{task_id}-{slug}"
    _validate_task_branch(task_id, branch, None)
    return TaskIdentity(
        task_id=task_id,
        project_id=canonical_id,
        normalized_title=normalized_title,
        base_sha=normalized_sha,
        slug=slug,
        branch=branch,
    )
