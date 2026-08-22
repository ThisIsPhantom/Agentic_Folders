"""Deterministic, preview-first commands for Agentic Folders operations."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from datetime import date
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import NoReturn

from .git_preflight import GitPreflightError, inspect_registered_clone
from .jsonio import JsonDocumentError, loads_strict_json
from .models import IntegrationMode, OperationResult, ProjectKind
from .policy import PolicyError, load_machine_config, load_policy
from .projects import (
    ProjectCreationError,
    ProjectCreationRequest,
    apply_project_creation,
    plan_project_creation,
)
from .registry import (
    Registry,
    RegistryError,
    load_registry,
    parse_registry_data,
    promote_registry_candidate,
    propose_v2_data,
    resolve_exact,
    write_migration_candidate,
)
from .tasks import load_task_state
from .skills import (
    SkillActivationApproval,
    SkillDraftPlan,
    SkillDraftRequest,
    SkillInvocationMode,
    SkillLibraryError,
    SkillMaterializationPlan,
    SkillResolutionKind,
    SkillStatus,
    apply_skill_activation,
    apply_skill_draft,
    apply_skill_materialization,
    load_skill_metadata,
    parse_skill_frontmatter,
    plan_skill_activation,
    plan_skill_draft,
    plan_skill_materialization,
    resolve_skill,
    validate_skill_library,
)


_PROJECT_REQUEST_FIELDS = frozenset({
    "id",
    "name",
    "kind",
    "aliases",
    "workspaceContext",
    "domainContexts",
    "controlRootId",
    "projectRelativePath",
    "localDirectory",
    "defaultBranch",
    "integrationMode",
    "durable",
    "ambiguous",
    "sensitiveDataResolved",
})
_GIT_HASH = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_LOWER_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SKILL_ID = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
_SKILL_REVISION_ID = re.compile(r"^[0-9]{8}-[0-9a-f]{12}$")
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_MAX_SKILL_APPROVAL_BYTES = 65536
_SKILL_APPROVAL_FIELDS = frozenset({
    "approvalId",
    "skillId",
    "reviewRevision",
    "revisionDigest",
    "invocationMode",
    "allowReviewedScripts",
    "replacedActiveRevision",
    "sourcesDigest",
    "forwardTestDigest",
})
_PATH_ISSUE_CODES = frozenset({
    "REGISTRY_IO",
    "POLICY_IO",
    "MACHINE_CONFIG_IO",
    "MACHINE_CONFIG_MISSING",
})


class _CliUsageError(ValueError):
    pass


class _CliPathError(ValueError):
    pass


class _CliValidationError(ValueError):
    def __init__(self, code: str, issue_codes: Sequence[str] = ()) -> None:
        self.code = code
        self.issue_codes = tuple(sorted(set(issue_codes)))
        super().__init__(code)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise _CliUsageError("command arguments are invalid")


def _result(
    status: str,
    code: str,
    message: str,
    recovery: str,
    evidence: Mapping[str, object] | None = None,
) -> OperationResult:
    return OperationResult(status, code, message, dict(evidence or {}), recovery)


def _path_error_result() -> OperationResult:
    return _result(
        "usage",
        "CONFIGURATION_PATH_ERROR",
        "A required configuration path is unavailable.",
        "Supply readable files and writable parent locations through explicit command arguments.",
    )


def _domain_error_result(
    error: RegistryError | PolicyError | ProjectCreationError | SkillLibraryError,
    *,
    code: str,
    message: str,
    recovery: str,
) -> OperationResult:
    issue_codes = tuple(sorted({issue.code for issue in error.issues}))
    if any(issue_code in _PATH_ISSUE_CODES for issue_code in issue_codes):
        return _path_error_result()
    return _result(
        "blocked",
        code,
        message,
        recovery,
        {"issueCodes": issue_codes},
    )


def _read_json(path: Path, *, label: str) -> object:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeError:
        raise _CliValidationError(f"{label}_ENCODING") from None
    except OSError:
        raise _CliPathError from None
    try:
        return loads_strict_json(text)
    except JsonDocumentError:
        raise _CliValidationError(f"{label}_JSON") from None


def _strict_defaults(path: Path, registry: Registry) -> dict[str, str]:
    data = _read_json(path, label="MIGRATION_DEFAULTS")
    if not isinstance(data, dict) or any(
        not isinstance(key, str)
        or not isinstance(value, str)
        or not value
        for key, value in data.items()
    ):
        raise _CliValidationError("MIGRATION_DEFAULTS_INVALID")
    expected = {
        project.id
        for project in registry.projects
        if project.kind is ProjectKind.CODE
    }
    supplied = set(data)
    if expected - supplied:
        raise _CliValidationError("MIGRATION_DEFAULT_BRANCH_REQUIRED")
    if supplied != expected:
        raise _CliValidationError("MIGRATION_DEFAULTS_INVALID")
    return {key: data[key] for key in sorted(data)}


def _project_request(path: Path) -> ProjectCreationRequest:
    data = _read_json(path, label="PROJECT_REQUEST")
    if not isinstance(data, dict) or set(data) != _PROJECT_REQUEST_FIELDS:
        raise _CliValidationError("PROJECT_REQUEST_INVALID")
    text_fields = (
        "id",
        "name",
        "workspaceContext",
        "controlRootId",
        "projectRelativePath",
    )
    if any(not isinstance(data[field], str) for field in text_fields):
        raise _CliValidationError("PROJECT_REQUEST_INVALID")
    if (
        not isinstance(data["aliases"], list)
        or any(not isinstance(value, str) for value in data["aliases"])
        or not isinstance(data["domainContexts"], list)
        or any(not isinstance(value, str) for value in data["domainContexts"])
        or any(
            type(data[field]) is not bool
            for field in ("durable", "ambiguous", "sensitiveDataResolved")
        )
    ):
        raise _CliValidationError("PROJECT_REQUEST_INVALID")
    optional_text = ("localDirectory", "defaultBranch")
    if any(
        data[field] is not None and not isinstance(data[field], str)
        for field in optional_text
    ):
        raise _CliValidationError("PROJECT_REQUEST_INVALID")
    try:
        kind = ProjectKind(data["kind"])
        integration_mode = (
            None
            if data["integrationMode"] is None
            else IntegrationMode(data["integrationMode"])
        )
    except (TypeError, ValueError):
        raise _CliValidationError("PROJECT_REQUEST_INVALID") from None
    return ProjectCreationRequest(
        id=data["id"],
        name=data["name"],
        kind=kind,
        aliases=tuple(data["aliases"]),
        workspace_context=data["workspaceContext"],
        domain_contexts=tuple(data["domainContexts"]),
        control_root_id=data["controlRootId"],
        project_relative_path=data["projectRelativePath"],
        local_directory=data["localDirectory"],
        default_branch=data["defaultBranch"],
        integration_mode=integration_mode,
        durable=data["durable"],
        ambiguous=data["ambiguous"],
        sensitive_data_resolved=data["sensitiveDataResolved"],
    )


def _project_evidence(project) -> dict[str, object]:
    evidence: dict[str, object] = {
        "projectId": project.id,
        "name": project.name,
        "kind": project.kind.value,
        "status": project.status.value,
        "workspaceContext": project.workspace_context,
        "domainContexts": list(project.domain_contexts),
    }
    optional = (
        ("repository", project.repository),
        ("localDirectory", project.local_directory),
        ("defaultBranch", project.default_branch),
        (
            "integrationMode",
            project.integration_mode.value if project.integration_mode is not None else None,
        ),
        ("syncedPath", project.synced_path),
    )
    for key, value in optional:
        if value is not None:
            evidence[key] = value
    return evidence


def _registry_validate(arguments: argparse.Namespace) -> OperationResult:
    registry = load_registry(arguments.registry)
    return _result(
        "ready",
        "REGISTRY_VALID",
        "The Registry is valid.",
        "Continue with exact project resolution or another preview operation.",
        {
            "sourceVersion": registry.source_version,
            "projectCount": len(registry.projects),
            "projectIds": [project.id for project in registry.projects],
        },
    )


def _registry_resolve(arguments: argparse.Namespace) -> OperationResult:
    registry = load_registry(arguments.registry)
    project = resolve_exact(registry, arguments.value)
    if project is None:
        return _result(
            "blocked",
            "PROJECT_NOT_FOUND",
            "No project matches the exact Registry lookup value.",
            "Use one exact Stable ID, project name, alias, or Repository identity.",
        )
    return _result(
        "ready",
        "PROJECT_RESOLVED",
        "Exactly one Registry project was resolved.",
        "Load only the resolved project context and task-relevant sources.",
        _project_evidence(project),
    )


def _registry_migrate(arguments: argparse.Namespace) -> OperationResult:
    registry = load_registry(arguments.registry)
    defaults = _strict_defaults(arguments.defaults, registry)
    if arguments.write:
        return write_migration_candidate(
            arguments.registry,
            arguments.output,
            default_branches=defaults,
        )
    proposal = propose_v2_data(registry, default_branches=defaults)
    return _result(
        "ready",
        "MIGRATION_PREVIEW_READY",
        "A version 2 Registry proposal is ready; no file was written.",
        "Review the proposal, then repeat with --write to create a separate candidate.",
        {
            "proposal": proposal,
            "outputName": arguments.output.name,
            "write": False,
        },
    )


def _parse_sha256(
    value: str,
    *,
    code: str = "MIGRATION_SHA256_INVALID",
) -> str:
    if _SHA256.fullmatch(value) is None:
        raise _CliValidationError(code)
    return value.lower()


def _promotion_paths(
    canonical: Path,
    candidate: Path,
    backup_directory: Path,
) -> tuple[Path, Path, Path]:
    try:
        canonical_path = canonical.resolve(strict=True)
        candidate_path = candidate.resolve(strict=True)
        if not canonical_path.is_file() or not candidate_path.is_file():
            raise _CliPathError
        if backup_directory.exists():
            backup_path = backup_directory.resolve(strict=True)
            if not backup_path.is_dir():
                raise _CliPathError
        else:
            existing_parent = backup_directory.parent
            while not existing_parent.exists():
                parent = existing_parent.parent
                if parent == existing_parent:
                    raise _CliPathError
                existing_parent = parent
            if not existing_parent.resolve(strict=True).is_dir():
                raise _CliPathError
            backup_path = backup_directory.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        raise _CliPathError from None
    return canonical_path, candidate_path, backup_path


def _promotion_preview(
    canonical_path: Path,
    candidate_path: Path,
    backup_path: Path,
    expected_sha256: str,
) -> OperationResult:
    try:
        canonical_bytes = canonical_path.read_bytes()
        candidate_bytes = candidate_path.read_bytes()
    except OSError:
        raise _CliPathError from None
    actual_sha256 = hashlib.sha256(canonical_bytes).hexdigest()
    if actual_sha256 != expected_sha256:
        return _result(
            "blocked",
            "REGISTRY_CHANGED",
            "The canonical Registry no longer matches the reviewed fingerprint.",
            "Re-read, revalidate, and review the current canonical Registry.",
            {"actualCanonicalSha256": actual_sha256},
        )
    canonical = _registry_from_bytes(canonical_bytes, label="canonical")
    candidate = _registry_from_bytes(candidate_bytes, label="candidate")
    if canonical.source_version != 1:
        return _result(
            "blocked",
            "MIGRATION_CANONICAL_NOT_V1",
            "The canonical Registry is not version 1.",
            "Promote only from an exact validated version 1 Registry.",
        )
    if candidate.source_version != 2:
        return _result(
            "blocked",
            "MIGRATION_CANDIDATE_NOT_V2",
            "The migration candidate is not version 2.",
            "Generate and review an exact version 2 candidate.",
        )
    defaults = {
        project.id: project.default_branch or ""
        for project in candidate.projects
        if project.kind is ProjectKind.CODE
    }
    try:
        proposed = propose_v2_data(canonical, default_branches=defaults)
        proposed_data = parse_registry_data(proposed, "<proposal>")
    except RegistryError:
        return _result(
            "blocked",
            "MIGRATION_CANDIDATE_MISMATCH",
            "The candidate is not an exact conservative extension of version 1.",
            "Regenerate the candidate from the unchanged version 1 Registry.",
        )
    if proposed_data != candidate:
        return _result(
            "blocked",
            "MIGRATION_CANDIDATE_MISMATCH",
            "The candidate is not an exact conservative extension of version 1.",
            "Regenerate the candidate from the unchanged version 1 Registry.",
        )
    backup_name = f"{canonical_path.stem}.v1.<timestamp>{canonical_path.suffix}.bak"
    return _result(
        "ready",
        "MIGRATION_PROMOTION_PREVIEW_READY",
        "The migration candidate is valid; no Registry or backup was written.",
        "Review the fingerprint and backup destination, then repeat with --apply.",
        {
            "canonicalSha256": actual_sha256,
            "candidateSha256": hashlib.sha256(candidate_bytes).hexdigest(),
            "backupDestination": f"<backup-directory>/{backup_name}",
            "apply": False,
        },
    )


def _registry_from_bytes(content: bytes, *, label: str) -> Registry:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise _CliValidationError("REGISTRY_ENCODING") from None
    try:
        data = loads_strict_json(text)
    except JsonDocumentError:
        raise _CliValidationError("REGISTRY_JSON") from None
    return parse_registry_data(data, f"<{label}>")


def _registry_promote(arguments: argparse.Namespace) -> OperationResult:
    expected_sha256 = _parse_sha256(arguments.expected_sha256)
    canonical_path, candidate_path, backup_path = _promotion_paths(
        arguments.registry,
        arguments.candidate,
        arguments.backup_directory,
    )
    if canonical_path == candidate_path:
        return _result(
            "blocked",
            "MIGRATION_PATH_CONFLICT",
            "The canonical and candidate Registry paths must be different.",
            "Use a separate additive candidate file.",
        )
    if arguments.apply:
        return promote_registry_candidate(
            canonical_path,
            candidate_path,
            backup_path,
            expected_canonical_sha256=expected_sha256,
        )
    return _promotion_preview(
        canonical_path,
        candidate_path,
        backup_path,
        expected_sha256,
    )


def _policy_validate(arguments: argparse.Namespace) -> OperationResult:
    policy = load_policy(arguments.policy)
    machine_config = load_machine_config(arguments.machine_config)
    return _result(
        "ready",
        "POLICY_VALID",
        "The Workspace Policy and machine root mapping are valid.",
        "Use only capabilities permitted by active Policy and concrete task authorization.",
        {
            "active": policy.active,
            "approvedRootIds": list(policy.approved_root_ids),
            "mappedRootIds": sorted(machine_config.roots),
        },
    )


def _project_create(arguments: argparse.Namespace) -> OperationResult:
    request = _project_request(arguments.request)
    registry = load_registry(arguments.registry)
    policy = load_policy(arguments.policy)
    machine_config = load_machine_config(arguments.machine_config)
    plan = plan_project_creation(
        request,
        registry=registry,
        policy=policy,
        machine_config=machine_config,
        registry_path=arguments.registry,
    )
    if arguments.apply:
        return apply_project_creation(plan, arguments.registry)
    return _result(
        "ready",
        "PROJECT_CREATION_PREVIEW_READY",
        "A validated project creation plan is ready; no file was written.",
        "Review the project scope and repeat with --apply to activate the plan.",
        {
            "projectId": plan.project_record.id,
            "kind": plan.project_record.kind.value,
            "controlRootId": plan.control_root_id,
            "projectRelativePath": plan.request.project_relative_path,
            "localDirectory": plan.project_record.local_directory,
            "controlFiles": [name for name, _ in plan.control_files],
            "localCodeFiles": [name for name, _ in plan.local_code_files],
            "expectedRegistrySha256": plan.expected_registry_sha256,
            "apply": False,
        },
    )


def _git_preflight(arguments: argparse.Namespace) -> OperationResult:
    registry = load_registry(arguments.registry)
    project = registry.by_id(arguments.project_id)
    machine_config = load_machine_config(arguments.machine_config)
    evidence = inspect_registered_clone(project, machine_config=machine_config)
    return _result(
        "ready",
        "GIT_PREFLIGHT_READY",
        "Read-only Git preflight evidence is ready.",
        "Use the recommendation to prepare isolated task resources through an authorized host action.",
        {
            "repository": evidence.repository,
            "defaultBranch": evidence.default_branch,
            "remoteRef": evidence.remote_ref,
            "remoteSha": evidence.remote_sha,
            "clean": evidence.clean,
            "worktreeCount": len(evidence.worktrees),
            "primaryBranch": evidence.primary_branch,
            "trackingRef": evidence.tracking_ref,
            "aheadCount": evidence.ahead_count,
            "behindCount": evidence.behind_count,
            "diverged": evidence.diverged,
            "syncPlaneExcluded": evidence.sync_plane_excluded,
            "recommendation": evidence.recommendation,
        },
    )


def _task_integration_plan(arguments: argparse.Namespace) -> OperationResult:
    if _GIT_HASH.fullmatch(arguments.remote_sha) is None:
        raise _CliValidationError("REMOTE_SHA_INVALID")
    state_path = arguments.state
    if (
        state_path.name != "state.json"
        or len(state_path.parents) < 3
        or not state_path.is_file()
    ):
        raise _CliPathError
    local_runtime_root = state_path.parents[2]
    try:
        state = load_task_state(state_path, local_runtime_root=local_runtime_root)
    except (OSError, UnicodeError):
        raise _CliPathError from None
    except ValueError:
        raise _CliValidationError("TASK_STATE_INVALID") from None
    return _result(
        "blocked",
        "POST_APPROVAL_FETCH_REQUIRED",
        "A caller-supplied Remote SHA is diagnostic input, not post-fetch evidence.",
        "In the same trusted process, call observe_post_fetch, recompute candidate review evidence, record every required CheckReceipt, and then call plan_integration.",
        {
            "taskId": state.task_id,
            "projectId": state.project_id,
            "remoteSha": arguments.remote_sha.casefold(),
            "actions": [],
        },
    )


def _plain_directory(path: Path) -> Path:
    try:
        metadata = path.lstat()
        if (
            path.is_symlink()
            or bool(getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT)
            or not stat.S_ISDIR(metadata.st_mode)
        ):
            raise _CliPathError
        resolved = path.resolve(strict=True)
        if not resolved.is_dir():
            raise _CliPathError
        return resolved
    except (OSError, RuntimeError, ValueError):
        raise _CliPathError from None


def _plain_file(path: Path) -> Path:
    try:
        metadata = path.lstat()
        if (
            path.is_symlink()
            or bool(getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT)
            or not stat.S_ISREG(metadata.st_mode)
        ):
            raise _CliPathError
        resolved = path.resolve(strict=True)
        if not resolved.is_file():
            raise _CliPathError
        return resolved
    except (OSError, RuntimeError, ValueError):
        raise _CliPathError from None


def _stable_input_after_lstat(*_args: object) -> None:
    return None


def _stable_input_after_open(*_args: object) -> None:
    return None


def _stable_input_after_read(*_args: object) -> None:
    return None


def _approval_uses_posix_dirfds() -> bool:
    return os.name == "posix"


def _close_descriptor_quietly(descriptor: int) -> None:
    try:
        os.close(descriptor)
    except OSError:
        pass


def _open_validated_posix_directory(
    path: str | Path,
    flags: int,
    *,
    dir_fd: int | None = None,
) -> int:
    descriptor = os.open(path, flags, dir_fd=dir_fd)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISDIR(metadata.st_mode):
            raise OSError("approval parent handle is not a directory")
    except BaseException:
        _close_descriptor_quietly(descriptor)
        raise
    return descriptor


def _posix_approval_parent_chain(absolute: Path) -> list[int]:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptors: list[int] = []
    try:
        root_descriptor = _open_validated_posix_directory(
            absolute.anchor or "/",
            flags,
        )
        descriptors.append(root_descriptor)
        for part in absolute.parts[1:-1]:
            descriptor = _open_validated_posix_directory(
                part,
                flags,
                dir_fd=descriptors[-1],
            )
            descriptors.append(descriptor)
    except BaseException:
        for descriptor in reversed(descriptors):
            _close_descriptor_quietly(descriptor)
        raise
    return descriptors


def _posix_approval_chain_matches(absolute: Path, descriptors: list[int]) -> bool:
    if not descriptors:
        return False
    current = Path(absolute.anchor or "/")
    paths = [current]
    for part in absolute.parts[1:-1]:
        current = current / part
        paths.append(current)
    if len(paths) != len(descriptors):
        return False
    for path, descriptor in zip(paths, descriptors, strict=True):
        try:
            path_metadata = path.lstat()
            handle_metadata = os.fstat(descriptor)
        except OSError:
            return False
        if (
            path.is_symlink()
            or bool(getattr(path_metadata, "st_file_attributes", 0) & _REPARSE_POINT)
            or not stat.S_ISDIR(path_metadata.st_mode)
            or not stat.S_ISDIR(handle_metadata.st_mode)
            or not os.path.samestat(path_metadata, handle_metadata)
        ):
            return False
    return True


def _normalized_windows_path(value: str | Path) -> str:
    text_value = str(value)
    if text_value.startswith("\\\\?\\UNC\\"):
        text_value = "\\\\" + text_value[8:]
    elif text_value.startswith("\\\\?\\"):
        text_value = text_value[4:]
    return os.path.normcase(os.path.normpath(text_value))


def _windows_descriptor_path(descriptor: int) -> str:
    import ctypes
    from ctypes import wintypes
    import msvcrt

    handle = msvcrt.get_osfhandle(descriptor)
    buffer = ctypes.create_unicode_buffer(32768)
    function = ctypes.windll.kernel32.GetFinalPathNameByHandleW
    function.argtypes = (
        wintypes.HANDLE,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
    )
    function.restype = wintypes.DWORD
    length = function(handle, buffer, len(buffer), 0)
    if length == 0 or length >= len(buffer):
        raise OSError("approval final handle path could not be resolved")
    return _normalized_windows_path(buffer.value)


def _stable_approval_bytes(path: Path) -> bytes:
    absolute = Path(os.path.abspath(path))
    current = Path(absolute.anchor)
    try:
        for part in absolute.parts[1:-1]:
            current = current / part
            metadata = current.lstat()
            if (
                current.is_symlink()
                or bool(getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT)
            ):
                raise _CliValidationError("SKILL_APPROVAL_UNSAFE")
            if not stat.S_ISDIR(metadata.st_mode):
                raise _CliPathError
        before_path = absolute.lstat()
    except FileNotFoundError:
        raise _CliPathError from None
    except _CliValidationError:
        raise
    except OSError:
        raise _CliPathError from None
    if (
        absolute.is_symlink()
        or bool(getattr(before_path, "st_file_attributes", 0) & _REPARSE_POINT)
        or not stat.S_ISREG(before_path.st_mode)
        or before_path.st_nlink != 1
    ):
        raise _CliValidationError("SKILL_APPROVAL_UNSAFE")
    if before_path.st_size > _MAX_SKILL_APPROVAL_BYTES:
        raise _CliValidationError("SKILL_APPROVAL_TOO_LARGE")
    try:
        expected_resolved = absolute.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise _CliPathError from None
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    parent_descriptors: list[int] = []
    descriptor: int | None = None
    try:
        use_posix_dirfds = _approval_uses_posix_dirfds()
        if use_posix_dirfds:
            parent_descriptors = _posix_approval_parent_chain(absolute)
        _stable_input_after_lstat(absolute)
        if use_posix_dirfds:
            if not _posix_approval_chain_matches(absolute, parent_descriptors):
                raise _CliValidationError("SKILL_APPROVAL_UNSAFE")
            try:
                descriptor = os.open(
                    absolute.name,
                    flags,
                    dir_fd=parent_descriptors[-1],
                )
            except OSError as error:
                if error.errno in {errno.ELOOP, errno.ENOTDIR}:
                    raise _CliValidationError("SKILL_APPROVAL_UNSAFE") from None
                raise
        else:
            descriptor = os.open(absolute, flags)
        assert descriptor is not None
        before_handle = os.fstat(descriptor)
        if (
            not stat.S_ISREG(before_handle.st_mode)
            or before_handle.st_nlink != 1
            or not os.path.samestat(before_path, before_handle)
            or before_path.st_size != before_handle.st_size
            or before_path.st_mtime_ns != before_handle.st_mtime_ns
            or before_handle.st_size > _MAX_SKILL_APPROVAL_BYTES
        ):
            raise OSError("approval identity changed before descriptor read")
        if not use_posix_dirfds and os.name == "nt" and _windows_descriptor_path(descriptor) != _normalized_windows_path(
            expected_resolved
        ):
            raise _CliValidationError("SKILL_APPROVAL_UNSAFE")
        if use_posix_dirfds and not _posix_approval_chain_matches(
            absolute, parent_descriptors
        ):
            raise _CliValidationError("SKILL_APPROVAL_UNSAFE")
        _stable_input_after_open(descriptor, absolute)
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(descriptor, min(8192, _MAX_SKILL_APPROVAL_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > _MAX_SKILL_APPROVAL_BYTES:
                raise _CliValidationError("SKILL_APPROVAL_TOO_LARGE")
        content = b"".join(chunks)
        _stable_input_after_read(descriptor, absolute)
        after_handle = os.fstat(descriptor)
        if (
            not stat.S_ISREG(after_handle.st_mode)
            or after_handle.st_nlink != 1
            or not os.path.samestat(before_handle, after_handle)
            or before_handle.st_size != after_handle.st_size
            or before_handle.st_mtime_ns != after_handle.st_mtime_ns
            or after_handle.st_size != len(content)
        ):
            raise OSError("approval changed during descriptor read")
        if not use_posix_dirfds and os.name == "nt" and _windows_descriptor_path(descriptor) != _normalized_windows_path(
            expected_resolved
        ):
            raise _CliValidationError("SKILL_APPROVAL_UNSAFE")
        if use_posix_dirfds and not _posix_approval_chain_matches(
            absolute, parent_descriptors
        ):
            raise _CliValidationError("SKILL_APPROVAL_UNSAFE")
        return content
    finally:
        if descriptor is not None:
            _close_descriptor_quietly(descriptor)
        for parent_descriptor in reversed(parent_descriptors):
            _close_descriptor_quietly(parent_descriptor)


def _json_from_stable_bytes(content: bytes, *, label: str) -> object:
    if content.startswith(b"\xef\xbb\xbf"):
        raise _CliValidationError(f"{label}_ENCODING")
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _CliValidationError(f"{label}_ENCODING") from None

    try:
        return loads_strict_json(text)
    except JsonDocumentError:
        raise _CliValidationError(f"{label}_JSON") from None


def _skill_library_validation(library_root: Path) -> OperationResult | None:
    issues = validate_skill_library(library_root)
    if not issues:
        return None
    return _result(
        "blocked",
        "SKILL_LIBRARY_INVALID",
        "The canonical Skill Library failed deterministic validation.",
        "Preserve every revision, correct the reported issue classes, and retry the read-only validation.",
        {"issueCodes": tuple(sorted({issue.code for issue in issues}))},
    )


def _skill_validate(arguments: argparse.Namespace) -> OperationResult:
    library_root = _plain_directory(arguments.skill_library)
    failure = _skill_library_validation(library_root)
    if failure is not None:
        return failure
    skill_ids = sorted(path.name for path in library_root.iterdir() if path.is_dir())
    return _result(
        "ready",
        "SKILL_LIBRARY_VALID",
        "The canonical Skill Library is valid.",
        "Review, resolve, or preview one bounded Skill operation; no file was changed.",
        {
            "skillCount": len(skill_ids),
            "skillIds": skill_ids,
        },
    )


def _parse_revision_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise _CliValidationError("SKILL_REVISION_DATE_INVALID") from None
    if parsed.isoformat() != value:
        raise _CliValidationError("SKILL_REVISION_DATE_INVALID")
    return parsed


def _new_skill_invocation_mode(source_revision: Path) -> SkillInvocationMode:
    native_policy = source_revision / "agents" / "openai.yaml"
    if not native_policy.exists():
        return SkillInvocationMode.AUTOMATIC
    try:
        lines = [
            line
            for line in native_policy.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except (OSError, UnicodeError):
        return SkillInvocationMode.AUTOMATIC
    if lines == ["policy:", "  allow_implicit_invocation: false"]:
        return SkillInvocationMode.EXPLICIT_ONLY
    return SkillInvocationMode.AUTOMATIC


def _skill_draft_request(arguments: argparse.Namespace) -> tuple[Path, SkillDraftRequest]:
    library_root = _plain_directory(arguments.skill_library)
    source_revision = _plain_directory(arguments.source_revision)
    if _SKILL_ID.fullmatch(arguments.skill_id) is None or len(arguments.skill_id) >= 64:
        raise _CliValidationError("SKILL_ID_INVALID")
    revision_date = _parse_revision_date(arguments.revision_date)
    skill_root = library_root / arguments.skill_id
    expected_metadata_sha256: str | None = None
    if skill_root.exists():
        metadata_path = _plain_file(skill_root / "skill.json")
        metadata = load_skill_metadata(metadata_path, source="skill.json")
        try:
            metadata_bytes = metadata_path.read_bytes()
        except OSError:
            raise _CliPathError from None
        expected_metadata_sha256 = hashlib.sha256(metadata_bytes).hexdigest()
        display_name = metadata.display_name
        invocation_mode = metadata.invocation_mode
        allow_reviewed_scripts = metadata.allow_reviewed_scripts
    else:
        try:
            frontmatter = parse_skill_frontmatter(
                (source_revision / "SKILL.md").read_bytes(),
                expected_skill_id=arguments.skill_id,
                source="SKILL.md",
            )
        except OSError:
            raise _CliPathError from None
        display_name = frontmatter.name
        invocation_mode = _new_skill_invocation_mode(source_revision)
        allow_reviewed_scripts = False
    return library_root, SkillDraftRequest(
        skill_id=arguments.skill_id,
        display_name=display_name,
        invocation_mode=invocation_mode,
        allow_reviewed_scripts=allow_reviewed_scripts,
        source_revision=source_revision,
        revision_date=revision_date,
        expected_metadata_sha256=expected_metadata_sha256,
    )


def _skill_prepare(arguments: argparse.Namespace) -> OperationResult:
    library_root, request = _skill_draft_request(arguments)
    plan = plan_skill_draft(library_root, request)
    if isinstance(plan, OperationResult):
        return plan
    if arguments.apply:
        return apply_skill_draft(library_root, plan)
    return _result(
        "ready",
        "SKILL_PREPARE_PREVIEW_READY",
        "An immutable inactive Skill Draft plan is ready; no file was written.",
        "Review the revision plan, then repeat with --apply to prepare it without activation.",
        {
            "skillId": plan.skill_id,
            "revisionId": plan.revision_id,
            "revisionDigest": plan.revision_digest,
            "invocationMode": plan.invocation_mode.value,
            "allowReviewedScripts": plan.allow_reviewed_scripts,
            "stagedFiles": list(plan.staged_files),
            "apply": False,
        },
    )


def _skill_activation_approval(path: Path, *, skill_id: str) -> SkillActivationApproval:
    data = _json_from_stable_bytes(
        _stable_approval_bytes(path),
        label="SKILL_APPROVAL",
    )
    if not isinstance(data, dict) or set(data) != _SKILL_APPROVAL_FIELDS:
        raise _CliValidationError("SKILL_APPROVAL_INVALID")
    approval_id = data["approvalId"]
    review_revision = data["reviewRevision"]
    revision_digest = data["revisionDigest"]
    sources_digest = data["sourcesDigest"]
    replaced = data["replacedActiveRevision"]
    forward = data["forwardTestDigest"]
    if (
        not isinstance(approval_id, str)
        or approval_id != approval_id.strip()
        or not approval_id
        or len(approval_id) > 128
        or any(ord(character) < 32 or ord(character) == 127 for character in approval_id)
        or data["skillId"] != skill_id
        or not isinstance(review_revision, str)
        or _SKILL_REVISION_ID.fullmatch(review_revision) is None
        or not isinstance(revision_digest, str)
        or _LOWER_SHA256.fullmatch(revision_digest) is None
        or not isinstance(sources_digest, str)
        or _LOWER_SHA256.fullmatch(sources_digest) is None
        or type(data["allowReviewedScripts"]) is not bool
        or (
            replaced is not None
            and (
                not isinstance(replaced, str)
                or _SKILL_REVISION_ID.fullmatch(replaced) is None
            )
        )
        or (
            forward is not None
            and (
                not isinstance(forward, str)
                or _LOWER_SHA256.fullmatch(forward) is None
            )
        )
    ):
        raise _CliValidationError("SKILL_APPROVAL_INVALID")
    try:
        invocation_mode = SkillInvocationMode(data["invocationMode"])
    except (TypeError, ValueError):
        raise _CliValidationError("SKILL_APPROVAL_INVALID") from None
    return SkillActivationApproval(
        approval_id=approval_id,
        skill_id=skill_id,
        review_revision=review_revision,
        revision_digest=revision_digest,
        invocation_mode=invocation_mode,
        allow_reviewed_scripts=data["allowReviewedScripts"],
        replaced_active_revision=replaced,
        sources_digest=sources_digest,
        forward_test_digest=forward,
    )


def _skill_activate(arguments: argparse.Namespace) -> OperationResult:
    library_root = _plain_directory(arguments.skill_library)
    if _SKILL_ID.fullmatch(arguments.skill_id) is None or len(arguments.skill_id) >= 64:
        raise _CliValidationError("SKILL_ID_INVALID")
    approval = _skill_activation_approval(
        arguments.approval,
        skill_id=arguments.skill_id,
    )
    expected_metadata_sha256 = _parse_sha256(
        arguments.expected_metadata_sha256,
        code="SKILL_METADATA_SHA256_INVALID",
    )
    plan = plan_skill_activation(
        library_root,
        approval=approval,
        expected_metadata_sha256=expected_metadata_sha256,
    )
    if isinstance(plan, OperationResult):
        return plan
    if arguments.apply:
        return apply_skill_activation(library_root, plan)
    return _result(
        "ready",
        "SKILL_ACTIVATION_PREVIEW_READY",
        "The exact reviewed Skill activation is ready; metadata remains unchanged.",
        "Confirm the operator-provided approval record, then repeat with --apply; no approval is inferred.",
        {
            "approvalId": plan.approval.approval_id,
            "skillId": plan.skill_id,
            "reviewRevision": plan.approval.review_revision,
            "revisionDigest": plan.validated_revision_digest,
            "sourcesDigest": plan.validated_sources_digest,
            "invocationMode": plan.approval.invocation_mode.value,
            "allowReviewedScripts": plan.approval.allow_reviewed_scripts,
            "expectedMetadataSha256": plan.expected_metadata_sha256,
            "apply": False,
        },
    )


def _skill_sync(arguments: argparse.Namespace) -> OperationResult:
    library_root = _plain_directory(arguments.skill_library)
    policy = load_policy(arguments.policy)
    machine_config = load_machine_config(arguments.machine_config)
    if not policy.active:
        return _result(
            "blocked",
            "POLICY_INACTIVE",
            "Inactive Workspace Policy grants no recurring Skill installation permission.",
            "Activate an exact validated Policy deliberately before syncing local Skills.",
        )
    if not policy.can_auto_install_active_revisions:
        return _result(
            "blocked",
            "SKILL_INSTALL_DISABLED",
            "Workspace Policy does not permit active-revision installation.",
            "Keep canonical revisions unchanged and do not install them on this machine.",
        )
    validation_failure = _skill_library_validation(library_root)
    if validation_failure is not None:
        return validation_failure
    metadata_by_id = {
        child.name: load_skill_metadata(child / "skill.json", source="skill.json")
        for child in sorted(library_root.iterdir(), key=lambda path: path.name)
        if child.is_dir()
    }
    if arguments.skill_id is not None:
        if _SKILL_ID.fullmatch(arguments.skill_id) is None or len(arguments.skill_id) >= 64:
            raise _CliValidationError("SKILL_ID_INVALID")
        selected = metadata_by_id.get(arguments.skill_id)
        if (
            selected is None
            or selected.status is not SkillStatus.ACTIVE
            or selected.active_revision is None
        ):
            return _result(
                "blocked",
                "SKILL_NOT_ACTIVE",
                "The restricted Skill ID does not name one active verified revision.",
                "Activate that exact reviewed Skill separately or omit it from this sync request.",
            )
        selected_ids = [arguments.skill_id]
    else:
        selected_ids = sorted(
            skill_id
            for skill_id, metadata in metadata_by_id.items()
            if metadata.status is SkillStatus.ACTIVE and metadata.active_revision is not None
        )

    plans: list[SkillMaterializationPlan] = []
    already_materialized: list[str] = []
    for skill_id in selected_ids:
        planned = plan_skill_materialization(
            library_root,
            skill_id=skill_id,
            policy=policy,
            machine_config=machine_config,
        )
        if isinstance(planned, OperationResult):
            if planned.status == "ready" and planned.code == "SKILL_ALREADY_MATERIALIZED":
                already_materialized.append(skill_id)
                continue
            return planned
        plans.append(planned)

    if not arguments.apply:
        return _result(
            "ready",
            "SKILL_SYNC_PREVIEW_READY",
            "Verified active Skill materialization plans are ready; no local target changed.",
            "Review the exact restricted set, then repeat with --apply to install without activation or catalog mutation.",
            {
                "skillIds": selected_ids,
                "plannedSkillIds": [plan.skill_id for plan in plans],
                "alreadyMaterializedSkillIds": already_materialized,
                "localRootId": policy.skills.local_root_id,
                "apply": False,
            },
        )

    materialized: list[str] = []
    for plan in plans:
        try:
            result = apply_skill_materialization(
                plan,
                library_root=library_root,
                policy=policy,
                machine_config=machine_config,
            )
        except OSError:
            return _result(
                "failed",
                "OPERATION_IO_FAILED",
                "A later Skill materialization encountered a filesystem race or unavailable resource.",
                "Preserve successful earlier Skills, repair local access, and retry the failing Skill from a fresh preview.",
                {
                    "partialApplied": bool(materialized),
                    "materializedSkillIds": list(materialized),
                    "failingSkillId": plan.skill_id,
                },
            )
        if result.status not in {"ready", "completed", "success"}:
            evidence = dict(result.evidence)
            evidence.update({
                "partialApplied": bool(materialized),
                "materializedSkillIds": list(materialized),
                "failingSkillId": plan.skill_id,
            })
            return OperationResult(
                result.status,
                result.code,
                result.message,
                evidence,
                result.recovery,
            )
        if result.code == "SKILL_ALREADY_MATERIALIZED":
            already_materialized.append(plan.skill_id)
        else:
            materialized.append(plan.skill_id)
    return _result(
        "completed",
        "SKILL_SYNC_COMPLETED",
        "The selected verified active Skill revisions are materialized locally.",
        "Start a new session for native catalog refresh; no Skill was activated and no Script was executed.",
        {
            "skillIds": selected_ids,
            "materializedSkillIds": materialized,
            "alreadyMaterializedSkillIds": already_materialized,
            "partialApplied": False,
            "localRootId": policy.skills.local_root_id,
        },
    )


def _skill_resolve(arguments: argparse.Namespace) -> OperationResult:
    library_root = _plain_directory(arguments.skill_library)
    validation_failure = _skill_library_validation(library_root)
    if validation_failure is not None:
        return validation_failure
    automatic_candidates = tuple(arguments.automatic_candidate_id)
    if automatic_candidates and arguments.policy is None:
        raise _CliUsageError
    allow_implicit = False
    if arguments.policy is not None:
        policy_path = _plain_file(arguments.policy)
        policy = load_policy(policy_path)
        allow_implicit = policy.can_invoke_skills_implicitly
    resolution = resolve_skill(
        library_root,
        explicit_reference=arguments.explicit,
        implicit_candidate_ids=automatic_candidates,
        allow_implicit_invocation=allow_implicit,
        native_catalog_ids=arguments.native_catalog_id,
    )
    blocked = (
        resolution.kind is SkillResolutionKind.AMBIGUOUS
        or resolution.code == "SKILL_NOT_FOUND"
    )
    return _result(
        "blocked" if blocked else "ready",
        resolution.code,
        (
            "Skill resolution is blocked by an absent or ambiguous exact match."
            if blocked
            else "Skill resolution completed without changing canonical or native catalog state."
        ),
        (
            "Provide one exact explicit Skill reference or one unique automatic candidate."
            if blocked
            else "Load only the selected canonical fallback for this session when reported."
        ),
        {
            "kind": resolution.kind.value,
            "skillId": resolution.skill_id,
            "revisionId": resolution.revision_id,
            "canonicalSkillMd": resolution.canonical_skill_md,
            "currentSessionCanonicalFallback": resolution.canonical_skill_md is not None,
            "candidates": list(resolution.candidates),
        },
    )


def _build_parser() -> _ArgumentParser:
    parser = _ArgumentParser(
        prog="agentic-folders",
        description="Preview and apply bounded Agentic Folders operations.",
    )
    areas = parser.add_subparsers(dest="area", required=True)

    registry = areas.add_parser("registry")
    registry_commands = registry.add_subparsers(dest="registry_command", required=True)
    validate = registry_commands.add_parser("validate")
    validate.add_argument("--registry", type=Path, required=True)
    validate.add_argument("--json", action="store_true")
    validate.set_defaults(handler=_registry_validate)
    resolve = registry_commands.add_parser("resolve")
    resolve.add_argument("--registry", type=Path, required=True)
    resolve.add_argument("--value", required=True)
    resolve.add_argument("--json", action="store_true")
    resolve.set_defaults(handler=_registry_resolve)
    migrate = registry_commands.add_parser("migrate")
    migrate.add_argument("--registry", type=Path, required=True)
    migrate.add_argument("--defaults", type=Path, required=True)
    migrate.add_argument("--output", type=Path, required=True)
    migrate.add_argument("--write", action="store_true")
    migrate.add_argument("--json", action="store_true")
    migrate.set_defaults(handler=_registry_migrate)
    promote = registry_commands.add_parser("promote")
    promote.add_argument("--registry", type=Path, required=True)
    promote.add_argument("--candidate", type=Path, required=True)
    promote.add_argument("--backup-directory", type=Path, required=True)
    promote.add_argument("--expected-sha256", required=True)
    promote.add_argument("--apply", action="store_true")
    promote.add_argument("--json", action="store_true")
    promote.set_defaults(handler=_registry_promote)

    policy = areas.add_parser("policy")
    policy_commands = policy.add_subparsers(dest="policy_command", required=True)
    policy_validate = policy_commands.add_parser("validate")
    policy_validate.add_argument("--policy", type=Path, required=True)
    policy_validate.add_argument("--machine-config", type=Path, required=True)
    policy_validate.add_argument("--json", action="store_true")
    policy_validate.set_defaults(handler=_policy_validate)

    project = areas.add_parser("project")
    project_commands = project.add_subparsers(dest="project_command", required=True)
    create = project_commands.add_parser("create")
    create.add_argument("--request", type=Path, required=True)
    create.add_argument("--registry", type=Path, required=True)
    create.add_argument("--policy", type=Path, required=True)
    create.add_argument("--machine-config", type=Path, required=True)
    create.add_argument("--apply", action="store_true")
    create.add_argument("--json", action="store_true")
    create.set_defaults(handler=_project_create)

    git = areas.add_parser("git")
    git_commands = git.add_subparsers(dest="git_command", required=True)
    preflight = git_commands.add_parser("preflight")
    preflight.add_argument("--project-id", required=True)
    preflight.add_argument("--registry", type=Path, required=True)
    preflight.add_argument("--machine-config", type=Path, required=True)
    preflight.add_argument("--json", action="store_true")
    preflight.set_defaults(handler=_git_preflight)

    task = areas.add_parser("task")
    task_commands = task.add_subparsers(dest="task_command", required=True)
    integration = task_commands.add_parser("integration-plan")
    integration.add_argument("--state", type=Path, required=True)
    integration.add_argument("--remote-sha", required=True)
    integration.add_argument("--json", action="store_true")
    integration.set_defaults(handler=_task_integration_plan)

    skill = areas.add_parser("skill")
    skill_commands = skill.add_subparsers(dest="skill_command", required=True)
    skill_validate = skill_commands.add_parser("validate")
    skill_validate.add_argument("--skill-library", type=Path, required=True)
    skill_validate.add_argument("--json", action="store_true")
    skill_validate.set_defaults(handler=_skill_validate)

    prepare = skill_commands.add_parser("prepare")
    prepare.add_argument("--skill-library", type=Path, required=True)
    prepare.add_argument("--skill-id", required=True)
    prepare.add_argument("--source-revision", type=Path, required=True)
    prepare.add_argument("--revision-date", required=True)
    prepare.add_argument("--apply", action="store_true")
    prepare.add_argument("--json", action="store_true")
    prepare.set_defaults(handler=_skill_prepare)

    activate = skill_commands.add_parser("activate")
    activate.add_argument("--skill-library", type=Path, required=True)
    activate.add_argument("--skill-id", required=True)
    activate.add_argument("--approval", type=Path, required=True)
    activate.add_argument("--expected-metadata-sha256", required=True)
    activate.add_argument("--apply", action="store_true")
    activate.add_argument("--json", action="store_true")
    activate.set_defaults(handler=_skill_activate)

    sync = skill_commands.add_parser("sync")
    sync.add_argument("--skill-library", type=Path, required=True)
    sync.add_argument("--policy", type=Path, required=True)
    sync.add_argument("--machine-config", type=Path, required=True)
    sync.add_argument("--skill-id")
    sync.add_argument("--apply", action="store_true")
    sync.add_argument("--json", action="store_true")
    sync.set_defaults(handler=_skill_sync)

    skill_resolve = skill_commands.add_parser("resolve")
    skill_resolve.add_argument("--skill-library", type=Path, required=True)
    skill_resolve.add_argument("--explicit")
    skill_resolve.add_argument(
        "--automatic-candidate-id", action="append", default=[]
    )
    skill_resolve.add_argument("--policy", type=Path)
    skill_resolve.add_argument("--native-catalog-id", action="append", default=[])
    skill_resolve.add_argument("--json", action="store_true")
    skill_resolve.set_defaults(handler=_skill_resolve)
    return parser


def _is_private_absolute_string(value: str) -> bool:
    if not value:
        return False
    if value.startswith(("/", "\\\\")) or re.match(r"^[A-Za-z]:[\\/]", value):
        return True
    try:
        return Path(value).is_absolute()
    except (OSError, ValueError):
        return False


def _redact_value(value: object) -> object:
    if isinstance(value, Path):
        return "<private-path>"
    if isinstance(value, str):
        return "<private-path>" if _is_private_absolute_string(value) else value
    if isinstance(value, Mapping):
        return {str(key): _redact_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_redact_value(item) for item in value]
    if is_dataclass(value):
        return _redact_value(asdict(value))
    if value is None or type(value) in {bool, int, float}:
        return value
    return str(value)


def _safe_result(result: OperationResult) -> OperationResult:
    return OperationResult(
        result.status,
        result.code,
        result.message,
        _redact_value(result.evidence),  # type: ignore[arg-type]
        result.recovery,
    )


def _exit_code(result: OperationResult) -> int:
    if result.status == "usage":
        return 2
    if result.status in {"ready", "completed", "success", "eligible"}:
        return 0
    return 1


def _render(result: OperationResult, *, json_output: bool, exit_code: int) -> None:
    safe = _safe_result(result)
    stream = sys.stdout if json_output or exit_code == 0 else sys.stderr
    if json_output:
        print(
            json.dumps(
                safe.to_dict(),
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            file=stream,
        )
        return
    evidence = json.dumps(
        dict(safe.evidence),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    print(f"Outcome: {safe.status}", file=stream)
    print(f"Code: {safe.code}", file=stream)
    print(f"Message: {safe.message}", file=stream)
    print(f"Evidence: {evidence}", file=stream)
    print(f"Recovery: {safe.recovery}", file=stream)


def main(argv: Sequence[str] | None = None) -> int:
    """Run one bounded CLI operation and return a stable process exit code."""
    arguments_list = list(sys.argv[1:] if argv is None else argv)
    json_output = "--json" in arguments_list
    try:
        arguments = _build_parser().parse_args(arguments_list)
        json_output = bool(getattr(arguments, "json", False))
        result = arguments.handler(arguments)
    except _CliUsageError:
        result = _result(
            "usage",
            "CLI_USAGE",
            "The command or its arguments are invalid.",
            "Use one documented command with all required named arguments.",
        )
    except _CliPathError:
        result = _path_error_result()
    except _CliValidationError as error:
        result = _result(
            "blocked",
            error.code,
            "Input validation failed.",
            "Correct the redacted validation issue and retry the same bounded command.",
            {"issueCodes": error.issue_codes} if error.issue_codes else {},
        )
    except (RegistryError, PolicyError, ProjectCreationError, SkillLibraryError) as error:
        result = _domain_error_result(
            error,
            code="VALIDATION_FAILED",
            message="A required document or operation failed validation.",
            recovery="Correct the reported issue codes and retry without changing unrelated data.",
        )
    except GitPreflightError as error:
        result = _result(
            "blocked",
            error.code,
            error.message,
            error.recovery,
            error.evidence,
        )
    except OSError:
        result = _result(
            "failed",
            "OPERATION_IO_FAILED",
            "The bounded operation encountered a concurrent or unavailable filesystem resource.",
            "Preserve existing data, restore stable local access, and retry from a fresh preview.",
        )
    exit_code = _exit_code(result)
    _render(result, json_output=json_output, exit_code=exit_code)
    return exit_code


__all__ = ["main"]
