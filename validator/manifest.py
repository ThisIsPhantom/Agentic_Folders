from __future__ import annotations

from collections import Counter
import copy
from pathlib import Path
import re

from agentic_folders.jsonio import JsonDocumentError, loads_strict_json
from agentic_folders.models import Issue
from agentic_folders.policy import validate_machine_data, validate_policy_data
from agentic_folders.registry import validate_registry_data

from .findings import Finding


_LEGACY_ISSUE_CODES = {
    f"REGISTRY_{suffix}": f"MANIFEST_{suffix}"
    for suffix in (
        "ROOT_TYPE",
        "ROOT_FIELDS",
        "VERSION",
        "PROJECTS",
        "PROJECT_TYPE",
        "PROJECT_KIND",
        "PROJECT_FIELDS",
        "PROJECT_ID",
        "DUPLICATE_ID",
        "ALIASES",
        "ALIAS",
        "DUPLICATE_ALIAS",
        "DOMAIN_CONTEXTS",
        "PATH",
        "DUPLICATE_PATH",
        "REPOSITORY",
        "CLONE_URL",
        "REPOSITORY_MISMATCH",
    )
}
_SAFE_SOURCE = re.compile(r"^[A-Za-z0-9._/-]{1,256}$")
_TEMPLATE_VARIABLE = re.compile(r"<([A-Z][A-Z0-9_]*)>")
_MACHINE_PLACEHOLDERS = {
    "sync-projects": "<SYNC_PROJECTS_ROOT>",
    "local-clones": "<LOCAL_CLONE_ROOT>",
    "local-tasks": "<LOCAL_TASK_ROOT>",
    "local-runtime": "<LOCAL_RUNTIME_ROOT>",
    "local-skills": "<LOCAL_CODEX_SKILL_ROOT>",
}
_PUBLIC_PROJECT_PERMISSIONS = {"autoCreateInsideApprovedRoots"}
_PUBLIC_GIT_PERMISSIONS = {
    "readRegisteredRemotes",
    "fetchRegisteredRepositories",
    "cloneRegisteredRepositories",
    "createLocalTaskBranches",
    "createLocalTaskWorktrees",
    "commitLocalTaskBranches",
    "deleteRemoteTaskBranchAfterIntegration",
}
_PUBLIC_SKILL_PERMISSIONS = {
    "autoCreateDraftsFromExplicitRequests",
    "autoInstallActiveRevisions",
    "allowImplicitInvocation",
    "allowReviewedScripts",
}
_RUNTIME_HISTORY_FIELDS = {
    "transcript",
    "transcripts",
    "conversation",
    "conversations",
    "message",
    "messages",
    "log",
    "logs",
    "chattranscript",
    "reasoningtrace",
    "reasoningtraces",
    "hiddenreasoning",
} | {
    f"{prefix}{suffix}"
    for prefix in ("message", "chat", "event", "operation", "execution", "runtime", "task")
    for suffix in ("log", "logs", "history", "histories")
}


def _source_label(value: str | None, path: Path, default: str) -> str:
    candidate = (value if value is not None else path.name).replace("\\", "/")
    parts = candidate.split("/")
    if (
        _SAFE_SOURCE.fullmatch(candidate) is None
        or candidate.startswith("/")
        or any(part in {"", ".", ".."} for part in parts)
    ):
        return default
    return candidate


def _read_json_document(
    path: Path,
    *,
    source: str,
    encoding_code: str,
    io_code: str,
    json_code: str,
    document_name: str,
) -> tuple[object | None, list[Finding]]:
    try:
        content = path.read_bytes()
    except OSError:
        return None, [Finding(io_code, source, f"{document_name} could not be read")]
    if content.startswith(b"\xef\xbb\xbf"):
        return None, [
            Finding(
                encoding_code,
                source,
                f"{document_name} must be UTF-8 without a BOM",
            )
        ]
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None, [
            Finding(encoding_code, source, f"{document_name} must be valid UTF-8")
        ]

    try:
        data = loads_strict_json(text)
    except JsonDocumentError:
        return None, [
            Finding(json_code, source, f"{document_name} must contain valid JSON")
        ]
    return data, []


def _issue_findings(
    issues: tuple[Issue, ...],
    *,
    source_prefix: str | None = None,
) -> list[Finding]:
    findings: list[Finding] = []
    for issue in issues:
        path = issue.path
        if source_prefix is not None and not (
            path == source_prefix
            or path.startswith(f"{source_prefix}.")
            or path.startswith(f"{source_prefix}/")
        ):
            path = f"{source_prefix}/{path}"
        findings.append(Finding(issue.code, path, issue.message))
    return findings


def validate_manifest_data(
    data: object, source: str = "<memory>"
) -> list[Finding]:
    safe_source = (
        source
        if source == "<memory>"
        else _source_label(source, Path("manifest.json"), "manifest.json")
    )
    return [
        Finding(_LEGACY_ISSUE_CODES.get(issue.code, issue.code), issue.path, issue.message)
        for issue in validate_registry_data(data, safe_source)
    ]


def validate_manifest_file(path: Path, *, source: str | None = None) -> list[Finding]:
    label = _source_label(source, path, "manifest.json")
    data, findings = _read_json_document(
        path,
        source=label,
        encoding_code="MANIFEST_ENCODING",
        io_code="MANIFEST_IO",
        json_code="MANIFEST_JSON",
        document_name="manifest",
    )
    if data is None:
        return findings
    return validate_manifest_data(data, label)


def validate_policy_file(
    path: Path,
    *,
    source: str | None = None,
    require_inactive: bool = False,
) -> list[Finding]:
    label = _source_label(source, path, "WORKSPACE_POLICY.json")
    data, findings = _read_json_document(
        path,
        source=label,
        encoding_code="POLICY_ENCODING",
        io_code="POLICY_IO",
        json_code="POLICY_JSON",
        document_name="Workspace Policy",
    )
    if data is None:
        return findings
    findings.extend(_issue_findings(validate_policy_data(data, label)))
    if require_inactive and isinstance(data, dict):
        project_creation = data.get("projectCreation")
        git = data.get("git")
        skills = data.get("skills")
        grants_standing_authorization = data.get("active") is not False
        if isinstance(project_creation, dict):
            grants_standing_authorization = grants_standing_authorization or any(
                project_creation.get(field) is True
                for field in _PUBLIC_PROJECT_PERMISSIONS
            )
        if isinstance(git, dict):
            grants_standing_authorization = grants_standing_authorization or any(
                git.get(field) is True for field in _PUBLIC_GIT_PERMISSIONS
            )
        if isinstance(skills, dict):
            grants_standing_authorization = grants_standing_authorization or any(
                skills.get(field) is True for field in _PUBLIC_SKILL_PERMISSIONS
            )
        if grants_standing_authorization:
            findings.append(
                Finding(
                    "POLICY_PUBLIC_AUTHORIZATION",
                    label,
                    "public Policy templates must remain inactive and conservative",
                )
            )
    return sorted(set(findings), key=lambda item: (item.path, item.code, item.message))


def _synthetic_machine_roots() -> dict[str, str]:
    anchor = Path.cwd().anchor
    base = Path(anchor if anchor else "/") / "agentic-folders-validation"
    return {root_id: str(base / root_id) for root_id in _MACHINE_PLACEHOLDERS}


def validate_machine_template_file(
    path: Path, *, source: str | None = None
) -> list[Finding]:
    label = _source_label(source, path, "machine.example.json")
    data, findings = _read_json_document(
        path,
        source=label,
        encoding_code="MACHINE_CONFIG_ENCODING",
        io_code="MACHINE_CONFIG_IO",
        json_code="MACHINE_CONFIG_JSON",
        document_name="machine configuration template",
    )
    if data is None:
        return findings
    substituted = copy.deepcopy(data)
    roots = substituted.get("roots") if isinstance(substituted, dict) else None
    placeholder_mismatch = not isinstance(roots, dict)
    if isinstance(roots, dict):
        synthetic = _synthetic_machine_roots()
        for root_id, placeholder in _MACHINE_PLACEHOLDERS.items():
            if roots.get(root_id) != placeholder:
                placeholder_mismatch = True
            else:
                roots[root_id] = synthetic[root_id]
    if placeholder_mismatch:
        findings.append(
            Finding(
                "MACHINE_TEMPLATE_PLACEHOLDERS",
                label,
                "machine configuration template must use only the declared root placeholders",
            )
        )
    findings.extend(_issue_findings(validate_machine_data(substituted, label)))
    return sorted(set(findings), key=lambda item: (item.path, item.code, item.message))


def validate_managed_skill_marker_template_file(
    path: Path, *, source: str | None = None
) -> list[Finding]:
    from agentic_folders.skills import (
        SkillLibraryError,
        parse_managed_skill_marker_data,
    )

    label = _source_label(source, path, "managed-skill.example.json")
    data, findings = _read_json_document(
        path,
        source=label,
        encoding_code="SKILL_MANAGED_MARKER_INVALID",
        io_code="SKILL_MANAGED_MARKER_INVALID",
        json_code="SKILL_MANAGED_MARKER_INVALID",
        document_name="managed Skill marker template",
    )
    if data is None:
        return findings
    substituted = copy.deepcopy(data)
    placeholder_mismatch = not isinstance(substituted, dict)
    if isinstance(substituted, dict):
        if substituted.get("canonicalRevision") != "<CANONICAL_REVISION>":
            placeholder_mismatch = True
        else:
            substituted["canonicalRevision"] = "20260822-0123456789ab"
        if substituted.get("treeDigest") != "<TREE_DIGEST>":
            placeholder_mismatch = True
        else:
            substituted["treeDigest"] = "0" * 64
    if placeholder_mismatch:
        findings.append(
            Finding(
                "SKILL_MANAGED_TEMPLATE_PLACEHOLDERS",
                label,
                "managed Skill marker template must use only the declared placeholders",
            )
        )
    try:
        parse_managed_skill_marker_data(substituted)
    except SkillLibraryError as error:
        findings.extend(_issue_findings(error.issues, source_prefix=label))
    return sorted(set(findings), key=lambda item: (item.path, item.code, item.message))


def validate_skill_metadata_file(
    path: Path, *, source: str | None = None
) -> list[Finding]:
    from agentic_folders.skills import validate_skill_metadata_data

    label = _source_label(source, path, "skill.json")
    data, findings = _read_json_document(
        path,
        source=label,
        encoding_code="SKILL_METADATA_ENCODING",
        io_code="SKILL_METADATA_IO",
        json_code="SKILL_METADATA_JSON",
        document_name="Skill metadata",
    )
    if data is None:
        return findings
    findings.extend(_issue_findings(validate_skill_metadata_data(data, label)))
    return sorted(set(findings), key=lambda item: (item.path, item.code, item.message))


def validate_skill_library_path(
    path: Path, *, source: str | None = None
) -> list[Finding]:
    from agentic_folders.skills import validate_skill_library

    label = _source_label(source, path, "skill-library")
    return sorted(
        set(
            _issue_findings(
                validate_skill_library(path),
                source_prefix=label,
            )
        ),
        key=lambda item: (item.path, item.code, item.message),
    )


def _contains_runtime_history_field(value: object) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", str(key).casefold())
            if normalized in _RUNTIME_HISTORY_FIELDS:
                return True
            if _contains_runtime_history_field(child):
                return True
    elif isinstance(value, list):
        return any(_contains_runtime_history_field(child) for child in value)
    return False


def _is_task_state_surface(source: str) -> bool:
    name = source.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    return name in {
        "state.json",
        "task-state.json",
        "task-state.example.json",
        "task-state.schema.json",
    }


def validate_no_runtime_history_file(
    path: Path, *, source: str | None = None
) -> list[Finding]:
    label = _source_label(source, path, "runtime-template.json")
    data, findings = _read_json_document(
        path,
        source=label,
        encoding_code="DOCUMENT_ENCODING",
        io_code="DOCUMENT_IO",
        json_code="DOCUMENT_JSON",
        document_name="runtime template",
    )
    if (
        data is not None
        and _is_task_state_surface(label)
        and _contains_runtime_history_field(data)
    ):
        findings.append(
            Finding(
                "DOCUMENT_RUNTIME_HISTORY",
                label,
                "synchronized runtime templates must not contain transcript, reasoning, or log fields",
            )
        )
    return findings


def _all_strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for child in value for item in _all_strings(child)]
    if isinstance(value, dict):
        return [str(key) for key in value] + [
            item for child in value.values() for item in _all_strings(child)
        ]
    return []


def _schema_descriptions(value: object) -> list[str]:
    if isinstance(value, list):
        return [item for child in value for item in _schema_descriptions(child)]
    if isinstance(value, dict):
        found = [value["description"]] if isinstance(value.get("description"), str) else []
        return found + [
            item
            for key, child in value.items()
            if key != "description"
            for item in _schema_descriptions(child)
        ]
    return []


def validate_json_template_pair(
    example_path: Path,
    schema_path: Path,
    *,
    example_source: str | None = None,
    schema_source: str | None = None,
) -> list[Finding]:
    example_label = _source_label(
        example_source, example_path, "template.example.json"
    )
    schema_label = _source_label(schema_source, schema_path, "template.schema.json")
    example, findings = _read_json_document(
        example_path,
        source=example_label,
        encoding_code="DOCUMENT_ENCODING",
        io_code="DOCUMENT_IO",
        json_code="DOCUMENT_JSON",
        document_name="JSON template example",
    )
    schema, schema_findings = _read_json_document(
        schema_path,
        source=schema_label,
        encoding_code="DOCUMENT_ENCODING",
        io_code="DOCUMENT_IO",
        json_code="DOCUMENT_JSON",
        document_name="JSON template schema",
    )
    findings.extend(schema_findings)
    if example is None or schema is None:
        return sorted(set(findings), key=lambda item: (item.path, item.code, item.message))
    used = Counter(_TEMPLATE_VARIABLE.findall("\n".join(_all_strings(example))))
    declared = Counter(
        _TEMPLATE_VARIABLE.findall("\n".join(_schema_descriptions(schema)))
    )
    if used != declared or any(count != 1 for count in used.values()):
        findings.append(
            Finding(
                "DOCUMENT_TEMPLATE_VARIABLES",
                example_label,
                "JSON template variables must be declared exactly once by the paired schema",
            )
        )
    return sorted(set(findings), key=lambda item: (item.path, item.code, item.message))
