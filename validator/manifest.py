from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .findings import Finding
from .paths import PathContractError, normalize_relative_path


_ROOT_FIELDS = {"version", "projects"}
_SHARED_PROJECT_FIELDS = {
    "id",
    "kind",
    "aliases",
    "workspaceContext",
    "domainContexts",
    "archivePath",
}
_CODE_FIELDS = _SHARED_PROJECT_FIELDS | {
    "repository",
    "cloneUrl",
    "localDirectory",
}
_NON_CODE_FIELDS = _SHARED_PROJECT_FIELDS | {"syncedPath"}
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")
_SCP_CLONE = re.compile(
    r"^(?P<user>[A-Za-z0-9._-]+)@(?P<host>[A-Za-z0-9.-]+):"
    r"(?P<owner>[A-Za-z0-9._-]+)/(?P<repository>[A-Za-z0-9._-]+)\.git$"
)


def _finding(code: str, path: str, message: str) -> Finding:
    return Finding(code=code, path=path, message=message)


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
            (
                scp_match.group("host"),
                scp_match.group("owner"),
                scp_match.group("repository"),
            )
        ).casefold()

    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"https", "ssh"}:
        return None
    if not parsed.hostname:
        return None
    if parsed.query or parsed.fragment or parsed.password is not None:
        return None
    if parsed.scheme == "https" and parsed.username is not None:
        return None
    if parsed.scheme == "ssh":
        if not parsed.username or not _IDENTIFIER.fullmatch(parsed.username):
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


def validate_manifest_data(
    data: object, source: str = "<memory>"
) -> list[Finding]:
    findings: list[Finding] = []
    if not isinstance(data, dict):
        return [
            _finding(
                "MANIFEST_ROOT_TYPE",
                source,
                "manifest root must be an object",
            )
        ]

    if set(data) != _ROOT_FIELDS:
        findings.append(
            _finding(
                "MANIFEST_ROOT_FIELDS",
                source,
                "manifest root must contain exactly version and projects",
            )
        )
    if type(data.get("version")) is not int or data.get("version") != 1:
        findings.append(
            _finding(
                "MANIFEST_VERSION",
                f"{source}.version",
                "manifest version must be integer 1",
            )
        )

    projects = data.get("projects")
    if not isinstance(projects, list) or not projects:
        findings.append(
            _finding(
                "MANIFEST_PROJECTS",
                f"{source}.projects",
                "projects must be a non-empty array",
            )
        )
        return sorted(findings)

    seen_ids: set[str] = set()
    seen_aliases: set[str] = set()
    seen_paths: set[str] = set()

    for index, project in enumerate(projects):
        project_path = f"{source}.projects[{index}]"
        if not isinstance(project, dict):
            findings.append(
                _finding(
                    "MANIFEST_PROJECT_TYPE",
                    project_path,
                    "project must be an object",
                )
            )
            continue

        kind = project.get("kind")
        expected_fields = (
            _CODE_FIELDS
            if kind == "code"
            else _NON_CODE_FIELDS if kind == "non-code" else None
        )
        if expected_fields is None:
            findings.append(
                _finding(
                    "MANIFEST_PROJECT_KIND",
                    f"{project_path}.kind",
                    "project kind must be code or non-code",
                )
            )
        elif set(project) != expected_fields:
            findings.append(
                _finding(
                    "MANIFEST_PROJECT_FIELDS",
                    project_path,
                    "project fields must exactly match its kind contract",
                )
            )

        project_id = project.get("id")
        if not isinstance(project_id, str) or not _IDENTIFIER.fullmatch(project_id):
            findings.append(
                _finding(
                    "MANIFEST_PROJECT_ID",
                    f"{project_path}.id",
                    "project id must be a portable identifier",
                )
            )
        else:
            canonical_id = project_id.casefold()
            if canonical_id in seen_ids:
                findings.append(
                    _finding(
                        "MANIFEST_DUPLICATE_ID",
                        f"{project_path}.id",
                        "project id must be unique without regard to case",
                    )
                )
            seen_ids.add(canonical_id)

        aliases = project.get("aliases")
        if not isinstance(aliases, list) or not aliases:
            findings.append(
                _finding(
                    "MANIFEST_ALIASES",
                    f"{project_path}.aliases",
                    "aliases must be a non-empty array of non-empty strings",
                )
            )
        else:
            for alias_index, alias in enumerate(aliases):
                alias_path = f"{project_path}.aliases[{alias_index}]"
                if not isinstance(alias, str) or not alias.strip():
                    findings.append(
                        _finding(
                            "MANIFEST_ALIAS",
                            alias_path,
                            "alias must be a non-empty string",
                        )
                    )
                    continue
                canonical_alias = alias.casefold()
                if canonical_alias in seen_aliases:
                    findings.append(
                        _finding(
                            "MANIFEST_DUPLICATE_ALIAS",
                            alias_path,
                            "alias must be globally unique without regard to case",
                        )
                    )
                seen_aliases.add(canonical_alias)

        path_values: list[tuple[str, object, bool]] = [
            ("workspaceContext", project.get("workspaceContext"), False)
        ]
        domain_contexts = project.get("domainContexts")
        if not isinstance(domain_contexts, list):
            findings.append(
                _finding(
                    "MANIFEST_DOMAIN_CONTEXTS",
                    f"{project_path}.domainContexts",
                    "domain contexts must be an array",
                )
            )
        else:
            path_values.extend(
                (f"domainContexts[{context_index}]", context, False)
                for context_index, context in enumerate(domain_contexts)
            )

        archive_path = project.get("archivePath")
        if archive_path is not None:
            path_values.append(("archivePath", archive_path, False))

        if kind == "code":
            path_values.append(("localDirectory", project.get("localDirectory"), True))
            repository = _canonical_repository(project.get("repository"))
            clone_repository = _canonical_clone_url(project.get("cloneUrl"))
            if repository is None:
                findings.append(
                    _finding(
                        "MANIFEST_REPOSITORY",
                        f"{project_path}.repository",
                        "repository must be a credential-free host/owner/name identity",
                    )
                )
            if clone_repository is None:
                findings.append(
                    _finding(
                        "MANIFEST_CLONE_URL",
                        f"{project_path}.cloneUrl",
                        "clone URL must be credential-free HTTPS or SSH ending in .git",
                    )
                )
            if (
                repository is not None
                and clone_repository is not None
                and repository != clone_repository
            ):
                findings.append(
                    _finding(
                        "MANIFEST_REPOSITORY_MISMATCH",
                        f"{project_path}.cloneUrl",
                        "clone URL must identify the declared repository",
                    )
                )
        elif kind == "non-code":
            path_values.append(("syncedPath", project.get("syncedPath"), False))

        for field, value, single_segment in path_values:
            value_path = f"{project_path}.{field}"
            try:
                canonical_path = normalize_relative_path(value).casefold()
                if single_segment and "/" in canonical_path:
                    raise PathContractError(
                        "local directory must contain one path segment"
                    )
            except (PathContractError, TypeError):
                findings.append(
                    _finding(
                        "MANIFEST_PATH",
                        value_path,
                        "path must be a safe portable relative path",
                    )
                )
                continue
            if canonical_path in seen_paths:
                findings.append(
                    _finding(
                        "MANIFEST_DUPLICATE_PATH",
                        value_path,
                        "canonical paths must be globally unique",
                    )
                )
            seen_paths.add(canonical_path)

    return sorted(findings)


def validate_manifest_file(path: Path) -> list[Finding]:
    source = path.as_posix()
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return [
            _finding(
                "MANIFEST_ENCODING",
                source,
                "manifest must be valid UTF-8",
            )
        ]
    except OSError:
        return [
            _finding(
                "MANIFEST_IO",
                source,
                "manifest could not be read",
            )
        ]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [
            _finding(
                "MANIFEST_JSON",
                source,
                "manifest must contain valid JSON",
            )
        ]
    return validate_manifest_data(data, source)
