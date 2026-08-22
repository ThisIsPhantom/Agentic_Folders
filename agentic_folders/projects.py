"""Contained project skeleton planning and activation."""

from __future__ import annotations

from dataclasses import dataclass
import errno
import hashlib
import json
import os
from pathlib import Path
import stat
import unicodedata
import uuid

from .jsonio import JsonDocumentError, loads_strict_json
from .models import (
    IntegrationMode,
    Issue,
    OperationResult,
    ProjectKind,
    ProjectStatus,
    canonical_lookup_key,
    canonical_project_id,
)
from .policy import MachineConfig, WorkspacePolicy
from .registry import (
    ProjectRecord,
    Registry,
    RegistryError,
    parse_registry_data,
    validate_registry_data,
)
from validator.paths import normalize_relative_path


_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_PREPARED_MARKER = ".agentic-folders-unregistered"


class ProjectCreationError(ValueError):
    """Raised when a project creation request cannot be planned safely."""

    def __init__(self, issues: tuple[Issue, ...]) -> None:
        self.issues = issues
        super().__init__("project creation planning failed")


@dataclass(frozen=True)
class ProjectCreationRequest:
    id: str
    name: str
    kind: ProjectKind
    aliases: tuple[str, ...]
    workspace_context: str
    domain_contexts: tuple[str, ...]
    control_root_id: str
    project_relative_path: str
    local_directory: str | None
    default_branch: str | None
    integration_mode: IntegrationMode | None
    durable: bool
    ambiguous: bool
    sensitive_data_resolved: bool


@dataclass(frozen=True)
class ProjectCreationPlan:
    request: ProjectCreationRequest
    project_record: ProjectRecord
    expected_registry_sha256: str
    control_root_id: str
    control_root: Path
    control_path: Path
    local_code_root: Path | None
    local_code_path: Path | None
    runtime_root: Path
    control_files: tuple[tuple[str, str], ...]
    local_code_files: tuple[tuple[str, str], ...]


def _creation_issue(code: str, path: str, message: str) -> ProjectCreationError:
    return ProjectCreationError((Issue(code, path, message),))


def _is_link_or_reparse(path: Path, metadata: os.stat_result) -> bool:
    attributes = getattr(metadata, "st_file_attributes", 0)
    return path.is_symlink() or bool(attributes & _REPARSE_POINT)


def resolve_contained_path(root: Path, candidate: Path) -> Path:
    """Resolve candidate without allowing an unchecked component outside root."""
    lexical_root = Path(os.path.abspath(root))
    lexical_candidate = Path(os.path.abspath(
        candidate if candidate.is_absolute() else lexical_root / candidate
    ))
    try:
        relative = lexical_candidate.relative_to(lexical_root)
        resolved_root = root.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError("path root or candidate is invalid") from error
    if not resolved_root.is_dir():
        raise ValueError("containment root must be an existing directory")

    current = resolved_root
    components = relative.parts
    for index, component in enumerate(components):
        next_path = current / component
        try:
            metadata = next_path.lstat()
        except FileNotFoundError:
            missing = normalize_relative_path("/".join(components[index:]))
            return current.joinpath(*missing.split("/"))
        except (OSError, RuntimeError, ValueError) as error:
            raise ValueError("candidate path cannot be inspected safely") from error

        try:
            if _is_link_or_reparse(next_path, metadata):
                resolved_component = next_path.resolve(strict=True)
            else:
                resolved_component = next_path.resolve(strict=True)
        except (OSError, RuntimeError, ValueError) as error:
            raise ValueError("candidate path component cannot be resolved safely") from error
        if not resolved_component.is_relative_to(resolved_root):
            raise ValueError("candidate path is outside the containment root")
        if index < len(components) - 1 and not resolved_component.is_dir():
            raise ValueError("candidate parent component is not a directory")
        current = resolved_component
    return current


def _read_registry_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _parse_registry_snapshot_bytes(
    content: bytes,
) -> tuple[dict[str, object], Registry]:
    try:
        text = content.decode("utf-8")
        data = loads_strict_json(text)
        registry = parse_registry_data(data, "registry")
    except (UnicodeDecodeError, JsonDocumentError, RegistryError) as error:
        raise _creation_issue(
            "REGISTRY_INVALID",
            "registry",
            "Registry must be readable exact UTF-8 version 2 data",
        ) from error
    if not isinstance(data, dict):
        raise _creation_issue(
            "REGISTRY_INVALID", "registry", "Registry root must be an object"
        )
    return data, registry


def _registry_snapshot(path: Path) -> tuple[bytes, dict[str, object], Registry]:
    try:
        content = _read_registry_bytes(path)
    except OSError as error:
        raise _creation_issue(
            "REGISTRY_INVALID",
            "registry",
            "Registry must be readable exact UTF-8 version 2 data",
        ) from error
    data, registry = _parse_registry_snapshot_bytes(content)
    return content, data, registry


def _has_control_character(value: str) -> bool:
    return any(unicodedata.category(character) == "Cc" for character in value)


def _contains_git_component(path: str) -> bool:
    return any(component.casefold() == ".git" for component in path.split("/"))


def _record_to_v2_data(record: ProjectRecord) -> dict[str, object]:
    data: dict[str, object] = {
        "id": record.id,
        "name": record.name,
        "kind": record.kind.value,
        "aliases": list(record.aliases),
        "workspaceContext": record.workspace_context,
        "domainContexts": list(record.domain_contexts),
        "status": record.status.value,
        "archivePath": record.archive_path,
        "dependsOn": list(record.depends_on),
        "relatedTo": list(record.related_to),
    }
    if record.kind is ProjectKind.CODE:
        if record.repository is not None:
            data["repository"] = record.repository
            data["cloneUrl"] = record.clone_url
        data.update({
            "localDirectory": record.local_directory,
            "defaultBranch": record.default_branch,
            "integrationMode": (
                record.integration_mode.value
                if record.integration_mode is not None
                else None
            ),
        })
    else:
        data["syncedPath"] = record.synced_path
    return data


def _candidate_registry_data(
    source_data: dict[str, object], record: ProjectRecord
) -> dict[str, object]:
    projects = source_data.get("projects")
    if not isinstance(projects, list):
        raise _creation_issue(
            "REGISTRY_INVALID", "registry.projects", "Registry projects must be an array"
        )
    candidate = {"version": 2, "projects": [*projects, _record_to_v2_data(record)]}
    issues = validate_registry_data(candidate, "registry")
    if issues:
        raise ProjectCreationError(issues)
    return candidate


def _lookup_values(project: ProjectRecord) -> tuple[str, ...]:
    values = (project.id, project.name, *project.aliases)
    if project.repository is not None:
        values += (project.repository,)
    return values


def _check_registry_collisions(
    registry: Registry,
    *,
    project_id: str,
    name: str,
    aliases: tuple[str, ...],
    local_directory: str | None,
) -> None:
    if any(project.id.casefold() == project_id.casefold() for project in registry.projects):
        raise _creation_issue(
            "PROJECT_ID_COLLISION",
            "request.id",
            "Stable ID already belongs to a registered project",
        )

    owners: dict[str, str] = {}
    for project in registry.projects:
        for value in _lookup_values(project):
            key = canonical_lookup_key(value)
            owner = owners.get(key)
            if owner is not None and owner != project.id.casefold():
                raise _creation_issue(
                    "REGISTRY_INVALID",
                    "registry.projects",
                    "Registry lookup ownership is ambiguous",
                )
            owners[key] = project.id.casefold()
    for value in (project_id, name, *aliases):
        key = canonical_lookup_key(value)
        if key in owners:
            raise _creation_issue(
                "PROJECT_LOOKUP_COLLISION",
                "request",
                "A request lookup key already belongs to another project",
            )

    if local_directory is not None:
        local_key = normalize_relative_path(local_directory).casefold()
        for project in registry.projects:
            if (
                project.local_directory is not None
                and normalize_relative_path(project.local_directory).casefold() == local_key
            ):
                raise _creation_issue(
                    "PROJECT_LOCAL_DIRECTORY_COLLISION",
                    "request.localDirectory",
                    "Local directory already belongs to a registered project",
                )


def _lstat_exists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    except OSError as error:
        raise _creation_issue(
            "PATH_INSPECTION_FAILED",
            "request.projectRelativePath",
            "Target path could not be inspected safely",
        ) from error
    return True


def _has_ambiguous_sibling(path: Path, lookup_keys: frozenset[str]) -> bool:
    parent = path.parent
    if not parent.exists():
        return False
    try:
        entries = tuple(os.scandir(parent))
    except OSError as error:
        raise _creation_issue(
            "PATH_INSPECTION_FAILED",
            "request.projectRelativePath",
            "Sibling paths could not be inspected safely",
        ) from error
    for entry in entries:
        if os.path.normcase(entry.name) == os.path.normcase(path.name):
            continue
        try:
            metadata = entry.stat(follow_symlinks=False)
            possible_directory = entry.is_dir(follow_symlinks=False) or bool(
                getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT
            )
        except OSError as error:
            raise _creation_issue(
                "PATH_INSPECTION_FAILED",
                "request.projectRelativePath",
                "Sibling path metadata could not be inspected safely",
            ) from error
        if possible_directory and canonical_lookup_key(entry.name) in lookup_keys:
            return True
    return False


def _context_content(record: ProjectRecord) -> str:
    if record.kind is ProjectKind.CODE:
        resolution = (
            "Resolve this pointer through the Registry, then use the machine-local "
            f"`local-clones` mapping and `{record.local_directory}` directory."
        )
        boundary = (
            "Repository rules, project memory, source, and active Git metadata belong "
            "only in the machine-local code directory."
        )
    else:
        resolution = (
            "Resolve this project through the Registry at its synchronized project path."
        )
        boundary = (
            "Keep suitable non-secret project content in this synchronized directory; "
            "Git setup is not required."
        )
    return (
        f"# {record.name} Context\n\n"
        f"Stable project ID: `{record.id}`\n\n"
        "## Resolution\n\n"
        f"{resolution}\n\n"
        "## Boundary\n\n"
        f"{boundary}\n"
    )


def _memory_content(record: ProjectRecord) -> str:
    sections = (
        ("Last Verified", "Not yet verified."),
        (
            "Project Overview",
            f"Durable project memory for {record.name} (`{record.id}`).",
        ),
        ("Current State", "Initial skeleton created."),
        (
            "Architecture and Key Paths",
            "Record stable project-relative paths here.",
        ),
        (
            "Commands and Verification",
            "Record only commands that were actually verified.",
        ),
        ("Decisions", "No durable decisions recorded."),
        ("Dependencies", "No verified dependencies recorded."),
        ("Important Findings", "No findings recorded."),
        ("Known Pitfalls", "No pitfalls recorded."),
        (
            "Open Issues and Risks",
            "Review and replace initial placeholder state.",
        ),
        (
            "Recent Material Changes",
            "- Initial project skeleton created.",
        ),
    )
    return "# Project Memory\n\n" + "".join(
        f"## {heading}\n\n{body}\n\n"
        for heading, body in sections[:-1]
    ) + f"## {sections[-1][0]}\n\n{sections[-1][1]}\n"


def _agents_content(record: ProjectRecord) -> str:
    if record.default_branch is None:
        raise ValueError("code project Default Branch is required")
    return (
        f"# {record.name} Repository Rules\n\n"
        f"Stable project ID: `{record.id}`\n\n"
        "## Repository-local truth\n\n"
        "Read applicable repository rules, `PROJECT_MEMORY.md`, current Git and task\n"
        "evidence, and relevant source, configuration, tests, specifications, plans, and\n"
        "documentation before changing files.\n\n"
        "## Git boundaries\n\n"
        "- Keep the active `.git` directory and worktree in the machine-local data plane,\n"
        "  never in the synchronized control plane.\n"
        f"- Never work on the configured Default Branch `{record.default_branch}`; use one isolated\n"
        "  task branch and one isolated task worktree from the verified Remote basis.\n"
        "- Preserve unrelated, dirty, ahead, divergent, and unpublished work.\n"
        "- No remote mutation before concrete Task Authorization for the frozen reviewed\n"
        "  diff and integration plan.\n"
        "- Never force-push, rewrite history, or perform hidden cleanup.\n\n"
        "## Implementation and verification\n\n"
        "Use focused failing tests before implementation, then run relevant regression,\n"
        "lint, type, format, build, and validator checks. Inspect final diff and status,\n"
        "commit only task changes locally when effective Workspace Policy permits\n"
        "`commitLocalTaskBranches`, and report exact outcomes.\n"
    )


def _readme_content(record: ProjectRecord) -> str:
    return (
        f"# {record.name}\n\n"
        f"Machine-local code project with stable project ID `{record.id}`.\n"
    )


def plan_project_creation(
    request: ProjectCreationRequest,
    *,
    registry: Registry,
    policy: WorkspacePolicy,
    machine_config: MachineConfig,
    registry_path: Path,
) -> ProjectCreationPlan:
    """Validate and return an immutable project skeleton plan without writing."""
    if not policy.active:
        raise _creation_issue(
            "POLICY_INACTIVE", "policy.active", "Active Policy is required"
        )
    if not policy.can_auto_create:
        raise _creation_issue(
            "PROJECT_CREATION_NOT_AUTHORIZED",
            "policy.projectCreation",
            "Policy does not authorize automatic project creation",
        )
    if request.control_root_id not in policy.approved_root_ids:
        raise _creation_issue(
            "PROJECT_ROOT_NOT_APPROVED",
            "request.controlRootId",
            "Requested control root is not approved by active Policy",
        )
    if request.control_root_id != "sync-projects":
        raise _creation_issue(
            "CONTROL_ROOT_NOT_SYNCHRONIZED",
            "request.controlRootId",
            "Project control skeleton must use the synchronized projects root",
        )
    if not request.durable:
        raise _creation_issue(
            "PROJECT_NOT_DURABLE", "request.durable", "Request is not a durable project"
        )
    if request.ambiguous:
        raise _creation_issue(
            "AMBIGUOUS_PROJECT",
            "request.ambiguous",
            "Ambiguous project scope requires operator resolution",
        )
    if not request.sensitive_data_resolved:
        raise _creation_issue(
            "SENSITIVE_DATA_UNRESOLVED",
            "request.sensitiveDataResolved",
            "Sensitive-data handling must be resolved before creation",
        )
    if not isinstance(request.kind, ProjectKind):
        raise _creation_issue(
            "PROJECT_KIND_INVALID", "request.kind", "Project kind must be code or non-code"
        )
    if (
        not isinstance(request.name, str)
        or not canonical_lookup_key(request.name)
        or _has_control_character(request.name)
        or not request.aliases
        or any(
            not isinstance(alias, str)
            or not canonical_lookup_key(alias)
            or _has_control_character(alias)
            for alias in request.aliases
        )
    ):
        raise _creation_issue(
            "PROJECT_LOOKUP_INVALID",
            "request",
            "Project name and aliases must be non-empty safe lookup values",
        )

    try:
        project_id = canonical_project_id(request.id)
        project_relative_path = normalize_relative_path(request.project_relative_path)
        workspace_context = normalize_relative_path(request.workspace_context)
        domain_contexts = tuple(
            normalize_relative_path(path) for path in request.domain_contexts
        )
    except (TypeError, ValueError) as error:
        raise _creation_issue(
            "PROJECT_REQUEST_INVALID",
            "request",
            "Project identifiers and paths must be portable",
        ) from error
    expected_context = f"{project_relative_path}/CONTEXT.md"
    if workspace_context != expected_context:
        raise _creation_issue(
            "PROJECT_CONTEXT_MISMATCH",
            "request.workspaceContext",
            "Workspace Context must resolve to the staged control pointer",
        )
    if _contains_git_component(project_relative_path):
        raise _creation_issue(
            "PROJECT_GIT_PATH_FORBIDDEN",
            "request.projectRelativePath",
            "Project control paths cannot contain active Git metadata components",
        )

    registry_bytes, registry_data, disk_registry = _registry_snapshot(registry_path)
    if disk_registry.source_version != 2:
        raise _creation_issue(
            "REGISTRY_V2_REQUIRED",
            "registry.version",
            "Project creation requires an exact version 2 Registry",
        )
    if disk_registry != registry:
        raise _creation_issue(
            "REGISTRY_CHANGED",
            "registry",
            "Registry content does not match the supplied validated snapshot",
        )

    local_directory: str | None = None
    if request.kind is ProjectKind.NON_CODE:
        if any(value is not None for value in (
            request.local_directory,
            request.default_branch,
            request.integration_mode,
        )):
            raise _creation_issue(
                "PROJECT_KIND_FIELDS",
                "request",
                "Non-code requests cannot contain code-project fields",
            )
        status = ProjectStatus.ACTIVE
        integration_mode = None
        synced_path = project_relative_path
    else:
        if (
            request.local_directory is None
            or request.default_branch is None
            or request.integration_mode is None
            or not isinstance(request.integration_mode, IntegrationMode)
        ):
            raise _creation_issue(
                "PROJECT_KIND_FIELDS",
                "request",
                "Local-only code requests require directory, branch, and integration mode",
            )
        try:
            local_directory = normalize_relative_path(request.local_directory)
        except (TypeError, ValueError) as error:
            raise _creation_issue(
                "PROJECT_LOCAL_DIRECTORY_INVALID",
                "request.localDirectory",
                "Local directory must be one portable segment",
            ) from error
        if "/" in local_directory:
            raise _creation_issue(
                "PROJECT_LOCAL_DIRECTORY_INVALID",
                "request.localDirectory",
                "Local directory must be one portable segment",
            )
        if local_directory.casefold() == ".git":
            raise _creation_issue(
                "PROJECT_GIT_PATH_FORBIDDEN",
                "request.localDirectory",
                "Local code directory cannot be the Git metadata directory",
            )
        status = ProjectStatus.LOCAL_ONLY
        integration_mode = request.integration_mode
        synced_path = None

    aliases = tuple(alias.strip() for alias in request.aliases)
    name = request.name.strip()
    _check_registry_collisions(
        registry,
        project_id=project_id,
        name=name,
        aliases=aliases,
        local_directory=local_directory,
    )

    record = ProjectRecord(
        id=project_id,
        name=name,
        kind=request.kind,
        aliases=aliases,
        workspace_context=workspace_context,
        domain_contexts=domain_contexts,
        status=status,
        archive_path=None,
        local_directory=local_directory,
        default_branch=request.default_branch,
        integration_mode=integration_mode,
        synced_path=synced_path,
    )
    _candidate_registry_data(registry_data, record)

    control_root = machine_config.roots.get(request.control_root_id)
    runtime_root = machine_config.roots.get("local-runtime")
    if control_root is None or runtime_root is None:
        raise _creation_issue(
            "MACHINE_ROOT_NOT_FOUND",
            "machine-config.roots",
            "Required machine roots are not mapped",
        )
    try:
        control_root = resolve_contained_path(control_root, control_root)
        runtime_root = resolve_contained_path(runtime_root, runtime_root)
        control_path = resolve_contained_path(
            control_root, control_root / project_relative_path
        )
    except ValueError as error:
        raise _creation_issue(
            "PATH_OUTSIDE_ROOT",
            "request.projectRelativePath",
            "Control path is not safely contained in the approved root",
        ) from error
    if _lstat_exists(control_path):
        raise _creation_issue(
            "PROJECT_TARGET_EXISTS",
            "request.projectRelativePath",
            "Final project control directory already exists",
        )

    lookup_keys = frozenset(
        canonical_lookup_key(value) for value in (project_id, name, *aliases)
    )
    if _has_ambiguous_sibling(control_path, lookup_keys):
        raise _creation_issue(
            "AMBIGUOUS_PREPARED_FOLDER",
            "request.projectRelativePath",
            "A plausible unregistered project folder already exists",
        )

    local_code_root: Path | None = None
    local_code_path: Path | None = None
    if record.kind is ProjectKind.CODE:
        mapped_local_root = machine_config.roots.get("local-clones")
        sync_root = machine_config.roots.get("sync-projects")
        if mapped_local_root is None or sync_root is None or local_directory is None:
            raise _creation_issue(
                "MACHINE_ROOT_NOT_FOUND",
                "machine-config.roots",
                "Code creation requires synchronized and local clone roots",
            )
        try:
            local_code_root = resolve_contained_path(mapped_local_root, mapped_local_root)
            resolved_sync_root = resolve_contained_path(sync_root, sync_root)
            local_code_path = resolve_contained_path(
                local_code_root, local_code_root / local_directory
            )
        except ValueError as error:
            raise _creation_issue(
                "PATH_OUTSIDE_ROOT",
                "request.localDirectory",
                "Local code path is not safely contained in its mapped root",
            ) from error
        if local_code_path.is_relative_to(resolved_sync_root):
            raise _creation_issue(
                "CODE_PATH_INSIDE_SYNC",
                "request.localDirectory",
                "Active code path must remain outside the synchronized root",
            )
        if _lstat_exists(local_code_path):
            raise _creation_issue(
                "PROJECT_TARGET_EXISTS",
                "request.localDirectory",
                "Final machine-local code directory already exists",
            )
        if _has_ambiguous_sibling(local_code_path, lookup_keys):
            raise _creation_issue(
                "AMBIGUOUS_PREPARED_FOLDER",
                "request.localDirectory",
                "A plausible unregistered local code folder already exists",
            )

    control_files = (("CONTEXT.md", _context_content(record)),)
    if record.kind is ProjectKind.NON_CODE:
        control_files += (("PROJECT_MEMORY.md", _memory_content(record)),)
        local_code_files: tuple[tuple[str, str], ...] = ()
    else:
        local_code_files = (
            ("AGENTS.md", _agents_content(record)),
            ("PROJECT_MEMORY.md", _memory_content(record)),
            ("README.md", _readme_content(record)),
            (".gitignore", ".venv/\n__pycache__/\n*.py[cod]\n"),
        )

    return ProjectCreationPlan(
        request=request,
        project_record=record,
        expected_registry_sha256=hashlib.sha256(registry_bytes).hexdigest(),
        control_root_id=request.control_root_id,
        control_root=control_root,
        control_path=control_path,
        local_code_root=local_code_root,
        local_code_path=local_code_path,
        runtime_root=runtime_root,
        control_files=control_files,
        local_code_files=local_code_files,
    )


@dataclass(frozen=True)
class _SkeletonTarget:
    root_id: str
    root: Path
    final_path: Path
    files: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class _CreationLock:
    descriptor: int
    path: Path


def _result(
    status: str,
    code: str,
    message: str,
    recovery: str,
    evidence: dict[str, object] | None = None,
) -> OperationResult:
    return OperationResult(status, code, message, evidence or {}, recovery)


def _lf_bytes(content: str) -> bytes:
    return content.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def _expected_skeleton_bytes(
    expected_files: tuple[tuple[str, str], ...],
) -> dict[str, bytes] | None:
    expected: dict[str, bytes] = {}
    canonical_names: set[str] = set()
    for name, content in expected_files:
        if not isinstance(name, str) or not isinstance(content, str):
            return None
        try:
            normalized_name = normalize_relative_path(name)
        except (TypeError, ValueError):
            return None
        if "/" in normalized_name or normalized_name != name.replace("\\", "/"):
            return None
        canonical_name = os.path.normcase(normalized_name)
        if canonical_name in canonical_names or normalized_name.casefold() == ".git":
            return None
        canonical_names.add(canonical_name)
        expected[normalized_name] = _lf_bytes(content)
    return expected


def _skeleton_matches(
    stage: Path,
    expected_files: tuple[tuple[str, str], ...],
) -> bool:
    expected = _expected_skeleton_bytes(expected_files)
    if expected is None:
        return False
    try:
        stage_metadata = stage.lstat()
        if _is_link_or_reparse(stage, stage_metadata) or not stage.is_dir():
            return False
        entries = tuple(os.scandir(stage))
    except OSError:
        return False

    if {entry.name for entry in entries} != set(expected):
        return False
    for entry in entries:
        entry_path = Path(entry.path)
        try:
            metadata = entry_path.lstat()
            if (
                _is_link_or_reparse(entry_path, metadata)
                or not stat.S_ISREG(metadata.st_mode)
                or entry_path.read_bytes() != expected[entry.name]
            ):
                return False
        except OSError:
            return False
    return True


def _validate_staged_skeleton(
    stage: Path,
    expected_files: tuple[tuple[str, str], ...],
) -> bool:
    """Return whether a staged skeleton exactly matches its immutable plan."""
    return _skeleton_matches(stage, expected_files)


def _safe_identifier(target: _SkeletonTarget) -> str:
    relative = target.final_path.relative_to(target.root).as_posix()
    return f"{target.root_id}:{relative}"


def _prepared_evidence(targets: list[_SkeletonTarget]) -> dict[str, object]:
    return {"preparedRoots": tuple(_safe_identifier(target) for target in targets)}


def _creation_targets(plan: ProjectCreationPlan) -> tuple[_SkeletonTarget, ...]:
    targets = [
        _SkeletonTarget(
            plan.control_root_id,
            plan.control_root,
            plan.control_path,
            plan.control_files,
        )
    ]
    if plan.local_code_path is not None:
        if plan.local_code_root is None or not plan.local_code_files:
            raise ValueError("local code skeleton plan is incomplete")
        targets.append(
            _SkeletonTarget(
                "local-clones",
                plan.local_code_root,
                plan.local_code_path,
                plan.local_code_files,
            )
        )
    elif plan.local_code_root is not None or plan.local_code_files:
        raise ValueError("non-code skeleton plan contains local code data")
    return tuple(targets)


def _validate_apply_paths(
    plan: ProjectCreationPlan,
    registry_path: Path,
) -> tuple[Path, Path, tuple[_SkeletonTarget, ...]]:
    runtime_root = resolve_contained_path(plan.runtime_root, plan.runtime_root)
    control_root = resolve_contained_path(plan.control_root, plan.control_root)
    safe_registry_path = resolve_contained_path(control_root, registry_path)
    if not safe_registry_path.is_file():
        raise ValueError("Registry path must be an existing contained file")

    safe_targets: list[_SkeletonTarget] = []
    for target in _creation_targets(plan):
        safe_root = resolve_contained_path(target.root, target.root)
        safe_final = resolve_contained_path(safe_root, target.final_path)
        safe_targets.append(
            _SkeletonTarget(target.root_id, safe_root, safe_final, target.files)
        )
    return runtime_root, safe_registry_path, tuple(safe_targets)


def _registry_candidate_for_plan(
    plan: ProjectCreationPlan,
    content: bytes,
) -> tuple[dict[str, object], Registry]:
    data, registry = _parse_registry_snapshot_bytes(content)
    if registry.source_version != 2:
        raise _creation_issue(
            "REGISTRY_V2_REQUIRED",
            "registry.version",
            "Project creation requires an exact version 2 Registry",
        )
    _check_registry_collisions(
        registry,
        project_id=plan.project_record.id,
        name=plan.project_record.name,
        aliases=plan.project_record.aliases,
        local_directory=plan.project_record.local_directory,
    )
    return _candidate_registry_data(data, plan.project_record), registry


def _write_skeleton_stage(target: _SkeletonTarget) -> Path:
    expected = _expected_skeleton_bytes(target.files)
    if expected is None:
        raise ValueError("skeleton file plan is invalid")

    target.final_path.parent.mkdir(parents=True, exist_ok=True)
    safe_parent = resolve_contained_path(target.root, target.final_path.parent)
    if safe_parent != target.final_path.parent:
        raise ValueError("skeleton parent changed during preparation")
    stage = safe_parent / f".{target.final_path.name}.{uuid.uuid4().hex}.staging"
    stage.mkdir()
    for name, content in expected.items():
        path = stage / name
        with path.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    return stage


def _staging_identifier(target: _SkeletonTarget, stage: Path) -> str:
    relative = stage.relative_to(target.root).as_posix()
    return f"{target.root_id}:{relative}"


def _load_windows_security_libraries():
    if os.name != "nt":
        raise OSError("Windows security APIs are unavailable")
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    except (AttributeError, ImportError, OSError) as error:
        raise OSError("Windows security APIs are unavailable") from error
    return ctypes, wintypes, kernel32, advapi32


def _windows_function(library, name: str, argtypes: list[object], restype):
    try:
        function = getattr(library, name)
    except AttributeError as error:
        raise OSError("required Windows security API is unavailable") from error
    function.argtypes = argtypes
    function.restype = restype
    return function


def _windows_sid_to_string(sid) -> str:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    convert_sid = _windows_function(
        advapi32,
        "ConvertSidToStringSidW",
        [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)],
        wintypes.BOOL,
    )
    local_free = _windows_function(
        kernel32,
        "LocalFree",
        [ctypes.c_void_p],
        ctypes.c_void_p,
    )
    sid_text = wintypes.LPWSTR()
    if not sid or not convert_sid(sid, ctypes.byref(sid_text)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        value = sid_text.value
        if not value:
            raise OSError("Windows user SID is empty")
        return value
    finally:
        local_free(ctypes.cast(sid_text, ctypes.c_void_p))


def _windows_current_user_sid_string() -> str:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()

    class _SidAndAttributes(ctypes.Structure):
        _fields_ = [
            ("sid", ctypes.c_void_p),
            ("attributes", wintypes.DWORD),
        ]

    class _TokenUser(ctypes.Structure):
        _fields_ = [("user", _SidAndAttributes)]

    get_current_process = _windows_function(
        kernel32,
        "GetCurrentProcess",
        [],
        wintypes.HANDLE,
    )
    open_process_token = _windows_function(
        advapi32,
        "OpenProcessToken",
        [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)],
        wintypes.BOOL,
    )
    get_token_information = _windows_function(
        advapi32,
        "GetTokenInformation",
        [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ],
        wintypes.BOOL,
    )
    close_handle = _windows_function(
        kernel32,
        "CloseHandle",
        [wintypes.HANDLE],
        wintypes.BOOL,
    )

    token = wintypes.HANDLE()
    token_query = 0x0008
    token_user_class = 1
    if not open_process_token(get_current_process(), token_query, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        required = wintypes.DWORD()
        ctypes.set_last_error(0)
        if get_token_information(
            token,
            token_user_class,
            None,
            0,
            ctypes.byref(required),
        ):
            raise OSError("Windows token size query unexpectedly succeeded")
        if ctypes.get_last_error() != 122 or required.value == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_string_buffer(required.value)
        if not get_token_information(
            token,
            token_user_class,
            buffer,
            required,
            ctypes.byref(required),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        token_user = ctypes.cast(buffer, ctypes.POINTER(_TokenUser)).contents
        return _windows_sid_to_string(token_user.user.sid)
    finally:
        close_handle(token)


def _windows_cleanup_directory_security_sddl(path: Path) -> str:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    get_named_security_info = _windows_function(
        advapi32,
        "GetNamedSecurityInfoW",
        [
            wintypes.LPWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
        ],
        wintypes.DWORD,
    )
    convert_descriptor = _windows_function(
        advapi32,
        "ConvertSecurityDescriptorToStringSecurityDescriptorW",
        [
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(wintypes.DWORD),
        ],
        wintypes.BOOL,
    )
    local_free = _windows_function(
        kernel32,
        "LocalFree",
        [ctypes.c_void_p],
        ctypes.c_void_p,
    )

    owner_sid = ctypes.c_void_p()
    dacl = ctypes.c_void_p()
    security_descriptor = ctypes.c_void_p()
    owner_security_information = 0x00000001
    dacl_security_information = 0x00000004
    requested_information = owner_security_information | dacl_security_information
    status = get_named_security_info(
        str(path),
        1,
        requested_information,
        ctypes.byref(owner_sid),
        None,
        ctypes.byref(dacl),
        None,
        ctypes.byref(security_descriptor),
    )
    if status != 0:
        raise ctypes.WinError(status)

    sddl_text = wintypes.LPWSTR()
    try:
        if not owner_sid.value or not dacl.value:
            raise OSError("Windows cleanup security descriptor is incomplete")
        if not convert_descriptor(
            security_descriptor,
            1,
            requested_information,
            ctypes.byref(sddl_text),
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        value = sddl_text.value
        if not value:
            raise OSError("Windows cleanup security descriptor is empty")
        return value
    finally:
        if sddl_text:
            local_free(ctypes.cast(sddl_text, ctypes.c_void_p))
        if security_descriptor:
            local_free(security_descriptor)


def _windows_cleanup_directory_is_owner_only(path: Path) -> bool:
    """Return whether path has the exact protected owner-only Windows DACL."""
    user_sid = _windows_current_user_sid_string()
    expected = f"O:{user_sid}D:P(A;;FA;;;{user_sid})"
    return _windows_cleanup_directory_security_sddl(path) == expected


def _create_windows_private_cleanup_directory(path: Path) -> None:
    """Atomically create path with an owner-only protected Windows DACL."""
    try:
        ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()

        class _SecurityAttributes(ctypes.Structure):
            _fields_ = [
                ("length", wintypes.DWORD),
                ("security_descriptor", ctypes.c_void_p),
                ("inherit_handle", wintypes.BOOL),
            ]

        convert_descriptor = _windows_function(
            advapi32,
            "ConvertStringSecurityDescriptorToSecurityDescriptorW",
            [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(wintypes.DWORD),
            ],
            wintypes.BOOL,
        )
        create_directory = _windows_function(
            kernel32,
            "CreateDirectoryW",
            [wintypes.LPCWSTR, ctypes.POINTER(_SecurityAttributes)],
            wintypes.BOOL,
        )
        local_free = _windows_function(
            kernel32,
            "LocalFree",
            [ctypes.c_void_p],
            ctypes.c_void_p,
        )

        user_sid = _windows_current_user_sid_string()
        sddl = f"O:{user_sid}D:P(A;;FA;;;{user_sid})"
        security_descriptor = ctypes.c_void_p()
        if not convert_descriptor(
            sddl,
            1,
            ctypes.byref(security_descriptor),
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            attributes = _SecurityAttributes(
                ctypes.sizeof(_SecurityAttributes),
                security_descriptor,
                False,
            )
            if not create_directory(str(path), ctypes.byref(attributes)):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            local_free(security_descriptor)
        if not _windows_cleanup_directory_is_owner_only(path):
            raise OSError("Windows cleanup directory DACL verification failed")
    except Exception as error:
        if isinstance(error, OSError):
            raise
        raise OSError("Windows private cleanup directory creation failed") from error


def _create_posix_private_cleanup_directory(path: Path) -> None:
    """Create path and verify exact owner-only POSIX permissions."""
    path.mkdir(mode=0o700)
    metadata = path.lstat()
    if (
        _is_link_or_reparse(path, metadata)
        or not stat.S_ISDIR(metadata.st_mode)
        or stat.S_IMODE(metadata.st_mode) != 0o700
    ):
        raise OSError("POSIX cleanup directory mode verification failed")


def _create_private_cleanup_directory(path: Path) -> None:
    if os.name == "nt":
        _create_windows_private_cleanup_directory(path)
        return
    if os.name == "posix":
        _create_posix_private_cleanup_directory(path)
        return
    raise OSError("private cleanup directories are unavailable on this platform")


def _cleanup_success_stages(
    stages: list[tuple[_SkeletonTarget, Path]],
) -> tuple[str, ...]:
    """Quarantine and remove exact stages only inside fresh private namespaces."""
    recovery_roots: list[str] = []
    for target, stage in stages:
        if not _validate_staged_skeleton(stage, target.files):
            recovery_roots.append(_staging_identifier(target, stage))
            continue
        expected = _expected_skeleton_bytes(target.files)
        if expected is None:
            recovery_roots.append(_staging_identifier(target, stage))
            continue

        try:
            stage_metadata = stage.lstat()
            if _is_link_or_reparse(stage, stage_metadata) or not stat.S_ISDIR(
                stage_metadata.st_mode
            ):
                raise ValueError("staging identity is not a plain directory")
        except (OSError, ValueError):
            recovery_roots.append(_staging_identifier(target, stage))
            continue

        cleanup_root = stage.parent / f".{stage.name}.{uuid.uuid4()}.cleanup"
        payload = cleanup_root / "payload"
        try:
            _create_private_cleanup_directory(cleanup_root)
            cleanup_metadata = cleanup_root.lstat()
            if (
                _is_link_or_reparse(cleanup_root, cleanup_metadata)
                or not stat.S_ISDIR(cleanup_metadata.st_mode)
                or tuple(os.scandir(cleanup_root))
            ):
                raise ValueError("cleanup namespace is not fresh and private")
            os.rename(stage, payload)
        except (OSError, ValueError):
            recovery_roots.append(_staging_identifier(target, stage))
            try:
                cleanup_root.lstat()
            except FileNotFoundError:
                pass
            except OSError:
                recovery_roots.append(_staging_identifier(target, cleanup_root))
            else:
                recovery_roots.append(_staging_identifier(target, cleanup_root))
            continue

        try:
            payload_metadata = payload.lstat()
            identity_matches = os.path.samestat(stage_metadata, payload_metadata)
        except OSError:
            identity_matches = False
        if not identity_matches or not _validate_staged_skeleton(payload, target.files):
            recovery_roots.append(_staging_identifier(target, cleanup_root))
            continue

        cleanup_failed = False
        for name, wanted in expected.items():
            staged_file = payload / name
            try:
                metadata = staged_file.lstat()
                if (
                    _is_link_or_reparse(staged_file, metadata)
                    or not stat.S_ISREG(metadata.st_mode)
                    or staged_file.read_bytes() != wanted
                ):
                    cleanup_failed = True
                    break
                staged_file.unlink()
            except OSError:
                cleanup_failed = True
                break
        if cleanup_failed:
            recovery_roots.append(_staging_identifier(target, cleanup_root))
            continue
        try:
            payload.rmdir()
            cleanup_root.rmdir()
        except OSError:
            recovery_roots.append(_staging_identifier(target, cleanup_root))
    return tuple(recovery_roots)


def _write_registry_stage(
    registry_path: Path,
    candidate_data: dict[str, object],
    project_id: str,
) -> tuple[Path, bytes]:
    content = (
        json.dumps(candidate_data, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    parsed_data, parsed_registry = _parse_registry_snapshot_bytes(content)
    if parsed_data != candidate_data:
        raise ValueError("Registry candidate serialization is not stable")
    if not any(project.id == project_id for project in parsed_registry.projects):
        raise ValueError("Registry candidate does not contain the planned project")

    stage = registry_path.parent / (
        f".{registry_path.name}.{uuid.uuid4().hex}.staging"
    )
    with stage.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    return stage, content


def _reserve_final_target(final_path: Path) -> None:
    """Atomically reserve an absent final path without replacing anything."""
    final_path.mkdir()


def _copy_staged_file_exclusive(source: Path, destination: Path) -> None:
    """Copy one validated staged file without replacing a raced destination file."""
    content = source.read_bytes()
    with destination.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _prepared_marker_bytes(token: str) -> bytes:
    return f"agentic-folders-unregistered:{token}\n".encode("utf-8")


def _prepared_skeleton_matches(
    target: _SkeletonTarget,
    token: str,
) -> bool:
    expected = _expected_skeleton_bytes(target.files)
    if expected is None:
        return False
    marker_content = _prepared_marker_bytes(token)
    try:
        metadata = target.final_path.lstat()
        if _is_link_or_reparse(target.final_path, metadata) or not target.final_path.is_dir():
            return False
        entries = tuple(os.scandir(target.final_path))
    except OSError:
        return False
    if {entry.name for entry in entries} != {*expected, _PREPARED_MARKER}:
        return False
    for entry in entries:
        entry_path = Path(entry.path)
        try:
            entry_metadata = entry_path.lstat()
            if _is_link_or_reparse(entry_path, entry_metadata) or not stat.S_ISREG(
                entry_metadata.st_mode
            ):
                return False
            wanted = (
                marker_content
                if entry.name == _PREPARED_MARKER
                else expected[entry.name]
            )
            if entry_path.read_bytes() != wanted:
                return False
        except OSError:
            return False
    return True


def _populate_reserved_target(
    target: _SkeletonTarget,
    stage: Path,
    token: str,
) -> None:
    marker_path = target.final_path / _PREPARED_MARKER
    with marker_path.open("xb") as handle:
        handle.write(_prepared_marker_bytes(token))
        handle.flush()
        os.fsync(handle.fileno())
    for name, _ in target.files:
        _copy_staged_file_exclusive(stage / name, target.final_path / name)
    if not _prepared_skeleton_matches(target, token):
        raise ValueError("reserved project target does not match validated staging")


def _remove_owned_prepared_marker(target: _SkeletonTarget, token: str) -> bool:
    marker_path = target.final_path / _PREPARED_MARKER
    try:
        if marker_path.read_bytes() != _prepared_marker_bytes(token):
            return False
        marker_path.unlink()
    except OSError:
        return False
    return True


def _failure_from_planning_error(
    error: ProjectCreationError,
    *,
    prepared: list[_SkeletonTarget],
) -> OperationResult:
    issue_codes = tuple(sorted({issue.code for issue in error.issues}))
    code = issue_codes[0] if len(issue_codes) == 1 else "PROJECT_CREATION_INVALID"
    evidence = _prepared_evidence(prepared) if prepared else {}
    evidence["issueCodes"] = issue_codes
    return _result(
        "blocked",
        code,
        "project creation validation no longer matches the plan",
        "Preserve prepared roots, then re-plan against the current Registry and filesystem.",
        evidence,
    )


def _validate_registry_activation_boundary(
    plan: ProjectCreationPlan,
    registry_path: Path,
    candidate_data: dict[str, object],
    prepared: list[_SkeletonTarget],
) -> OperationResult | None:
    """Revalidate canonical Registry bytes at the final replacement boundary."""
    try:
        canonical_bytes = _read_registry_bytes(registry_path)
    except OSError:
        return _result(
            "failed",
            "REGISTRY_READ_FAILED",
            "Registry could not be read at the activation boundary",
            "Preserve the unregistered prepared roots and staged Registry candidate.",
            _prepared_evidence(prepared),
        )
    canonical_sha256 = hashlib.sha256(canonical_bytes).hexdigest()
    if canonical_sha256 != plan.expected_registry_sha256:
        evidence = _prepared_evidence(prepared)
        evidence["actualRegistrySha256"] = canonical_sha256
        return _result(
            "blocked",
            "REGISTRY_CHANGED",
            "Registry changed at the project activation boundary",
            "Preserve the unregistered prepared roots and re-plan against the current Registry.",
            evidence,
        )
    try:
        current_candidate, _ = _registry_candidate_for_plan(plan, canonical_bytes)
    except ProjectCreationError as error:
        return _failure_from_planning_error(error, prepared=prepared)
    if current_candidate != candidate_data:
        return _result(
            "blocked",
            "REGISTRY_CHANGED",
            "Registry validation no longer produces the staged activation candidate",
            "Preserve the unregistered prepared roots and re-plan against the current Registry.",
            _prepared_evidence(prepared),
        )
    return None


def _apply_project_creation_locked(
    plan: ProjectCreationPlan,
    registry_path: Path,
) -> OperationResult:
    try:
        _, safe_registry_path, targets = _validate_apply_paths(plan, registry_path)
    except (OSError, RuntimeError, ValueError):
        return _result(
            "blocked",
            "PATH_OUTSIDE_ROOT",
            "planned project paths are no longer safely contained",
            "Re-read machine mappings and create a new contained project plan.",
        )

    try:
        registry_bytes = _read_registry_bytes(safe_registry_path)
    except OSError:
        return _result(
            "blocked",
            "REGISTRY_READ_FAILED",
            "Registry could not be read before project preparation",
            "Restore a readable Registry and create a new project plan.",
        )
    registry_sha256 = hashlib.sha256(registry_bytes).hexdigest()
    if registry_sha256 != plan.expected_registry_sha256:
        return _result(
            "blocked",
            "REGISTRY_CHANGED",
            "Registry no longer matches the planned fingerprint",
            "Re-read and re-plan against the current Registry.",
            {"actualRegistrySha256": registry_sha256},
        )
    try:
        candidate_data, _ = _registry_candidate_for_plan(plan, registry_bytes)
    except ProjectCreationError as error:
        return _failure_from_planning_error(error, prepared=[])

    lookup_keys = frozenset(
        canonical_lookup_key(value)
        for value in (
            plan.project_record.id,
            plan.project_record.name,
            *plan.project_record.aliases,
        )
    )
    for target in targets:
        if _lstat_exists(target.final_path):
            return _result(
                "blocked",
                "PROJECT_TARGET_EXISTS",
                "a final project directory now exists",
                "Preserve the existing directory and re-plan after resolving ownership.",
            )
        if _has_ambiguous_sibling(target.final_path, lookup_keys):
            return _result(
                "blocked",
                "AMBIGUOUS_PREPARED_FOLDER",
                "a plausible unregistered project directory now exists",
                "Inspect the preserved directory and resolve ownership before retrying.",
            )

    stages: list[tuple[_SkeletonTarget, Path]] = []
    try:
        for target in targets:
            stage = _write_skeleton_stage(target)
            stages.append((target, stage))
    except (OSError, RuntimeError, ValueError):
        return _result(
            "failed",
            "SKELETON_STAGING_FAILED",
            "project skeleton staging could not be completed",
            "Preserve any sibling staging directories for inspection and retry with a new plan.",
        )

    for target, stage in stages:
        if not _validate_staged_skeleton(stage, target.files):
            return _result(
                "failed",
                "SKELETON_VALIDATION_FAILED",
                "a staged project skeleton failed validation",
                "Preserve the sibling staging directory for inspection and create a new plan.",
            )

    prepared: list[_SkeletonTarget] = []
    reservation_token = uuid.uuid4().hex
    for target, stage in stages:
        try:
            safe_final = resolve_contained_path(target.root, target.final_path)
            if safe_final != target.final_path:
                raise ValueError("final target changed during reservation")
        except (OSError, RuntimeError, ValueError):
            return _result(
                "blocked",
                "PATH_OUTSIDE_ROOT",
                "a final project path changed before reservation",
                "Preserve sibling staging directories and re-plan from current machine mappings.",
                _prepared_evidence(prepared) if prepared else None,
            )
        try:
            _reserve_final_target(safe_final)
        except FileExistsError:
            return _result(
                "blocked",
                "PROJECT_TARGET_EXISTS",
                "a final project directory appeared at the reservation boundary",
                "Preserve the raced target and sibling staging directories; resolve ownership before retrying.",
                _prepared_evidence(prepared) if prepared else None,
            )
        except OSError:
            return _result(
                "failed",
                "PROJECT_RESERVATION_FAILED",
                "exclusive final project-directory reservation failed",
                "Preserve sibling staging directories, inspect the target parent, and re-plan.",
                _prepared_evidence(prepared) if prepared else None,
            )
        prepared.append(target)
        try:
            _populate_reserved_target(target, stage, reservation_token)
        except (OSError, RuntimeError, ValueError):
            return _result(
                "failed",
                "PROJECT_POPULATION_FAILED",
                "exclusive population of a reserved project directory failed",
                "Preserve all marked unregistered roots and sibling staging directories for recovery.",
                _prepared_evidence(prepared),
            )

    for target in targets:
        if (
            not _prepared_skeleton_matches(target, reservation_token)
            or _has_ambiguous_sibling(target.final_path, lookup_keys)
        ):
            return _result(
                "failed",
                "PREPARED_SKELETON_CHANGED",
                "a marked prepared project skeleton changed before Registry activation",
                "Preserve the marked unregistered roots, inspect them, and create a new plan.",
                _prepared_evidence(prepared),
            )

    try:
        registry_stage, candidate_bytes = _write_registry_stage(
            safe_registry_path,
            candidate_data,
            plan.project_record.id,
        )
    except (OSError, RuntimeError, ValueError, ProjectCreationError):
        return _result(
            "failed",
            "REGISTRY_STAGING_FAILED",
            "validated Registry activation data could not be staged",
            "Preserve the marked unregistered roots and Registry staging evidence, then re-plan.",
            _prepared_evidence(prepared),
        )

    for target in targets:
        if not _remove_owned_prepared_marker(target, reservation_token):
            evidence = _prepared_evidence(prepared)
            evidence["registryCandidate"] = registry_stage.name
            return _result(
                "failed",
                "PREPARED_MARKER_OWNERSHIP_CHANGED",
                "a prepared-root marker no longer belongs to this operation",
                "Leave the foreign marker and prepared roots untouched; inspect ownership before recovery.",
                evidence,
            )
        if not _skeleton_matches(target.final_path, target.files):
            return _result(
                "failed",
                "PREPARED_SKELETON_CHANGED",
                "a prepared project skeleton changed before Registry activation",
                "Preserve the unregistered roots and staged Registry candidate for inspection.",
                _prepared_evidence(prepared),
            )

    # Python's standard library has no cross-platform atomic directory or file
    # compare-and-swap against noncooperating writers. The shared creation lock,
    # this immediately adjacent canonical byte/validation check, and the exact
    # post-replacement byte verification are the supported activation contract.
    boundary_failure = _validate_registry_activation_boundary(
        plan,
        safe_registry_path,
        candidate_data,
        prepared,
    )
    if boundary_failure is not None:
        return boundary_failure
    try:
        os.replace(registry_stage, safe_registry_path)
    except OSError:
        evidence = _prepared_evidence(prepared)
        evidence["registryCandidate"] = registry_stage.name
        return _result(
            "failed",
            "REGISTRY_REPLACE_FAILED",
            "atomic Registry activation failed",
            "Preserve the unregistered prepared roots and staged Registry candidate for recovery.",
            evidence,
        )

    try:
        activated_bytes = safe_registry_path.read_bytes()
        if activated_bytes != candidate_bytes:
            raise ValueError("canonical Registry bytes differ after replacement")
        activated_data, activated_registry = _parse_registry_snapshot_bytes(
            activated_bytes
        )
        activated = next(
            (
                project
                for project in activated_registry.projects
                if project.id == plan.project_record.id
            ),
            None,
        )
        if (
            activated_data != candidate_data
            or activated != plan.project_record
            or any(
                not _skeleton_matches(target.final_path, target.files)
                for target in targets
            )
        ):
            raise ValueError("activated project does not match the validated plan")
    except (OSError, RuntimeError, ValueError, ProjectCreationError):
        return _result(
            "failed",
            "PROJECT_ACTIVATION_VERIFICATION_FAILED",
            "Registry activation could not be verified against the complete skeleton",
            "Preserve the active Registry and prepared roots for inspection; do not delete data.",
            _prepared_evidence(prepared),
        )

    evidence = _prepared_evidence(prepared)
    evidence["projectId"] = plan.project_record.id
    evidence["registrySha256"] = hashlib.sha256(activated_bytes).hexdigest()
    remaining_stages = _cleanup_success_stages(stages)
    if remaining_stages:
        evidence["cleanupRoots"] = remaining_stages
        return _result(
            "completed",
            "PROJECT_CREATED_STAGING_PRESERVED",
            "project was activated but private staging cleanup could not be completed",
            "Keep the active project; inspect only the reported staging or cleanup namespaces.",
            evidence,
        )
    return _result(
        "completed",
        "PROJECT_CREATED",
        "project skeleton was activated through the Registry",
        "Continue work through the newly active project route.",
        evidence,
    )


def _lock_advisory_handle(descriptor: int) -> None:
    """Acquire the platform advisory lock without waiting."""
    if os.name == "posix":
        try:
            import fcntl
        except ImportError as error:
            raise NotImplementedError("POSIX advisory locks are unavailable") from error
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    if os.name == "nt":
        try:
            import msvcrt
        except ImportError as error:
            raise NotImplementedError("Windows advisory locks are unavailable") from error
        if os.fstat(descriptor).st_size == 0:
            os.lseek(descriptor, 0, os.SEEK_SET)
            os.write(descriptor, b"\0")
            os.fsync(descriptor)
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        return
    raise NotImplementedError("advisory locks are unavailable on this platform")


def _unlock_advisory_handle(descriptor: int) -> None:
    """Release the platform advisory lock held by descriptor."""
    if os.name == "posix":
        try:
            import fcntl
        except ImportError as error:
            raise NotImplementedError("POSIX advisory locks are unavailable") from error
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return
    if os.name == "nt":
        try:
            import msvcrt
        except ImportError as error:
            raise NotImplementedError("Windows advisory locks are unavailable") from error
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        return
    raise NotImplementedError("advisory locks are unavailable on this platform")


def _is_advisory_contention(error: OSError) -> bool:
    return isinstance(error, BlockingIOError) or error.errno in {
        errno.EACCES,
        errno.EAGAIN,
        errno.EDEADLK,
    }


def _acquire_creation_lock(
    lock_directory: Path,
) -> tuple[_CreationLock | None, OperationResult | None]:
    # This persistent advisory lock coordinates cooperative Agentic Folders
    # writers. A malicious same-user pathname replacement can point later
    # opens at another inode and is outside that mutual-exclusion contract.
    lock_path = lock_directory / "project-creation.lock"
    try:
        descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return None, _result(
            "failed",
            "PROJECT_CREATION_LOCK_FAILED",
            "persistent project creation lock could not be opened",
            "Repair the contained machine-local runtime lock path before retrying.",
        )
    try:
        _lock_advisory_handle(descriptor)
    except NotImplementedError:
        os.close(descriptor)
        return None, _result(
            "blocked",
            "PROJECT_CREATION_ADVISORY_LOCK_UNAVAILABLE",
            "required nonblocking advisory locks are unavailable",
            "Use a supported POSIX flock or Windows msvcrt locking runtime.",
        )
    except OSError as error:
        os.close(descriptor)
        if _is_advisory_contention(error):
            return None, _result(
                "blocked",
                "PROJECT_CREATION_LOCKED",
                "another Agentic Folders writer holds the project creation lock",
                "Wait for the cooperative writer to close its lock handle before retrying.",
            )
        return None, _result(
            "blocked",
            "PROJECT_CREATION_ADVISORY_LOCK_UNAVAILABLE",
            "required nonblocking advisory lock acquisition failed",
            "Use a supported local runtime filesystem and advisory lock implementation.",
        )
    return _CreationLock(descriptor, lock_path), None


def _release_advisory_lock(lock: _CreationLock) -> OperationResult | None:
    unlock_failed = False
    try:
        _unlock_advisory_handle(lock.descriptor)
    except (NotImplementedError, OSError):
        unlock_failed = True
    try:
        os.close(lock.descriptor)
    except OSError:
        unlock_failed = True
    if unlock_failed:
        return _result(
            "failed",
            "PROJECT_CREATION_LOCK_RELEASE_FAILED",
            "persistent advisory project creation lock could not be released cleanly",
            "Inspect the cooperative writer process; never delete the persistent lock path.",
        )
    return None


def _merge_release_failure_evidence(
    operation_result: OperationResult | None,
    release_failure: OperationResult,
) -> dict[str, object]:
    """Combine safe operation and lock recovery evidence in stable key order."""
    merged: dict[str, object] = {}
    if operation_result is not None:
        for key in sorted(operation_result.evidence):
            merged[key] = operation_result.evidence[key]
    for key in sorted(release_failure.evidence):
        merged[key] = release_failure.evidence[key]
    merged["operationCode"] = (
        operation_result.code
        if operation_result is not None
        else "PROJECT_CREATION_INTERRUPTED"
    )
    return {key: merged[key] for key in sorted(merged)}


def apply_project_creation(
    plan: ProjectCreationPlan,
    registry_path: Path,
) -> OperationResult:
    """Apply a planned project creation transaction."""
    try:
        runtime_root = resolve_contained_path(plan.runtime_root, plan.runtime_root)
        lock_directory = resolve_contained_path(runtime_root, runtime_root / "locks")
        lock_directory.mkdir(parents=True, exist_ok=True)
        lock_directory = resolve_contained_path(runtime_root, lock_directory)
    except (OSError, RuntimeError, ValueError):
        return _result(
            "failed",
            "PROJECT_CREATION_LOCK_FAILED",
            "machine-local project creation lock could not be prepared",
            "Repair the local runtime mapping and retry with a new plan.",
        )

    creation_lock, acquisition_failure = _acquire_creation_lock(lock_directory)
    if acquisition_failure is not None:
        return acquisition_failure
    if creation_lock is None:
        return _result(
            "failed",
            "PROJECT_CREATION_LOCK_FAILED",
            "project creation lock acquisition returned no open handle",
            "Inspect the local runtime lock directory before retrying.",
        )

    operation_result: OperationResult | None = None
    release_failure: OperationResult | None = None
    try:
        operation_result = _apply_project_creation_locked(plan, registry_path)
    finally:
        release_failure = _release_advisory_lock(creation_lock)
    if release_failure is not None:
        evidence = _merge_release_failure_evidence(operation_result, release_failure)
        return _result(
            "failed",
            release_failure.code,
            release_failure.message,
            release_failure.recovery,
            evidence,
        )
    if operation_result is None:
        return _result(
            "failed",
            "PROJECT_CREATION_INTERRUPTED",
            "project creation ended without a structured result",
            "Inspect preserved Registry, staging, and prepared-root evidence before retrying.",
        )
    return operation_result
