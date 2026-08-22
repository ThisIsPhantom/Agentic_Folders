"""Read-only Git evidence and pure lifecycle planning for code tasks."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from types import MappingProxyType
from typing import Mapping, Sequence

from .models import IntegrationMode, OperationResult, ProjectKind
from .policy import MachineConfig, WorkspacePolicy, resolve_root
from .registry import ProjectRecord, Registry, _canonical_clone_url
from .tasks import ReviewEvidence, TaskState, TaskStatus


_OBJECT_ID = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")
_REMOTE_HEAD = re.compile(r"^ref: refs/remotes/origin/(?P<branch>[^\s]+)$")
_MAX_GIT_OUTPUT = 4 * 1024 * 1024
_MAX_REMOTE_URLS = 16
_EVIDENCE_FACTORY_TOKEN = object()
_PLAN_FACTORY_TOKEN = object()
_CHECK_OUTCOMES = frozenset({"passed", "failed", "skipped", "unavailable"})
_GIT_OS_ENVIRONMENT_ALLOWLIST = frozenset({
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "TEMP",
    "TMP",
    "TMPDIR",
})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _has_private_provenance(value: object, expected_type: type, token: object) -> bool:
    return (
        type(value) is expected_type
        and getattr(value, "_provenance", None) is token
    )


def _sanitized_git_environment() -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _GIT_OS_ENVIRONMENT_ALLOWLIST
    }
    environment.update({
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_ATTR_NOSYSTEM": "1",
        "LC_ALL": "C",
        "LANG": "C",
    })
    return environment


class GitPreflightError(ValueError):
    """A stable, redacted failure from a read-only Git evidence probe."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        recovery: str,
        evidence: Mapping[str, object] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.recovery = recovery
        self.evidence = dict(evidence or {})
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class GitWorktreeEvidence:
    """One worktree entry reported by Git porcelain output."""

    path: Path
    head_sha: str
    branch: str | None


@dataclass(frozen=True, init=False)
class PostFetchEvidence:
    """The exact registered remote ref observed after an external fetch."""

    repository: str
    remote_ref: str
    observed_sha: str
    observed_at: datetime
    _provenance: object = field(repr=False, compare=False)

    def __init__(
        self,
        repository: str,
        remote_ref: str,
        observed_sha: str,
        observed_at: datetime,
        *,
        _token: object,
    ) -> None:
        if _token is not _EVIDENCE_FACTORY_TOKEN:
            raise TypeError("post-fetch evidence must be created by observe_post_fetch")
        object.__setattr__(self, "repository", repository)
        object.__setattr__(self, "remote_ref", remote_ref)
        object.__setattr__(self, "observed_sha", observed_sha)
        object.__setattr__(self, "observed_at", observed_at)
        object.__setattr__(self, "_provenance", _EVIDENCE_FACTORY_TOKEN)
        if not isinstance(self.repository, str) or not self.repository:
            raise ValueError("post-fetch evidence requires a Repository identity")
        if (
            not isinstance(self.remote_ref, str)
            or not self.remote_ref.startswith("origin/")
            or not _valid_branch_name(self.remote_ref[len("origin/"):])
        ):
            raise ValueError("post-fetch evidence requires one exact origin ref")
        if _OBJECT_ID.fullmatch(self.observed_sha) is None:
            raise ValueError("post-fetch evidence requires one exact commit identity")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("post-fetch evidence time must be timezone-aware")

    def __copy__(self):
        raise TypeError("post-fetch evidence cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("post-fetch evidence cannot be copied")


@dataclass(frozen=True, init=False)
class CheckReceipt:
    """A process-created receipt for a caller-reported check, not execution proof."""

    repository: str
    remote_ref: str
    basis_sha: str
    candidate_head_sha: str
    review_fingerprint: str
    check_name: str
    outcome: str
    executed_at: datetime
    _provenance: object = field(repr=False, compare=False)

    def __init__(
        self,
        repository: str,
        remote_ref: str,
        basis_sha: str,
        candidate_head_sha: str,
        review_fingerprint: str,
        check_name: str,
        outcome: str,
        executed_at: datetime,
        *,
        _token: object,
    ) -> None:
        if _token is not _EVIDENCE_FACTORY_TOKEN:
            raise TypeError("check receipts must be created by record_check_receipt")
        for name, value in (
            ("repository", repository),
            ("remote_ref", remote_ref),
            ("basis_sha", basis_sha),
            ("candidate_head_sha", candidate_head_sha),
            ("review_fingerprint", review_fingerprint),
            ("check_name", check_name),
            ("outcome", outcome),
            ("executed_at", executed_at),
        ):
            object.__setattr__(self, name, value)
        object.__setattr__(self, "_provenance", _EVIDENCE_FACTORY_TOKEN)
        if not isinstance(self.repository, str) or not self.repository:
            raise ValueError("check receipt requires a Repository identity")
        if (
            not isinstance(self.remote_ref, str)
            or not self.remote_ref.startswith("origin/")
            or not _valid_branch_name(self.remote_ref[len("origin/"):])
        ):
            raise ValueError("check receipt requires one exact origin ref")
        if any(
            _OBJECT_ID.fullmatch(value) is None
            for value in (self.basis_sha, self.candidate_head_sha)
        ):
            raise ValueError("check receipt requires exact basis and head identities")
        if re.fullmatch(r"[0-9a-fA-F]{64}", self.review_fingerprint) is None:
            raise ValueError("check receipt requires an exact review fingerprint")
        if not isinstance(self.check_name, str) or not self.check_name.strip():
            raise ValueError("check receipt requires a named check")
        if self.outcome not in _CHECK_OUTCOMES:
            raise ValueError("check receipt outcome is invalid")
        if self.executed_at.tzinfo is None or self.executed_at.utcoffset() is None:
            raise ValueError("check receipt time must be timezone-aware")

    def __copy__(self):
        raise TypeError("check receipts cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("check receipts cannot be copied")


def _new_post_fetch_evidence(
    *,
    repository: str,
    remote_ref: str,
    observed_sha: str,
    observed_at: datetime,
) -> PostFetchEvidence:
    return PostFetchEvidence(
        repository=repository,
        remote_ref=remote_ref,
        observed_sha=observed_sha,
        observed_at=observed_at,
        _token=_EVIDENCE_FACTORY_TOKEN,
    )


def record_check_receipt(
    *,
    repository: str,
    remote_ref: str,
    basis_sha: str,
    candidate_head_sha: str,
    review_fingerprint: str,
    check_name: str,
    outcome: str,
) -> CheckReceipt:
    """Record a caller-reported outcome; this receipt is not command proof."""
    return CheckReceipt(
        repository=repository,
        remote_ref=remote_ref,
        basis_sha=basis_sha.lower(),
        candidate_head_sha=candidate_head_sha.lower(),
        review_fingerprint=review_fingerprint.lower(),
        check_name=check_name,
        outcome=outcome,
        executed_at=_utc_now(),
        _token=_EVIDENCE_FACTORY_TOKEN,
    )


_REMOTE_ACTIONS = frozenset({
    "push_task_branch",
    "create_pull_request",
    "wait_required_checks",
    "merge_pull_request",
    "push_default_branch_non_force",
    "fetch_verify_remote",
})
_REMOTE_ACTION_PARAMETER_KEYS = {
    "push_task_branch": frozenset({
        "repository", "taskBranch", "defaultBranch", "expectedHead",
    }),
    "create_pull_request": frozenset({
        "repository", "taskBranch", "defaultBranch", "expectedHead",
    }),
    "wait_required_checks": frozenset({
        "repository", "taskBranch", "defaultBranch", "expectedHead",
    }),
    "merge_pull_request": frozenset({
        "repository", "taskBranch", "defaultBranch", "expectedHead",
    }),
    "push_default_branch_non_force": frozenset({
        "repository", "taskBranch", "defaultBranch", "expectedHead",
    }),
    "fetch_verify_remote": frozenset({
        "repository", "defaultBranch", "expectedHead",
    }),
}
_EXPLICIT_FORCE_PARAMETER_KEYS = frozenset({
    "force",
    "allowforce",
    "forcepush",
    "forcewithlease",
})


def _parameter_key_token(value: str) -> str:
    return re.sub(r"[-_]", "", value).casefold()


def _is_prohibited_force_parameter(key: str, value: str) -> bool:
    if _parameter_key_token(key) in _EXPLICIT_FORCE_PARAMETER_KEYS:
        return True
    folded = value.casefold()
    return (
        folded in {"--force", "-f", "--force-with-lease"}
        or folded.startswith("--force=")
        or folded.startswith("--force-with-lease=")
        or (value.startswith("+") and len(value) > 1)
    )


def _valid_typed_parameters(
    action_name: str,
    parameters: object,
    allowlists: Mapping[str, frozenset[str]],
) -> bool:
    if not isinstance(parameters, tuple):
        return False
    if any(
        not isinstance(item, tuple)
        or len(item) != 2
        or not all(isinstance(value, str) and value for value in item)
        for item in parameters
    ):
        return False
    pairs = tuple(parameters)
    keys = tuple(key for key, _value in pairs)
    if len(set(keys)) != len(keys) or frozenset(keys) != allowlists[action_name]:
        return False
    return not any(
        _is_prohibited_force_parameter(key, value)
        for key, value in pairs
    )


@dataclass(frozen=True, init=False)
class RemoteAction:
    """Planner-created action with process provenance, not a security boundary."""

    name: str
    parameters: tuple[tuple[str, str], ...]
    _provenance: object = field(repr=False, compare=False)

    def __init__(
        self,
        name: str,
        parameters: tuple[tuple[str, str], ...],
        *,
        _token: object,
    ) -> None:
        if _token is not _PLAN_FACTORY_TOKEN:
            raise TypeError("remote actions must be created by plan_integration")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "parameters", parameters)
        object.__setattr__(self, "_provenance", _PLAN_FACTORY_TOKEN)
        if self.name not in _REMOTE_ACTIONS:
            raise ValueError("remote action is not supported")
        if not _valid_typed_parameters(
            self.name,
            self.parameters,
            _REMOTE_ACTION_PARAMETER_KEYS,
        ):
            raise ValueError("remote action parameters are invalid")

    def __copy__(self):
        raise TypeError("remote actions cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("remote actions cannot be copied")


@dataclass(frozen=True, init=False)
class IntegrationPlan:
    """Planner-created process provenance; private tokens are not a security boundary."""

    status: str
    code: str
    actions: tuple[RemoteAction, ...]
    message: str
    recovery: str
    evidence: Mapping[str, object]
    _provenance: object = field(repr=False, compare=False)
    _identity: object = field(repr=False, compare=False)

    def __init__(
        self,
        *,
        status: str,
        code: str,
        actions: tuple[RemoteAction, ...],
        message: str,
        recovery: str,
        evidence: Mapping[str, object],
        _token: object,
    ) -> None:
        if _token is not _PLAN_FACTORY_TOKEN:
            raise TypeError("integration plans must be created by plan_integration")
        if not isinstance(actions, tuple) or any(
            not _has_private_provenance(action, RemoteAction, _PLAN_FACTORY_TOKEN)
            for action in actions
        ):
            raise TypeError("integration plans require planner-created actions")
        for name, value in (
            ("status", status),
            ("code", code),
            ("actions", actions),
            ("message", message),
            ("recovery", recovery),
        ):
            object.__setattr__(self, name, value)
        object.__setattr__(self, "evidence", MappingProxyType(dict(evidence)))
        object.__setattr__(self, "_provenance", _PLAN_FACTORY_TOKEN)
        object.__setattr__(self, "_identity", object())

    def __copy__(self):
        raise TypeError("integration plans cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("integration plans cannot be copied")

    @property
    def eligible(self) -> bool:
        return self.status == "eligible" and bool(self.actions)

    @property
    def repository(self) -> str | None:
        value = self.evidence.get("repository")
        return value if isinstance(value, str) and value else None

    @property
    def task_id(self) -> str | None:
        value = self.evidence.get("taskId")
        return value if isinstance(value, str) and value else None

    @property
    def task_branch(self) -> str | None:
        value = self.evidence.get("taskBranch")
        return value if isinstance(value, str) and value else None

    @property
    def mode(self) -> IntegrationMode | None:
        value = self.evidence.get("integrationMode")
        try:
            return IntegrationMode(value) if isinstance(value, str) else None
        except ValueError:
            return None

    @property
    def approved_fingerprint(self) -> str | None:
        value = self.evidence.get("approvedFingerprint")
        return value if isinstance(value, str) and value else None

    @property
    def candidate_fingerprint(self) -> str | None:
        value = self.evidence.get("candidateFingerprint")
        return value if isinstance(value, str) and value else None

    @property
    def expected_head(self) -> str | None:
        value = self.evidence.get("expectedHead")
        return value if isinstance(value, str) and value else None

    @property
    def remote_ref(self) -> str | None:
        value = self.evidence.get("remoteRef")
        return value if isinstance(value, str) and value else None


@dataclass(frozen=True, init=False)
class RemoteVerificationEvidence:
    """Process-provenance receipt, not a security boundary against private imports."""

    repository: str
    task_id: str
    task_branch: str
    mode: IntegrationMode
    approved_fingerprint: str
    candidate_fingerprint: str
    expected_head: str
    provider_result_sha: str | None
    remote_ref: str
    remote_sha: str
    observed_at: datetime
    _provenance: object = field(repr=False, compare=False)
    _plan_identity: object = field(repr=False, compare=False)

    def __init__(
        self,
        *,
        repository: str,
        task_id: str,
        task_branch: str,
        mode: IntegrationMode,
        approved_fingerprint: str,
        candidate_fingerprint: str,
        expected_head: str,
        provider_result_sha: str | None,
        remote_ref: str,
        remote_sha: str,
        observed_at: datetime,
        _plan_identity: object,
        _token: object,
    ) -> None:
        if _token is not _EVIDENCE_FACTORY_TOKEN:
            raise TypeError(
                "remote verification evidence must be created by verify_remote_result"
            )
        for name, value in (
            ("repository", repository),
            ("task_id", task_id),
            ("task_branch", task_branch),
            ("mode", mode),
            ("approved_fingerprint", approved_fingerprint),
            ("candidate_fingerprint", candidate_fingerprint),
            ("expected_head", expected_head),
            ("provider_result_sha", provider_result_sha),
            ("remote_ref", remote_ref),
            ("remote_sha", remote_sha),
            ("observed_at", observed_at),
            ("_plan_identity", _plan_identity),
        ):
            object.__setattr__(self, name, value)
        object.__setattr__(self, "_provenance", _EVIDENCE_FACTORY_TOKEN)
        if not isinstance(self.repository, str) or not self.repository:
            raise ValueError("remote verification requires a Repository identity")
        if not isinstance(self.task_id, str) or not self.task_id:
            raise ValueError("remote verification requires a Task ID")
        if not isinstance(self.task_branch, str) or not self.task_branch:
            raise ValueError("remote verification requires a task branch")
        if not isinstance(self.mode, IntegrationMode):
            raise ValueError("remote verification requires an integration mode")
        if re.fullmatch(r"[0-9a-fA-F]{64}", self.approved_fingerprint) is None:
            raise ValueError("remote verification requires an approval fingerprint")
        if re.fullmatch(r"[0-9a-fA-F]{64}", self.candidate_fingerprint) is None:
            raise ValueError("remote verification requires a candidate fingerprint")
        object_ids = (self.expected_head, self.remote_sha)
        if self.provider_result_sha is not None:
            object_ids += (self.provider_result_sha,)
        if any(_OBJECT_ID.fullmatch(value) is None for value in object_ids):
            raise ValueError("remote verification requires exact commit identities")
        if (
            not self.remote_ref.startswith("origin/")
            or not _valid_branch_name(self.remote_ref[len("origin/"):])
        ):
            raise ValueError("remote verification requires one exact origin ref")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("remote verification time must be timezone-aware")

    def __copy__(self):
        raise TypeError("remote verification evidence cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("remote verification evidence cannot be copied")


_CLEANUP_ACTIONS = frozenset({
    "remove_clean_task_worktree",
    "delete_integrated_local_task_branch",
    "delete_remote_task_branch",
    "fast_forward_clean_local_default",
})
_CLEANUP_ACTION_PARAMETER_KEYS = {
    "remove_clean_task_worktree": frozenset({
        "projectId", "taskId", "taskBranch",
    }),
    "delete_integrated_local_task_branch": frozenset({
        "projectId", "taskId", "taskBranch",
    }),
    "delete_remote_task_branch": frozenset({"repository", "taskBranch"}),
    "fast_forward_clean_local_default": frozenset({"projectId", "defaultBranch"}),
}


@dataclass(frozen=True)
class CleanupAction:
    """One guarded cleanup action; execution remains outside this module."""

    name: str
    parameters: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.name not in _CLEANUP_ACTIONS:
            raise ValueError("cleanup action is not supported")
        if not _valid_typed_parameters(
            self.name,
            self.parameters,
            _CLEANUP_ACTION_PARAMETER_KEYS,
        ):
            raise ValueError("cleanup action parameters are invalid")


@dataclass(frozen=True)
class CleanupPlan:
    """A pure cleanup proposal with every unsafe resource preserved."""

    status: str
    code: str
    actions: tuple[CleanupAction, ...]
    preserved_resources: tuple[str, ...]
    message: str
    recovery: str


@dataclass(frozen=True)
class GitRepositoryEvidence:
    """A fixed read-only observation of one registered local clone."""

    repository: str
    default_branch: str
    remote_ref: str
    remote_sha: str
    observed_at: datetime
    worktree_root: Path
    common_git_dir: Path
    clean: bool
    worktrees: tuple[GitWorktreeEvidence, ...]
    primary_branch: str | None
    tracking_ref: str | None
    ahead_count: int
    behind_count: int
    diverged: bool
    sync_plane_excluded: bool
    recommendation: str


def _error(
    code: str,
    message: str,
    recovery: str,
    *,
    evidence: Mapping[str, object] | None = None,
) -> GitPreflightError:
    return GitPreflightError(
        code,
        message,
        recovery=recovery,
        evidence=evidence,
    )


def _run_git_process(
    repository: Path,
    arguments: Sequence[str],
    *,
    text_mode: bool,
    input_data: str | bytes | None = None,
) -> subprocess.CompletedProcess:
    try:
        options: dict[str, object] = {
            "cwd": repository,
            "shell": False,
            "check": False,
            "text": text_mode,
            "input": input_data,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "env": _sanitized_git_environment(),
        }
        if text_mode:
            options["encoding"] = "utf-8"
        command = ["git", "--no-pager", "--no-replace-objects"]
        if arguments and arguments[0] == "status":
            command.extend((
                "-c",
                "status.showUntrackedFiles=all",
                "-c",
                "core.fsmonitor=false",
            ))
        command.extend(arguments)
        completed = subprocess.run(  # type: ignore[arg-type]
            command,
            **options,
        )
    except (FileNotFoundError, OSError, UnicodeError):
        raise _error(
            "GIT_UNAVAILABLE",
            "Git evidence could not be collected.",
            "Verify the local Git executable and retry the read-only Git probe.",
        ) from None
    if len(completed.stdout) > _MAX_GIT_OUTPUT or len(completed.stderr) > _MAX_GIT_OUTPUT:
        raise _error(
            "GIT_OUTPUT_INVALID",
            "Git returned more evidence than the read-only probe accepts.",
            "Inspect the Repository locally and retry after resolving unusual metadata.",
        )
    return completed


def _run_git(
    repository: Path,
    arguments: Sequence[str],
    *,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    completed = _run_git_process(
        repository,
        arguments,
        text_mode=True,
        input_data=input_text,
    )
    assert isinstance(completed.stdout, str) and isinstance(completed.stderr, str)
    return completed


def _run_git_bytes(
    repository: Path,
    arguments: Sequence[str],
) -> subprocess.CompletedProcess[bytes]:
    completed = _run_git_process(
        repository,
        arguments,
        text_mode=False,
    )
    assert isinstance(completed.stdout, bytes) and isinstance(completed.stderr, bytes)
    return completed


def _require_success(
    completed: subprocess.CompletedProcess[str],
    *,
    code: str,
    message: str,
    recovery: str,
) -> str:
    if completed.returncode != 0:
        raise _error(code, message, recovery)
    return completed.stdout


def _resolved_directory(path: Path) -> Path:
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise _error(
            "CLONE_MISSING",
            "The registered local clone is unavailable.",
            "Restore or clone the registered Repository inside the configured local clone root.",
        ) from None
    if not resolved.is_dir():
        raise _error(
            "CLONE_MISSING",
            "The registered local clone is unavailable.",
            "Restore or clone the registered Repository inside the configured local clone root.",
        )
    return resolved


def _path_key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _is_equal_or_below(candidate: Path, root: Path) -> bool:
    candidate_key = _path_key(candidate)
    root_key = _path_key(root)
    try:
        return os.path.commonpath((candidate_key, root_key)) == root_key
    except ValueError:
        return False


def _require_local_git_boundary(
    worktree_root: Path,
    common_git_dir: Path | None,
    machine_config: MachineConfig,
) -> None:
    sync_root = resolve_root(machine_config, "sync-projects").resolve(strict=False)
    clone_root = resolve_root(machine_config, "local-clones").resolve(strict=False)
    task_root = resolve_root(machine_config, "local-tasks").resolve(strict=False)
    allowed_worktree = any(
        _is_equal_or_below(worktree_root, root)
        for root in (clone_root, task_root)
    )
    outside_sync = not _is_equal_or_below(worktree_root, sync_root)
    common_safe = common_git_dir is None or (
        not _is_equal_or_below(common_git_dir, sync_root)
        and any(
            _is_equal_or_below(common_git_dir, root)
            for root in (clone_root, task_root)
        )
    )
    if not allowed_worktree or not outside_sync or not common_safe:
        raise _error(
            "PATH_OUTSIDE_ROOT",
            "Git metadata is not contained in an approved machine-local root.",
            "Move the active clone and worktrees outside synchronized roots and retry.",
            evidence={"requiredRoots": ("local-clones", "local-tasks")},
        )


def _resolve_git_path(worktree_root: Path, value: str) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = worktree_root / candidate
    try:
        return candidate.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise _error(
            "GIT_METADATA_INVALID",
            "Git reported unavailable repository metadata.",
            "Inspect the local Repository metadata before retrying.",
        ) from None


def _valid_branch_name(value: str) -> bool:
    return (
        bool(value)
        and value != "HEAD"
        and not value.startswith(("/", "."))
        and not value.endswith(("/", ".", ".lock"))
        and ".." not in value
        and "@{" not in value
        and "//" not in value
        and not any(character.isspace() or ord(character) < 32 for character in value)
        and not any(character in "~^:?*[\\" for character in value)
    )


def _discover_v1_default_branch(common_git_dir: Path) -> str:
    remote_head = common_git_dir / "refs" / "remotes" / "origin" / "HEAD"
    try:
        if remote_head.stat().st_size > 512:
            raise ValueError
        lines = remote_head.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise _error(
            "REMOTE_BRANCH_MISSING",
            "The remote default branch metadata is unavailable.",
            "Set one verified origin/HEAD target or configure an explicit Default Branch.",
        ) from None
    except (OSError, UnicodeError, ValueError):
        raise _error(
            "AMBIGUOUS_DEFAULT_BRANCH",
            "The remote default branch metadata is not uniquely verifiable.",
            "Repair origin/HEAD or configure one explicit Default Branch.",
        ) from None
    if not lines:
        raise _error(
            "REMOTE_BRANCH_MISSING",
            "The remote default branch metadata is unavailable.",
            "Set one verified origin/HEAD target or configure an explicit Default Branch.",
        )
    if len(lines) != 1:
        raise _error(
            "AMBIGUOUS_DEFAULT_BRANCH",
            "The remote default branch metadata is not uniquely verifiable.",
            "Repair origin/HEAD or configure one explicit Default Branch.",
        )
    match = _REMOTE_HEAD.fullmatch(lines[0])
    if match is None or not _valid_branch_name(match.group("branch")):
        raise _error(
            "AMBIGUOUS_DEFAULT_BRANCH",
            "The remote default branch metadata is not uniquely verifiable.",
            "Repair origin/HEAD or configure one explicit Default Branch.",
        )
    return match.group("branch")


def _local_url_key(value: str) -> str | None:
    if "://" in value or value.startswith("git@"):
        return None
    try:
        return _path_key(Path(value).resolve(strict=False))
    except (OSError, RuntimeError, ValueError):
        return None


def _remote_matches(project: ProjectRecord, remote_url: str) -> bool:
    if project.repository is None:
        return False
    canonical = _canonical_clone_url(remote_url)
    if canonical is not None:
        return canonical == project.repository.casefold()
    if project.clone_url is None:
        return False
    if remote_url == project.clone_url:
        return True
    remote_key = _local_url_key(remote_url)
    configured_key = _local_url_key(project.clone_url)
    return remote_key is not None and remote_key == configured_key


def _origin_urls(repository: Path) -> tuple[str, ...]:
    output = _require_success(
        _run_git(repository, ("remote", "get-url", "--all", "origin")),
        code="IDENTITY_MISMATCH",
        message="The local origin identity does not match a registered Repository.",
        recovery="Restore one credential-free registered origin identity and retry.",
    )
    urls = tuple(line for line in output.splitlines() if line)
    if not urls or len(urls) > _MAX_REMOTE_URLS:
        raise _error(
            "IDENTITY_MISMATCH",
            "The local origin identity does not match a registered Repository.",
            "Restore one credential-free registered origin identity and retry.",
        )
    return urls


def _verify_project_identity(project: ProjectRecord, origin_urls: tuple[str, ...]) -> None:
    if project.repository is None or not all(
        _remote_matches(project, remote_url) for remote_url in origin_urls
    ):
        raise _error(
            "IDENTITY_MISMATCH",
            "The local origin identity does not match the registered Repository.",
            "Restore the exact credential-free registered origin identity and retry.",
            evidence={"projectId": project.id},
        )


def _parse_worktrees(output: str) -> tuple[GitWorktreeEvidence, ...]:
    records: list[GitWorktreeEvidence] = []
    for block in output.strip().split("\n\n"):
        if not block:
            continue
        values: dict[str, str] = {}
        detached = False
        for line in block.splitlines():
            if line == "detached":
                detached = True
                continue
            key, separator, value = line.partition(" ")
            if separator:
                values[key] = value
        path_value = values.get("worktree")
        head = values.get("HEAD")
        if path_value is None or head is None or _OBJECT_ID.fullmatch(head) is None:
            raise _error(
                "GIT_METADATA_INVALID",
                "Git returned invalid worktree evidence.",
                "Inspect the local worktree list and retry.",
            )
        try:
            path = Path(path_value).resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            raise _error(
                "GIT_METADATA_INVALID",
                "Git returned invalid worktree evidence.",
                "Inspect the local worktree list and retry.",
            ) from None
        branch_value = values.get("branch")
        branch = None
        if not detached and branch_value is not None:
            prefix = "refs/heads/"
            if not branch_value.startswith(prefix):
                raise _error(
                    "GIT_METADATA_INVALID",
                    "Git returned invalid worktree evidence.",
                    "Inspect the local worktree list and retry.",
                )
            branch = branch_value[len(prefix):]
        records.append(GitWorktreeEvidence(path, head.lower(), branch))
    if not records:
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned no worktree evidence.",
            "Inspect the local Repository metadata and retry.",
        )
    return tuple(records)


def _parse_tracking_status(
    header: str,
    primary_branch: str | None,
) -> tuple[str | None, int, int, bool]:
    if primary_branch is None:
        if header != "## HEAD (no branch)":
            raise _error(
                "GIT_METADATA_INVALID",
                "Git returned inconsistent detached-HEAD status evidence.",
                "Inspect the selected worktree branch and retry.",
            )
        return None, 0, 0, False
    prefix = f"## {primary_branch}"
    if not header.startswith(prefix):
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned inconsistent branch status evidence.",
            "Inspect the selected worktree branch and retry.",
        )
    remainder = header[len(prefix):]
    if not remainder:
        return None, 0, 0, False
    if not remainder.startswith("..."):
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned invalid tracking status evidence.",
            "Inspect the selected worktree upstream and retry.",
        )
    tracking_and_counts = remainder[3:]
    tracking_ref, separator, counts_text = tracking_and_counts.partition(" [")
    if not _valid_branch_name(tracking_ref):
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned invalid tracking status evidence.",
            "Inspect the selected worktree upstream and retry.",
        )
    ahead = 0
    behind = 0
    if separator:
        if not counts_text.endswith("]"):
            raise _error(
                "GIT_METADATA_INVALID",
                "Git returned invalid tracking-distance evidence.",
                "Inspect the selected worktree upstream and retry.",
            )
        count_parts = counts_text[:-1].split(", ")
        seen: set[str] = set()
        for part in count_parts:
            name, space, count_text = part.partition(" ")
            if (
                not space
                or name not in {"ahead", "behind"}
                or name in seen
                or not count_text.isdecimal()
            ):
                raise _error(
                    "GIT_METADATA_INVALID",
                    "Git returned invalid tracking-distance evidence.",
                    "Inspect the selected worktree upstream and retry.",
                )
            seen.add(name)
            if name == "ahead":
                ahead = int(count_text)
            else:
                behind = int(count_text)
    return tracking_ref, ahead, behind, ahead > 0 and behind > 0


def _observation_time() -> datetime:
    observed_at = _utc_now()
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("Git evidence time must be timezone-aware")
    return observed_at


def _repository_roots(repository: Path) -> tuple[Path, Path]:
    top_level_output = _require_success(
        _run_git(repository, ("rev-parse", "--show-toplevel")),
        code="GIT_REPOSITORY_INVALID",
        message="The selected path is not a usable Git worktree.",
        recovery="Select the registered local clone or one of its worktrees.",
    ).strip()
    worktree_root = _resolve_git_path(repository, top_level_output)
    common_output = _require_success(
        _run_git(worktree_root, ("rev-parse", "--git-common-dir")),
        code="GIT_REPOSITORY_INVALID",
        message="The selected path is not a usable Git worktree.",
        recovery="Inspect the registered local Repository metadata and retry.",
    ).strip()
    common_git_dir = _resolve_git_path(worktree_root, common_output)
    return worktree_root, common_git_dir


def inspect_registered_clone(
    project: ProjectRecord,
    *,
    machine_config: MachineConfig,
    clone_path: Path | None = None,
) -> GitRepositoryEvidence:
    """Collect fixed read-only identity, ref, status, and worktree evidence."""
    if not isinstance(project, ProjectRecord) or project.kind is not ProjectKind.CODE:
        raise _error(
            "PROJECT_KIND_MISMATCH",
            "Git preflight requires one registered code project.",
            "Resolve one Registry code project before Git preparation.",
        )
    if project.local_directory is None:
        raise _error(
            "CLONE_MISSING",
            "The code project has no configured local directory.",
            "Repair the Registry code record before Git preparation.",
        )
    selected = clone_path
    if selected is None:
        selected = resolve_root(machine_config, "local-clones") / project.local_directory
    selected = _resolved_directory(selected)
    _require_local_git_boundary(selected, None, machine_config)
    worktree_root, common_git_dir = _repository_roots(selected)
    _require_local_git_boundary(worktree_root, common_git_dir, machine_config)

    origin_urls = _origin_urls(worktree_root)
    _verify_project_identity(project, origin_urls)
    default_branch = project.default_branch
    if default_branch is None:
        default_branch = _discover_v1_default_branch(common_git_dir)
    if not _valid_branch_name(default_branch):
        raise _error(
            "REMOTE_BRANCH_MISSING",
            "The configured remote default branch is invalid.",
            "Configure one valid Default Branch and retry.",
        )
    remote_ref = f"origin/{default_branch}"
    remote_sha_output = _require_success(
        _run_git(
            worktree_root,
            ("rev-parse", "--verify", f"{remote_ref}^{{commit}}"),
        ),
        code="REMOTE_BRANCH_MISSING",
        message="The configured remote default branch is unavailable locally.",
        recovery="Fetch the registered origin through an authorized host action and retry.",
    ).strip()
    if _OBJECT_ID.fullmatch(remote_sha_output) is None:
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned an invalid remote commit identity.",
            "Inspect the remote-tracking ref and retry.",
        )

    status_output = _require_success(
        _run_git(
            worktree_root,
            ("status", "--porcelain=v1", "--branch", "--untracked-files=all"),
        ),
        code="GIT_STATUS_FAILED",
        message="Git worktree status could not be inspected.",
        recovery="Inspect the local worktree and retry.",
    )
    status_lines = status_output.splitlines()
    if not status_lines or not status_lines[0].startswith("## "):
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned invalid status evidence.",
            "Inspect the local worktree and retry.",
        )
    clean = not any(status_lines[1:])

    worktrees_output = _require_success(
        _run_git(worktree_root, ("worktree", "list", "--porcelain")),
        code="GIT_WORKTREE_FAILED",
        message="Git worktrees could not be inspected.",
        recovery="Inspect the local worktree registry and retry.",
    )
    worktrees = _parse_worktrees(worktrees_output)
    for worktree in worktrees:
        _require_local_git_boundary(worktree.path, None, machine_config)

    branch_probe = _run_git(
        worktree_root,
        ("symbolic-ref", "--quiet", "--short", "HEAD"),
    )
    if branch_probe.returncode == 0:
        primary_branch = branch_probe.stdout.strip()
        if not _valid_branch_name(primary_branch):
            raise _error(
                "GIT_METADATA_INVALID",
                "Git returned an invalid primary branch.",
                "Inspect the selected worktree branch and retry.",
            )
    elif branch_probe.returncode == 1:
        primary_branch = None
    else:
        raise _error(
            "GIT_METADATA_INVALID",
            "Git could not resolve the selected worktree branch.",
            "Inspect the selected worktree and retry.",
        )
    tracking_ref, ahead_count, behind_count, diverged = _parse_tracking_status(
        status_lines[0],
        primary_branch,
    )

    return GitRepositoryEvidence(
        repository=project.repository or "",
        default_branch=default_branch,
        remote_ref=remote_ref,
        remote_sha=remote_sha_output.lower(),
        observed_at=_observation_time(),
        worktree_root=worktree_root,
        common_git_dir=common_git_dir,
        clean=clean,
        worktrees=worktrees,
        primary_branch=primary_branch,
        tracking_ref=tracking_ref,
        ahead_count=ahead_count,
        behind_count=behind_count,
        diverged=diverged,
        sync_plane_excluded=True,
        recommendation=(
            "create_task_worktree"
            if clean and ahead_count == 0 and not diverged
            else "separate_worktree"
        ),
    )


def observe_post_fetch(
    project: ProjectRecord,
    *,
    machine_config: MachineConfig,
    clone_path: Path | None = None,
) -> PostFetchEvidence:
    """Read and internally timestamp the exact registered remote-tracking ref."""
    observed = inspect_registered_clone(
        project,
        machine_config=machine_config,
        clone_path=clone_path,
    )
    return _new_post_fetch_evidence(
        repository=observed.repository,
        remote_ref=observed.remote_ref,
        observed_sha=observed.remote_sha,
        observed_at=observed.observed_at,
    )


def resolve_current_code_project(
    registry: Registry,
    *,
    current_path: Path,
    machine_config: MachineConfig,
) -> ProjectRecord:
    """Resolve exactly one Registry code project from the current origin identity."""
    if not isinstance(registry, Registry):
        raise TypeError("current code-project resolution requires a Registry")
    selected = _resolved_directory(current_path)
    worktree_root, common_git_dir = _repository_roots(selected)
    _require_local_git_boundary(worktree_root, common_git_dir, machine_config)
    origin_urls = _origin_urls(worktree_root)
    remote_projects = tuple(
        project
        for project in registry.projects
        if project.kind is ProjectKind.CODE and project.repository is not None
    )
    matches_by_url = tuple(
        tuple(project for project in remote_projects if _remote_matches(project, url))
        for url in origin_urls
    )
    if any(len(matches) != 1 for matches in matches_by_url):
        raise _error(
            "IDENTITY_MISMATCH",
            "The current origin identity does not resolve to one registered code project.",
            "Repair the Registry or origin identity before selecting the project.",
        )
    project_ids = {matches[0].id.casefold() for matches in matches_by_url}
    if len(project_ids) != 1:
        raise _error(
            "IDENTITY_MISMATCH",
            "Conflicting origin identities resolve to different registered projects.",
            "Restore one canonical registered origin identity and retry.",
        )
    return matches_by_url[0][0]


def _valid_changed_path(value: str) -> bool:
    if (
        not value
        or "\\" in value
        or "\0" in value
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and all(
        part not in {"", ".", ".."} for part in path.parts
    )


def _parse_raw_changes(output: str) -> tuple[tuple[str, str], ...]:
    tokens = output.split("\0")
    if tokens and tokens[-1] == "":
        tokens.pop()
    if len(tokens) % 2 != 0:
        raise _error(
            "GIT_DIFF_INVALID",
            "Git returned invalid changed-path evidence.",
            "Inspect the basis-to-head diff and retry.",
        )
    changes: list[tuple[str, str]] = []
    for index in range(0, len(tokens), 2):
        header = tokens[index]
        path = tokens[index + 1]
        fields = header.split()
        if (
            len(fields) != 5
            or not fields[0].startswith(":")
            or len(fields[0]) != 7
            or len(fields[1]) != 6
            or not all(character in "01234567" for character in fields[0][1:] + fields[1])
            or fields[4][:1] not in {"A", "D", "M", "T", "U", "X", "B"}
            or not _valid_changed_path(path)
        ):
            raise _error(
                "GIT_DIFF_INVALID",
                "Git returned invalid changed-path evidence.",
                "Inspect the basis-to-head diff and retry.",
            )
        changes.append((path, fields[1]))
    ordered = tuple(sorted(changes))
    if not ordered or len({path for path, _ in ordered}) != len(ordered):
        raise _error(
            "GIT_DIFF_INVALID",
            "Git returned empty or duplicate changed-path evidence.",
            "Confirm the task contains one committed basis-to-head change.",
        )
    return ordered


def _parse_binary_paths(output: str) -> tuple[str, ...]:
    entries = output.split("\0")
    if entries and entries[-1] == "":
        entries.pop()
    binary_paths: list[str] = []
    for entry in entries:
        fields = entry.split("\t", 2)
        if len(fields) != 3 or not _valid_changed_path(fields[2]):
            raise _error(
                "GIT_DIFF_INVALID",
                "Git returned invalid binary-path evidence.",
                "Inspect the basis-to-head diff and retry.",
            )
        added, deleted, path = fields
        if (added, deleted) == ("-", "-"):
            binary_paths.append(path)
        elif not (added.isdecimal() and deleted.isdecimal()):
            raise _error(
                "GIT_DIFF_INVALID",
                "Git returned invalid binary-path evidence.",
                "Inspect the basis-to-head diff and retry.",
            )
    return tuple(sorted(binary_paths))


def _review_time(value: datetime | None) -> datetime:
    reviewed_at = value if value is not None else datetime.now(timezone.utc)
    if reviewed_at.tzinfo is None or reviewed_at.utcoffset() is None:
        raise ValueError("review time must be timezone-aware")
    return reviewed_at


def compute_review_evidence(
    repository_path: Path,
    *,
    state: TaskState,
    reviewed_at: datetime | None = None,
) -> ReviewEvidence:
    """Compute deterministic committed basis-to-head review evidence."""
    if not isinstance(state, TaskState):
        raise TypeError("review generation requires a TaskState")
    if state.status is not TaskStatus.VERIFIED:
        raise _error(
            "TASK_STATE_INVALID",
            "Review evidence requires a verified task.",
            "Complete local implementation and checks before generating review evidence.",
        )
    expected_basis_ref = (
        f"origin/{state.default_branch}"
        if isinstance(state.default_branch, str)
        else None
    )
    if (
        state.repository is None
        or state.task_branch is None
        or state.basis_sha is None
        or state.basis_ref != expected_basis_ref
    ):
        raise _error(
            "TASK_SCOPE_MISMATCH",
            "Review evidence requires exact Repository, branch, and basis scope.",
            "Restore the task scope from verified local evidence and retry.",
        )
    if _OBJECT_ID.fullmatch(state.basis_sha) is None:
        raise _error(
            "TASK_SCOPE_MISMATCH",
            "Review evidence requires an exact basis commit.",
            "Restore the verified remote basis and retry.",
        )
    if not state.checks:
        raise _error(
            "CHECKS_REQUIRED",
            "Review evidence requires exact check results.",
            "Run and record the relevant checks before review.",
        )
    if any(check.outcome == "failed" for check in state.checks):
        raise _error(
            "CHECKS_FAILED",
            "Review evidence cannot be frozen while a recorded check failed.",
            "Fix the failure, rerun the relevant checks, and generate fresh evidence.",
        )
    if state.remote_actions:
        raise _error(
            "REMOTE_ACTION_ALREADY_RECORDED",
            "Review evidence requires zero prior task remote actions.",
            "Start a fresh review scope before requesting integration approval.",
        )

    selected = _resolved_directory(repository_path)
    worktree_root, _ = _repository_roots(selected)
    if state.worktree_path is not None:
        try:
            expected_worktree = state.worktree_path.resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            raise _error(
                "TASK_SCOPE_MISMATCH",
                "The recorded task worktree is unavailable.",
                "Restore the isolated task worktree and retry.",
            ) from None
        if _path_key(expected_worktree) != _path_key(worktree_root):
            raise _error(
                "TASK_SCOPE_MISMATCH",
                "The selected worktree does not match the task state.",
                "Select the exact isolated task worktree and retry.",
            )

    status_output = _require_success(
        _run_git(
            worktree_root,
            ("status", "--porcelain=v1", "--branch", "--untracked-files=all"),
        ),
        code="GIT_STATUS_FAILED",
        message="Git worktree status could not be inspected.",
        recovery="Inspect the isolated task worktree and retry.",
    )
    status_lines = status_output.splitlines()
    if not status_lines or not status_lines[0].startswith("## "):
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned invalid task status evidence.",
            "Inspect the isolated task worktree and retry.",
        )
    if any(status_lines[1:]):
        raise _error(
            "DIRTY_WORKTREE_BLOCKED",
            "The task worktree changed after its committed head.",
            "Commit the intended work or remove unintended edits before a new review.",
        )

    branch_probe = _require_success(
        _run_git(worktree_root, ("symbolic-ref", "--quiet", "--short", "HEAD")),
        code="TASK_SCOPE_MISMATCH",
        message="Review requires the exact isolated task branch.",
        recovery="Select the recorded task branch and retry.",
    ).strip()
    if branch_probe != state.task_branch:
        raise _error(
            "TASK_SCOPE_MISMATCH",
            "The selected branch does not match the task state.",
            "Select the exact isolated task branch and retry.",
        )

    basis_sha = _require_success(
        _run_git(
            worktree_root,
            ("rev-parse", "--verify", f"{state.basis_ref}^{{commit}}"),
        ),
        code="TASK_SCOPE_MISMATCH",
        message="The recorded task basis is unavailable.",
        recovery="Restore the verified basis commit and retry.",
    ).strip().lower()
    if basis_sha != state.basis_sha.lower():
        raise _error(
            "TASK_SCOPE_MISMATCH",
            "The recorded task basis is not an exact commit identity.",
            "Restore the exact verified basis commit and retry.",
        )
    head_sha = _require_success(
        _run_git(worktree_root, ("rev-parse", "--verify", "HEAD^{commit}")),
        code="TASK_HEAD_UNCOMMITTED",
        message="The task head is not a committed Git object.",
        recovery="Commit the intended task change locally before review.",
    ).strip().lower()
    tree_sha = _require_success(
        _run_git(
            worktree_root,
            ("rev-parse", "--verify", f"{head_sha}^{{tree}}"),
        ),
        code="TASK_HEAD_UNCOMMITTED",
        message="The task tree is not a committed Git object.",
        recovery="Commit the intended task change locally before review.",
    ).strip().lower()
    if any(_OBJECT_ID.fullmatch(value) is None for value in (head_sha, tree_sha)):
        raise _error(
            "GIT_METADATA_INVALID",
            "Git returned invalid task object identities.",
            "Inspect the committed task head and retry.",
        )

    raw_output = _require_success(
        _run_git(
            worktree_root,
            (
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--raw",
                "-z",
                "--no-renames",
                basis_sha,
                head_sha,
            ),
        ),
        code="GIT_DIFF_FAILED",
        message="The committed changed-path evidence could not be generated.",
        recovery="Inspect the basis-to-head diff and retry.",
    )
    changed_files = _parse_raw_changes(raw_output)

    patch_output = _require_success(
        _run_git(
            worktree_root,
            (
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--binary",
                "--full-index",
                "--no-renames",
                basis_sha,
                head_sha,
            ),
        ),
        code="GIT_DIFF_FAILED",
        message="The committed patch evidence could not be generated.",
        recovery="Inspect the basis-to-head diff and retry.",
    )
    patch_id_output = _require_success(
        _run_git(
            worktree_root,
            ("patch-id", "--stable"),
            input_text=patch_output,
        ),
        code="GIT_DIFF_FAILED",
        message="The stable patch fingerprint could not be generated.",
        recovery="Inspect the basis-to-head diff and retry.",
    )
    patch_lines = tuple(line.split() for line in patch_id_output.splitlines() if line)
    if (
        len(patch_lines) != 1
        or not patch_lines[0]
        or _OBJECT_ID.fullmatch(patch_lines[0][0]) is None
    ):
        raise _error(
            "GIT_DIFF_INVALID",
            "Git returned invalid stable patch evidence.",
            "Inspect the basis-to-head diff and retry.",
        )
    stable_patch_id = patch_lines[0][0].lower()

    binary_output = _require_success(
        _run_git(
            worktree_root,
            (
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--numstat",
                "-z",
                "--no-renames",
                basis_sha,
                head_sha,
            ),
        ),
        code="GIT_DIFF_FAILED",
        message="The binary changed-path evidence could not be generated.",
        recovery="Inspect the basis-to-head diff and retry.",
    )
    binary_paths = _parse_binary_paths(binary_output)
    modes = dict(changed_files)
    binary_hashes: list[tuple[str, str]] = []
    for path in binary_paths:
        if modes.get(path) == "000000":
            continue
        blob_sha = _require_success(
            _run_git(worktree_root, ("rev-parse", "--verify", f"{head_sha}:{path}")),
            code="GIT_DIFF_FAILED",
            message="A binary target blob could not be resolved.",
            recovery="Inspect the committed binary target and retry.",
        ).strip().lower()
        if _OBJECT_ID.fullmatch(blob_sha) is None:
            raise _error(
                "GIT_DIFF_INVALID",
                "Git returned an invalid binary target identity.",
                "Inspect the committed binary target and retry.",
            )
        blob = _run_git_bytes(worktree_root, ("cat-file", "blob", blob_sha))
        if blob.returncode != 0:
            raise _error(
                "GIT_DIFF_FAILED",
                "A binary target blob could not be read.",
                "Inspect the committed binary target and retry.",
            )
        binary_hashes.append((path, hashlib.sha256(blob.stdout).hexdigest()))

    final_basis = _run_git(
        worktree_root,
        ("rev-parse", "--verify", f"{state.basis_ref}^{{commit}}"),
    )
    final_head = _run_git(
        worktree_root,
        ("rev-parse", "--verify", "HEAD^{commit}"),
    )
    final_status = _run_git(
        worktree_root,
        ("status", "--porcelain=v1", "--branch", "--untracked-files=all"),
    )
    final_basis_sha = final_basis.stdout.strip().lower()
    final_head_sha = final_head.stdout.strip().lower()
    if (
        final_basis.returncode != 0
        or final_head.returncode != 0
        or final_status.returncode != 0
        or final_basis_sha != basis_sha
        or final_head_sha != head_sha
        or final_status.stdout != status_output
        or any(final_status.stdout.splitlines()[1:])
    ):
        raise _error(
            "GIT_SNAPSHOT_CHANGED",
            "Git basis, head, or status changed while review evidence was collected.",
            "Preserve the worktree and generate a new coherent review snapshot.",
        )

    evidence = ReviewEvidence(
        repository=state.repository,
        task_id=state.task_id,
        task_branch=state.task_branch,
        reviewed_at=_review_time(reviewed_at),
        worktree_clean=True,
        head_committed=True,
        basis_sha=basis_sha,
        head_sha=head_sha,
        tree_sha=tree_sha,
        changed_files=changed_files,
        stable_patch_id=stable_patch_id,
        binary_hashes=tuple(sorted(binary_hashes)),
        checks=state.checks,
        remote_actions=(),
    )
    current_values = (
        (state.head_sha, evidence.head_sha),
        (state.tree_sha, evidence.tree_sha),
        (state.file_modes or None, evidence.changed_files),
        (state.stable_patch_id, evidence.stable_patch_id),
        (state.binary_hashes or None, evidence.binary_hashes),
    )
    if any(current is not None and current != observed for current, observed in current_values):
        raise _error(
            "TASK_EVIDENCE_STALE",
            "The committed task no longer matches its recorded evidence.",
            "Return to verification and freeze a new review scope.",
        )
    return evidence


def _decision(
    status: str,
    code: str,
    message: str,
    recovery: str,
    *,
    evidence: Mapping[str, object] | None = None,
) -> OperationResult:
    return OperationResult(
        status=status,
        code=code,
        message=message,
        evidence=dict(evidence or {}),
        recovery=recovery,
    )


def _approval_is_current(state: TaskState) -> bool:
    review = state.review
    approval = state.approval
    return (
        review is not None
        and approval is not None
        and state.repository is not None
        and state.task_branch is not None
        and state.integration_mode is not None
        and approval.repository == state.repository == review.repository
        and approval.task_id == state.task_id == review.task_id
        and approval.task_branch == state.task_branch == review.task_branch
        and approval.review_fingerprint == review.fingerprint
        and approval.integration_mode is state.integration_mode
        and approval.approved_at.tzinfo is not None
        and approval.approved_at.utcoffset() is not None
        and review.reviewed_at.tzinfo is not None
        and review.reviewed_at.utcoffset() is not None
        and approval.approved_at >= review.reviewed_at
    )


def _candidate_shape_is_safe(candidate: ReviewEvidence) -> bool:
    if (
        not isinstance(candidate, ReviewEvidence)
        or candidate.reviewed_at.tzinfo is None
        or candidate.reviewed_at.utcoffset() is None
        or candidate.worktree_clean is not True
        or candidate.head_committed is not True
        or any(
            _OBJECT_ID.fullmatch(value) is None
            for value in (
                candidate.basis_sha,
                candidate.head_sha,
                candidate.tree_sha,
                candidate.stable_patch_id,
            )
        )
        or not candidate.changed_files
        or candidate.changed_files != tuple(sorted(candidate.changed_files))
        or len({path for path, _ in candidate.changed_files})
        != len(candidate.changed_files)
        or any(
            not _valid_changed_path(path)
            or re.fullmatch(r"[0-7]{6}", mode) is None
            for path, mode in candidate.changed_files
        )
        or candidate.binary_hashes != tuple(sorted(candidate.binary_hashes))
        or len({path for path, _ in candidate.binary_hashes})
        != len(candidate.binary_hashes)
        or any(
            not _valid_changed_path(path)
            or re.fullmatch(r"[0-9a-fA-F]{64}", blob_hash) is None
            for path, blob_hash in candidate.binary_hashes
        )
        or not candidate.checks
        or candidate.remote_actions != ()
    ):
        return False
    return True


def evaluate_post_fetch(
    state: TaskState,
    *,
    post_fetch: PostFetchEvidence | None,
    candidate_review: ReviewEvidence,
    semantic_equivalence_confirmed: bool,
    check_receipts: tuple[CheckReceipt, ...] = (),
    conflict: bool = False,
) -> OperationResult:
    """Evaluate approval freshness and post-fetch review equivalence purely."""
    if not isinstance(state, TaskState):
        raise TypeError("post-fetch evaluation requires a TaskState")
    if type(semantic_equivalence_confirmed) is not bool or type(conflict) is not bool:
        raise TypeError("post-fetch equivalence and conflict flags must be boolean")
    if post_fetch is not None and not _has_private_provenance(
        post_fetch, PostFetchEvidence, _EVIDENCE_FACTORY_TOKEN
    ):
        raise TypeError("post-fetch evidence requires genuine process provenance")
    if not isinstance(check_receipts, tuple) or any(
        not _has_private_provenance(
            receipt, CheckReceipt, _EVIDENCE_FACTORY_TOKEN
        )
        for receipt in check_receipts
    ):
        raise TypeError("post-fetch check receipts must be an exact tuple")
    if state.status is not TaskStatus.AWAITING_APPROVAL:
        return _decision(
            "blocked",
            "TASK_STATE_INVALID",
            "Integration planning requires the current AWAITING_APPROVAL state.",
            "Restore the exact approved lifecycle state before planning integration.",
        )
    if state.approval is None:
        return _decision(
            "blocked",
            "APPROVAL_REQUIRED",
            "No current task-specific integration approval is recorded.",
            "Present the frozen review evidence and obtain explicit task approval.",
        )
    if state.review is None or not _approval_is_current(state):
        return _decision(
            "blocked",
            "APPROVAL_INVALIDATED",
            "The recorded approval no longer matches the frozen review scope.",
            "Return to verification, freeze a new review, and request new approval.",
        )
    approval = state.approval
    original = state.review
    if post_fetch is None or post_fetch.observed_at <= approval.approved_at:
        return _decision(
            "blocked",
            "POST_APPROVAL_FETCH_REQUIRED",
            "A newer post-approval remote observation is required.",
            "Re-verify identity, fetch through an authorized host action, and inspect again.",
        )
    expected_ref = f"origin/{state.default_branch}" if state.default_branch else ""
    if (
        post_fetch.repository != state.repository
        or post_fetch.remote_ref != expected_ref
    ):
        return _decision(
            "blocked",
            "IDENTITY_MISMATCH",
            "Post-fetch evidence does not match the approved Repository and ref.",
            "Re-verify the registered origin identity and configured Default Branch.",
        )
    if conflict:
        return _decision(
            "blocked",
            "CONFLICT",
            "The task cannot be moved to the fetched basis without a conflict.",
            "Preserve the branch and worktree, resolve separately, then request new review.",
            evidence={"remoteRef": post_fetch.remote_ref},
        )
    if not _candidate_shape_is_safe(candidate_review):
        return _decision(
            "blocked",
            "APPROVAL_INVALIDATED",
            "The post-fetch candidate evidence is incomplete or unsafe.",
            "Return to verification, generate complete evidence, and request new approval.",
        )
    if (
        candidate_review.repository != original.repository
        or candidate_review.task_id != original.task_id
        or candidate_review.task_branch != original.task_branch
        or candidate_review.basis_sha.lower() != post_fetch.observed_sha.lower()
        or candidate_review.reviewed_at < post_fetch.observed_at
        or any(check.outcome != "passed" for check in candidate_review.checks)
        or tuple(check.name for check in candidate_review.checks)
        != tuple(check.name for check in original.checks)
    ):
        return _decision(
            "blocked",
            "APPROVAL_INVALIDATED",
            "The post-fetch candidate is outside the approved scope or checks.",
            "Return to verification, freeze a new review, and request new approval.",
        )
    equivalent_change = (
        candidate_review.changed_files == original.changed_files
        and candidate_review.stable_patch_id.lower()
        == original.stable_patch_id.lower()
        and tuple(
            (path, blob_hash.lower())
            for path, blob_hash in candidate_review.binary_hashes
        )
        == tuple(
            (path, blob_hash.lower())
            for path, blob_hash in original.binary_hashes
        )
    )
    remote_unchanged = post_fetch.observed_sha.lower() == original.basis_sha.lower()
    exact_head_retained = (
        candidate_review.head_sha.lower() == original.head_sha.lower()
        and candidate_review.tree_sha.lower() == original.tree_sha.lower()
    )
    if (
        not semantic_equivalence_confirmed
        or not equivalent_change
        or (remote_unchanged and not exact_head_retained)
    ):
        return _decision(
            "blocked",
            "APPROVAL_INVALIDATED",
            "The reviewed change, task head, or risk equivalence changed after approval.",
            "Return to verification, freeze a new review, and request new approval.",
        )
    if not remote_unchanged:
        required_check_names = tuple(check.name for check in original.checks)
        receipt_names = tuple(receipt.check_name for receipt in check_receipts)
        receipts_match = (
            len(check_receipts) == len(required_check_names)
            and len(set(receipt_names)) == len(receipt_names)
            and set(receipt_names) == set(required_check_names)
            and all(
                receipt.repository == state.repository
                and receipt.remote_ref == post_fetch.remote_ref
                and receipt.basis_sha.lower() == candidate_review.basis_sha.lower()
                and receipt.candidate_head_sha.lower()
                == candidate_review.head_sha.lower()
                and receipt.review_fingerprint.lower()
                == candidate_review.fingerprint.lower()
                and receipt.outcome == "passed"
                and receipt.executed_at > approval.approved_at
                and receipt.executed_at > post_fetch.observed_at
                and receipt.executed_at > candidate_review.reviewed_at
                for receipt in check_receipts
            )
        )
        if not receipts_match:
            return _decision(
                "blocked",
                "APPROVAL_INVALIDATED",
                "Fresh post-fetch check receipts do not match the candidate review.",
                "Rerun every required check, record bound receipts, and request review if scope changed.",
            )
    return _decision(
        "eligible",
        "POST_FETCH_ELIGIBLE",
        "The post-fetch candidate remains within the approved integration scope.",
        "Execute only the returned typed integration plan, then verify remote history.",
        evidence={
            "repository": state.repository or "",
            "remoteRef": post_fetch.remote_ref,
            "remoteSha": post_fetch.observed_sha.lower(),
            "candidateHead": candidate_review.head_sha.lower(),
        },
    )


def _remote_action(
    name: str,
    **parameters: str,
) -> RemoteAction:
    return RemoteAction(
        name=name,
        parameters=tuple(sorted(parameters.items())),
        _token=_PLAN_FACTORY_TOKEN,
    )


def _new_integration_plan(
    *,
    status: str,
    code: str,
    actions: tuple[RemoteAction, ...],
    message: str,
    recovery: str,
    evidence: Mapping[str, object],
) -> IntegrationPlan:
    return IntegrationPlan(
        status=status,
        code=code,
        actions=actions,
        message=message,
        recovery=recovery,
        evidence=evidence,
        _token=_PLAN_FACTORY_TOKEN,
    )


def _blocked_plan(decision: OperationResult) -> IntegrationPlan:
    return _new_integration_plan(
        status=decision.status,
        code=decision.code,
        actions=(),
        message=decision.message,
        recovery=decision.recovery,
        evidence=dict(decision.evidence),
    )


def plan_integration(
    state: TaskState,
    *,
    post_fetch: PostFetchEvidence | None,
    candidate_review: ReviewEvidence,
    semantic_equivalence_confirmed: bool,
    check_receipts: tuple[CheckReceipt, ...] = (),
    conflict: bool = False,
) -> IntegrationPlan:
    """Return the only remote actions permitted by current frozen evidence."""
    if not isinstance(state, TaskState):
        raise TypeError("integration planning requires a TaskState")
    task_branch = state.task_branch
    default_branch = state.default_branch
    typed_inputs = (
        ("repository", state.repository),
        ("taskBranch", task_branch),
        ("defaultBranch", default_branch),
    )
    if any(
        isinstance(value, str) and _is_prohibited_force_parameter(key, value)
        for key, value in typed_inputs
    ):
        return _new_integration_plan(
            status="blocked",
            code="FORCE_OPERATION_FORBIDDEN",
            actions=(),
            message="Force options and force refspecs are prohibited.",
            recovery="Use exact ordinary repository and branch identifiers with a normal non-force plan.",
            evidence={"projectId": state.project_id},
        )
    if (
        not isinstance(task_branch, str)
        or not isinstance(default_branch, str)
        or task_branch.casefold() in {"main", default_branch.casefold()}
    ):
        return _new_integration_plan(
            status="blocked",
            code="DEFAULT_BRANCH_TASK_FORBIDDEN",
            actions=(),
            message="A task branch cannot be main or the configured Default Branch.",
            recovery="Prepare the change on a separate codex task branch and review again.",
            evidence={"projectId": state.project_id},
        )
    decision = evaluate_post_fetch(
        state,
        post_fetch=post_fetch,
        candidate_review=candidate_review,
        semantic_equivalence_confirmed=semantic_equivalence_confirmed,
        check_receipts=check_receipts,
        conflict=conflict,
    )
    if decision.status != "eligible":
        return _blocked_plan(decision)
    assert post_fetch is not None
    common = {
        "repository": state.repository or "",
        "taskBranch": task_branch,
        "defaultBranch": default_branch,
        "expectedHead": candidate_review.head_sha.lower(),
    }
    if state.integration_mode is IntegrationMode.PULL_REQUEST:
        actions = (
            _remote_action("push_task_branch", **common),
            _remote_action("create_pull_request", **common),
            _remote_action("wait_required_checks", **common),
            _remote_action("merge_pull_request", **common),
            _remote_action(
                "fetch_verify_remote",
                repository=state.repository or "",
                defaultBranch=default_branch,
                expectedHead=candidate_review.head_sha.lower(),
            ),
        )
    elif state.integration_mode is IntegrationMode.DIRECT_MERGE:
        actions = (
            _remote_action("push_default_branch_non_force", **common),
            _remote_action(
                "fetch_verify_remote",
                repository=state.repository or "",
                defaultBranch=default_branch,
                expectedHead=candidate_review.head_sha.lower(),
            ),
        )
    else:
        return _new_integration_plan(
            status="blocked",
            code="INTEGRATION_MODE_UNSUPPORTED",
            actions=(),
            message="The approved integration mode is not supported.",
            recovery="Configure pull_request or direct_merge and request matching approval.",
            evidence={"projectId": state.project_id},
        )
    return _new_integration_plan(
        status="eligible",
        code="INTEGRATION_PLANNED",
        actions=actions,
        message="Typed non-force integration actions are ready for the authorized host.",
        recovery="Execute actions in order and stop on any race, check failure, or mismatch.",
        evidence={
            "repository": state.repository or "",
            "taskId": state.task_id,
            "taskBranch": task_branch,
            "integrationMode": state.integration_mode.value,
            "approvedFingerprint": (
                state.approval.review_fingerprint if state.approval is not None else ""
            ),
            "candidateFingerprint": candidate_review.fingerprint,
            "remoteRef": post_fetch.remote_ref,
            "remoteSha": post_fetch.observed_sha.lower(),
            "expectedHead": candidate_review.head_sha.lower(),
        },
    )


def verify_remote_result(
    repository_path: Path,
    *,
    project: ProjectRecord,
    machine_config: MachineConfig,
    state: TaskState,
    plan: IntegrationPlan,
    provider_result_sha: str | None = None,
) -> RemoteVerificationEvidence | OperationResult:
    """Verify already-fetched remote history without fetching or cleaning."""
    if not isinstance(project, ProjectRecord) or project.kind is not ProjectKind.CODE:
        raise TypeError("remote verification requires a registered code project")
    if not isinstance(machine_config, MachineConfig):
        raise TypeError("remote verification requires a MachineConfig")
    if not isinstance(state, TaskState) or not _has_private_provenance(
        plan, IntegrationPlan, _PLAN_FACTORY_TOKEN
    ):
        raise TypeError(
            "remote verification requires TaskState and a planner-created IntegrationPlan"
        )
    if any(
        not _has_private_provenance(action, RemoteAction, _PLAN_FACTORY_TOKEN)
        for action in plan.actions
    ):
        raise TypeError("remote verification requires planner-created RemoteActions")
    review = state.review
    approval = state.approval
    default_branch = state.default_branch
    task_branch = state.task_branch
    mode = state.integration_mode
    expected_ref = (
        f"origin/{default_branch}" if isinstance(default_branch, str) else ""
    )
    expected_head_value = plan.expected_head
    expected_actions = (
        (
            "push_task_branch",
            "create_pull_request",
            "wait_required_checks",
            "merge_pull_request",
            "fetch_verify_remote",
        )
        if mode is IntegrationMode.PULL_REQUEST
        else ("push_default_branch_non_force", "fetch_verify_remote")
    )
    common_parameters = {
        "repository": state.repository or "",
        "taskBranch": task_branch or "",
        "defaultBranch": default_branch or "",
        "expectedHead": expected_head_value or "",
    }
    verify_parameters = {
        "repository": state.repository or "",
        "defaultBranch": default_branch or "",
        "expectedHead": expected_head_value or "",
    }
    expected_action_parameters = (
        (common_parameters, common_parameters, common_parameters, common_parameters, verify_parameters)
        if mode is IntegrationMode.PULL_REQUEST
        else (common_parameters, verify_parameters)
    )
    candidate_fingerprint = plan.candidate_fingerprint
    scope_matches = (
        state.status is TaskStatus.INTEGRATING
        and review is not None
        and approval is not None
        and project.repository is not None
        and project.repository == state.repository == review.repository
        and project.default_branch in {None, default_branch}
        and project.integration_mode is mode
        and isinstance(task_branch, str)
        and approval.task_id == state.task_id == review.task_id
        and approval.task_branch == task_branch == review.task_branch
        and approval.integration_mode is mode
        and approval.review_fingerprint == review.fingerprint
        and plan.status == "eligible"
        and plan.code == "INTEGRATION_PLANNED"
        and tuple(action.name for action in plan.actions) == expected_actions
        and tuple(dict(action.parameters) for action in plan.actions)
        == expected_action_parameters
        and plan.repository == state.repository
        and plan.task_id == state.task_id
        and plan.task_branch == task_branch
        and plan.mode is mode
        and plan.approved_fingerprint == approval.review_fingerprint
        and isinstance(candidate_fingerprint, str)
        and re.fullmatch(r"[0-9a-fA-F]{64}", candidate_fingerprint) is not None
        and plan.remote_ref == expected_ref
        and isinstance(expected_head_value, str)
        and _OBJECT_ID.fullmatch(expected_head_value) is not None
    )
    if not scope_matches or not isinstance(default_branch, str):
        return _decision(
            "blocked",
            "REMOTE_VERIFICATION_FAILED",
            "Remote verification scope does not match one approved integration plan.",
            "Preserve resources and restore exact Repository, task, approval, and plan scope.",
        )
    selected = _resolved_directory(repository_path)
    worktree_root, common_git_dir = _repository_roots(selected)
    _require_local_git_boundary(worktree_root, common_git_dir, machine_config)
    _verify_project_identity(project, _origin_urls(worktree_root))
    remote_ref = f"origin/{default_branch}"
    remote_probe = _run_git(
        worktree_root,
        ("rev-parse", "--verify", f"{remote_ref}^{{commit}}"),
    )
    if remote_probe.returncode != 0:
        return _decision(
            "blocked",
            "REMOTE_VERIFICATION_FAILED",
            "The fetched remote Default Branch could not be verified.",
            "Fetch the registered origin through an authorized host action and retry.",
            evidence={"remoteRef": remote_ref},
        )
    remote_sha = remote_probe.stdout.strip().lower()
    if _OBJECT_ID.fullmatch(remote_sha) is None:
        return _decision(
            "blocked",
            "REMOTE_VERIFICATION_FAILED",
            "The fetched remote Default Branch returned an invalid commit identity.",
            "Inspect the remote-tracking ref before retrying.",
            evidence={"remoteRef": remote_ref},
        )

    if mode is IntegrationMode.DIRECT_MERGE:
        if provider_result_sha is not None or remote_sha != expected_head_value.lower():
            return _decision(
                "blocked",
                "REMOTE_VERIFICATION_FAILED",
                "The fetched remote Default Branch is not the expected task head.",
                "Preserve task resources and inspect the non-force push or intervening race.",
                evidence={"remoteRef": remote_ref, "remoteSha": remote_sha},
            )
    else:
        if provider_result_sha is None or _OBJECT_ID.fullmatch(provider_result_sha) is None:
            return _decision(
                "blocked",
                "REMOTE_VERIFICATION_FAILED",
                "A valid provider result commit is required for pull-request verification.",
                "Record the provider result commit and fetch the Default Branch before retrying.",
                evidence={"remoteRef": remote_ref, "remoteSha": remote_sha},
            )
        ancestor = _run_git(
            worktree_root,
            (
                "merge-base",
                "--is-ancestor",
                provider_result_sha.lower(),
                remote_sha,
            ),
        )
        if ancestor.returncode != 0:
            return _decision(
                "blocked",
                "REMOTE_VERIFICATION_FAILED",
                "The provider result is not contained in the fetched Default Branch.",
                "Preserve task resources and reconcile provider and fetched Git evidence.",
                evidence={"remoteRef": remote_ref, "remoteSha": remote_sha},
            )
    return RemoteVerificationEvidence(
        repository=state.repository or "",
        task_id=state.task_id,
        task_branch=task_branch,
        mode=mode,
        approved_fingerprint=approval.review_fingerprint,
        candidate_fingerprint=candidate_fingerprint,
        expected_head=expected_head_value.lower(),
        provider_result_sha=(
            provider_result_sha.lower() if provider_result_sha is not None else None
        ),
        remote_ref=remote_ref,
        remote_sha=remote_sha,
        observed_at=_utc_now(),
        _plan_identity=plan._identity,
        _token=_EVIDENCE_FACTORY_TOKEN,
    )


def _cleanup_action(name: str, **parameters: str) -> CleanupAction:
    return CleanupAction(name=name, parameters=tuple(sorted(parameters.items())))


def _existing_resources(
    *,
    task_worktree_exists: bool,
    local_task_branch_exists: bool,
    remote_task_branch_exists: bool,
    local_default_exists: bool,
) -> tuple[str, ...]:
    resources: list[str] = []
    if task_worktree_exists:
        resources.append("task_worktree")
    if local_task_branch_exists:
        resources.append("local_task_branch")
    if remote_task_branch_exists:
        resources.append("remote_task_branch")
    if local_default_exists:
        resources.append("local_default_branch")
    return tuple(resources)


def plan_cleanup(
    state: TaskState,
    *,
    plan: IntegrationPlan,
    remote_verification: RemoteVerificationEvidence | None,
    policy: WorkspacePolicy,
    task_worktree_exists: bool,
    task_worktree_clean: bool,
    local_task_branch_exists: bool,
    task_branch_integrated: bool,
    remote_task_branch_exists: bool,
    local_default_exists: bool,
    local_default_clean: bool,
    local_default_has_unique_commits: bool,
    local_default_can_fast_forward: bool,
) -> CleanupPlan:
    """Plan guarded cleanup without deleting, moving, or updating anything."""
    if not isinstance(state, TaskState):
        raise TypeError("cleanup planning requires a TaskState")
    if not _has_private_provenance(plan, IntegrationPlan, _PLAN_FACTORY_TOKEN) or any(
        not _has_private_provenance(action, RemoteAction, _PLAN_FACTORY_TOKEN)
        for action in plan.actions
    ):
        raise TypeError("cleanup planning requires a planner-created IntegrationPlan")
    if remote_verification is not None and not _has_private_provenance(
        remote_verification,
        RemoteVerificationEvidence,
        _EVIDENCE_FACTORY_TOKEN,
    ):
        raise TypeError(
            "cleanup planning accepts only typed RemoteVerificationEvidence or None"
        )
    if not isinstance(policy, WorkspacePolicy):
        raise TypeError("cleanup planning requires a WorkspacePolicy")
    boolean_values = (
        task_worktree_exists,
        task_worktree_clean,
        local_task_branch_exists,
        task_branch_integrated,
        remote_task_branch_exists,
        local_default_exists,
        local_default_clean,
        local_default_has_unique_commits,
        local_default_can_fast_forward,
    )
    if any(type(value) is not bool for value in boolean_values):
        raise TypeError("cleanup resource evidence must be boolean")
    preserved_if_blocked = _existing_resources(
        task_worktree_exists=task_worktree_exists,
        local_task_branch_exists=local_task_branch_exists,
        remote_task_branch_exists=remote_task_branch_exists,
        local_default_exists=local_default_exists,
    )
    verified_remote_ref = (
        f"origin/{state.default_branch}"
        if isinstance(state.default_branch, str)
        else None
    )
    review = state.review
    approval = state.approval
    verification_matches = (
        remote_verification is not None
        and review is not None
        and approval is not None
        and remote_verification.repository == state.repository == review.repository
        and remote_verification.task_id == state.task_id == review.task_id
        and remote_verification.task_branch == state.task_branch == review.task_branch
        and remote_verification.mode is state.integration_mode
        and remote_verification.approved_fingerprint
        == approval.review_fingerprint
        == review.fingerprint
        and remote_verification.candidate_fingerprint
        == plan.candidate_fingerprint
        and remote_verification.expected_head == plan.expected_head
        and remote_verification._plan_identity is plan._identity
        and plan.status == "eligible"
        and plan.code == "INTEGRATION_PLANNED"
        and plan.repository == state.repository
        and plan.task_id == state.task_id
        and plan.task_branch == state.task_branch
        and plan.mode is state.integration_mode
        and plan.approved_fingerprint == review.fingerprint
        and plan.remote_ref == verified_remote_ref
        and remote_verification.remote_ref == verified_remote_ref
        and remote_verification.observed_at > approval.approved_at
        and (
            remote_verification.mode is not IntegrationMode.DIRECT_MERGE
            or remote_verification.remote_sha == remote_verification.expected_head
        )
        and (
            remote_verification.mode is not IntegrationMode.PULL_REQUEST
            or remote_verification.provider_result_sha is not None
        )
    )
    if not verification_matches:
        return CleanupPlan(
            status="blocked",
            code="REMOTE_VERIFICATION_REQUIRED",
            actions=(),
            preserved_resources=preserved_if_blocked,
            message="Cleanup is blocked until fetched remote history is verified.",
            recovery="Preserve every resource, verify the remote result, and plan again.",
        )
    if (
        state.status not in {TaskStatus.INTEGRATING, TaskStatus.COMPLETED}
        or state.review is None
        or state.approval is None
        or state.task_branch is None
        or state.default_branch is None
    ):
        return CleanupPlan(
            status="blocked",
            code="CLEANUP_NOT_ELIGIBLE",
            actions=(),
            preserved_resources=preserved_if_blocked,
            message="Task state does not prove an approved integration lifecycle.",
            recovery="Preserve every resource and restore verified lifecycle evidence.",
        )

    task_parameters = {
        "projectId": state.project_id,
        "taskId": state.task_id,
        "taskBranch": state.task_branch,
    }
    actions: list[CleanupAction] = []
    preserved: list[str] = []
    remove_worktree = False
    if task_worktree_exists:
        if not task_worktree_clean:
            preserved.append("dirty_task_worktree")
        elif not task_branch_integrated:
            preserved.append("unintegrated_task_worktree")
        else:
            actions.append(
                _cleanup_action("remove_clean_task_worktree", **task_parameters)
            )
            remove_worktree = True

    if local_task_branch_exists:
        if not task_branch_integrated:
            preserved.append("unintegrated_local_task_branch")
        elif task_worktree_exists and not remove_worktree:
            preserved.append("local_task_branch_checked_out_in_preserved_worktree")
        else:
            actions.append(
                _cleanup_action(
                    "delete_integrated_local_task_branch",
                    **task_parameters,
                )
            )

    if remote_task_branch_exists:
        if not task_branch_integrated:
            preserved.append("unintegrated_remote_task_branch")
        elif not policy.can_delete_remote_task_branch_after_integration:
            preserved.append("remote_task_branch_policy_disabled")
        else:
            actions.append(
                _cleanup_action(
                    "delete_remote_task_branch",
                    repository=state.repository or "local-only",
                    taskBranch=state.task_branch,
                )
            )

    if local_default_exists:
        if not local_default_clean:
            preserved.append("dirty_local_default")
        elif local_default_has_unique_commits:
            preserved.append("local_default_unique_commits")
        elif not local_default_can_fast_forward:
            preserved.append("local_default_not_fast_forwardable")
        else:
            actions.append(
                _cleanup_action(
                    "fast_forward_clean_local_default",
                    projectId=state.project_id,
                    defaultBranch=state.default_branch,
                )
            )

    return CleanupPlan(
        status="planned",
        code="CLEANUP_PLANNED",
        actions=tuple(actions),
        preserved_resources=tuple(preserved),
        message="Only verified safe cleanup actions were planned.",
        recovery="Execute actions individually and preserve any resource whose evidence changes.",
    )
