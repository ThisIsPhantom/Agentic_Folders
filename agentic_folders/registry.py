"""Strict immutable Registry records with V1 compatibility."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path
from typing import Collection, Mapping
from urllib.parse import urlsplit

from .jsonio import JsonDocumentError, loads_strict_json
from .locks import (
    LockContendedError,
    LockReleaseError,
    LockSecurityError,
    LockUnavailableError,
    acquire_machine_lock,
)
from .models import (
    IntegrationMode,
    Issue,
    OperationResult,
    ProjectKind,
    ProjectStatus,
    canonical_lookup_key,
    canonical_project_id,
)


_ROOT_FIELDS = {"version", "projects"}
_V1_SHARED_FIELDS = {
    "id", "kind", "aliases", "workspaceContext", "domainContexts", "archivePath"
}
_V1_CODE_FIELDS = _V1_SHARED_FIELDS | {"repository", "cloneUrl", "localDirectory"}
_V1_NON_CODE_FIELDS = _V1_SHARED_FIELDS | {"syncedPath"}
_V2_SHARED_REQUIRED_FIELDS = {
    "id", "name", "kind", "aliases", "workspaceContext", "domainContexts", "status"
}
_V2_SHARED_OPTIONAL_FIELDS = {"archivePath", "dependsOn", "relatedTo"}
_V2_CODE_REMOTE_FIELDS = {
    "repository", "cloneUrl", "localDirectory", "defaultBranch", "integrationMode"
}
_V2_CODE_LOCAL_ONLY_FIELDS = {"localDirectory", "defaultBranch", "integrationMode"}
_V2_NON_CODE_FIELDS = {"syncedPath"}
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_V2_STABLE_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")
_SCP_CLONE = re.compile(
    r"^(?P<user>[A-Za-z0-9._-]+)@(?P<host>[A-Za-z0-9.-]+):"
    r"(?P<owner>[A-Za-z0-9._-]+)/(?P<repository>[A-Za-z0-9._-]+)\.git$"
)


@dataclass(frozen=True)
class ProjectRecord:
    id: str
    name: str
    kind: ProjectKind
    aliases: tuple[str, ...]
    workspace_context: str
    domain_contexts: tuple[str, ...]
    status: ProjectStatus
    archive_path: str | None
    repository: str | None = None
    clone_url: str | None = None
    local_directory: str | None = None
    default_branch: str | None = None
    integration_mode: IntegrationMode | None = None
    synced_path: str | None = None
    depends_on: tuple[str, ...] = ()
    related_to: tuple[str, ...] = ()


class RegistryError(ValueError):
    """Raised when a Registry cannot be safely parsed."""

    def __init__(self, issues: tuple[Issue, ...]) -> None:
        self.issues = issues
        super().__init__("registry validation failed")


@dataclass(frozen=True)
class Registry:
    source_version: int
    projects: tuple[ProjectRecord, ...]

    def by_id(self, project_id: str) -> ProjectRecord:
        lookup = project_id[8:] if project_id[:8].casefold() == "project:" else project_id
        for project in self.projects:
            if project.id.casefold() == lookup.casefold():
                return project
        raise RegistryError(
            (Issue("REGISTRY_PROJECT_NOT_FOUND", "registry", "project was not found"),)
        )


def _issue(code: str, path: str, message: str) -> Issue:
    return Issue(code=code, path=path, message=message)


def _safe_source_label(value: object, default: str = "registry") -> str:
    if isinstance(value, str):
        if re.fullmatch(r"<[A-Za-z0-9_.-]+>", value):
            return value
        leaf = value.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if re.fullmatch(r"[A-Za-z0-9_.-]+", leaf):
            return leaf
    return default


def _normalize_relative_path(value: str) -> str:
    """Load the legacy path contract lazily to avoid a validator import cycle."""
    from validator.paths import normalize_relative_path

    return normalize_relative_path(value)


def _code(version: int | None, suffix: str) -> str:
    return f"{'MANIFEST' if version == 1 else 'REGISTRY'}_{suffix}"


def _canonical_repository(value: object) -> str | None:
    if not isinstance(value, str) or value != value.strip():
        return None
    parts = value.split("/")
    if len(parts) != 3:
        return None
    host, owner, repository = parts
    if not _HOST.fullmatch(host):
        return None
    if not _IDENTIFIER.fullmatch(owner) or not _IDENTIFIER.fullmatch(repository):
        return None
    if repository.casefold().endswith(".git"):
        return None
    return "/".join(parts).casefold()


def _canonical_clone_url(value: object) -> str | None:
    if not isinstance(value, str) or value != value.strip():
        return None
    if any(character.isspace() for character in value):
        return None
    scp_match = _SCP_CLONE.fullmatch(value)
    if scp_match:
        return "/".join(
            (scp_match.group("host"), scp_match.group("owner"), scp_match.group("repository"))
        ).casefold()
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"https", "ssh"} or not parsed.hostname:
        return None
    if parsed.query or parsed.fragment or parsed.password is not None:
        return None
    if parsed.scheme == "https" and parsed.username is not None:
        return None
    if parsed.scheme == "ssh" and (
        not parsed.username or not _IDENTIFIER.fullmatch(parsed.username)
    ):
        return None
    if not parsed.path.startswith("/") or parsed.path.startswith("//"):
        return None
    path_parts = parsed.path[1:].split("/")
    if len(path_parts) != 2 or not path_parts[1].endswith(".git"):
        return None
    owner, repository_with_suffix = path_parts
    repository = repository_with_suffix[:-4]
    if not _HOST.fullmatch(parsed.hostname):
        return None
    if not _IDENTIFIER.fullmatch(owner) or not _IDENTIFIER.fullmatch(repository):
        return None
    return f"{parsed.hostname}/{owner}/{repository}".casefold()


def _project_lookup_keys(project: ProjectRecord) -> tuple[str, ...]:
    values = (project.id, project.name, *project.aliases)
    if project.repository is not None:
        values += (project.repository,)
    return tuple(
        key for value in values if (key := canonical_lookup_key(value))
    )


def _lookup_owner_index(registry: Registry) -> dict[str, ProjectRecord]:
    owners: dict[str, ProjectRecord] = {}
    for project in registry.projects:
        for key in _project_lookup_keys(project):
            owner = owners.get(key)
            if owner is not None and owner.id.casefold() != project.id.casefold():
                raise RegistryError((
                    _issue(
                        "REGISTRY_DUPLICATE_LOOKUP",
                        "registry.projects",
                        "one lookup key cannot belong to multiple projects",
                    ),
                ))
            owners[key] = project
    return owners


def _valid_git_ref(value: object) -> bool:
    if not isinstance(value, str) or not value or value == "@":
        return False
    if value.startswith((".", "-", "/")) or value.endswith(("/", ".")):
        return False
    if ".." in value or "@{" in value or "//" in value:
        return False
    if any(
        character.isspace()
        or unicodedata.category(character) == "Cc"
        or character in {"~", "^", ":", "?", "*", "[", "\\"}
        for character in value
    ):
        return False
    return all(
        component
        and not component.startswith(".")
        and not component.endswith((".", ".lock"))
        for component in value.split("/")
    )


def _validate_path(
    findings: list[Issue], *, code: str, path: str, value: object,
    seen_paths: set[str], single_segment: bool = False,
) -> str | None:
    try:
        canonical_path = _normalize_relative_path(value).casefold()
        if single_segment and "/" in canonical_path:
            raise ValueError("local directory must contain one path segment")
    except (ValueError, TypeError):
        findings.append(_issue(code, path, "path must be a safe portable relative path"))
        return None
    if canonical_path in seen_paths:
        findings.append(_issue(
            code.replace("_PATH", "_DUPLICATE_PATH"), path,
            "canonical paths must be globally unique",
        ))
    seen_paths.add(canonical_path)
    return canonical_path


def _has_expected_fields(project: dict[object, object], version: int, kind: object, status: object) -> bool:
    if version == 1:
        expected = _V1_CODE_FIELDS if kind == "code" else _V1_NON_CODE_FIELDS if kind == "non-code" else None
        return expected is not None and set(project) == expected
    if kind == "code":
        if status == "local-only":
            required = _V2_CODE_LOCAL_ONLY_FIELDS
            allowed = _V2_SHARED_REQUIRED_FIELDS | _V2_SHARED_OPTIONAL_FIELDS | required | {"repository", "cloneUrl"}
            return (
                _V2_SHARED_REQUIRED_FIELDS <= set(project)
                and required <= set(project)
                and set(project) <= allowed
                and (("repository" in project) == ("cloneUrl" in project))
            )
        specific = _V2_CODE_REMOTE_FIELDS
    elif kind == "non-code":
        specific = _V2_NON_CODE_FIELDS
    else:
        return False
    allowed = _V2_SHARED_REQUIRED_FIELDS | _V2_SHARED_OPTIONAL_FIELDS | specific
    return _V2_SHARED_REQUIRED_FIELDS <= set(project) and specific <= set(project) and set(project) <= allowed


def validate_registry_data(data: object, source: str = "<memory>") -> tuple[Issue, ...]:
    source = _safe_source_label(source)
    if not isinstance(data, dict):
        return (_issue("REGISTRY_ROOT_TYPE", source, "registry root must be an object"),)
    version_value = data.get("version")
    version = version_value if type(version_value) is int and version_value in {1, 2} else None
    code_version = version if version is not None else 1
    findings: list[Issue] = []
    if set(data) != _ROOT_FIELDS:
        findings.append(_issue(
            _code(code_version, "ROOT_FIELDS"), source,
            "registry root must contain exactly version and projects",
        ))
    if version is None:
        findings.append(_issue(
            _code(code_version, "VERSION"), f"{source}.version",
            "registry version must be integer 1 or 2",
        ))
    projects = data.get("projects")
    if not isinstance(projects, list) or not projects:
        findings.append(_issue(
            _code(code_version, "PROJECTS"), f"{source}.projects",
            "projects must be a non-empty array",
        ))
        return tuple(sorted(findings))
    if version is None:
        return tuple(sorted(findings))

    seen_ids: set[str] = set()
    seen_aliases: set[str] = set()
    seen_lookup_owners: dict[str, str] = {}
    lookup_owners: dict[str, str] = {}
    reported_lookup_collisions: set[tuple[str, str]] = set()
    seen_paths: set[str] = set()
    seen_repositories: set[str] = set()
    seen_directories: set[str] = set()
    seen_synced_paths: set[str] = set()
    relations: list[tuple[str, str, tuple[str, ...], str]] = []
    for index, raw_project in enumerate(projects):
        project_path = f"{source}.projects[{index}]"
        if not isinstance(raw_project, dict):
            findings.append(_issue(_code(version, "PROJECT_TYPE"), project_path, "project must be an object"))
            continue
        project: dict[object, object] = raw_project
        kind = project.get("kind")
        status = project.get("status") if version == 2 else "active"
        if kind not in {"code", "non-code"}:
            findings.append(_issue(_code(version, "PROJECT_KIND"), f"{project_path}.kind", "project kind must be code or non-code"))
        if version == 2 and status not in {item.value for item in ProjectStatus}:
            findings.append(_issue(_code(version, "PROJECT_STATUS"), f"{project_path}.status", "project status must be active, paused, archived, or local-only"))
        if version == 2 and kind == "non-code" and status == "local-only":
            findings.append(_issue(_code(version, "PROJECT_STATUS"), f"{project_path}.status", "local-only status is only valid for code projects"))
        if not _has_expected_fields(project, version, kind, status):
            findings.append(_issue(_code(version, "PROJECT_FIELDS"), project_path, "project fields must exactly match its kind contract"))

        project_id = project.get("id")
        if version == 1:
            valid_id = isinstance(project_id, str) and _IDENTIFIER.fullmatch(project_id)
        else:
            try:
                valid_id = (
                    isinstance(project_id, str)
                    and canonical_project_id(project_id) == project_id
                    and _V2_STABLE_ID.fullmatch(project_id) is not None
                )
            except ValueError:
                valid_id = False
        canonical_id = project_id.casefold() if valid_id else None
        if not valid_id:
            findings.append(_issue(_code(version, "PROJECT_ID"), f"{project_path}.id", "project id must be a portable identifier"))
        elif canonical_id in seen_ids:
            findings.append(_issue(_code(version, "DUPLICATE_ID"), f"{project_path}.id", "project id must be unique without regard to case"))
        if canonical_id is not None:
            seen_ids.add(canonical_id)

        if version == 2:
            name = project.get("name")
            if not isinstance(name, str) or not canonical_lookup_key(name):
                findings.append(_issue(_code(version, "PROJECT_NAME"), f"{project_path}.name", "project name must be a non-empty string"))
            else:
                name_key = canonical_lookup_key(name)
                owner = seen_lookup_owners.get(name_key)
                if owner is not None and owner != canonical_id:
                    findings.append(_issue(_code(version, "DUPLICATE_LOOKUP_KEY"), f"{project_path}.name", "project names and aliases must resolve uniquely"))
                elif canonical_id is not None:
                    seen_lookup_owners[name_key] = canonical_id
        aliases = project.get("aliases")
        if not isinstance(aliases, list) or not aliases:
            findings.append(_issue(_code(version, "ALIASES"), f"{project_path}.aliases", "aliases must be a non-empty array of non-empty strings"))
        else:
            for alias_index, alias in enumerate(aliases):
                alias_path = f"{project_path}.aliases[{alias_index}]"
                if (
                    not isinstance(alias, str)
                    or not alias.strip()
                    or (version == 2 and not canonical_lookup_key(alias))
                ):
                    findings.append(_issue(_code(version, "ALIAS"), alias_path, "alias must be a non-empty string"))
                    continue
                canonical_alias = alias.casefold() if version == 1 else canonical_lookup_key(alias)
                if canonical_alias in seen_aliases:
                    findings.append(_issue(_code(version, "DUPLICATE_ALIAS"), alias_path, "alias must be globally unique without regard to case"))
                seen_aliases.add(canonical_alias)
                if version == 2:
                    owner = seen_lookup_owners.get(canonical_alias)
                    if owner is not None and owner != canonical_id:
                        findings.append(_issue(_code(version, "DUPLICATE_LOOKUP_KEY"), alias_path, "project names and aliases must resolve uniquely"))
                    elif canonical_id is not None:
                        seen_lookup_owners[canonical_alias] = canonical_id

        _validate_path(findings, code=_code(version, "PATH"), path=f"{project_path}.workspaceContext", value=project.get("workspaceContext"), seen_paths=seen_paths)
        domain_contexts = project.get("domainContexts")
        if not isinstance(domain_contexts, list):
            findings.append(_issue(_code(version, "DOMAIN_CONTEXTS"), f"{project_path}.domainContexts", "domain contexts must be an array"))
        else:
            for context_index, context in enumerate(domain_contexts):
                _validate_path(findings, code=_code(version, "PATH"), path=f"{project_path}.domainContexts[{context_index}]", value=context, seen_paths=seen_paths)
        if project.get("archivePath") is not None:
            _validate_path(findings, code=_code(version, "PATH"), path=f"{project_path}.archivePath", value=project.get("archivePath"), seen_paths=seen_paths)

        if kind == "code":
            directory = _validate_path(findings, code=_code(version, "PATH"), path=f"{project_path}.localDirectory", value=project.get("localDirectory"), seen_paths=seen_paths, single_segment=True)
            if directory is not None:
                if directory in seen_directories:
                    findings.append(_issue(_code(version, "DUPLICATE_LOCAL_DIRECTORY"), f"{project_path}.localDirectory", "local directories must be globally unique"))
                seen_directories.add(directory)
            has_remote_identity = "repository" in project and "cloneUrl" in project
            if version == 1 or status != "local-only" or has_remote_identity:
                repository = _canonical_repository(project.get("repository"))
                clone_repository = _canonical_clone_url(project.get("cloneUrl"))
                if repository is None:
                    findings.append(_issue(_code(version, "REPOSITORY"), f"{project_path}.repository", "repository must be a credential-free host/owner/name identity"))
                if clone_repository is None:
                    findings.append(_issue(_code(version, "CLONE_URL"), f"{project_path}.cloneUrl", "clone URL must be credential-free HTTPS or SSH ending in .git"))
                if repository is not None:
                    if repository in seen_repositories:
                        findings.append(_issue(_code(version, "DUPLICATE_REPOSITORY"), f"{project_path}.repository", "repositories must be globally unique"))
                    seen_repositories.add(repository)
                if repository is not None and clone_repository is not None and repository != clone_repository:
                    findings.append(_issue(_code(version, "REPOSITORY_MISMATCH"), f"{project_path}.cloneUrl", "clone URL must identify the declared repository"))
            if version == 2:
                if not _valid_git_ref(project.get("defaultBranch")):
                    findings.append(_issue(_code(version, "DEFAULT_BRANCH"), f"{project_path}.defaultBranch", "default branch must be a safe Git reference name"))
                if project.get("integrationMode") not in {item.value for item in IntegrationMode}:
                    findings.append(_issue(_code(version, "INTEGRATION_MODE"), f"{project_path}.integrationMode", "integration mode must be pull_request or direct_merge"))
        elif kind == "non-code":
            synced_path = _validate_path(findings, code=_code(version, "PATH"), path=f"{project_path}.syncedPath", value=project.get("syncedPath"), seen_paths=seen_paths)
            if synced_path is not None:
                if synced_path in seen_synced_paths:
                    findings.append(_issue(_code(version, "DUPLICATE_SYNCED_PATH"), f"{project_path}.syncedPath", "synchronized paths must be globally unique"))
                seen_synced_paths.add(synced_path)

        if version == 2 and canonical_id is not None:
            lookup_values: list[object] = [project_id, project.get("name")]
            if isinstance(aliases, list):
                lookup_values.extend(aliases)
            canonical_repository = _canonical_repository(project.get("repository"))
            if canonical_repository is not None:
                lookup_values.append(canonical_repository)
            for lookup_value in lookup_values:
                if not isinstance(lookup_value, str):
                    continue
                lookup_key = canonical_lookup_key(lookup_value)
                if not lookup_key:
                    continue
                owner = lookup_owners.get(lookup_key)
                if owner is not None and owner != canonical_id:
                    collision = (lookup_key, canonical_id)
                    if collision not in reported_lookup_collisions:
                        findings.append(_issue(
                            "REGISTRY_DUPLICATE_LOOKUP",
                            project_path,
                            "one lookup key cannot belong to multiple projects",
                        ))
                        reported_lookup_collisions.add(collision)
                else:
                    lookup_owners[lookup_key] = canonical_id

        if version == 2 and isinstance(project_id, str):
            for relation_field in ("dependsOn", "relatedTo"):
                values = project.get(relation_field, [])
                relation_path = f"{project_path}.{relation_field}"
                if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
                    findings.append(_issue(_code(version, "RELATION"), relation_path, "project relations must be arrays of project IDs"))
                    continue
                relations.append((project_id, relation_field, tuple(values), relation_path))
    if version == 2:
        _validate_relations(findings, relations, seen_ids)
    return tuple(sorted(findings))


def _validate_relations(findings: list[Issue], relations: list[tuple[str, str, tuple[str, ...], str]], known_ids: set[str]) -> None:
    dependencies: dict[str, set[str]] = {}
    for project_id, relation_field, values, relation_path in relations:
        project_key = project_id.casefold()
        targets: set[str] = set()
        for index, value in enumerate(values):
            target_path = f"{relation_path}[{index}]"
            try:
                target = canonical_project_id(value)
            except ValueError:
                target = ""
            if not target or target != value:
                findings.append(_issue("REGISTRY_RELATION", target_path, "relation must use an exact lowercase kebab-case project ID"))
            elif target not in known_ids:
                findings.append(_issue("REGISTRY_RELATION", target_path, "relation must reference an existing project ID"))
            elif target == project_key:
                findings.append(_issue("REGISTRY_RELATION", target_path, "project relations cannot reference themselves"))
            else:
                targets.add(target)
        if relation_field == "dependsOn":
            dependencies[project_key] = targets

    states: dict[str, int] = {}

    def has_cycle(project_id: str) -> bool:
        state = states.get(project_id, 0)
        if state == 1:
            return True
        if state == 2:
            return False
        states[project_id] = 1
        for target in sorted(dependencies.get(project_id, ())):
            if has_cycle(target):
                return True
        states[project_id] = 2
        return False

    if any(has_cycle(project_id) for project_id in sorted(known_ids)):
        findings.append(_issue("REGISTRY_DEPENDENCY_CYCLE", "registry.projects", "project dependencies must be acyclic"))


def parse_registry_data(data: object, source: str = "<memory>") -> Registry:
    issues = validate_registry_data(data, source)
    if issues:
        raise RegistryError(issues)
    assert isinstance(data, dict)
    version = data["version"]
    assert type(version) is int
    raw_projects = data["projects"]
    assert isinstance(raw_projects, list)
    projects: list[ProjectRecord] = []
    for raw_project in raw_projects:
        assert isinstance(raw_project, dict)
        kind = ProjectKind(raw_project["kind"])
        projects.append(ProjectRecord(
            id=raw_project["id"],
            name=raw_project["id"] if version == 1 else raw_project["name"],
            kind=kind,
            aliases=tuple(raw_project["aliases"]),
            workspace_context=_normalize_relative_path(raw_project["workspaceContext"]),
            domain_contexts=tuple(_normalize_relative_path(value) for value in raw_project["domainContexts"]),
            status=ProjectStatus.ACTIVE if version == 1 else ProjectStatus(raw_project["status"]),
            archive_path=_normalize_relative_path(raw_project["archivePath"]) if raw_project.get("archivePath") is not None else None,
            repository=raw_project.get("repository"),
            clone_url=raw_project.get("cloneUrl"),
            local_directory=raw_project.get("localDirectory"),
            default_branch=raw_project.get("defaultBranch"),
            integration_mode=(IntegrationMode(raw_project["integrationMode"]) if version == 2 and kind is ProjectKind.CODE else IntegrationMode.PULL_REQUEST if kind is ProjectKind.CODE else None),
            synced_path=_normalize_relative_path(raw_project["syncedPath"]) if kind is ProjectKind.NON_CODE else None,
            depends_on=tuple(raw_project.get("dependsOn", ())),
            related_to=tuple(raw_project.get("relatedTo", ())),
        ))
    return Registry(source_version=version, projects=tuple(projects))


def load_registry(path: Path) -> Registry:
    source = _safe_source_label(path.name)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise RegistryError((Issue("REGISTRY_ENCODING", source, "registry must be valid UTF-8"),)) from None
    except OSError:
        raise RegistryError((Issue("REGISTRY_IO", source, "registry could not be read"),)) from None
    try:
        data = loads_strict_json(text)
    except JsonDocumentError:
        raise RegistryError((Issue("REGISTRY_JSON", source, "registry must contain valid JSON"),)) from None
    return parse_registry_data(data, source)


def resolve_exact(registry: Registry, value: str) -> ProjectRecord | None:
    """Resolve one exact canonical ID, name, alias, or repository identity."""
    key = canonical_lookup_key(value)
    if not key:
        return None
    return _lookup_owner_index(registry).get(key)


def _resolved_path_key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _is_equal_or_below(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def resolve_non_code_path(
    registry: Registry,
    *,
    sync_root: Path,
    current_path: Path,
) -> ProjectRecord | None:
    """Resolve the longest containing non-code project by canonical real path."""
    resolved_root = sync_root.resolve()
    resolved_current = current_path.resolve()
    if not _is_equal_or_below(resolved_current, resolved_root):
        return None

    matches: list[tuple[int, str, ProjectRecord]] = []
    for project in registry.projects:
        if project.kind is not ProjectKind.NON_CODE or project.synced_path is None:
            continue
        project_path = (resolved_root / project.synced_path).resolve()
        if not _is_equal_or_below(project_path, resolved_root):
            continue
        if _is_equal_or_below(resolved_current, project_path):
            matches.append((len(project_path.parts), _resolved_path_key(project_path), project))
    if not matches:
        return None

    longest = max(length for length, _, _ in matches)
    owners = [item for item in matches if item[0] == longest]
    canonical_paths = {path_key for _, path_key, _ in owners}
    if len(owners) > 1 and len(canonical_paths) == 1:
        raise RegistryError((
            _issue(
                "AMBIGUOUS_PROJECT",
                "registry.projects",
                "multiple non-code projects resolve to the same path",
            ),
        ))
    if len(owners) > 1:
        raise RegistryError((
            _issue(
                "AMBIGUOUS_PROJECT",
                "registry.projects",
                "multiple non-code projects contain the current path",
            ),
        ))
    return owners[0][2]


def project_relation_ids(
    registry: Registry,
    project_id: str,
    relevant_ids: Collection[str],
) -> tuple[str, ...]:
    """Return only task-relevant declared dependencies and symmetric relations."""
    project = registry.by_id(project_id)
    relevant = {
        value.casefold()
        for value in relevant_ids
        if isinstance(value, str)
    }
    declared = {value.casefold() for value in project.depends_on}
    declared.update(value.casefold() for value in project.related_to)
    project_key = project.id.casefold()
    for other in registry.projects:
        if project_key in {value.casefold() for value in other.related_to}:
            declared.add(other.id.casefold())
    by_key = {item.id.casefold(): item.id for item in registry.projects}
    return tuple(
        by_key[key]
        for key in sorted(declared & relevant)
        if key in by_key
    )


def propose_v2_data(
    registry: Registry,
    *,
    default_branches: Mapping[str, str],
    default_integration_mode: IntegrationMode = IntegrationMode.PULL_REQUEST,
) -> dict[str, object]:
    """Build and validate an additive V2 representation of a V1 Registry."""
    if registry.source_version != 1:
        raise RegistryError((
            _issue(
                "MIGRATION_SOURCE_NOT_V1",
                "registry.version",
                "only a version 1 registry can be migrated",
            ),
        ))
    if not isinstance(default_integration_mode, IntegrationMode):
        raise RegistryError((
            _issue(
                "REGISTRY_INTEGRATION_MODE",
                "registry.projects",
                "integration mode must be pull_request or direct_merge",
            ),
        ))

    projects: list[dict[str, object]] = []
    for project in registry.projects:
        migrated: dict[str, object] = {
            "id": project.id,
            "name": project.id,
            "kind": project.kind.value,
            "aliases": list(project.aliases),
            "workspaceContext": project.workspace_context,
            "domainContexts": list(project.domain_contexts),
            "status": ProjectStatus.ACTIVE.value,
            "archivePath": project.archive_path,
            "dependsOn": [],
            "relatedTo": [],
        }
        if project.kind is ProjectKind.CODE:
            if project.id not in default_branches:
                raise RegistryError((
                    _issue(
                        "MIGRATION_DEFAULT_BRANCH_REQUIRED",
                        "registry.projects",
                        "every code project requires an explicit default branch mapping",
                    ),
                ))
            migrated.update({
                "repository": project.repository,
                "cloneUrl": project.clone_url,
                "localDirectory": project.local_directory,
                "defaultBranch": default_branches[project.id],
                "integrationMode": default_integration_mode.value,
            })
        else:
            migrated["syncedPath"] = project.synced_path
        projects.append(migrated)

    candidate: dict[str, object] = {"version": 2, "projects": projects}
    issues = validate_registry_data(candidate)
    if issues:
        raise RegistryError(issues)
    return candidate


def _operation_result(
    status: str,
    code: str,
    message: str,
    recovery: str,
    evidence: Mapping[str, object] | None = None,
) -> OperationResult:
    return OperationResult(status, code, message, evidence or {}, recovery)


def write_migration_candidate(
    source: Path,
    destination: Path,
    *,
    default_branches: Mapping[str, str],
) -> OperationResult:
    """Write a separate V2 candidate without modifying or replacing V1."""
    if destination.exists():
        return _operation_result(
            "blocked",
            "MIGRATION_DESTINATION_EXISTS",
            "migration destination already exists",
            "Choose a new destination or explicitly preserve and remove the existing file.",
        )
    try:
        registry = load_registry(source)
    except RegistryError as error:
        return _operation_result(
            "blocked",
            "MIGRATION_SOURCE_INVALID",
            "migration source is not a valid registry",
            "Validate and repair the source Registry before retrying.",
            {"issueCodes": tuple(sorted({issue.code for issue in error.issues}))},
        )
    try:
        candidate = propose_v2_data(
            registry,
            default_branches=default_branches,
        )
    except RegistryError as error:
        issue_codes = tuple(sorted({issue.code for issue in error.issues}))
        code_required = "MIGRATION_DEFAULT_BRANCH_REQUIRED" in issue_codes
        code = (
            "MIGRATION_DEFAULT_BRANCH_REQUIRED"
            if code_required
            else "MIGRATION_CANDIDATE_INVALID"
        )
        return _operation_result(
            "blocked",
            code,
            "migration candidate could not be generated",
            (
                "Supply an explicit verified default branch for every code project."
                if code_required
                else "Correct the reported Registry issues before retrying."
            ),
            {"issueCodes": issue_codes},
        )

    content = json.dumps(candidate, ensure_ascii=False, indent=2) + "\n"
    try:
        with destination.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        return _operation_result(
            "blocked",
            "MIGRATION_DESTINATION_EXISTS",
            "migration destination already exists",
            "Choose a new destination or explicitly preserve and remove the existing file.",
        )
    except OSError:
        return _operation_result(
            "failed",
            "MIGRATION_WRITE_FAILED",
            "migration candidate could not be written",
            "Inspect the destination and filesystem permissions before retrying.",
        )
    return _operation_result(
        "completed",
        "MIGRATION_CANDIDATE_WRITTEN",
        "migration candidate was written without modifying the source",
        "Validate and review the candidate before any explicit promotion.",
        {"sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()},
    )


def _parse_registry_bytes(content: bytes, source: str) -> Registry:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise RegistryError((
            _issue("REGISTRY_ENCODING", source, "registry must be valid UTF-8"),
        )) from None
    try:
        data = loads_strict_json(text)
    except JsonDocumentError:
        raise RegistryError((
            _issue("REGISTRY_JSON", source, "registry must contain valid JSON"),
        )) from None
    return parse_registry_data(data, source)


def _remove_staged_file(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _validate_migration_candidate_equivalence(
    canonical_bytes: bytes,
    candidate_bytes: bytes,
) -> tuple[Issue, ...]:
    """Require a V2 candidate to be an exact conservative extension of V1."""
    canonical_data = loads_strict_json(canonical_bytes)
    candidate_data = loads_strict_json(candidate_bytes)
    assert isinstance(canonical_data, dict)
    assert isinstance(candidate_data, dict)
    canonical_projects = canonical_data["projects"]
    candidate_projects = candidate_data["projects"]
    assert isinstance(canonical_projects, list)
    assert isinstance(candidate_projects, list)

    mismatch = (_issue(
        "MIGRATION_CANDIDATE_MISMATCH",
        "<candidate>.projects",
        "migration candidate must be an exact conservative extension of version 1",
    ),)
    if len(canonical_projects) != len(candidate_projects):
        return mismatch
    canonical_by_id = {
        project["id"]: project
        for project in canonical_projects
        if isinstance(project, dict)
    }
    candidate_by_id = {
        project["id"]: project
        for project in candidate_projects
        if isinstance(project, dict)
    }
    if set(canonical_by_id) != set(candidate_by_id):
        return mismatch

    shared_fields = (
        "id",
        "kind",
        "aliases",
        "workspaceContext",
        "domainContexts",
        "archivePath",
    )
    for project_id in sorted(canonical_by_id):
        source = canonical_by_id[project_id]
        proposed = candidate_by_id[project_id]
        if any(
            field not in proposed or proposed[field] != source[field]
            for field in shared_fields
        ):
            return mismatch
        if (
            proposed.get("name") != source["id"]
            or proposed.get("status") != ProjectStatus.ACTIVE.value
            or proposed.get("dependsOn") != []
            or proposed.get("relatedTo") != []
        ):
            return mismatch
        if source["kind"] == ProjectKind.CODE.value:
            if any(
                proposed.get(field) != source.get(field)
                for field in ("repository", "cloneUrl", "localDirectory")
            ):
                return mismatch
            if (
                not _valid_git_ref(proposed.get("defaultBranch"))
                or proposed.get("integrationMode")
                != IntegrationMode.PULL_REQUEST.value
            ):
                return mismatch
        elif proposed.get("syncedPath") != source.get("syncedPath"):
            return mismatch
    return ()


def _migration_candidate_mismatch_result() -> OperationResult:
    return _operation_result(
        "blocked",
        "MIGRATION_CANDIDATE_MISMATCH",
        "migration candidate is not an exact conservative extension of version 1",
        "Regenerate the candidate from the unchanged version 1 Registry and review it again.",
    )


def _registry_conflict_copy_exists(path: Path) -> bool:
    try:
        entries = tuple(os.scandir(path.parent))
    except OSError:
        return True
    stem = path.stem.casefold()
    suffix = path.suffix.casefold()
    exact = path.name.casefold()
    for entry in entries:
        lowered = entry.name.casefold()
        if lowered == exact or not lowered.startswith(stem) or not lowered.endswith(suffix):
            continue
        middle = lowered[len(stem):len(lowered) - len(suffix) if suffix else None]
        if (
            "conflict" in middle
            or re.fullmatch(r"\s*\([0-9]+\)", middle)
            or re.fullmatch(r"(?:\s+-\s+|[\s_-]+)copy(?:\s*\([0-9]+\))?", middle)
        ):
            return True
    return False


def _promote_registry_candidate_locked(
    canonical: Path,
    candidate: Path,
    backup_directory: Path,
    *,
    expected_canonical_sha256: str,
) -> OperationResult:
    """Validate, back up, and atomically promote a Registry V2 candidate."""
    if canonical.resolve() == candidate.resolve():
        return _operation_result(
            "blocked",
            "MIGRATION_PATH_CONFLICT",
            "canonical and candidate paths must be different",
            "Use a separate additive candidate file.",
        )
    if _registry_conflict_copy_exists(canonical) or _registry_conflict_copy_exists(candidate):
        return _operation_result(
            "blocked",
            "REGISTRY_CHANGED",
            "Registry conflict-copy state blocks promotion",
            "Preserve every copy, reconcile synchronized bytes, and review promotion again.",
        )
    try:
        canonical_bytes = canonical.read_bytes()
        candidate_bytes = candidate.read_bytes()
    except OSError:
        return _operation_result(
            "blocked",
            "MIGRATION_READ_FAILED",
            "canonical Registry or migration candidate could not be read",
            "Restore readable files and retry with the same reviewed fingerprint.",
        )

    canonical_sha256 = hashlib.sha256(canonical_bytes).hexdigest()
    candidate_sha256 = hashlib.sha256(candidate_bytes).hexdigest()
    if canonical_sha256 != expected_canonical_sha256:
        return _operation_result(
            "blocked",
            "REGISTRY_CHANGED",
            "canonical Registry no longer matches the reviewed fingerprint",
            "Re-read, revalidate, and review the current canonical Registry.",
            {"actualCanonicalSha256": canonical_sha256},
        )
    try:
        canonical_registry = _parse_registry_bytes(canonical_bytes, "<canonical>")
    except RegistryError as error:
        return _operation_result(
            "blocked",
            "MIGRATION_CANONICAL_INVALID",
            "canonical Registry is invalid",
            "Repair or restore the canonical Registry before promotion.",
            {"issueCodes": tuple(sorted({issue.code for issue in error.issues}))},
        )
    if canonical_registry.source_version != 1:
        return _operation_result(
            "blocked",
            "MIGRATION_CANONICAL_NOT_V1",
            "canonical Registry is not version 1",
            "Promote only from an exact validated version 1 Registry.",
        )
    try:
        candidate_registry = _parse_registry_bytes(candidate_bytes, "<candidate>")
    except RegistryError as error:
        return _operation_result(
            "blocked",
            "MIGRATION_CANDIDATE_INVALID",
            "migration candidate is invalid",
            "Regenerate and review a valid version 2 candidate.",
            {"issueCodes": tuple(sorted({issue.code for issue in error.issues}))},
        )
    if candidate_registry.source_version != 2:
        return _operation_result(
            "blocked",
            "MIGRATION_CANDIDATE_NOT_V2",
            "migration candidate is not version 2",
            "Generate and review an exact version 2 candidate.",
        )
    if _validate_migration_candidate_equivalence(
        canonical_bytes,
        candidate_bytes,
    ):
        return _migration_candidate_mismatch_result()

    try:
        pre_backup_canonical = canonical.read_bytes()
        pre_backup_candidate = candidate.read_bytes()
    except OSError:
        return _operation_result(
            "blocked",
            "MIGRATION_READ_FAILED",
            "canonical Registry or migration candidate could not be re-read",
            "Restore readable files and repeat validation before promotion.",
        )
    if (
        hashlib.sha256(pre_backup_canonical).hexdigest() != canonical_sha256
        or canonical_sha256 != expected_canonical_sha256
    ):
        return _operation_result(
            "blocked",
            "REGISTRY_CHANGED",
            "canonical Registry changed before backup",
            "Re-read, revalidate, and review the current canonical Registry.",
        )
    if hashlib.sha256(pre_backup_candidate).hexdigest() != candidate_sha256:
        return _operation_result(
            "blocked",
            "MIGRATION_CANDIDATE_CHANGED",
            "migration candidate changed before backup",
            "Re-read, revalidate, and review the migration candidate.",
        )
    try:
        pre_backup_canonical_registry = _parse_registry_bytes(
            pre_backup_canonical,
            "<canonical>",
        )
        pre_backup_candidate_registry = _parse_registry_bytes(
            pre_backup_candidate,
            "<candidate>",
        )
    except RegistryError:
        return _operation_result(
            "blocked",
            "MIGRATION_VALIDATION_CHANGED",
            "Registry validation changed before backup",
            "Re-read, revalidate, and review both Registry files.",
        )
    if (
        pre_backup_canonical_registry.source_version != 1
        or pre_backup_candidate_registry.source_version != 2
        or _validate_migration_candidate_equivalence(
            pre_backup_canonical,
            pre_backup_candidate,
        )
    ):
        return _migration_candidate_mismatch_result()

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_name = f"{canonical.stem}.v1.{timestamp}{canonical.suffix}.bak"
    try:
        backup_directory.mkdir(parents=True, exist_ok=True)
        backup_path = backup_directory / backup_name
        with backup_path.open("xb") as handle:
            handle.write(canonical_bytes)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        return _operation_result(
            "failed",
            "MIGRATION_BACKUP_FAILED",
            "byte-identical Registry backup could not be created",
            "Preserve both Registry files and repair the backup destination before retrying.",
        )

    staged_path: Path | None = None
    try:
        descriptor, staged_name = tempfile.mkstemp(
            prefix=f".{canonical.name}.",
            suffix=".migration",
            dir=canonical.parent,
        )
        staged_path = Path(staged_name)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(candidate_bytes)
            handle.flush()
            os.fsync(handle.fileno())

        current_canonical = canonical.read_bytes()
        current_candidate = candidate.read_bytes()
        if (
            hashlib.sha256(current_canonical).hexdigest() != canonical_sha256
            or canonical_sha256 != expected_canonical_sha256
        ):
            _remove_staged_file(staged_path)
            return _operation_result(
                "blocked",
                "REGISTRY_CHANGED",
                "canonical Registry changed during promotion preparation",
                "Re-read, revalidate, and review the current canonical Registry.",
            )
        if hashlib.sha256(current_candidate).hexdigest() != candidate_sha256:
            _remove_staged_file(staged_path)
            return _operation_result(
                "blocked",
                "MIGRATION_CANDIDATE_CHANGED",
                "migration candidate changed during promotion preparation",
                "Re-read, revalidate, and review the migration candidate.",
            )
        current_canonical_registry = _parse_registry_bytes(
            current_canonical,
            "<canonical>",
        )
        current_candidate_registry = _parse_registry_bytes(
            current_candidate,
            "<candidate>",
        )
        if current_canonical_registry.source_version != 1:
            _remove_staged_file(staged_path)
            return _operation_result(
                "blocked",
                "MIGRATION_CANONICAL_NOT_V1",
                "canonical Registry is no longer exact version 1",
                "Re-read, revalidate, and review the current canonical Registry.",
            )
        if current_candidate_registry.source_version != 2:
            _remove_staged_file(staged_path)
            return _operation_result(
                "blocked",
                "MIGRATION_CANDIDATE_NOT_V2",
                "migration candidate is no longer exact version 2",
                "Re-read, revalidate, and review the migration candidate.",
            )
        if _validate_migration_candidate_equivalence(
            current_canonical,
            current_candidate,
        ):
            _remove_staged_file(staged_path)
            return _migration_candidate_mismatch_result()
        os.replace(staged_path, canonical)
        promoted_bytes = canonical.read_bytes()
        promoted_registry = _parse_registry_bytes(promoted_bytes, "<canonical>")
        if promoted_bytes != candidate_bytes or promoted_registry.source_version != 2:
            return _operation_result(
                "failed",
                "MIGRATION_PROMOTION_VERIFICATION_FAILED",
                "promoted Registry bytes or identity could not be verified",
                "Preserve the canonical Registry, candidate, and backup for inspection.",
                {"backup": backup_name},
            )
    except (OSError, RegistryError):
        if staged_path is not None:
            _remove_staged_file(staged_path)
        return _operation_result(
            "failed",
            "MIGRATION_PROMOTION_FAILED",
            "atomic Registry promotion failed",
            "Preserve the canonical Registry, candidate, and backup for inspection and retry.",
            {"backup": backup_name},
        )

    return _operation_result(
        "completed",
        "MIGRATION_PROMOTED",
        "version 2 Registry candidate was promoted atomically",
        "Retain the byte-identical version 1 backup for reversible rollback.",
        {
            "backup": backup_name,
            "canonicalSha256Before": canonical_sha256,
            "canonicalSha256After": hashlib.sha256(candidate_bytes).hexdigest(),
        },
    )


def promote_registry_candidate(
    canonical: Path,
    candidate: Path,
    backup_directory: Path,
    *,
    expected_canonical_sha256: str,
) -> OperationResult:
    """Promote one candidate while holding a secure machine-local writer lock."""
    try:
        lock = acquire_machine_lock(canonical, namespace="registry-promotion")
    except LockContendedError:
        return _operation_result(
            "blocked",
            "REGISTRY_PROMOTION_LOCKED",
            "another local Registry promotion holds the cooperative lock",
            "Wait for that writer to finish, then re-read and review current Registry bytes.",
        )
    except LockSecurityError:
        return _operation_result(
            "failed",
            "REGISTRY_PROMOTION_LOCK_FAILED",
            "machine-local Registry promotion lock failed security validation",
            "Repair the owner-only local lock area without changing Registry files.",
        )
    except LockUnavailableError:
        return _operation_result(
            "blocked",
            "REGISTRY_PROMOTION_LOCK_UNAVAILABLE",
            "required secure cooperative Registry locks are unavailable",
            "Use a supported owner-only local filesystem and advisory-lock runtime.",
        )

    result: OperationResult | None = None
    released = False
    try:
        result = _promote_registry_candidate_locked(
            canonical,
            candidate,
            backup_directory,
            expected_canonical_sha256=expected_canonical_sha256,
        )
    finally:
        try:
            lock.release()
            released = True
        except LockReleaseError:
            released = False
    if not released:
        return _operation_result(
            "failed",
            "REGISTRY_PROMOTION_LOCK_RELEASE_FAILED",
            "Registry promotion lock did not release cleanly",
            "Inspect the local writer process and preserve every Registry and backup file.",
            {"operationCode": result.code if result is not None else "PROMOTION_INTERRUPTED"},
        )
    if result is None:
        return _operation_result(
            "failed",
            "MIGRATION_PROMOTION_FAILED",
            "Registry promotion ended without a structured result",
            "Preserve the canonical Registry, candidate, and backup for inspection.",
        )
    return result
