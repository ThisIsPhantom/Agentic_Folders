"""Revisioned, review-gated synchronized Skill Library primitives."""

from __future__ import annotations

from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from urllib.parse import unquote, urlsplit
import uuid
import weakref

from .jsonio import JsonDocumentError, loads_strict_json
from .locks import (
    LockContendedError,
    LockReleaseError,
    LockSecurityError,
    LockUnavailableError,
    acquire_machine_lock,
)
from .models import Issue, OperationResult
from .policy import MachineConfig, WorkspacePolicy
from validator.markdown import validate_markdown_links
from validator.paths import normalize_relative_path


_METADATA_FIELDS = {
    "version",
    "id",
    "displayName",
    "status",
    "invocationMode",
    "allowReviewedScripts",
    "activeRevision",
    "reviewRevision",
}
_SKILL_ID = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
_REVISION_ID = re.compile(r"^(?P<day>[0-9]{8})-(?P<digest>[0-9a-f]{12})$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_EMPTY_SOURCES_DIGEST = hashlib.sha256(b"").hexdigest()
_FRONTMATTER_FIELD = re.compile(r"^(?P<key>[a-z][a-z0-9_-]*):[ \t]*(?P<value>.*)$")
_SOURCE_LINK = re.compile(r"^\[[^\]]+\]\((?P<target>[^\s)]+)\)$")
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_TRANSCRIPT = re.compile(r"(?i)\b(?:user|assistant|system)\s*:")
_HIDDEN_REASONING = re.compile(
    r"(?i)(?:<\/?analysis>|<\/?reasoning>|chain[- ]of[- ]thought|hidden reasoning)"
)
_ABSOLUTE_LOCAL_PATH = re.compile(
    r"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/][^\s]+|/(?:home|Users)/[^/\s]+"
)
_UNFINISHED_TEXT = re.compile(
    r"(?im)^\s*(?:(?:[-*+]\s+)|(?:\d+[.)]\s+))?(?:TODO|TBD|PLACEHOLDER)\b"
)
_EXTRA_SECRET = re.compile(
    r"(?i)\b(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"]?[^'\"\s]{8,}"
)
_PLACEHOLDER = re.compile(r"(?i)^(?:todo|tbd|placeholder)\b")
_SAFE_ANGLE_LABEL = re.compile(
    r"^<[a-z][a-z0-9-]*>(?:\.[A-Za-z][A-Za-z0-9_-]*)*$"
)
_TOKEN_SECRET = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}")
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")
_CREDENTIAL_LABEL = re.compile(
    r"(?i)(?:api[_-]?key|access[_-]?token|token|secret|password|credential|private[\s_-]*key)"
)
_SOURCE_USER_ROOT = re.compile(
    r"(?i)(?:^|/)(?:Users|home)/[^/]+(?:/|$)"
)
_REFERENCE_TEXT_SUFFIXES = {".md", ".txt", ".json", ".yaml", ".yml"}
_SCRIPT_TEXT_SUFFIXES = {".py", ".sh", ".ps1", ".bat", ".cmd"}
_ASSET_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".svg",
    ".ttf",
    ".otf",
}
_BINARY_SUSPICIOUS = (
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"(?i)\b(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*['\"]?[^\s'\"\x00]{8,}"),
    re.compile(rb"(?i)(?:user|assistant|system)\s*:"),
    re.compile(rb"(?i)(?:<\/?analysis>|<\/?reasoning>|chain[- ]of[- ]thought|hidden reasoning)"),
    re.compile(rb"(?im)^\s*(?:TODO|TBD|PLACEHOLDER)\b"),
    re.compile(rb"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/][^\s]+"),
    re.compile(rb"/(?:home|Users)/[^/\s]+"),
)
_MANAGED_MARKER_NAME = ".agentic-folders-managed.json"
_MANAGED_MARKER_FIELDS = {
    "version",
    "manager",
    "skillId",
    "canonicalRevision",
    "treeDigest",
    "previousManagedDigest",
}
_MANAGED_MANAGER = "agentic-folders"


class SkillStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    RETIRED = "retired"


class SkillInvocationMode(str, Enum):
    AUTOMATIC = "automatic"
    EXPLICIT_ONLY = "explicit-only"


class SkillResolutionKind(str, Enum):
    EXPLICIT_ID = "explicit-id"
    EXPLICIT_DISPLAY_NAME = "explicit-display-name"
    IMPLICIT_AUTOMATIC = "implicit-automatic"
    NONE = "none"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class SkillMetadata:
    id: str
    display_name: str
    status: SkillStatus
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    active_revision: str | None
    review_revision: str | None


@dataclass(frozen=True)
class SkillFrontmatter:
    name: str
    description: str
    body: str


@dataclass(frozen=True)
class SkillTreeFingerprint:
    revision_id: str
    tree_digest: str
    entries: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True)
class SkillDraftRequest:
    skill_id: str
    display_name: str
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    source_revision: Path
    revision_date: date
    expected_metadata_sha256: str | None


@dataclass(frozen=True)
class SkillDraftPlan:
    skill_id: str
    display_name: str
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    revision_id: str
    revision_digest: str
    source_revision: Path
    expected_metadata_sha256: str | None
    staged_files: tuple[str, ...]
    library_inventory_digest: str
    skill_inventory_digest: str | None


@dataclass(frozen=True)
class SkillActivationApproval:
    approval_id: str
    skill_id: str
    review_revision: str
    revision_digest: str
    invocation_mode: SkillInvocationMode
    allow_reviewed_scripts: bool
    replaced_active_revision: str | None
    sources_digest: str
    forward_test_digest: str | None


@dataclass(frozen=True)
class SkillActivationPlan:
    skill_id: str
    expected_metadata_sha256: str
    approval: SkillActivationApproval
    validated_revision_digest: str
    validated_sources_digest: str
    library_inventory_digest: str
    skill_inventory_digest: str


@dataclass(frozen=True)
class SkillResolution:
    kind: SkillResolutionKind
    code: str
    skill_id: str | None
    revision_id: str | None
    canonical_skill_md: str | None
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class ManagedSkillMarker:
    version: int
    manager: str
    skill_id: str
    canonical_revision: str
    tree_digest: str
    previous_managed_digest: str | None


@dataclass(frozen=True, init=False)
class SkillMaterializationPlan:
    skill_id: str
    revision_id: str
    tree_digest: str
    local_root_id: str
    target_name: str
    previous_managed_digest: str | None
    expected_target_fingerprint: str | None
    _plan_token: object = field(repr=False, compare=False)
    _library_root: Path = field(repr=False, compare=False)
    _sync_root: Path = field(repr=False, compare=False)
    _local_root: Path = field(repr=False, compare=False)
    _policy_signature: tuple[object, ...] = field(repr=False, compare=False)
    _library_identity: "_DirectoryIdentity" = field(repr=False, compare=False)
    _sync_identity: "_DirectoryIdentity" = field(repr=False, compare=False)
    _local_root_identity: "_DirectoryIdentity" = field(repr=False, compare=False)
    _local_parent_identity: "_DirectoryIdentity" = field(repr=False, compare=False)
    _target_identity: "_DirectoryIdentity | None" = field(repr=False, compare=False)

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        raise TypeError("SkillMaterializationPlan is created only by its planner")


class SkillLibraryError(ValueError):
    """Raised when Skill data cannot be used without weakening the contract."""

    def __init__(self, issues: tuple[Issue, ...]) -> None:
        self.issues = issues
        super().__init__("Skill Library validation failed")


@dataclass(frozen=True)
class _InventoryFingerprint:
    digest: str
    entries: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True)
class _ManagedTargetSnapshot:
    marker: ManagedSkillMarker
    marker_bytes: bytes
    payload: SkillTreeFingerprint
    target_fingerprint: str


@dataclass(frozen=True)
class _DirectoryIdentity:
    device: int
    inode: int


@dataclass(frozen=True)
class _MaterializationPaths:
    library_root: Path
    sync_root: Path
    local_root: Path
    target: Path
    library_identity: _DirectoryIdentity
    sync_identity: _DirectoryIdentity
    local_root_identity: _DirectoryIdentity
    local_parent_identity: _DirectoryIdentity
    target_identity: _DirectoryIdentity | None


@dataclass(frozen=True)
class _DirectoryWitness:
    descriptor: int | None
    identity: _DirectoryIdentity


class _ManagedTargetChanged(SkillLibraryError):
    pass


class _MaterializationAbort(RuntimeError):
    def __init__(self, result: OperationResult) -> None:
        self.result = result
        super().__init__(result.code)


_MATERIALIZATION_PLAN_TOKEN = object()
_MATERIALIZATION_PLAN_INSTANCES: dict[int, weakref.ReferenceType[SkillMaterializationPlan]] = {}


def _issue(code: str, path: str, message: str) -> Issue:
    return Issue(code, _safe_source_label(path, "input"), message)


def _revision_issue(path: str, message: str) -> Issue:
    return Issue(
        "SKILL_REVISION_INVALID",
        _safe_source_label(path, "revision"),
        message,
    )


def _safe_source_label(value: object, default: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 256:
        return default
    if _SAFE_ANGLE_LABEL.fullmatch(value):
        return value if not _CREDENTIAL_LABEL.search(value) else default

    def checked(candidate: str) -> str | None:
        try:
            normalized = normalize_relative_path(candidate)
        except (TypeError, ValueError):
            return None
        if (
            _TOKEN_SECRET.search(normalized)
            or _PRIVATE_KEY.search(normalized)
            or _EXTRA_SECRET.search(normalized)
            or _CREDENTIAL_LABEL.search(normalized)
            or _ABSOLUTE_LOCAL_PATH.search(normalized)
            or _SOURCE_USER_ROOT.search(normalized)
            or _HIDDEN_REASONING.search(normalized)
        ):
            return None
        return normalized

    safe = checked(value)
    if safe is not None:
        return safe
    basename = value.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    safe_basename = checked(basename)
    return safe_basename if safe_basename is not None else default


def _sorted_issues(issues: Collection[Issue]) -> tuple[Issue, ...]:
    return tuple(sorted(set(issues), key=lambda item: (item.path, item.code, item.message)))


def _result(
    status: str,
    code: str,
    message: str,
    recovery: str,
    evidence: dict[str, object] | None = None,
) -> OperationResult:
    return OperationResult(status, code, message, evidence or {}, recovery)


def _is_plain_directory(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(metadata.st_mode) and not _is_link_or_reparse(path, metadata)


def _lstat(path: Path) -> os.stat_result:
    """Single indirection for deterministic synthetic-stat verification."""
    return path.lstat()


def _is_link_or_reparse(path: Path, metadata: os.stat_result) -> bool:
    return path.is_symlink() or bool(
        getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT
    )


def _canonical_revision_relative_path(
    raw_path: str,
    *,
    require_posix_spelling: bool = False,
) -> str:
    try:
        normalized = normalize_relative_path(raw_path)
    except (TypeError, ValueError):
        raise SkillLibraryError((
            _revision_issue("revision", "revision path is not portable"),
        )) from None
    if require_posix_spelling and raw_path != normalized:
        raise SkillLibraryError((
            _revision_issue(
                "revision",
                "revision paths must use their exact portable normalized POSIX spelling",
            ),
        ))
    return normalized


def _canonical_revision_entry_fields(
    raw_path: str,
    raw_mode: int,
    *,
    require_posix_spelling: bool = False,
) -> tuple[str, str]:
    """Return host-independent path and semantic mode for one regular file."""
    relative = _canonical_revision_relative_path(
        raw_path,
        require_posix_spelling=require_posix_spelling,
    )
    if type(raw_mode) is not int or not stat.S_ISREG(raw_mode):
        raise SkillLibraryError((
            _revision_issue("revision", "canonical revision entries must be regular files"),
        ))
    return relative, "0755" if relative.startswith("scripts/") else "0644"


def _canonical_revision_entry_set(
    raw_entries: Collection[tuple[str, int]],
) -> tuple[tuple[str, str], ...]:
    """Canonicalize synthetic host entries and reject slash/case collisions."""
    canonical: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw_path, raw_mode in raw_entries:
        entry = _canonical_revision_entry_fields(raw_path, raw_mode)
        key = entry[0].casefold()
        if key in seen:
            raise SkillLibraryError((
                _revision_issue(
                    "revision",
                    "revision paths collide after portable case and slash normalization",
                ),
            ))
        seen.add(key)
        canonical.append(entry)
    return tuple(sorted(canonical))


def _valid_skill_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) < 64
        and _SKILL_ID.fullmatch(value) is not None
    )


def _valid_revision_id(value: object) -> bool:
    if not isinstance(value, str):
        return False
    match = _REVISION_ID.fullmatch(value)
    if match is None:
        return False
    try:
        parsed = datetime.strptime(match.group("day"), "%Y%m%d")
    except ValueError:
        return False
    return parsed.strftime("%Y%m%d") == match.group("day")


def _valid_display_name(value: object) -> bool:
    return (
        isinstance(value, str)
        and value == value.strip()
        and 0 < len(value) <= 128
        and not any(ord(character) < 32 or ord(character) == 127 for character in value)
    )


def _source_directory_name(source: str) -> str | None:
    if source.startswith("<") and source.endswith(">"):
        return None
    normalized = source.replace("\\", "/").rstrip("/")
    if not normalized.endswith("/skill.json"):
        return None
    parts = normalized.rsplit("/", 2)
    if len(parts) < 2:
        return None
    parent = parts[-2]
    return parent or None


def validate_skill_metadata_data(
    data: object, source: str = "<memory>"
) -> tuple[Issue, ...]:
    """Validate one exact version-1 ``skill.json`` object without echoing values."""
    source = _safe_source_label(source, "skill.json")
    if not isinstance(data, dict) or set(data) != _METADATA_FIELDS:
        return (_issue(
            "SKILL_METADATA_FIELDS",
            source,
            "Skill metadata must contain exactly the required version 1 fields",
        ),)

    issues: list[Issue] = []
    if type(data["version"]) is not int or data["version"] != 1:
        issues.append(_issue(
            "SKILL_METADATA_VERSION", f"{source}.version", "Skill metadata version must be 1"
        ))
    if not _valid_skill_id(data["id"]):
        issues.append(_issue(
            "SKILL_ID", f"{source}.id", "Skill ID must be portable lowercase kebab-case and shorter than 64 characters"
        ))
    if not _valid_display_name(data["displayName"]):
        issues.append(_issue(
            "SKILL_DISPLAY_NAME", f"{source}.displayName", "Skill display name must be a focused non-empty scalar"
        ))

    try:
        status = SkillStatus(data["status"])
    except (TypeError, ValueError):
        status = None
        issues.append(_issue(
            "SKILL_STATUS", f"{source}.status", "Skill status must be a supported string value"
        ))
    try:
        invocation_mode = SkillInvocationMode(data["invocationMode"])
    except (TypeError, ValueError):
        invocation_mode = None
        issues.append(_issue(
            "SKILL_INVOCATION_MODE",
            f"{source}.invocationMode",
            "Skill invocation mode must be a supported string value",
        ))
    if type(data["allowReviewedScripts"]) is not bool:
        issues.append(_issue(
            "SKILL_METADATA_TYPE",
            f"{source}.allowReviewedScripts",
            "reviewed Script permission must be boolean",
        ))

    pointers: dict[str, str | None] = {}
    for field in ("activeRevision", "reviewRevision"):
        value = data[field]
        if value is not None and not _valid_revision_id(value):
            issues.append(_issue(
                "SKILL_POINTERS", f"{source}.{field}", "Skill revision pointers must be null or valid revision IDs"
            ))
        else:
            pointers[field] = value
    active = pointers.get("activeRevision")
    review = pointers.get("reviewRevision")
    if status is SkillStatus.DRAFT and (active is not None or review is None):
        issues.append(_issue(
            "SKILL_POINTERS", source, "Draft Skills require one review pointer and no active pointer"
        ))
    elif status is SkillStatus.ACTIVE and active is None:
        issues.append(_issue(
            "SKILL_POINTERS", source, "active Skills require an active revision pointer"
        ))
    if active is not None and review is not None and active == review:
        issues.append(_issue(
            "SKILL_POINTERS", source, "active and review revision pointers must be different"
        ))

    directory_name = _source_directory_name(source)
    if (
        directory_name is not None
        and _valid_skill_id(data["id"])
        and directory_name != data["id"]
    ):
        issues.append(_issue(
            "SKILL_ID_DIRECTORY_MISMATCH",
            source,
            "Skill metadata ID must equal its direct directory name",
        ))
    return _sorted_issues(issues)


def parse_skill_metadata_data(
    data: object, source: str = "<memory>"
) -> SkillMetadata:
    """Parse one exact metadata object after strict semantic validation."""
    issues = validate_skill_metadata_data(data, source)
    if issues:
        raise SkillLibraryError(issues)
    assert isinstance(data, dict)
    return SkillMetadata(
        id=data["id"],
        display_name=data["displayName"],
        status=SkillStatus(data["status"]),
        invocation_mode=SkillInvocationMode(data["invocationMode"]),
        allow_reviewed_scripts=data["allowReviewedScripts"],
        active_revision=data["activeRevision"],
        review_revision=data["reviewRevision"],
    )


def _strict_json_object(content: bytes, *, source: str) -> object:
    source = _safe_source_label(source, "skill.json")
    if content.startswith(b"\xef\xbb\xbf"):
        raise SkillLibraryError((
            _issue("SKILL_METADATA_ENCODING", source, "Skill metadata must be UTF-8 without a BOM"),
        ))
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise SkillLibraryError((
            _issue("SKILL_METADATA_ENCODING", source, "Skill metadata must be valid UTF-8"),
        )) from None

    try:
        return loads_strict_json(text)
    except JsonDocumentError:
        raise SkillLibraryError((
            _issue("SKILL_METADATA_JSON", source, "Skill metadata must contain one exact JSON object"),
        )) from None


def load_skill_metadata(path: Path, *, source: str | None = None) -> SkillMetadata:
    """Load exact Skill metadata without disclosing invalid file content."""
    safe_source = _safe_source_label(source if source is not None else path.name, "skill.json")
    try:
        metadata = path.lstat()
        parent_metadata = path.parent.lstat()
        if (
            _is_link_or_reparse(path, metadata)
            or not stat.S_ISREG(metadata.st_mode)
            or _is_link_or_reparse(path.parent, parent_metadata)
            or not stat.S_ISDIR(parent_metadata.st_mode)
        ):
            raise OSError("metadata path is not plain")
        content = path.read_bytes()
    except OSError:
        raise SkillLibraryError((
            _issue("SKILL_METADATA_IO", safe_source, "Skill metadata could not be read"),
        )) from None
    data = _strict_json_object(content, source=safe_source)
    metadata_value = parse_skill_metadata_data(data, safe_source)
    if path.parent.name != metadata_value.id:
        raise SkillLibraryError((
            _issue(
                "SKILL_ID_DIRECTORY_MISMATCH",
                safe_source,
                "Skill metadata ID must equal its direct directory name",
            ),
        ))
    return metadata_value


def _restricted_scalar(value: str) -> str | None:
    if not value or value != value.strip():
        return None
    if value[0] in "|>{[&*!":
        return None
    if value in {"~", "null", "Null", "NULL", "true", "false", "True", "False"}:
        return None
    if value.startswith('"') or value.startswith("'"):
        if len(value) < 2 or value[-1] != value[0]:
            return None
        if value[0] == '"':
            try:
                parsed = loads_strict_json(value)
            except JsonDocumentError:
                return None
            return parsed if isinstance(parsed, str) and parsed else None
        parsed = value[1:-1].replace("''", "'")
        return parsed or None
    return value


def parse_skill_frontmatter(
    content: bytes, *, expected_skill_id: str, source: str
) -> SkillFrontmatter:
    """Parse only the two required scalar native Skill frontmatter fields."""
    source = _safe_source_label(source, "SKILL.md")
    issues: list[Issue] = []
    if content.startswith(b"\xef\xbb\xbf"):
        raise SkillLibraryError((
            _issue("SKILL_FRONTMATTER_ENCODING", source, "SKILL.md must be UTF-8 without a BOM"),
        ))
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise SkillLibraryError((
            _issue("SKILL_FRONTMATTER_ENCODING", source, "SKILL.md must be valid UTF-8"),
        )) from None
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise SkillLibraryError((
            _issue("SKILL_FRONTMATTER_DELIMITER", source, "SKILL.md must begin with an exact frontmatter delimiter"),
        ))
    try:
        closing = lines.index("---", 1)
    except ValueError:
        raise SkillLibraryError((
            _issue("SKILL_FRONTMATTER_DELIMITER", source, "SKILL.md must contain an exact closing frontmatter delimiter"),
        )) from None

    values: dict[str, str] = {}
    for line in lines[1:closing]:
        if not line:
            continue
        match = _FRONTMATTER_FIELD.fullmatch(line)
        if match is None or match.group("key") not in {"name", "description"}:
            issues.append(_issue(
                "SKILL_FRONTMATTER_FIELDS", source, "frontmatter supports only scalar name and description fields"
            ))
            continue
        key = match.group("key")
        scalar = _restricted_scalar(match.group("value"))
        if key in values:
            issues.append(_issue(
                "SKILL_FRONTMATTER_DUPLICATE", source, "frontmatter fields must not be duplicated"
            ))
        elif scalar is None:
            issues.append(_issue(
                "SKILL_FRONTMATTER_SCALAR", source, "frontmatter values must be non-empty single-line strings"
            ))
        else:
            values[key] = scalar
    if set(values) != {"name", "description"}:
        issues.append(_issue(
            "SKILL_FRONTMATTER_FIELDS", source, "frontmatter requires exactly name and description"
        ))
    if values.get("name") != expected_skill_id:
        issues.append(_issue(
            "SKILL_FRONTMATTER_NAME", source, "frontmatter name must equal the canonical Skill ID"
        ))
    description = values.get("description", "")
    if (
        not description.strip()
        or len(description) > 1024
        or _PLACEHOLDER.match(description)
        or any(ord(character) < 32 or ord(character) == 127 for character in description)
    ):
        issues.append(_issue(
            "SKILL_FRONTMATTER_DESCRIPTION", source, "frontmatter description must be a focused non-empty scalar"
        ))
    body = "\n".join(lines[closing + 1 :]).strip()
    if not body:
        issues.append(_issue(
            "SKILL_BODY_REQUIRED", source, "SKILL.md must contain focused instruction body content"
        ))
    if issues:
        raise SkillLibraryError(_sorted_issues(issues))
    return SkillFrontmatter(values["name"], description, body)


def _walk_revision_files(
    root: Path,
    *,
    excluded_root_names: Collection[str] = (),
) -> tuple[Path, ...]:
    issues: list[Issue] = []
    files: list[Path] = []
    try:
        root_metadata = _lstat(root)
    except OSError:
        raise SkillLibraryError((
            _revision_issue("revision", "revision root could not be inspected"),
        )) from None
    if _is_link_or_reparse(root, root_metadata) or not stat.S_ISDIR(root_metadata.st_mode):
        raise SkillLibraryError((
            _revision_issue("revision", "revision root must be one plain directory"),
        ))

    canonical_keys: dict[str, str] = {}

    def canonical_relative(path: Path) -> str | None:
        try:
            raw = path.relative_to(root).as_posix()
            normalized = _canonical_revision_relative_path(
                raw, require_posix_spelling=True
            )
        except (OSError, RuntimeError, SkillLibraryError):
            issues.append(_revision_issue("revision", "revision contains an unsafe path"))
            return None
        key = normalized.casefold()
        owner = canonical_keys.get(key)
        if owner is not None and owner != normalized:
            issues.append(_revision_issue(
                "revision",
                "revision paths collide after portable case and slash normalization",
            ))
            return None
        canonical_keys[key] = normalized
        return normalized

    excluded = set(excluded_root_names)
    if any(
        not isinstance(name, str)
        or not name
        or "/" in name
        or "\\" in name
        for name in excluded
    ):
        raise SkillLibraryError((
            _revision_issue("revision", "revision exclusion names are invalid"),
        ))

    def walk(directory: Path) -> None:
        try:
            entries = sorted(os.scandir(directory), key=lambda item: (item.name.casefold(), item.name))
        except OSError:
            issues.append(_revision_issue("revision", "revision content could not be enumerated"))
            return
        if directory == root:
            entries = [entry for entry in entries if entry.name not in excluded]
        if not entries:
            relative = canonical_relative(directory) if directory != root else "revision"
            issues.append(_revision_issue(
                relative or "revision",
                "empty directories are prohibited because they are absent from the canonical fingerprint",
            ))
            return
        for entry in entries:
            path = Path(entry.path)
            try:
                metadata = _lstat(path)
            except OSError:
                issues.append(_revision_issue("revision", "revision path could not be inspected"))
                continue
            relative = canonical_relative(path)
            if relative is None:
                continue
            if any(part.casefold() == ".git" for part in relative.split("/")):
                issues.append(_revision_issue(relative, "Git metadata is prohibited in Skill revisions"))
                continue
            if _is_link_or_reparse(path, metadata):
                issues.append(_revision_issue(relative, "links and reparse points are prohibited"))
            elif stat.S_ISDIR(metadata.st_mode):
                walk(path)
            elif stat.S_ISREG(metadata.st_mode):
                if metadata.st_nlink > 1:
                    issues.append(_revision_issue(
                        relative,
                        "hardlinked files are prohibited in immutable Skill revisions",
                    ))
                else:
                    files.append(path)
            else:
                issues.append(_revision_issue(relative, "revision entries must be plain files or directories"))

    walk(root)
    if issues:
        raise SkillLibraryError(_sorted_issues(issues))
    return tuple(sorted(files, key=lambda path: path.relative_to(root).as_posix()))


def fingerprint_skill_revision(
    revision_root: Path,
    *,
    revision_date: date,
    _excluded_root_names: Collection[str] = (),
) -> SkillTreeFingerprint:
    """Fingerprint one link-free revision using its canonical file tree."""
    if type(revision_date) is not date:
        raise SkillLibraryError((
            _revision_issue("revision", "revision date must be a concrete calendar date"),
        ))
    entries: list[tuple[str, str, str]] = []
    for path in _walk_revision_files(
        revision_root, excluded_root_names=_excluded_root_names
    ):
        raw_relative = path.relative_to(revision_root).as_posix()
        try:
            relative = _canonical_revision_relative_path(
                raw_relative, require_posix_spelling=True
            )
        except SkillLibraryError:
            raise SkillLibraryError((
                _revision_issue("revision", "revision path is not portable"),
            )) from None
        try:
            metadata = _lstat(path)
            if metadata.st_nlink > 1:
                raise SkillLibraryError((
                    _revision_issue(relative, "hardlinked files are prohibited"),
                ))
            content = path.read_bytes()
            final_metadata = _lstat(path)
        except OSError:
            raise SkillLibraryError((
                _revision_issue(relative, "revision file could not be fingerprinted"),
            )) from None
        if (
            _is_link_or_reparse(path, metadata)
            or _is_link_or_reparse(path, final_metadata)
            or not stat.S_ISREG(metadata.st_mode)
            or not stat.S_ISREG(final_metadata.st_mode)
            or not os.path.samestat(metadata, final_metadata)
            or metadata.st_nlink > 1
            or final_metadata.st_nlink > 1
            or final_metadata.st_size != len(content)
            or metadata.st_mtime_ns != final_metadata.st_mtime_ns
        ):
            raise SkillLibraryError((
                _revision_issue(relative, "revision changed while it was fingerprinted"),
            ))
        canonical_relative, canonical_mode = _canonical_revision_entry_fields(
            relative,
            metadata.st_mode,
            require_posix_spelling=True,
        )
        entries.append((
            canonical_relative,
            canonical_mode,
            hashlib.sha256(content).hexdigest(),
        ))
    canonical = b"".join(
        relative.encode("utf-8")
        + b"\0"
        + mode.encode("ascii")
        + b"\0"
        + digest.encode("ascii")
        + b"\n"
        for relative, mode, digest in entries
    )
    tree_digest = hashlib.sha256(canonical).hexdigest()
    return SkillTreeFingerprint(
        f"{revision_date:%Y%m%d}-{tree_digest[:12]}",
        tree_digest,
        tuple(entries),
    )


def _revision_file_kind(relative: str) -> str | None:
    if relative == "SKILL.md":
        return "text"
    if relative == "agents/openai.yaml":
        return "text"
    parts = relative.split("/")
    if len(parts) < 2:
        return None
    suffix = Path(parts[-1]).suffix
    if parts[0] == "references" and suffix in _REFERENCE_TEXT_SUFFIXES:
        return "text"
    if parts[0] == "scripts" and suffix in _SCRIPT_TEXT_SUFFIXES:
        return "text"
    if parts[0] == "assets" and suffix in _ASSET_SUFFIXES:
        return "text" if suffix == ".svg" else "binary"
    return None


def _allowed_revision_path(relative: str) -> bool:
    return _revision_file_kind(relative) is not None


def _scan_text_content(relative: str, content: bytes) -> list[Issue]:
    issues: list[Issue] = []
    if content.startswith(b"\xef\xbb\xbf"):
        return [_revision_issue(relative, "controlled text must be UTF-8 without a BOM")]
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return [_revision_issue(relative, "controlled text must be valid UTF-8")]
    if any(
        ord(character) < 32 and character not in {"\t", "\n", "\r"}
        for character in text
    ):
        issues.append(_revision_issue(
            relative, "controlled text contains prohibited control characters"
        ))
    if _TOKEN_SECRET.search(text) or _PRIVATE_KEY.search(text) or _EXTRA_SECRET.search(text):
        issues.append(_revision_issue(relative, "controlled text contains a potential secret"))
    if _ABSOLUTE_LOCAL_PATH.search(text):
        issues.append(_revision_issue(relative, "private absolute local paths are prohibited"))
    if _TRANSCRIPT.search(text):
        issues.append(_revision_issue(relative, "Chat transcripts are prohibited in reusable Skills"))
    if _HIDDEN_REASONING.search(text):
        issues.append(_revision_issue(relative, "hidden reasoning markers are prohibited in reusable Skills"))
    if _UNFINISHED_TEXT.search(text):
        issues.append(_revision_issue(relative, "unfinished scaffold prose is prohibited"))
    return issues


def _scan_binary_content(relative: str, content: bytes) -> list[Issue]:
    if any(pattern.search(content) for pattern in _BINARY_SUSPICIOUS):
        return [_revision_issue(
            relative,
            "binary asset contains a suspicious ASCII secret, path, transcript, reasoning, or scaffold marker",
        )]
    return []


def _validate_revision_directories(revision_root: Path) -> list[Issue]:
    issues: list[Issue] = []
    allowed_roots = {"references", "scripts", "assets", "agents"}
    try:
        directories = sorted(
            (path for path in revision_root.rglob("*") if path.is_dir()),
            key=lambda path: path.relative_to(revision_root).as_posix(),
        )
    except OSError:
        return [_revision_issue("revision", "revision directories could not be inspected")]
    for directory in directories:
        try:
            metadata = directory.lstat()
            relative = normalize_relative_path(
                directory.relative_to(revision_root).as_posix()
            )
        except (OSError, RuntimeError, ValueError):
            issues.append(_revision_issue("revision", "revision contains an unsafe directory"))
            continue
        if _is_link_or_reparse(directory, metadata):
            issues.append(_revision_issue(relative, "links and reparse points are prohibited"))
            continue
        parts = relative.split("/")
        if parts[0] not in allowed_roots or (parts[0] == "agents" and len(parts) > 1):
            issues.append(_revision_issue(
                relative, "revision directory is outside the supported native Skill layout"
            ))
    return issues


def _extract_source_target(value: str) -> str:
    match = _SOURCE_LINK.fullmatch(value)
    if match is not None:
        return match.group("target")
    if value.startswith("<") and value.endswith(">"):
        return value[1:-1]
    return value


def _valid_https_source(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


def _validate_sources(revision_root: Path) -> list[Issue]:
    path = revision_root / "references" / "sources.md"
    try:
        content = path.read_bytes()
    except OSError:
        return [_revision_issue("references/sources.md", "every revision requires a readable sources table")]
    if content.startswith(b"\xef\xbb\xbf"):
        return [_revision_issue("references/sources.md", "sources table must be UTF-8 without a BOM")]
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return [_revision_issue("references/sources.md", "sources table must be valid UTF-8")]
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 3 or lines[:2] != [
        "| Source | Verified | Supports |",
        "| --- | --- | --- |",
    ]:
        return [_revision_issue(
            "references/sources.md", "sources must use the exact deterministic Source, Verified, Supports table"
        )]
    issues: list[Issue] = []
    for line in lines[2:]:
        if not line.startswith("|") or not line.endswith("|"):
            issues.append(_revision_issue("references/sources.md", "every source row must use exactly three table cells"))
            continue
        cells = [cell.strip() for cell in line[1:-1].split("|")]
        if len(cells) != 3:
            issues.append(_revision_issue("references/sources.md", "every source row must use exactly three table cells"))
            continue
        source, verified, supports = cells
        target = _extract_source_target(source)
        if _valid_https_source(target):
            pass
        else:
            raw_path, _, _fragment = unquote(target).partition("#")
            try:
                normalized = normalize_relative_path(raw_path)
                resolved = (path.parent / normalized).resolve(strict=True)
                root_resolved = revision_root.resolve(strict=True)
                if not resolved.is_relative_to(root_resolved) or not resolved.is_file():
                    raise ValueError
            except (OSError, RuntimeError, ValueError):
                issues.append(_revision_issue(
                    "references/sources.md", "source references must be credential-free HTTPS URLs or contained portable files"
                ))
        try:
            parsed_day = date.fromisoformat(verified)
        except ValueError:
            parsed_day = None
        if parsed_day is None or parsed_day.isoformat() != verified:
            issues.append(_revision_issue(
                "references/sources.md", "source verification dates must use exact YYYY-MM-DD format"
            ))
        if not supports or _PLACEHOLDER.match(supports):
            issues.append(_revision_issue(
                "references/sources.md", "every source row requires a focused supported statement"
            ))
    return issues


def _parse_native_policy(path: Path) -> tuple[bool | None, list[Issue]]:
    try:
        content = path.read_bytes()
    except OSError:
        return None, [_revision_issue("agents/openai.yaml", "native invocation policy could not be read")]
    if content.startswith(b"\xef\xbb\xbf"):
        return None, [_revision_issue("agents/openai.yaml", "native invocation policy must be UTF-8 without a BOM")]
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None, [_revision_issue("agents/openai.yaml", "native invocation policy must be valid UTF-8")]
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) != 2 or lines[0] != "policy:":
        return None, [_revision_issue(
            "agents/openai.yaml", "only the supported native invocation policy field is accepted"
        )]
    prefix = "  allow_implicit_invocation: "
    if not lines[1].startswith(prefix) or lines[1][len(prefix):] not in {"true", "false"}:
        return None, [_revision_issue(
            "agents/openai.yaml", "native invocation policy must contain one boolean scalar"
        )]
    return lines[1][len(prefix):] == "true", []


def _metadata_for_revision(revision_root: Path) -> SkillMetadata | None:
    if revision_root.parent.name != "revisions":
        return None
    metadata_path = revision_root.parent.parent / "skill.json"
    if not metadata_path.is_file():
        return None
    return load_skill_metadata(metadata_path)


def _validate_skill_revision_internal(
    revision_root: Path,
    *,
    skill_id: str,
    revision_id: str,
    invocation_mode: SkillInvocationMode | None,
    allow_reviewed_scripts: bool | None,
    excluded_root_names: Collection[str] = (),
    require_sources: bool = False,
) -> tuple[Issue, ...]:
    issues: list[Issue] = []
    if not _valid_skill_id(skill_id):
        issues.append(_revision_issue("SKILL.md", "expected Skill ID is invalid"))
    match = _REVISION_ID.fullmatch(revision_id) if isinstance(revision_id, str) else None
    if not _valid_revision_id(revision_id) or match is None:
        return (_revision_issue("revision", "revision ID must use YYYYMMDD and twelve lowercase digest characters"),)
    revision_date = datetime.strptime(match.group("day"), "%Y%m%d").date()
    try:
        fingerprint = fingerprint_skill_revision(
            revision_root,
            revision_date=revision_date,
            _excluded_root_names=excluded_root_names,
        )
    except SkillLibraryError as error:
        return error.issues
    if fingerprint.revision_id != revision_id:
        issues.append(_revision_issue(
            "revision", "revision path, mode, or content no longer matches its immutable revision ID"
        ))
    if revision_root.parent.name == "revisions" and revision_root.name != revision_id:
        issues.append(_revision_issue("revision", "canonical revision directory must equal its revision ID"))

    paths = {relative for relative, _mode, _digest in fingerprint.entries}
    issues.extend(_validate_revision_directories(revision_root))
    for relative in sorted(paths):
        if not _allowed_revision_path(relative):
            issues.append(_revision_issue(
                relative,
                "revision file is outside the supported native Skill layout because its file type is not permitted",
            ))
    required_paths = (
        ("SKILL.md", "references/sources.md")
        if require_sources
        else ("SKILL.md",)
    )
    for required in required_paths:
        if required not in paths:
            issues.append(_revision_issue(required, "required revision file is missing"))

    skill_md = revision_root / "SKILL.md"
    if "SKILL.md" in paths:
        try:
            parse_skill_frontmatter(
                skill_md.read_bytes(), expected_skill_id=skill_id, source="SKILL.md"
            )
        except (OSError, SkillLibraryError) as error:
            if isinstance(error, SkillLibraryError):
                issues.extend(_revision_issue(issue.path, issue.message) for issue in error.issues)
            else:
                issues.append(_revision_issue("SKILL.md", "SKILL.md could not be read"))
    if "references/sources.md" in paths:
        issues.extend(_validate_sources(revision_root))

    for finding in validate_markdown_links(revision_root):
        issues.append(_revision_issue(finding.path, finding.message))

    for relative, _mode, _digest in fingerprint.entries:
        path = revision_root / relative
        kind = _revision_file_kind(relative)
        if kind is None:
            continue
        try:
            content = path.read_bytes()
        except OSError:
            issues.append(_revision_issue(relative, "revision content could not be read"))
            continue
        issues.extend(
            _scan_text_content(relative, content)
            if kind == "text"
            else _scan_binary_content(relative, content)
        )

    native_path = revision_root / "agents" / "openai.yaml"
    native_value: bool | None = None
    if "agents/openai.yaml" in paths:
        native_value, native_issues = _parse_native_policy(native_path)
        issues.extend(native_issues)
    if invocation_mode is SkillInvocationMode.EXPLICIT_ONLY and native_value is not False:
        issues.append(_revision_issue(
            "agents/openai.yaml", "explicit-only Skills require the supported false implicit-invocation policy"
        ))
    if invocation_mode is SkillInvocationMode.AUTOMATIC and native_value is False:
        issues.append(_revision_issue(
            "agents/openai.yaml", "automatic Skills must not contradict automatic native invocation"
        ))
    has_scripts = any(relative.startswith("scripts/") for relative in paths)
    if has_scripts and allow_reviewed_scripts is False:
        issues.append(_revision_issue(
            "scripts", "revision contains Scripts while reviewed Script permission is disabled"
        ))
    return _sorted_issues(issues)


def validate_skill_revision(
    revision_root: Path, *, skill_id: str, revision_id: str
) -> tuple[Issue, ...]:
    """Validate one immutable native Skill revision and its content-derived ID."""
    metadata: SkillMetadata | None = None
    try:
        metadata = _metadata_for_revision(revision_root)
    except SkillLibraryError as error:
        return _sorted_issues(
            [_revision_issue("skill.json", issue.message) for issue in error.issues]
        )
    return _validate_skill_revision_internal(
        revision_root,
        skill_id=skill_id,
        revision_id=revision_id,
        invocation_mode=metadata.invocation_mode if metadata is not None else None,
        allow_reviewed_scripts=(metadata.allow_reviewed_scripts if metadata is not None else None),
    )


def _metadata_to_data(metadata: SkillMetadata) -> dict[str, object]:
    return {
        "version": 1,
        "id": metadata.id,
        "displayName": metadata.display_name,
        "status": metadata.status.value,
        "invocationMode": metadata.invocation_mode.value,
        "allowReviewedScripts": metadata.allow_reviewed_scripts,
        "activeRevision": metadata.active_revision,
        "reviewRevision": metadata.review_revision,
    }


def _metadata_bytes(metadata: SkillMetadata) -> bytes:
    return (
        json.dumps(_metadata_to_data(metadata), ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")


def _read_metadata_snapshot(path: Path) -> tuple[bytes, SkillMetadata]:
    metadata = path.lstat()
    if _is_link_or_reparse(path, metadata) or not stat.S_ISREG(metadata.st_mode):
        raise OSError("metadata path is not one plain file")
    content = path.read_bytes()
    final_metadata = path.lstat()
    if (
        _is_link_or_reparse(path, final_metadata)
        or not stat.S_ISREG(final_metadata.st_mode)
        or not os.path.samestat(metadata, final_metadata)
        or metadata.st_mtime_ns != final_metadata.st_mtime_ns
        or final_metadata.st_size != len(content)
    ):
        raise OSError("metadata changed while read")
    data = _strict_json_object(content, source="skill.json")
    parsed = parse_skill_metadata_data(data, "skill.json")
    if path.parent.name != parsed.id:
        raise SkillLibraryError((
            _issue(
                "SKILL_ID_DIRECTORY_MISMATCH",
                "skill.json",
                "Skill metadata ID must equal its direct directory name",
            ),
        ))
    return content, parsed


def _inventory_digest(
    entries: Collection[tuple[str, str, str]],
) -> _InventoryFingerprint:
    ordered = tuple(sorted(entries))
    canonical = b"".join(
        relative.encode("utf-8")
        + b"\0"
        + kind.encode("ascii")
        + b"\0"
        + digest.encode("ascii")
        + b"\n"
        for relative, kind, digest in ordered
    )
    return _InventoryFingerprint(hashlib.sha256(canonical).hexdigest(), ordered)


def _inventory_with_file_content(
    inventory: _InventoryFingerprint,
    relative: str,
    content: bytes,
) -> _InventoryFingerprint:
    entries = [entry for entry in inventory.entries if entry[0] != relative]
    entries.append((relative, "file", hashlib.sha256(content).hexdigest()))
    return _inventory_digest(entries)


def _inventory_with_entries(
    inventory: _InventoryFingerprint,
    additions: Collection[tuple[str, str, str]],
) -> _InventoryFingerprint:
    entries = {entry[0]: entry for entry in inventory.entries}
    for addition in additions:
        existing = entries.get(addition[0])
        if existing is not None and existing != addition:
            raise SkillLibraryError((
                _revision_issue("skill", "planned inventory delta collides with existing bytes"),
            ))
        entries[addition[0]] = addition
    return _inventory_digest(entries.values())


def _planned_revision_inventory_entries(
    revision_id: str,
    fingerprint: SkillTreeFingerprint,
) -> tuple[tuple[str, str, str], ...]:
    prefix = PurePosixPath("revisions") / revision_id
    directories = {prefix.as_posix()}
    files: list[tuple[str, str, str]] = []
    for relative, _mode, digest in fingerprint.entries:
        relative_path = PurePosixPath(relative)
        parent = relative_path.parent
        while parent != PurePosixPath("."):
            directories.add((prefix / parent).as_posix())
            parent = parent.parent
        files.append(((prefix / relative_path).as_posix(), "file", digest))
    return tuple(
        sorted(
            [(relative, "directory", "-") for relative in directories],
            key=lambda entry: entry[0],
        )
        + sorted(files)
    )


def _stable_plain_file_digest(path: Path, *, label: str) -> str:
    try:
        before = path.lstat()
        if (
            _is_link_or_reparse(path, before)
            or not stat.S_ISREG(before.st_mode)
            or before.st_nlink > 1
        ):
            raise OSError("inventory file is not one plain unlinked file")
        content = path.read_bytes()
        after = path.lstat()
    except OSError:
        raise SkillLibraryError((
            _revision_issue(label, "inventory file could not be read as one stable plain file"),
        )) from None
    if (
        _is_link_or_reparse(path, after)
        or not stat.S_ISREG(after.st_mode)
        or after.st_nlink > 1
        or not os.path.samestat(before, after)
        or before.st_mtime_ns != after.st_mtime_ns
        or after.st_size != len(content)
    ):
        raise SkillLibraryError((
            _revision_issue(label, "inventory file changed while it was fingerprinted"),
        ))
    return hashlib.sha256(content).hexdigest()


def _library_inventory(
    library_root: Path,
    *,
    ignored_names: Collection[str] = (),
) -> _InventoryFingerprint:
    if not _is_plain_directory(library_root):
        raise SkillLibraryError((
            _revision_issue("skill-library", "Skill Library root must be one plain directory"),
        ))
    ignored = set(ignored_names)
    entries: list[tuple[str, str, str]] = []
    canonical_names: dict[str, str] = {}
    try:
        children = sorted(os.scandir(library_root), key=lambda item: (item.name.casefold(), item.name))
    except OSError:
        raise SkillLibraryError((
            _revision_issue("skill-library", "Skill Library inventory could not be enumerated"),
        )) from None
    for child in children:
        if child.name in ignored:
            continue
        path = Path(child.path)
        try:
            normalized = normalize_relative_path(child.name)
            metadata = path.lstat()
        except (OSError, RuntimeError, ValueError):
            raise SkillLibraryError((
                _revision_issue("skill-library", "Skill Library contains an unsafe child entry"),
            )) from None
        if normalized != child.name or not _valid_skill_id(normalized):
            raise SkillLibraryError((
                _revision_issue("skill-library", "Skill Library children must be canonical Skill ID directories"),
            ))
        owner = canonical_names.get(normalized.casefold())
        if owner is not None and owner != normalized:
            raise SkillLibraryError((
                _revision_issue("skill-library", "Skill Library child names collide portably"),
            ))
        canonical_names[normalized.casefold()] = normalized
        if _is_link_or_reparse(path, metadata) or not stat.S_ISDIR(metadata.st_mode):
            raise SkillLibraryError((
                _revision_issue("skill-library", "Skill Library children must be plain directories"),
            ))
        entries.append((normalized, "directory", "-"))
    return _inventory_digest(entries)


def _skill_inventory(
    skill_root: Path,
    *,
    require_metadata: bool = True,
    ignored_relative_roots: Collection[str] = (),
) -> _InventoryFingerprint:
    if not _is_plain_directory(skill_root):
        raise SkillLibraryError((
            _revision_issue("skill", "Skill root must be one plain directory"),
        ))
    ignored = tuple(sorted(ignored_relative_roots))
    entries: list[tuple[str, str, str]] = []
    canonical_paths: dict[str, str] = {}

    def is_ignored(relative: str) -> bool:
        return any(relative == root or relative.startswith(f"{root}/") for root in ignored)

    def add_path(relative: str, kind: str, digest: str) -> None:
        key = relative.casefold()
        owner = canonical_paths.get(key)
        if owner is not None and owner != relative:
            raise SkillLibraryError((
                _revision_issue("skill", "Skill inventory paths collide portably"),
            ))
        canonical_paths[key] = relative
        entries.append((relative, kind, digest))

    def walk(directory: Path) -> None:
        try:
            children = sorted(os.scandir(directory), key=lambda item: (item.name.casefold(), item.name))
        except OSError:
            raise SkillLibraryError((
                _revision_issue("skill", "Skill inventory could not be enumerated"),
            )) from None
        for child in children:
            path = Path(child.path)
            raw = path.relative_to(skill_root).as_posix()
            if is_ignored(raw):
                continue
            try:
                relative = normalize_relative_path(raw)
                metadata = path.lstat()
            except (OSError, RuntimeError, ValueError):
                raise SkillLibraryError((
                    _revision_issue("skill", "Skill inventory contains an unsafe path"),
                )) from None
            if raw != relative:
                raise SkillLibraryError((
                    _revision_issue("skill", "Skill inventory paths must use canonical POSIX spelling"),
                ))
            if _is_link_or_reparse(path, metadata):
                raise SkillLibraryError((
                    _revision_issue(relative, "Skill inventory must not contain links or reparse points"),
                ))
            if stat.S_ISDIR(metadata.st_mode):
                add_path(relative, "directory", "-")
                walk(path)
            elif stat.S_ISREG(metadata.st_mode):
                add_path(relative, "file", _stable_plain_file_digest(path, label=relative))
            else:
                raise SkillLibraryError((
                    _revision_issue(relative, "Skill inventory contains a non-regular entry"),
                ))

    try:
        direct = {entry.name for entry in os.scandir(skill_root)}
    except OSError:
        raise SkillLibraryError((
            _revision_issue("skill", "Skill inventory could not be enumerated"),
        )) from None
    expected = {"revisions", "skill.json"} if require_metadata else {"revisions"}
    ignored_direct = {root for root in ignored if "/" not in root}
    if direct - ignored_direct != expected:
        raise SkillLibraryError((
            _revision_issue("skill", "Skill directory must contain exactly skill.json and revisions"),
        ))
    revisions = skill_root / "revisions"
    if not _is_plain_directory(revisions):
        raise SkillLibraryError((
            _revision_issue("revisions", "Skill revisions must be one plain directory"),
        ))
    try:
        revision_children = tuple(os.scandir(revisions))
    except OSError:
        raise SkillLibraryError((
            _revision_issue("revisions", "Skill revisions could not be enumerated"),
        )) from None
    for child in revision_children:
        relative = f"revisions/{child.name}"
        if is_ignored(relative):
            continue
        if not _valid_revision_id(child.name):
            raise SkillLibraryError((
                _revision_issue("revisions", "revision directories must use canonical revision IDs"),
            ))
        revision_root = Path(child.path)
        issues = _validate_skill_revision_internal(
            revision_root,
            skill_id=skill_root.name,
            revision_id=child.name,
            invocation_mode=None,
            allow_reviewed_scripts=None,
        )
        if issues:
            raise SkillLibraryError(issues)
    if require_metadata:
        metadata = load_skill_metadata(skill_root / "skill.json", source="skill.json")
        available_revisions = {child.name for child in revision_children}
        for pointer in (metadata.active_revision, metadata.review_revision):
            if pointer is not None and pointer not in available_revisions:
                raise SkillLibraryError((
                    _revision_issue(
                        "skill.json",
                        "Skill metadata pointers must name present immutable revision directories",
                    ),
                ))
    walk(skill_root)
    return _inventory_digest(entries)


def _library_skill_children(library_root: Path) -> Iterator[Path]:
    try:
        entries = sorted(os.scandir(library_root), key=lambda item: (item.name.casefold(), item.name))
    except OSError:
        return
    for entry in entries:
        path = Path(entry.path)
        try:
            metadata = path.lstat()
        except OSError:
            continue
        if stat.S_ISDIR(metadata.st_mode) and not _is_link_or_reparse(path, metadata):
            yield path


def _has_sync_conflict(skill_root: Path, skill_id: str) -> bool:
    try:
        siblings = tuple(os.scandir(skill_root.parent))
    except OSError:
        return True
    normalized_id = skill_id.casefold()
    for entry in siblings:
        lowered = entry.name.casefold()
        if lowered == normalized_id and entry.name != skill_id:
            return True
        if not lowered.startswith(normalized_id) or lowered == normalized_id:
            continue
        suffix = lowered[len(normalized_id):]
        if (
            re.fullmatch(r"\s*\([^)]*conflict[^)]*\)", suffix)
            or re.fullmatch(r"\s*\([0-9]+\)", suffix)
            or re.fullmatch(r"(?:\s+-\s+|[\s_-]+)copy(?:\s*\([0-9]+\))?", suffix)
            or re.fullmatch(r"[\s_-]+conflicted(?:[\s_-]+copy)?", suffix)
        ):
            return True
    try:
        skill_metadata = skill_root.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if _is_link_or_reparse(skill_root, skill_metadata) or not stat.S_ISDIR(
        skill_metadata.st_mode
    ):
        return True
    try:
        entries = tuple(os.scandir(skill_root))
    except OSError:
        return True
    for entry in entries:
        lowered = entry.name.casefold()
        if "conflict" in lowered or "conflicted" in lowered:
            return True
        if lowered.startswith("skill") and lowered.endswith(".json") and entry.name != "skill.json":
            return True
    return False


def _draft_failure(code: str, message: str, *, issue_codes: tuple[str, ...] = ()) -> OperationResult:
    evidence: dict[str, object] = {}
    if issue_codes:
        evidence["issueCodes"] = issue_codes
    return _result(
        "blocked",
        code,
        message,
        "Preserve every existing Skill revision and create a new plan from current canonical bytes.",
        evidence,
    )


def _validate_draft_request(request: SkillDraftRequest) -> tuple[Issue, ...]:
    issues: list[Issue] = []
    if not _valid_skill_id(request.skill_id):
        issues.append(_issue("SKILL_ID", "request.skill_id", "Draft Skill ID is invalid"))
    if not _valid_display_name(request.display_name):
        issues.append(_issue("SKILL_DISPLAY_NAME", "request.display_name", "Draft display name is invalid"))
    if not isinstance(request.invocation_mode, SkillInvocationMode):
        issues.append(_issue("SKILL_INVOCATION_MODE", "request.invocation_mode", "Draft invocation mode is invalid"))
    if type(request.allow_reviewed_scripts) is not bool:
        issues.append(_issue("SKILL_METADATA_TYPE", "request.allow_reviewed_scripts", "Draft Script permission must be boolean"))
    if not isinstance(request.source_revision, Path):
        issues.append(_issue("SKILL_REVISION_INVALID", "request.source_revision", "Draft source must be an explicit Path"))
    if type(request.revision_date) is not date:
        issues.append(_issue("SKILL_REVISION_INVALID", "request.revision_date", "Draft revision date is invalid"))
    if request.expected_metadata_sha256 is not None and (
        not isinstance(request.expected_metadata_sha256, str)
        or _DIGEST.fullmatch(request.expected_metadata_sha256) is None
    ):
        issues.append(_issue("SKILL_CHANGED", "request.expected_metadata_sha256", "expected metadata fingerprint is invalid"))
    return _sorted_issues(issues)


def plan_skill_draft(
    library_root: Path, request: SkillDraftRequest
) -> SkillDraftPlan | OperationResult:
    """Purely validate and fingerprint a requested inactive Skill revision."""
    request_issues = _validate_draft_request(request)
    if request_issues:
        return _draft_failure(
            "SKILL_REVISION_INVALID",
            "Skill Draft request is invalid",
            issue_codes=tuple(sorted({issue.code for issue in request_issues})),
        )
    if not _is_plain_directory(library_root):
        return _draft_failure("PATH_OUTSIDE_ROOT", "Skill Library root must be one existing plain directory")
    try:
        library_inventory = _library_inventory(library_root)
    except SkillLibraryError:
        return _draft_failure("SKILL_CHANGED", "Skill Library inventory is not canonical")
    assert isinstance(request.source_revision, Path)
    if not _is_plain_directory(request.source_revision):
        return _draft_failure(
            "SKILL_REVISION_INVALID", "Skill Draft source must be one plain directory"
        )
    try:
        source = request.source_revision.resolve(strict=True)
    except (OSError, RuntimeError):
        return _draft_failure("SKILL_REVISION_INVALID", "Skill Draft source could not be resolved")
    if not _is_plain_directory(source):
        return _draft_failure("SKILL_REVISION_INVALID", "Skill Draft source must be one plain directory")

    matching_children = [
        child for child in _library_skill_children(library_root)
        if child.name.casefold() == request.skill_id.casefold()
    ]
    if len(matching_children) > 1 or (
        matching_children and matching_children[0].name != request.skill_id
    ):
        return _draft_failure("SKILL_CHANGED", "Skill directory identity is ambiguous")
    skill_root = library_root / request.skill_id
    if _has_sync_conflict(skill_root, request.skill_id):
        return _draft_failure(
            "SKILL_CHANGED", "synchronization conflict copy requires operator reconciliation"
        )
    existing: SkillMetadata | None = None
    skill_inventory: _InventoryFingerprint | None = None
    if matching_children:
        metadata_path = skill_root / "skill.json"
        try:
            metadata_content, existing = _read_metadata_snapshot(metadata_path)
        except (OSError, SkillLibraryError):
            return _draft_failure("SKILL_CHANGED", "existing Skill metadata is invalid or unreadable")
        metadata_sha = hashlib.sha256(metadata_content).hexdigest()
        if request.expected_metadata_sha256 != metadata_sha:
            return _draft_failure("SKILL_CHANGED", "existing Skill metadata does not match the requested fingerprint")
        if existing.status is SkillStatus.RETIRED:
            return _draft_failure("SKILL_CHANGED", "retired Skill metadata cannot receive an implicit Draft update")
        if (
            existing.id != request.skill_id
            or existing.display_name != request.display_name
            or existing.invocation_mode is not request.invocation_mode
            or existing.allow_reviewed_scripts is not request.allow_reviewed_scripts
        ):
            return _draft_failure("SKILL_CHANGED", "Draft request does not match existing Skill identity or behavior")
        try:
            skill_inventory = _skill_inventory(skill_root)
        except SkillLibraryError:
            return _draft_failure("SKILL_CHANGED", "existing Skill inventory is not canonical")
    elif request.expected_metadata_sha256 is not None or skill_root.exists():
        return _draft_failure("SKILL_CHANGED", "new Skill target changed before planning")

    try:
        fingerprint = fingerprint_skill_revision(source, revision_date=request.revision_date)
    except SkillLibraryError as error:
        return _draft_failure(
            "SKILL_REVISION_INVALID",
            "Skill Draft revision could not be fingerprinted",
            issue_codes=tuple(sorted({issue.code for issue in error.issues})),
        )
    revision_issues = _validate_skill_revision_internal(
        source,
        skill_id=request.skill_id,
        revision_id=fingerprint.revision_id,
        invocation_mode=request.invocation_mode,
        allow_reviewed_scripts=request.allow_reviewed_scripts,
        require_sources=True,
    )
    if revision_issues:
        return _draft_failure(
            "SKILL_REVISION_INVALID",
            "Skill Draft revision failed deterministic validation",
            issue_codes=tuple(sorted({issue.code for issue in revision_issues})),
        )

    if existing is not None and existing.active_revision == fingerprint.revision_id:
        return _draft_failure(
            "SKILL_CHANGED",
            "review revision must differ from the current active revision",
        )

    target = skill_root / "revisions" / fingerprint.revision_id
    if target.exists():
        try:
            target_fingerprint = fingerprint_skill_revision(target, revision_date=request.revision_date)
        except SkillLibraryError:
            return _draft_failure("SKILL_CHANGED", "existing revision target is invalid")
        if target_fingerprint != fingerprint:
            return _draft_failure("SKILL_CHANGED", "revision ID collides with different immutable bytes")
    return SkillDraftPlan(
        skill_id=request.skill_id,
        display_name=request.display_name,
        invocation_mode=request.invocation_mode,
        allow_reviewed_scripts=request.allow_reviewed_scripts,
        revision_id=fingerprint.revision_id,
        revision_digest=fingerprint.tree_digest,
        source_revision=source,
        expected_metadata_sha256=request.expected_metadata_sha256,
        staged_files=tuple(relative for relative, _mode, _digest in fingerprint.entries),
        library_inventory_digest=library_inventory.digest,
        skill_inventory_digest=(skill_inventory.digest if skill_inventory is not None else None),
    )


def _copy_revision_tree(source: Path, target: Path) -> None:
    if target.exists():
        if not _is_plain_directory(target) or tuple(os.scandir(target)):
            raise FileExistsError("revision target is not one empty reserved directory")
    else:
        target.mkdir(mode=0o755)
    target.chmod(0o755)
    source_files = _walk_revision_files(source)
    directories = sorted(
        {
            parent
            for file in source_files
            for parent in file.relative_to(source).parents
            if str(parent) != "."
        },
        key=lambda item: (len(item.parts), item.as_posix()),
    )
    for relative in directories:
        directory = target / relative
        directory.mkdir(mode=0o755)
        directory.chmod(0o755)
    for source_file in source_files:
        relative = source_file.relative_to(source)
        source_metadata = source_file.lstat()
        if _is_link_or_reparse(source_file, source_metadata) or source_metadata.st_nlink > 1:
            raise OSError("source changed to a link")
        destination = target / relative
        content = source_file.read_bytes()
        final_source_metadata = source_file.lstat()
        if (
            _is_link_or_reparse(source_file, final_source_metadata)
            or final_source_metadata.st_nlink > 1
            or not os.path.samestat(source_metadata, final_source_metadata)
            or source_metadata.st_mtime_ns != final_source_metadata.st_mtime_ns
            or final_source_metadata.st_size != len(content)
        ):
            raise OSError("source changed while copied")
        with destination.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        relative_text = relative.as_posix()
        destination.chmod(0o755 if relative_text.startswith("scripts/") else 0o644)


def _remove_exact_stage(stage: Path, fingerprint: SkillTreeFingerprint) -> bool:
    try:
        stage_fingerprint = fingerprint_skill_revision(
            stage, revision_date=datetime.strptime(fingerprint.revision_id[:8], "%Y%m%d").date()
        )
        if stage_fingerprint != fingerprint:
            return False
        files = _walk_revision_files(stage)
        for path in files:
            path.unlink()
        directories = sorted(
            (path for path in stage.rglob("*") if path.is_dir()),
            key=lambda item: len(item.parts),
            reverse=True,
        )
        for directory in directories:
            directory.rmdir()
        stage.rmdir()
    except (OSError, RuntimeError, SkillLibraryError, ValueError):
        return False
    return True


def _current_metadata_for_plan(
    skill_root: Path, plan: SkillDraftPlan
) -> tuple[bytes | None, SkillMetadata | None] | None:
    metadata_path = skill_root / "skill.json"
    if plan.expected_metadata_sha256 is None:
        if metadata_path.exists():
            return None
        return None, None
    try:
        content, metadata = _read_metadata_snapshot(metadata_path)
    except (OSError, SkillLibraryError):
        return None
    if hashlib.sha256(content).hexdigest() != plan.expected_metadata_sha256:
        return None
    if (
        metadata.id != plan.skill_id
        or metadata.display_name != plan.display_name
        or metadata.invocation_mode is not plan.invocation_mode
        or metadata.allow_reviewed_scripts is not plan.allow_reviewed_scripts
        or metadata.status is SkillStatus.RETIRED
    ):
        return None
    return content, metadata


def _fingerprint_for_plan(path: Path, plan: SkillDraftPlan) -> SkillTreeFingerprint | None:
    try:
        fingerprint = fingerprint_skill_revision(
            path, revision_date=datetime.strptime(plan.revision_id[:8], "%Y%m%d").date()
        )
    except (SkillLibraryError, ValueError):
        return None
    if (
        fingerprint.revision_id != plan.revision_id
        or fingerprint.tree_digest != plan.revision_digest
        or tuple(relative for relative, _mode, _digest in fingerprint.entries) != plan.staged_files
    ):
        return None
    return fingerprint


def _lstat_exists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def _draft_inventory_snapshot(
    library_root: Path,
    plan: SkillDraftPlan,
) -> tuple[_InventoryFingerprint, _InventoryFingerprint | None] | None:
    try:
        library_inventory = _library_inventory(library_root)
    except SkillLibraryError:
        return None
    if library_inventory.digest != plan.library_inventory_digest:
        return None
    skill_root = library_root / plan.skill_id
    if plan.skill_inventory_digest is None:
        return (library_inventory, None) if not _lstat_exists(skill_root) else None
    try:
        skill_inventory = _skill_inventory(skill_root)
    except SkillLibraryError:
        return None
    if skill_inventory.digest != plan.skill_inventory_digest:
        return None
    return library_inventory, skill_inventory


def _draft_after_revision_promotion(
    library_root: Path,
    skill_root: Path,
    plan: SkillDraftPlan,
) -> None:
    """No-op seam for deterministic race-injection tests."""


def _apply_skill_draft_locked(library_root: Path, plan: SkillDraftPlan) -> OperationResult:
    if not _is_plain_directory(library_root) or not _valid_skill_id(plan.skill_id):
        return _draft_failure("PATH_OUTSIDE_ROOT", "planned Skill Library path is no longer safe")
    original_inventories = _draft_inventory_snapshot(library_root, plan)
    if original_inventories is None:
        return _draft_failure("SKILL_CHANGED", "Skill Library or target inventory changed after planning")
    original_library_inventory, original_skill_inventory = original_inventories
    source_fingerprint = _fingerprint_for_plan(plan.source_revision, plan)
    if source_fingerprint is None:
        return _draft_failure("SKILL_CHANGED", "staged Skill source changed after planning")
    source_issues = _validate_skill_revision_internal(
        plan.source_revision,
        skill_id=plan.skill_id,
        revision_id=plan.revision_id,
        invocation_mode=plan.invocation_mode,
        allow_reviewed_scripts=plan.allow_reviewed_scripts,
        require_sources=True,
    )
    if source_issues:
        return _draft_failure("SKILL_CHANGED", "staged Skill source no longer validates")

    skill_root = library_root / plan.skill_id
    if _has_sync_conflict(skill_root, plan.skill_id):
        return _draft_failure("SKILL_CHANGED", "synchronization conflict copy requires operator reconciliation")
    current = _current_metadata_for_plan(skill_root, plan)
    if current is None:
        return _draft_failure("SKILL_CHANGED", "Skill metadata changed after planning")
    current_bytes, current_metadata = current
    new_skill = current_metadata is None
    current_inventories = _draft_inventory_snapshot(library_root, plan)
    if current_inventories != original_inventories:
        return _draft_failure("SKILL_CHANGED", "Skill Library or target inventory changed before mutation")
    if new_skill:
        try:
            skill_root.mkdir()
        except FileExistsError:
            return _draft_failure("SKILL_CHANGED", "new Skill target appeared after planning")
        except OSError:
            return _result(
                "failed", "SKILL_DRAFT_WRITE_FAILED", "new Skill directory could not be reserved",
                "Preserve the synchronized target and re-plan after inspecting ownership.",
            )
    elif not _is_plain_directory(skill_root):
        return _draft_failure("SKILL_CHANGED", "existing Skill directory identity changed")

    revisions = skill_root / "revisions"
    try:
        if revisions.exists():
            if not _is_plain_directory(revisions):
                raise OSError("invalid revisions directory")
        else:
            revisions.mkdir()
    except OSError:
        return _result(
            "failed", "SKILL_DRAFT_WRITE_FAILED", "immutable revision container could not be prepared",
            "Preserve the unreferenced Skill directory and retry only after inspection.",
            {"skillId": plan.skill_id},
        )

    target = revisions / plan.revision_id
    stage: Path | None = None
    target_fingerprint: SkillTreeFingerprint | None = None
    if target.exists():
        target_fingerprint = _fingerprint_for_plan(target, plan)
        if target_fingerprint is None:
            return _draft_failure("SKILL_CHANGED", "immutable revision collision contains different bytes")
    else:
        stage = revisions / f".{plan.revision_id}.{uuid.uuid4().hex}.staging"
        try:
            _copy_revision_tree(plan.source_revision, stage)
            staged_fingerprint = _fingerprint_for_plan(stage, plan)
            if staged_fingerprint is None or _fingerprint_for_plan(plan.source_revision, plan) is None:
                raise ValueError("staged revision differs from the immutable plan")
            target.mkdir()
            _copy_revision_tree(stage, target)
            target_fingerprint = _fingerprint_for_plan(target, plan)
            if target_fingerprint is None:
                raise ValueError("promoted immutable revision differs from the plan")
        except FileExistsError:
            target_fingerprint = _fingerprint_for_plan(target, plan)
            if target_fingerprint is None:
                return _draft_failure("SKILL_CHANGED", "immutable revision target raced with different bytes")
        except (OSError, RuntimeError, SkillLibraryError, ValueError):
            return _result(
                "failed", "SKILL_DRAFT_WRITE_FAILED", "immutable revision staging or promotion failed",
                "Preserve every staged and unreferenced revision directory for inspection.",
                {"skillId": plan.skill_id, "revisionId": plan.revision_id},
            )
    assert target_fingerprint is not None

    ignored_revision_roots = (
        (f"revisions/{stage.name}",) if stage is not None else ()
    )
    try:
        expected_library_inventory = original_library_inventory
        if new_skill:
            expected_library_inventory = _inventory_with_entries(
                expected_library_inventory,
                ((plan.skill_id, "directory", "-"),),
            )
        expected_promoted_inventory = (
            original_skill_inventory
            if original_skill_inventory is not None
            else _inventory_digest(())
        )
        if new_skill:
            expected_promoted_inventory = _inventory_with_entries(
                expected_promoted_inventory,
                (("revisions", "directory", "-"),),
            )
        revision_root_entry = f"revisions/{plan.revision_id}"
        revision_was_in_baseline = any(
            entry[0] == revision_root_entry
            for entry in expected_promoted_inventory.entries
        )
        if not revision_was_in_baseline:
            expected_promoted_inventory = _inventory_with_entries(
                expected_promoted_inventory,
                _planned_revision_inventory_entries(
                    plan.revision_id,
                    source_fingerprint,
                ),
            )
    except SkillLibraryError:
        return _result(
            "failed",
            "SKILL_DRAFT_VERIFICATION_FAILED",
            "planned Skill inventory delta could not be constructed",
            "Preserve every staged and unreferenced revision for inspection.",
            {"skillId": plan.skill_id, "revisionId": plan.revision_id},
        )

    try:
        _draft_after_revision_promotion(library_root, skill_root, plan)
    except Exception:
        return _result(
            "failed",
            "SKILL_DRAFT_VERIFICATION_FAILED",
            "post-promotion verification hook failed",
            "Preserve every staged and unreferenced revision for inspection.",
            {"skillId": plan.skill_id, "revisionId": plan.revision_id},
        )

    if current_metadata is None:
        candidate = SkillMetadata(
            plan.skill_id,
            plan.display_name,
            SkillStatus.DRAFT,
            plan.invocation_mode,
            plan.allow_reviewed_scripts,
            None,
            plan.revision_id,
        )
        completed_code = "SKILL_DRAFT_CREATED"
    else:
        candidate = SkillMetadata(
            current_metadata.id,
            current_metadata.display_name,
            current_metadata.status,
            current_metadata.invocation_mode,
            current_metadata.allow_reviewed_scripts,
            current_metadata.active_revision,
            plan.revision_id,
        )
        completed_code = "SKILL_DRAFT_UPDATED"
    candidate_bytes = _metadata_bytes(candidate)
    expected_activated_inventory = _inventory_with_file_content(
        expected_promoted_inventory,
        "skill.json",
        candidate_bytes,
    )
    try:
        parse_skill_metadata_data(_metadata_to_data(candidate), "skill.json")
    except SkillLibraryError:
        return _draft_failure(
            "SKILL_CHANGED", "planned metadata pointers no longer form a valid Draft state"
        )
    metadata_path = skill_root / "skill.json"
    metadata_stage = library_root / f".{plan.skill_id}.skill.json.{uuid.uuid4().hex}.staging"
    try:
        with metadata_stage.open("xb") as handle:
            handle.write(candidate_bytes)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        return _result(
            "failed", "SKILL_DRAFT_WRITE_FAILED", "Skill metadata activation candidate could not be staged",
            "Preserve the promoted unreferenced revision and retry from current bytes.",
            {"skillId": plan.skill_id, "revisionId": plan.revision_id, "unreferencedRevision": True},
        )

    boundary = _current_metadata_for_plan(skill_root, plan)
    try:
        boundary_library_inventory = _library_inventory(
            library_root, ignored_names=(metadata_stage.name,)
        )
        boundary_skill_inventory = _skill_inventory(
            skill_root,
            require_metadata=not new_skill,
            ignored_relative_roots=ignored_revision_roots,
        )
    except SkillLibraryError:
        boundary_library_inventory = None
        boundary_skill_inventory = None
    if (
        boundary is None
        or boundary[0] != current_bytes
        or _has_sync_conflict(skill_root, plan.skill_id)
        or boundary_library_inventory is None
        or boundary_skill_inventory is None
        or boundary_library_inventory.digest != expected_library_inventory.digest
        or boundary_skill_inventory.digest != expected_promoted_inventory.digest
    ):
        return _result(
            "blocked",
            "SKILL_CHANGED",
            "Skill metadata changed at the local activation boundary",
            "Preserve the promoted immutable revision and re-plan from current synchronized bytes.",
            {
                "skillId": plan.skill_id,
                "revisionId": plan.revision_id,
                "unreferencedRevision": True,
                "metadataCandidate": metadata_stage.name,
            },
        )
    if _fingerprint_for_plan(target, plan) is None or _fingerprint_for_plan(plan.source_revision, plan) is None:
        return _result(
            "blocked",
            "SKILL_CHANGED",
            "Skill revision changed at the local activation boundary",
            "Preserve the promoted immutable revision and re-plan from current synchronized bytes.",
            {
                "skillId": plan.skill_id,
                "revisionId": plan.revision_id,
                "unreferencedRevision": True,
            },
        )
    try:
        os.replace(metadata_stage, metadata_path)
    except OSError:
        return _result(
            "failed", "SKILL_DRAFT_WRITE_FAILED", "atomic Skill metadata activation failed",
            "Preserve the metadata candidate and unreferenced immutable revision for recovery.",
            {"skillId": plan.skill_id, "revisionId": plan.revision_id, "unreferencedRevision": True},
        )
    try:
        activated_bytes, activated = _read_metadata_snapshot(metadata_path)
    except (OSError, SkillLibraryError):
        return _result(
            "failed", "SKILL_DRAFT_VERIFICATION_FAILED", "activated Skill metadata could not be verified",
            "Preserve the active metadata and every immutable revision for operator inspection.",
            {"skillId": plan.skill_id, "revisionId": plan.revision_id},
        )
    try:
        activated_inventory = _skill_inventory(
            skill_root,
            ignored_relative_roots=ignored_revision_roots,
        )
    except SkillLibraryError:
        activated_inventory = None
    if (
        activated_bytes != candidate_bytes
        or activated != candidate
        or _fingerprint_for_plan(target, plan) is None
        or activated_inventory is None
        or activated_inventory.digest != expected_activated_inventory.digest
    ):
        return _result(
            "failed", "SKILL_DRAFT_VERIFICATION_FAILED", "activated Skill Draft differs from the validated plan",
            "Preserve the active metadata and every immutable revision for operator inspection.",
            {"skillId": plan.skill_id, "revisionId": plan.revision_id},
        )
    evidence: dict[str, object] = {
        "skillId": plan.skill_id,
        "revisionId": plan.revision_id,
        "revisionDigest": plan.revision_digest,
    }
    if stage is not None and not _remove_exact_stage(stage, source_fingerprint):
        evidence["stagingPreserved"] = stage.name
    return _result(
        "completed", completed_code, "immutable Skill Draft revision is awaiting explicit activation approval",
        "Review the exact revision and create a revision-specific SkillActivationApproval before activation.",
        evidence,
    )


def _run_locked(library_root: Path, operation) -> OperationResult:
    try:
        lock = acquire_machine_lock(library_root, namespace="skill")
    except LockContendedError:
        return _result(
            "blocked", "SKILL_LOCKED", "another local cooperative Skill writer holds the lock",
            "Wait for the local writer to finish, then re-plan from synchronized bytes.",
        )
    except LockSecurityError:
        return _result(
            "failed", "SKILL_LOCK_FAILED", "machine-local Skill lock security validation failed",
            "Repair the owner-only machine-local lock area without deleting canonical revisions.",
        )
    except LockUnavailableError:
        return _result(
            "blocked", "SKILL_ADVISORY_LOCK_UNAVAILABLE", "required secure cooperative locks are unavailable",
            "Use a supported POSIX flock or Windows msvcrt runtime and owner-only local filesystem.",
        )
    result: OperationResult | None = None
    released = False
    try:
        result = operation()
    finally:
        try:
            lock.release()
            released = True
        except LockReleaseError:
            released = False
    if not released:
        evidence = dict(result.evidence) if result is not None else {}
        evidence["operationCode"] = result.code if result is not None else "SKILL_OPERATION_INTERRUPTED"
        return _result(
            "failed", "SKILL_LOCK_RELEASE_FAILED", "cooperative Skill lock did not release cleanly",
            "Inspect the local writer process; do not delete canonical revisions or the persistent lock path.",
            evidence,
        )
    if result is None:
        return _result(
            "failed", "SKILL_OPERATION_INTERRUPTED", "Skill operation ended without a structured result",
            "Inspect all preserved synchronized files and re-plan.",
        )
    return result


def apply_skill_draft(
    library_root: Path, plan: SkillDraftPlan
) -> OperationResult:
    """Apply one locally serialized Draft without activation or installation."""
    return _run_locked(library_root, lambda: _apply_skill_draft_locked(library_root, plan))


def _sources_digest(revision_root: Path) -> str | None:
    path = revision_root / "references" / "sources.md"
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return _EMPTY_SOURCES_DIGEST
    except OSError:
        return None


def _approval_matches(
    approval: SkillActivationApproval,
    metadata: SkillMetadata,
    fingerprint: SkillTreeFingerprint,
    sources_digest: str,
) -> bool:
    return (
        isinstance(approval.approval_id, str)
        and approval.approval_id == approval.approval_id.strip()
        and 0 < len(approval.approval_id) <= 128
        and not any(
            ord(character) < 32 or ord(character) == 127
            for character in approval.approval_id
        )
        and approval.skill_id == metadata.id
        and approval.review_revision == metadata.review_revision
        and approval.revision_digest == fingerprint.tree_digest
        and approval.invocation_mode is metadata.invocation_mode
        and type(approval.allow_reviewed_scripts) is bool
        and approval.allow_reviewed_scripts is metadata.allow_reviewed_scripts
        and approval.replaced_active_revision == metadata.active_revision
        and approval.sources_digest == sources_digest
        and _DIGEST.fullmatch(approval.revision_digest) is not None
        and _DIGEST.fullmatch(approval.sources_digest) is not None
        and (
            approval.forward_test_digest is None
            or (
                isinstance(approval.forward_test_digest, str)
                and _DIGEST.fullmatch(approval.forward_test_digest) is not None
            )
        )
    )


def _activation_snapshot(
    library_root: Path,
    *,
    approval: SkillActivationApproval,
    expected_metadata_sha256: str,
) -> tuple[bytes, SkillMetadata, SkillTreeFingerprint, str] | OperationResult:
    if (
        not _is_plain_directory(library_root)
        or not _valid_skill_id(approval.skill_id)
        or not isinstance(expected_metadata_sha256, str)
        or _DIGEST.fullmatch(expected_metadata_sha256) is None
    ):
        return _result(
            "blocked", "SKILL_APPROVAL_REQUIRED", "activation request lacks a valid revision-specific approval",
            "Obtain a fresh human approval record for the exact current Skill revision.",
        )
    skill_root = library_root / approval.skill_id
    if _has_sync_conflict(skill_root, approval.skill_id):
        return _result(
            "blocked", "SKILL_CHANGED", "synchronization conflict copy requires operator reconciliation",
            "Reconcile synchronized conflict copies without deleting revisions, then request fresh approval.",
        )
    metadata_path = skill_root / "skill.json"
    try:
        metadata_bytes, metadata = _read_metadata_snapshot(metadata_path)
    except FileNotFoundError:
        return _result(
            "blocked", "SKILL_APPROVAL_REQUIRED", "approved Skill identity does not name current canonical metadata",
            "Obtain a fresh human approval record for the exact current Skill identity.",
        )
    except (OSError, SkillLibraryError):
        return _result(
            "blocked", "SKILL_CHANGED", "current Skill metadata is invalid or unreadable",
            "Repair or reconcile canonical metadata, then create a fresh activation plan.",
        )
    if hashlib.sha256(metadata_bytes).hexdigest() != expected_metadata_sha256:
        return _result(
            "blocked", "SKILL_CHANGED", "Skill metadata changed from the expected fingerprint",
            "Re-read current metadata and obtain fresh revision-specific approval.",
        )
    if metadata.status is SkillStatus.RETIRED or metadata.review_revision is None:
        return _result(
            "blocked", "SKILL_APPROVAL_REQUIRED", "Skill has no activatable reviewed revision",
            "Prepare and review a valid Draft revision before requesting activation.",
        )
    revision_root = skill_root / "revisions" / metadata.review_revision
    issues = _validate_skill_revision_internal(
        revision_root,
        skill_id=metadata.id,
        revision_id=metadata.review_revision,
        invocation_mode=metadata.invocation_mode,
        allow_reviewed_scripts=metadata.allow_reviewed_scripts,
    )
    if issues:
        return _result(
            "blocked", "SKILL_CHANGED", "reviewed Skill revision no longer validates",
            "Preserve the revision and create a new Draft from validated immutable bytes.",
            {"issueCodes": tuple(sorted({issue.code for issue in issues}))},
        )
    match = _REVISION_ID.fullmatch(metadata.review_revision)
    assert match is not None
    try:
        fingerprint = fingerprint_skill_revision(
            revision_root,
            revision_date=datetime.strptime(match.group("day"), "%Y%m%d").date(),
        )
    except (SkillLibraryError, ValueError):
        return _result(
            "blocked", "SKILL_CHANGED", "reviewed Skill revision changed during validation",
            "Preserve the revision and create a fresh review from current bytes.",
        )
    sources_digest = _sources_digest(revision_root)
    if sources_digest is None:
        return _result(
            "blocked", "SKILL_CHANGED", "reviewed Skill sources no longer match canonical bytes",
            "Preserve the revision and create a fresh review from current bytes.",
        )
    if not _approval_matches(approval, metadata, fingerprint, sources_digest):
        return _result(
            "blocked", "SKILL_APPROVAL_REQUIRED", "approval does not match every current revision-specific field",
            "Obtain concrete human approval for the exact Skill, revision, behavior, Scripts, sources, tests, and replaced pointer.",
        )
    return metadata_bytes, metadata, fingerprint, sources_digest


def plan_skill_activation(
    library_root: Path,
    *,
    approval: SkillActivationApproval,
    expected_metadata_sha256: str,
) -> SkillActivationPlan | OperationResult:
    """Purely bind a caller-supplied human approval to current immutable bytes."""
    snapshot = _activation_snapshot(
        library_root,
        approval=approval,
        expected_metadata_sha256=expected_metadata_sha256,
    )
    if isinstance(snapshot, OperationResult):
        return snapshot
    try:
        library_inventory = _library_inventory(library_root)
        skill_inventory = _skill_inventory(library_root / approval.skill_id)
    except (AttributeError, SkillLibraryError):
        return _result(
            "blocked", "SKILL_CHANGED", "Skill Library or target inventory is not canonical",
            "Reconcile synchronized inventory without deleting revisions, then create a fresh activation plan.",
        )
    _metadata_bytes_value, _metadata, fingerprint, sources_digest = snapshot
    return SkillActivationPlan(
        skill_id=approval.skill_id,
        expected_metadata_sha256=expected_metadata_sha256,
        approval=approval,
        validated_revision_digest=fingerprint.tree_digest,
        validated_sources_digest=sources_digest,
        library_inventory_digest=library_inventory.digest,
        skill_inventory_digest=skill_inventory.digest,
    )


def _activation_inventories_match(
    library_root: Path,
    plan: SkillActivationPlan,
    *,
    ignored_library_names: Collection[str] = (),
) -> bool:
    try:
        library_inventory = _library_inventory(
            library_root, ignored_names=ignored_library_names
        )
        skill_inventory = _skill_inventory(library_root / plan.skill_id)
    except SkillLibraryError:
        return False
    return (
        library_inventory.digest == plan.library_inventory_digest
        and skill_inventory.digest == plan.skill_inventory_digest
    )


def _apply_skill_activation_locked(
    library_root: Path, plan: SkillActivationPlan
) -> OperationResult:
    if plan.skill_id != plan.approval.skill_id:
        return _result(
            "blocked", "SKILL_APPROVAL_REQUIRED", "activation plan identity does not match its approval",
            "Create a fresh plan from one exact revision-specific approval record.",
        )
    if not _activation_inventories_match(library_root, plan):
        return _result(
            "blocked", "SKILL_CHANGED", "Skill Library or target inventory changed after approval planning",
            "Preserve all synchronized bytes and create a fresh activation plan.",
        )
    snapshot = _activation_snapshot(
        library_root,
        approval=plan.approval,
        expected_metadata_sha256=plan.expected_metadata_sha256,
    )
    if isinstance(snapshot, OperationResult):
        return snapshot
    current_bytes, metadata, fingerprint, sources_digest = snapshot
    if (
        fingerprint.tree_digest != plan.validated_revision_digest
        or sources_digest != plan.validated_sources_digest
    ):
        return _result(
            "blocked", "SKILL_CHANGED", "reviewed Skill bytes differ from the activation plan",
            "Preserve all revisions and obtain fresh approval for current bytes.",
        )
    assert metadata.review_revision is not None
    candidate = SkillMetadata(
        metadata.id,
        metadata.display_name,
        SkillStatus.ACTIVE,
        metadata.invocation_mode,
        metadata.allow_reviewed_scripts,
        metadata.review_revision,
        None,
    )
    candidate_bytes = _metadata_bytes(candidate)
    skill_root = library_root / plan.skill_id
    metadata_path = skill_root / "skill.json"
    if not _activation_inventories_match(library_root, plan):
        return _result(
            "blocked", "SKILL_CHANGED", "Skill Library or target inventory changed before activation mutation",
            "Preserve all synchronized bytes and create a fresh activation plan.",
        )
    try:
        pre_activation_inventory = _skill_inventory(skill_root)
    except SkillLibraryError:
        return _result(
            "blocked", "SKILL_CHANGED", "Skill target inventory changed before activation mutation",
            "Preserve all synchronized bytes and create a fresh activation plan.",
        )
    expected_activated_inventory = _inventory_with_file_content(
        pre_activation_inventory,
        "skill.json",
        candidate_bytes,
    )
    stage = library_root / f".{plan.skill_id}.skill.json.{uuid.uuid4().hex}.staging"
    try:
        with stage.open("xb") as handle:
            handle.write(candidate_bytes)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        return _result(
            "failed", "SKILL_ACTIVATION_FAILED", "Skill activation metadata could not be staged",
            "Preserve current metadata and every immutable revision, then retry from a fresh plan.",
        )

    # Standard Python filesystems expose no distributed compare-and-swap across
    # synchronized clients. This immediately adjacent byte check plus the local
    # cooperative lock is the supported single-computer activation boundary.
    try:
        boundary_bytes = metadata_path.read_bytes()
    except OSError:
        return _result(
            "blocked", "SKILL_CHANGED", "Skill metadata disappeared at the activation boundary",
            "Reconcile synchronized state and create a fresh activation plan.",
        )
    boundary = _activation_snapshot(
        library_root,
        approval=plan.approval,
        expected_metadata_sha256=plan.expected_metadata_sha256,
    )
    inventories_match = _activation_inventories_match(
        library_root,
        plan,
        ignored_library_names=(stage.name,),
    )
    if (
        isinstance(boundary, OperationResult)
        or boundary_bytes != current_bytes
        or boundary[2].tree_digest != plan.validated_revision_digest
        or boundary[3] != plan.validated_sources_digest
        or not inventories_match
    ):
        return _result(
            "blocked", "SKILL_CHANGED", "Skill metadata or revision changed at the activation boundary",
            "Preserve every revision and obtain fresh approval from current synchronized bytes.",
        )
    try:
        os.replace(stage, metadata_path)
    except OSError:
        return _result(
            "failed", "SKILL_ACTIVATION_FAILED", "atomic local Skill metadata replacement failed",
            "Preserve the staged candidate, current metadata, and every immutable revision for recovery.",
        )
    try:
        activated_bytes, activated = _read_metadata_snapshot(metadata_path)
    except (OSError, SkillLibraryError):
        return _result(
            "failed", "SKILL_ACTIVATION_VERIFICATION_FAILED", "activated Skill metadata could not be verified",
            "Preserve activated metadata and every immutable revision for operator inspection.",
        )
    try:
        activated_inventory = _skill_inventory(skill_root)
    except SkillLibraryError:
        activated_inventory = None
    if (
        activated_bytes != candidate_bytes
        or activated != candidate
        or activated_inventory is None
        or activated_inventory.digest != expected_activated_inventory.digest
    ):
        return _result(
            "failed", "SKILL_ACTIVATION_VERIFICATION_FAILED", "activated Skill metadata differs from approved bytes",
            "Preserve activated metadata and every immutable revision for operator inspection.",
        )
    return _result(
        "completed", "SKILL_ACTIVATED", "reviewed immutable Skill revision is active",
        "Materialize it only through a separately authorized Task 10 operation when Policy permits.",
        {
            "approvalId": plan.approval.approval_id,
            "skillId": plan.skill_id,
            "revisionId": candidate.active_revision,
            "revisionDigest": plan.validated_revision_digest,
            "sourcesDigest": plan.validated_sources_digest,
        },
    )


def apply_skill_activation(
    library_root: Path, plan: SkillActivationPlan
) -> OperationResult:
    """Activate one exactly approved revision under a local cooperative lock."""
    return _run_locked(
        library_root, lambda: _apply_skill_activation_locked(library_root, plan)
    )


def _valid_active_skills(library_root: Path) -> tuple[tuple[SkillMetadata, str], ...]:
    valid: list[tuple[SkillMetadata, str]] = []
    if not _is_plain_directory(library_root):
        return ()
    for skill_root in _library_skill_children(library_root):
        try:
            _skill_inventory(skill_root)
            metadata = load_skill_metadata(skill_root / "skill.json")
        except SkillLibraryError:
            continue
        if (
            metadata.status is not SkillStatus.ACTIVE
            or metadata.active_revision is None
            or _has_sync_conflict(skill_root, metadata.id)
        ):
            continue
        revision_root = skill_root / "revisions" / metadata.active_revision
        issues = _validate_skill_revision_internal(
            revision_root,
            skill_id=metadata.id,
            revision_id=metadata.active_revision,
            invocation_mode=metadata.invocation_mode,
            allow_reviewed_scripts=metadata.allow_reviewed_scripts,
        )
        if not issues:
            valid.append((metadata, metadata.active_revision))
    return tuple(sorted(valid, key=lambda item: item[0].id))


def _resolution(
    kind: SkillResolutionKind,
    code: str,
    selected: tuple[SkillMetadata, str] | None,
    candidates: Collection[str],
    native_catalog_ids: Collection[str],
) -> SkillResolution:
    ordered_candidates = tuple(sorted(set(candidates)))
    if selected is None:
        return SkillResolution(kind, code, None, None, None, ordered_candidates)
    metadata, revision_id = selected
    native = set(native_catalog_ids)
    fallback = None
    if metadata.id not in native:
        fallback = f"{metadata.id}/revisions/{revision_id}/SKILL.md"
    return SkillResolution(
        kind,
        code,
        metadata.id,
        revision_id,
        fallback,
        ordered_candidates,
    )


def resolve_skill(
    library_root: Path,
    *,
    explicit_reference: str | None,
    implicit_candidate_ids: Collection[str],
    allow_implicit_invocation: bool,
    native_catalog_ids: Collection[str] = (),
) -> SkillResolution:
    """Filter caller-supplied exact candidates without semantic matching or inference."""
    valid = _valid_active_skills(library_root)
    if isinstance(explicit_reference, str):
        reference = explicit_reference
        explicit_id = reference[1:] if reference.startswith("$") else reference
        id_matches = [item for item in valid if item[0].id == explicit_id]
        if len(id_matches) == 1:
            return _resolution(
                SkillResolutionKind.EXPLICIT_ID,
                "SKILL_EXPLICIT_ID",
                id_matches[0],
                (id_matches[0][0].id,),
                native_catalog_ids,
            )
        if len(id_matches) > 1:
            return _resolution(
                SkillResolutionKind.AMBIGUOUS,
                "SKILL_AMBIGUOUS",
                None,
                (item[0].id for item in id_matches),
                native_catalog_ids,
            )
        name_matches = [item for item in valid if item[0].display_name == reference]
        if len(name_matches) == 1:
            return _resolution(
                SkillResolutionKind.EXPLICIT_DISPLAY_NAME,
                "SKILL_EXPLICIT_DISPLAY_NAME",
                name_matches[0],
                (name_matches[0][0].id,),
                native_catalog_ids,
            )
        if len(name_matches) > 1:
            return _resolution(
                SkillResolutionKind.AMBIGUOUS,
                "SKILL_AMBIGUOUS",
                None,
                (item[0].id for item in name_matches),
                native_catalog_ids,
            )
        return _resolution(
            SkillResolutionKind.NONE, "SKILL_NOT_FOUND", None, (), native_catalog_ids
        )

    if type(allow_implicit_invocation) is not bool or not allow_implicit_invocation:
        return _resolution(
            SkillResolutionKind.NONE, "SKILL_NONE", None, (), native_catalog_ids
        )
    supplied = {
        candidate for candidate in implicit_candidate_ids
        if isinstance(candidate, str) and _valid_skill_id(candidate)
    }
    matches = [
        item for item in valid
        if item[0].invocation_mode is SkillInvocationMode.AUTOMATIC
        and item[0].id in supplied
    ]
    if len(matches) == 1:
        return _resolution(
            SkillResolutionKind.IMPLICIT_AUTOMATIC,
            "SKILL_IMPLICIT_AUTOMATIC",
            matches[0],
            (matches[0][0].id,),
            native_catalog_ids,
        )
    if len(matches) > 1:
        return _resolution(
            SkillResolutionKind.AMBIGUOUS,
            "SKILL_AMBIGUOUS",
            None,
            (item[0].id for item in matches),
            native_catalog_ids,
        )
    return _resolution(
        SkillResolutionKind.NONE, "SKILL_NONE", None, (), native_catalog_ids
    )


def _managed_marker_issue(message: str) -> Issue:
    return _issue(
        "SKILL_MANAGED_MARKER_INVALID",
        _MANAGED_MARKER_NAME,
        message,
    )


def parse_managed_skill_marker_data(data: object) -> ManagedSkillMarker:
    """Parse the exact generated marker record without accepting extensions."""
    if not isinstance(data, dict) or set(data) != _MANAGED_MARKER_FIELDS:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker must contain exactly the required fields"),
        ))
    if type(data["version"]) is not int or data["version"] != 1:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker version must be 1"),
        ))
    if data["manager"] != _MANAGED_MANAGER:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker manager identity is invalid"),
        ))
    if not _valid_skill_id(data["skillId"]):
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker Skill ID is invalid"),
        ))
    if not _valid_revision_id(data["canonicalRevision"]):
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker canonical revision is invalid"),
        ))
    if not isinstance(data["treeDigest"], str) or _DIGEST.fullmatch(data["treeDigest"]) is None:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker tree digest is invalid"),
        ))
    previous = data["previousManagedDigest"]
    if previous is not None and (
        not isinstance(previous, str) or _DIGEST.fullmatch(previous) is None
    ):
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker previous digest is invalid"),
        ))
    return ManagedSkillMarker(
        version=1,
        manager=_MANAGED_MANAGER,
        skill_id=data["skillId"],
        canonical_revision=data["canonicalRevision"],
        tree_digest=data["treeDigest"],
        previous_managed_digest=previous,
    )


def _managed_marker_data(marker: ManagedSkillMarker) -> dict[str, object]:
    return {
        "version": marker.version,
        "manager": marker.manager,
        "skillId": marker.skill_id,
        "canonicalRevision": marker.canonical_revision,
        "treeDigest": marker.tree_digest,
        "previousManagedDigest": marker.previous_managed_digest,
    }


def _managed_marker_bytes(marker: ManagedSkillMarker) -> bytes:
    parsed = parse_managed_skill_marker_data(_managed_marker_data(marker))
    if parsed != marker:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker record is invalid"),
        ))
    return (
        json.dumps(_managed_marker_data(marker), ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")


def _stable_plain_file_bytes(path: Path, *, label: str) -> bytes:
    try:
        before = path.lstat()
        if (
            _is_link_or_reparse(path, before)
            or not stat.S_ISREG(before.st_mode)
            or before.st_nlink > 1
        ):
            raise OSError("file is not one plain unlinked file")
        content = path.read_bytes()
        after = path.lstat()
    except OSError:
        raise SkillLibraryError((
            _issue(
                "SKILL_MANAGED_MARKER_INVALID",
                label,
                "managed Skill marker could not be read as one stable plain file",
            ),
        )) from None
    if (
        _is_link_or_reparse(path, after)
        or not stat.S_ISREG(after.st_mode)
        or after.st_nlink > 1
        or not os.path.samestat(before, after)
        or before.st_mtime_ns != after.st_mtime_ns
        or after.st_size != len(content)
    ):
        raise SkillLibraryError((
            _issue(
                "SKILL_MANAGED_MARKER_INVALID",
                label,
                "managed Skill marker changed while it was read",
            ),
        ))
    return content


def _parse_managed_marker_bytes(content: bytes) -> ManagedSkillMarker:
    if content.startswith(b"\xef\xbb\xbf"):
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker must be UTF-8 without a BOM"),
        ))
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker must be valid UTF-8"),
        )) from None

    try:
        data = loads_strict_json(text)
    except JsonDocumentError:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker must contain one exact JSON object"),
        )) from None
    return parse_managed_skill_marker_data(data)


def load_managed_skill_marker(path: Path) -> ManagedSkillMarker:
    """Load one strict UTF-8 marker without following links or echoing bytes."""
    content = _stable_plain_file_bytes(path, label=_MANAGED_MARKER_NAME)
    return _parse_managed_marker_bytes(content)


def validate_skill_library(library_root: Path) -> tuple[Issue, ...]:
    """Validate the canonical direct Skill inventory without changing it."""
    issues: list[Issue] = []
    try:
        _library_inventory(library_root)
    except SkillLibraryError as error:
        return _sorted_issues(error.issues)
    for skill_root in _library_skill_children(library_root):
        try:
            _skill_inventory(skill_root)
            metadata = load_skill_metadata(skill_root / "skill.json", source="skill.json")
        except SkillLibraryError as error:
            issues.extend(error.issues)
            continue
        for revision_id in {
            revision
            for revision in (metadata.active_revision, metadata.review_revision)
            if revision is not None
        }:
            issues.extend(_validate_skill_revision_internal(
                skill_root / "revisions" / revision_id,
                skill_id=metadata.id,
                revision_id=revision_id,
                invocation_mode=metadata.invocation_mode,
                allow_reviewed_scripts=metadata.allow_reviewed_scripts,
            ))
    return _sorted_issues(issues)


def _path_equal_or_below(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def _componentwise_plain_directory(path: Path) -> bool:
    if not isinstance(path, Path) or not path.is_absolute():
        return False
    try:
        anchor = Path(path.anchor)
        current = anchor
        parts = path.parts[1:]
        for part in parts:
            current = current / part
            metadata = current.lstat()
            if _is_link_or_reparse(current, metadata) or not stat.S_ISDIR(metadata.st_mode):
                return False
        return bool(parts) or anchor.is_dir()
    except (OSError, RuntimeError, ValueError):
        return False


def _directory_identity(path: Path) -> _DirectoryIdentity:
    try:
        metadata = path.lstat()
    except OSError:
        raise SkillLibraryError((
            _revision_issue("directory", "directory identity could not be inspected"),
        )) from None
    if _is_link_or_reparse(path, metadata) or not stat.S_ISDIR(metadata.st_mode):
        raise SkillLibraryError((
            _revision_issue("directory", "directory identity requires one plain directory"),
        ))
    return _DirectoryIdentity(metadata.st_dev, metadata.st_ino)


def _open_directory_witness(path: Path) -> _DirectoryWitness:
    identity = _directory_identity(path)
    if os.name != "posix":
        return _DirectoryWitness(None, identity)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        raise SkillLibraryError((
            _revision_issue("directory", "directory witness could not be opened"),
        )) from None
    try:
        metadata = os.fstat(descriptor)
    except BaseException as error:
        try:
            os.close(descriptor)
        except OSError:
            pass
        if isinstance(error, OSError):
            raise SkillLibraryError((
                _revision_issue("directory", "directory witness could not be opened"),
            )) from None
        raise
    handle_identity = _DirectoryIdentity(metadata.st_dev, metadata.st_ino)
    if not stat.S_ISDIR(metadata.st_mode) or handle_identity != identity:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise SkillLibraryError((
            _revision_issue("directory", "directory changed while its witness was opened"),
        ))
    return _DirectoryWitness(descriptor, identity)


def _directory_witness_matches(path: Path, witness: _DirectoryWitness) -> bool:
    try:
        if _directory_identity(path) != witness.identity:
            return False
        if witness.descriptor is not None:
            metadata = os.fstat(witness.descriptor)
            return (
                stat.S_ISDIR(metadata.st_mode)
                and _DirectoryIdentity(metadata.st_dev, metadata.st_ino) == witness.identity
            )
    except (OSError, SkillLibraryError):
        return False
    return True


def _close_directory_witness(witness: _DirectoryWitness | None) -> None:
    if witness is None or witness.descriptor is None:
        return
    try:
        os.close(witness.descriptor)
    except OSError:
        pass


def _materialization_policy_signature(policy: WorkspacePolicy) -> tuple[object, ...]:
    return (
        policy.active,
        policy.skills.canonical_project_id,
        policy.skills.local_root_id,
        policy.can_auto_install_active_revisions,
        policy.can_use_reviewed_skill_scripts,
    )


def _materialization_policy_check(
    policy: object,
    *,
    has_scripts: bool,
) -> OperationResult | None:
    if type(policy) is not WorkspacePolicy or not policy.active:
        return _materialization_failure(
            "POLICY_INACTIVE",
            "inactive or invalid Workspace Policy grants no recurring Skill installation permission",
            "Supply the current exact validated active Workspace Policy and create a fresh plan.",
        )
    if (
        policy.skills.canonical_project_id != "skill-library"
        or policy.skills.local_root_id != "local-skills"
    ):
        return _materialization_failure(
            "SKILL_POLICY_INVALID",
            "Workspace Policy does not name the canonical Skill Library and local root",
            "Install an exact validated Policy without inferring alternate roots.",
        )
    if not policy.can_auto_install_active_revisions:
        return _materialization_failure(
            "SKILL_INSTALL_DISABLED",
            "Workspace Policy does not permit automatic active-revision installation",
            "Keep the canonical revision active but do not materialize it on this machine.",
        )
    if has_scripts and not policy.can_use_reviewed_skill_scripts:
        return _materialization_failure(
            "SKILL_SCRIPT_INSTALL_DISABLED",
            "active revision contains reviewed Scripts but current Policy does not permit their installation",
            "Change Policy deliberately or activate a reviewed Script-free revision; no Script is executed.",
        )
    return None


def _register_materialization_plan(
    *,
    skill_id: str,
    revision_id: str,
    tree_digest: str,
    local_root_id: str,
    target_name: str,
    previous_managed_digest: str | None,
    expected_target_fingerprint: str | None,
    paths: _MaterializationPaths,
    policy: WorkspacePolicy,
) -> SkillMaterializationPlan:
    plan = object.__new__(SkillMaterializationPlan)
    values: dict[str, object] = {
        "skill_id": skill_id,
        "revision_id": revision_id,
        "tree_digest": tree_digest,
        "local_root_id": local_root_id,
        "target_name": target_name,
        "previous_managed_digest": previous_managed_digest,
        "expected_target_fingerprint": expected_target_fingerprint,
        "_plan_token": _MATERIALIZATION_PLAN_TOKEN,
        "_library_root": paths.library_root,
        "_sync_root": paths.sync_root,
        "_local_root": paths.local_root,
        "_policy_signature": _materialization_policy_signature(policy),
        "_library_identity": paths.library_identity,
        "_sync_identity": paths.sync_identity,
        "_local_root_identity": paths.local_root_identity,
        "_local_parent_identity": paths.local_parent_identity,
        "_target_identity": paths.target_identity,
    }
    for name, value in values.items():
        object.__setattr__(plan, name, value)
    plan_id = id(plan)

    def remove(reference: weakref.ReferenceType[SkillMaterializationPlan]) -> None:
        if _MATERIALIZATION_PLAN_INSTANCES.get(plan_id) is reference:
            _MATERIALIZATION_PLAN_INSTANCES.pop(plan_id, None)

    _MATERIALIZATION_PLAN_INSTANCES[plan_id] = weakref.ref(plan, remove)
    return plan


def _authentic_materialization_plan(plan: object) -> bool:
    if type(plan) is not SkillMaterializationPlan:
        return False
    try:
        reference = _MATERIALIZATION_PLAN_INSTANCES.get(id(plan))
        return (
            plan._plan_token is _MATERIALIZATION_PLAN_TOKEN
            and reference is not None
            and reference() is plan
        )
    except AttributeError:
        return False


def _materialization_failure(
    code: str,
    message: str,
    recovery: str,
    evidence: dict[str, object] | None = None,
) -> OperationResult:
    return _result("blocked", code, message, recovery, evidence)


def _materialization_roots(
    library_root: Path,
    *,
    skill_id: str,
    machine_config: MachineConfig,
) -> _MaterializationPaths | OperationResult:
    if type(machine_config) is not MachineConfig:
        return _materialization_failure(
            "SKILL_LOCAL_ROOT_INVALID",
            "machine-local Skill root mapping is invalid",
            "Supply one validated machine configuration with the exact local-skills root.",
        )
    sync_root = machine_config.roots.get("sync-projects")
    local_root = machine_config.roots.get("local-skills")
    if not isinstance(sync_root, Path) or not isinstance(local_root, Path):
        return _materialization_failure(
            "SKILL_LOCAL_ROOT_INVALID",
            "required synchronized and local Skill roots are missing",
            "Supply one validated machine configuration with sync-projects and local-skills.",
        )
    if (
        not _componentwise_plain_directory(sync_root)
        or not _componentwise_plain_directory(local_root)
        or not _componentwise_plain_directory(local_root.parent)
        or not _componentwise_plain_directory(library_root)
    ):
        return _materialization_failure(
            "SKILL_LOCAL_ROOT_INVALID",
            "Skill Library or local Skill root is missing, linked, or not one plain directory",
            "Create and validate the explicit machine-local root without adopting existing Skill targets.",
        )
    try:
        canonical_sync = sync_root.resolve(strict=True)
        canonical_local = local_root.resolve(strict=True)
        canonical_library = library_root.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return _materialization_failure(
            "SKILL_LOCAL_ROOT_INVALID",
            "Skill Library or local Skill root could not be resolved safely",
            "Repair the explicit root mapping and retry from a fresh plan.",
        )
    expected_library = canonical_sync / "projects" / "skill-library" / "skills"
    try:
        canonical_expected_library = expected_library.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return _materialization_failure(
            "SKILL_LIBRARY_ROOT_INVALID",
            "canonical Skill Library path is missing or cannot be resolved",
            "Use exactly sync-projects/projects/skill-library/skills.",
        )
    if canonical_library != canonical_expected_library:
        return _materialization_failure(
            "SKILL_LIBRARY_ROOT_INVALID",
            "Skill Library must be the exact canonical synchronized project path",
            "Use exactly sync-projects/projects/skill-library/skills; alternate valid libraries are not authority.",
        )
    if (
        _path_equal_or_below(canonical_local, canonical_sync)
        or _path_equal_or_below(canonical_sync, canonical_local)
    ):
        return _materialization_failure(
            "SKILL_LOCAL_ROOT_INVALID",
            "local Skills must remain outside synchronized roots and canonical source must remain inside",
            "Move only the generated local Skill root through an explicit machine-configuration migration.",
        )
    try:
        children = tuple(os.scandir(canonical_local))
    except OSError:
        return _materialization_failure(
            "SKILL_LOCAL_ROOT_INVALID",
            "local Skill root could not be enumerated",
            "Repair the explicit local-skills root and retry without deleting existing Skills.",
        )
    for child in children:
        if child.name.casefold() == skill_id.casefold() and child.name != skill_id:
            return _materialization_failure(
                "SKILL_TARGET_COLLISION",
                "local Skill target collides under portable name comparison",
                "Preserve both entries and choose a non-colliding canonical Skill ID.",
            )
    target = canonical_local / skill_id
    try:
        if target.parent.resolve(strict=True) != canonical_local:
            raise ValueError
    except (OSError, RuntimeError, ValueError):
        return _materialization_failure(
            "PATH_OUTSIDE_ROOT",
            "local Skill target does not resolve as one direct managed child",
            "Use the exact configured local-skills root and canonical Skill ID.",
        )
    try:
        target_identity = None
        if _lstat_exists(target):
            try:
                target_identity = _directory_identity(target)
            except SkillLibraryError:
                target_identity = None
        return _MaterializationPaths(
            library_root=canonical_library,
            sync_root=canonical_sync,
            local_root=canonical_local,
            target=target,
            library_identity=_directory_identity(canonical_library),
            sync_identity=_directory_identity(canonical_sync),
            local_root_identity=_directory_identity(canonical_local),
            local_parent_identity=_directory_identity(canonical_local.parent),
            target_identity=target_identity,
        )
    except SkillLibraryError:
        return _materialization_failure(
            "SKILL_LOCAL_ROOT_INVALID",
            "materialization root or target directory identity is not stable and plain",
            "Preserve all local entries and create a fresh plan after repairing root identity.",
        )


def _active_materialization_snapshot(
    library_root: Path,
    skill_id: str,
) -> tuple[SkillMetadata, Path, SkillTreeFingerprint] | OperationResult:
    if not _valid_skill_id(skill_id):
        return _materialization_failure(
            "SKILL_REVISION_INVALID",
            "materialization Skill ID is invalid",
            "Use one exact lowercase canonical Skill ID.",
        )
    skill_root = library_root / skill_id
    if _has_sync_conflict(skill_root, skill_id):
        return _materialization_failure(
            "SKILL_CHANGED",
            "synchronization conflict copy requires operator reconciliation",
            "Preserve every revision, reconcile conflict copies, and create a fresh plan.",
        )
    try:
        _skill_inventory(skill_root)
        metadata = load_skill_metadata(skill_root / "skill.json", source="skill.json")
    except SkillLibraryError as error:
        return _materialization_failure(
            "SKILL_REVISION_INVALID",
            "canonical Skill metadata or revision inventory is invalid",
            "Repair canonical synchronized bytes without changing local unmanaged Skills.",
            {"issueCodes": tuple(sorted({issue.code for issue in error.issues}))},
        )
    if metadata.status is not SkillStatus.ACTIVE or metadata.active_revision is None:
        return _materialization_failure(
            "SKILL_NOT_ACTIVE",
            "only an approved active Skill revision may be materialized",
            "Complete exact review and activation separately before planning installation.",
        )
    revision_root = skill_root / "revisions" / metadata.active_revision
    issues = _validate_skill_revision_internal(
        revision_root,
        skill_id=metadata.id,
        revision_id=metadata.active_revision,
        invocation_mode=metadata.invocation_mode,
        allow_reviewed_scripts=metadata.allow_reviewed_scripts,
    )
    if issues:
        return _materialization_failure(
            "SKILL_REVISION_INVALID",
            "active canonical Skill revision failed deterministic validation",
            "Preserve the revision and activate only a newly reviewed immutable revision.",
            {"issueCodes": tuple(sorted({issue.code for issue in issues}))},
        )
    match = _REVISION_ID.fullmatch(metadata.active_revision)
    assert match is not None
    try:
        fingerprint = fingerprint_skill_revision(
            revision_root,
            revision_date=datetime.strptime(match.group("day"), "%Y%m%d").date(),
        )
    except (SkillLibraryError, ValueError):
        return _materialization_failure(
            "SKILL_REVISION_INVALID",
            "active canonical Skill revision changed while it was fingerprinted",
            "Preserve current bytes and create a fresh reviewed revision.",
        )
    if fingerprint.revision_id != metadata.active_revision:
        return _materialization_failure(
            "SKILL_REVISION_INVALID",
            "active revision ID does not match current immutable bytes",
            "Preserve current bytes and activate only a content-derived revision.",
        )
    return metadata, revision_root, fingerprint


def _managed_target_snapshot(
    target: Path,
    *,
    expected_skill_id: str,
) -> _ManagedTargetSnapshot:
    if not _is_plain_directory(target):
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill target must be one plain directory"),
        ))
    marker_path = target / _MANAGED_MARKER_NAME
    marker_bytes = _stable_plain_file_bytes(marker_path, label=_MANAGED_MARKER_NAME)
    marker = _parse_managed_marker_bytes(marker_bytes)
    if marker.skill_id != expected_skill_id:
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker does not match the exact target Skill ID"),
        ))
    match = _REVISION_ID.fullmatch(marker.canonical_revision)
    assert match is not None
    issues = _validate_skill_revision_internal(
        target,
        skill_id=marker.skill_id,
        revision_id=marker.canonical_revision,
        invocation_mode=None,
        allow_reviewed_scripts=None,
        excluded_root_names=(_MANAGED_MARKER_NAME,),
    )
    if issues:
        raise SkillLibraryError(issues)
    payload = fingerprint_skill_revision(
        target,
        revision_date=datetime.strptime(match.group("day"), "%Y%m%d").date(),
        _excluded_root_names=(_MANAGED_MARKER_NAME,),
    )
    if (
        payload.revision_id != marker.canonical_revision
        or payload.tree_digest != marker.tree_digest
    ):
        raise SkillLibraryError((
            _managed_marker_issue("managed Skill marker does not match installed tree bytes"),
        ))
    if os.name == "posix":
        expected_modes: dict[Path, int] = {target: 0o755}
        directory_paths = {target}
        expected_modes[marker_path] = 0o644
        for relative, _semantic_mode, _digest in payload.entries:
            path = target / relative
            expected_modes[path] = 0o755 if relative.startswith("scripts/") else 0o644
            parent = path.parent
            while parent != target:
                expected_modes[parent] = 0o755
                directory_paths.add(parent)
                parent = parent.parent
        for path, expected_mode in expected_modes.items():
            try:
                metadata = path.lstat()
            except OSError:
                raise _ManagedTargetChanged((
                    _issue(
                        "SKILL_MANAGED_TARGET_CHANGED",
                        "managed-target",
                        "managed target mode entry could not be inspected",
                    ),
                )) from None
            actual_mode = stat.S_IMODE(metadata.st_mode)
            expected_directory = path in directory_paths
            if (
                _is_link_or_reparse(path, metadata)
                or actual_mode != expected_mode
                or actual_mode & 0o7000
                or (expected_directory and not stat.S_ISDIR(metadata.st_mode))
                or (not expected_directory and not stat.S_ISREG(metadata.st_mode))
            ):
                raise _ManagedTargetChanged((
                    _issue(
                        "SKILL_MANAGED_TARGET_CHANGED",
                        "managed-target",
                        "managed target POSIX modes differ from the installed contract",
                    ),
                ))
    target_inventory = _inventory_digest((*payload.entries, (
        _MANAGED_MARKER_NAME,
        "0644",
        hashlib.sha256(marker_bytes).hexdigest(),
    )))
    return _ManagedTargetSnapshot(
        marker=marker,
        marker_bytes=marker_bytes,
        payload=payload,
        target_fingerprint=target_inventory.digest,
    )


def plan_skill_materialization(
    library_root: Path,
    *,
    skill_id: str,
    policy: WorkspacePolicy,
    machine_config: MachineConfig,
) -> SkillMaterializationPlan | OperationResult:
    """Purely plan one managed machine-local installation of an active revision."""
    policy_failure = _materialization_policy_check(policy, has_scripts=False)
    if policy_failure is not None:
        return policy_failure
    assert type(policy) is WorkspacePolicy
    roots = _materialization_roots(
        library_root,
        skill_id=skill_id,
        machine_config=machine_config,
    )
    if isinstance(roots, OperationResult):
        return roots
    active = _active_materialization_snapshot(roots.library_root, skill_id)
    if isinstance(active, OperationResult):
        return active
    metadata, _revision_root, fingerprint = active
    has_scripts = any(
        relative.startswith("scripts/")
        for relative, _mode, _digest in fingerprint.entries
    )
    policy_failure = _materialization_policy_check(policy, has_scripts=has_scripts)
    if policy_failure is not None:
        return policy_failure

    if not _lstat_exists(roots.target):
        return _register_materialization_plan(
            skill_id=skill_id,
            revision_id=fingerprint.revision_id,
            tree_digest=fingerprint.tree_digest,
            local_root_id=policy.skills.local_root_id,
            target_name=skill_id,
            previous_managed_digest=None,
            expected_target_fingerprint=None,
            paths=roots,
            policy=policy,
        )
    try:
        installed = _managed_target_snapshot(roots.target, expected_skill_id=skill_id)
    except _ManagedTargetChanged:
        return _materialization_failure(
            "SKILL_MANAGED_TARGET_CHANGED",
            "managed local Skill modes changed from the verified installation contract",
            "Preserve the target and create a fresh explicit recovery plan; do not treat it as idempotent.",
        )
    except (OSError, SkillLibraryError, ValueError):
        return _materialization_failure(
            "SKILL_UNMANAGED_TARGET",
            "existing local Skill target is not an exactly verified managed installation",
            "Preserve it byte-for-byte; move or reconcile it only through an explicit operator action.",
        )
    try:
        if (
            roots.target_identity is None
            or _directory_identity(roots.target) != roots.target_identity
        ):
            raise SkillLibraryError((
                _managed_marker_issue("managed target identity changed during planning"),
            ))
    except SkillLibraryError:
        return _materialization_failure(
            "SKILL_CHANGED",
            "managed target identity changed while the read-only plan was created",
            "Preserve all local bytes and create a fresh plan after the target is stable.",
        )
    if (
        installed.marker.canonical_revision == fingerprint.revision_id
        and installed.marker.tree_digest == fingerprint.tree_digest
    ):
        return _result(
            "ready",
            "SKILL_ALREADY_MATERIALIZED",
            "active canonical Skill revision is already installed with a verified managed marker",
            "No local change is required; refresh the native catalog only in a new session.",
            {
                "skillId": skill_id,
                "revisionId": fingerprint.revision_id,
                "treeDigest": fingerprint.tree_digest,
                "localRootId": policy.skills.local_root_id,
                "targetName": skill_id,
                "changed": False,
            },
        )
    return _register_materialization_plan(
        skill_id=skill_id,
        revision_id=fingerprint.revision_id,
        tree_digest=fingerprint.tree_digest,
        local_root_id=policy.skills.local_root_id,
        target_name=skill_id,
        previous_managed_digest=installed.marker.tree_digest,
        expected_target_fingerprint=installed.target_fingerprint,
        paths=roots,
        policy=policy,
    )


def _valid_materialization_plan(plan: object) -> bool:
    return (
        _authentic_materialization_plan(plan)
        and _valid_skill_id(plan.skill_id)
        and plan.target_name == plan.skill_id
        and plan.local_root_id == "local-skills"
        and _valid_revision_id(plan.revision_id)
        and isinstance(plan.tree_digest, str)
        and _DIGEST.fullmatch(plan.tree_digest) is not None
        and (
            plan.previous_managed_digest is None
            or _DIGEST.fullmatch(plan.previous_managed_digest) is not None
        )
        and (
            plan.expected_target_fingerprint is None
            or _DIGEST.fullmatch(plan.expected_target_fingerprint) is not None
        )
        and (
            (plan.previous_managed_digest is None)
            == (plan.expected_target_fingerprint is None)
        )
    )


def _canonical_revision_for_plan(
    library_root: Path,
    plan: SkillMaterializationPlan,
) -> tuple[Path, SkillTreeFingerprint] | OperationResult:
    active = _active_materialization_snapshot(library_root, plan.skill_id)
    if isinstance(active, OperationResult):
        return _materialization_failure(
            "SKILL_CHANGED",
            "canonical active Skill state changed after materialization planning",
            "Preserve all local resources and create a fresh plan from current canonical bytes.",
        )
    _metadata, revision_root, fingerprint = active
    if (
        fingerprint.revision_id != plan.revision_id
        or fingerprint.tree_digest != plan.tree_digest
    ):
        return _materialization_failure(
            "SKILL_CHANGED",
            "canonical active Skill revision differs from the materialization plan",
            "Preserve all local resources and create a fresh plan from current canonical bytes.",
        )
    return revision_root, fingerprint


def _materialization_context_for_plan(
    plan: SkillMaterializationPlan,
    *,
    library_root: Path,
    policy: WorkspacePolicy,
    machine_config: MachineConfig,
    require_planned_target: bool,
) -> tuple[_MaterializationPaths, Path, SkillTreeFingerprint] | OperationResult:
    roots = _materialization_roots(
        library_root,
        skill_id=plan.skill_id,
        machine_config=machine_config,
    )
    if isinstance(roots, OperationResult):
        return roots
    if (
        roots.library_root != plan._library_root
        or roots.sync_root != plan._sync_root
        or roots.local_root != plan._local_root
        or roots.library_identity != plan._library_identity
        or roots.sync_identity != plan._sync_identity
        or roots.local_root_identity != plan._local_root_identity
        or roots.local_parent_identity != plan._local_parent_identity
    ):
        return _materialization_failure(
            "SKILL_CHANGED",
            "canonical or machine-local materialization root identity changed after planning",
            "Preserve all roots and staged resources, repair the mapping, and create a fresh plan.",
        )
    if require_planned_target:
        if plan._target_identity is None:
            if _lstat_exists(roots.target):
                return _materialization_failure(
                    "SKILL_UNMANAGED_TARGET",
                    "a local Skill target appeared after planning and will not be adopted",
                    "Preserve the target byte-for-byte and create a fresh plan after operator reconciliation.",
                )
        elif roots.target_identity != plan._target_identity:
            return _managed_target_changed_result(
                "local managed Skill target directory identity changed after planning"
            )
    canonical = _canonical_revision_for_plan(roots.library_root, plan)
    if isinstance(canonical, OperationResult):
        return canonical
    revision_root, fingerprint = canonical
    has_scripts = any(
        relative.startswith("scripts/")
        for relative, _mode, _digest in fingerprint.entries
    )
    policy_failure = _materialization_policy_check(policy, has_scripts=has_scripts)
    if policy_failure is not None:
        return policy_failure
    if _materialization_policy_signature(policy) != plan._policy_signature:
        return _materialization_failure(
            "SKILL_POLICY_CHANGED",
            "materialization-relevant Workspace Policy changed after planning",
            "Use the current exact active Policy and create a fresh materialization plan.",
        )
    return roots, revision_root, fingerprint


def _target_matches_plan(
    target: Path,
    plan: SkillMaterializationPlan,
) -> OperationResult | None:
    if plan.expected_target_fingerprint is None:
        if _lstat_exists(target):
            return _materialization_failure(
                "SKILL_UNMANAGED_TARGET",
                "a local Skill target appeared after planning and will not be adopted",
                "Preserve the target byte-for-byte and create a fresh plan after operator reconciliation.",
            )
        return None
    if not _lstat_exists(target):
        return _managed_target_changed_result(
            "previous managed Skill target disappeared after planning"
        )
    try:
        snapshot = _managed_target_snapshot(target, expected_skill_id=plan.skill_id)
    except _ManagedTargetChanged:
        return _materialization_failure(
            "SKILL_MANAGED_TARGET_CHANGED",
            "managed local Skill modes changed after planning",
            "Preserve the changed target and create a fresh explicit recovery plan.",
        )
    except (OSError, SkillLibraryError, ValueError):
        return _managed_target_changed_result(
            "previous local target no longer matches its verified marker, payload, modes, or entry ownership"
        )
    if (
        snapshot.target_fingerprint != plan.expected_target_fingerprint
        or snapshot.marker.tree_digest != plan.previous_managed_digest
    ):
        return _managed_target_changed_result(
            "verified managed Skill target changed after planning"
        )
    return None


def _write_managed_marker(path: Path, marker: ManagedSkillMarker) -> None:
    content = _managed_marker_bytes(marker)
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    path.chmod(0o644)


def _materialization_before_backup_move(*_args: object) -> None:
    return None


def _materialization_after_backup_move(*_args: object) -> None:
    return None


def _materialization_after_stage(*_args: object) -> None:
    return None


def _materialization_after_target_witness(*_args: object) -> None:
    return None


def _materialization_before_target_reservation(*_args: object) -> None:
    return None


def _materialization_before_each_population(*_args: object) -> None:
    return None


def _materialization_before_install_move(*_args: object) -> None:
    return None


def _materialization_after_install_move(*_args: object) -> None:
    return None


def _materialization_before_verification(*_args: object) -> None:
    return None


def _materialization_after_verification(*_args: object) -> None:
    return None


def _materialization_before_stage_cleanup(*_args: object) -> None:
    return None


def _materialization_before_backup_cleanup(*_args: object) -> None:
    return None


def _managed_path_matches_witness(
    path: Path,
    *,
    witness: _DirectoryWitness | None,
    expected_target_fingerprint: str,
    skill_id: str,
) -> bool:
    if witness is None or not _directory_witness_matches(path, witness):
        return False
    try:
        snapshot = _managed_target_snapshot(path, expected_skill_id=skill_id)
    except (OSError, SkillLibraryError, ValueError):
        return False
    return snapshot.target_fingerprint == expected_target_fingerprint


def _managed_target_changed_result(message: str) -> OperationResult:
    return _materialization_failure(
        "SKILL_MANAGED_TARGET_CHANGED",
        message,
        "Preserve the changed managed target byte-for-byte and create a fresh plan.",
    )


def _stable_stage_file_bytes(path: Path, *, expected_digest: str) -> bytes:
    try:
        before = path.lstat()
        if (
            _is_link_or_reparse(path, before)
            or not stat.S_ISREG(before.st_mode)
            or before.st_nlink > 1
        ):
            raise OSError
        content = path.read_bytes()
        after = path.lstat()
    except OSError:
        raise SkillLibraryError((
            _revision_issue("stage", "staged file could not be read as one stable plain file"),
        )) from None
    if (
        _is_link_or_reparse(path, after)
        or not stat.S_ISREG(after.st_mode)
        or after.st_nlink > 1
        or not os.path.samestat(before, after)
        or before.st_mtime_ns != after.st_mtime_ns
        or after.st_size != len(content)
        or hashlib.sha256(content).hexdigest() != expected_digest
    ):
        raise SkillLibraryError((
            _revision_issue("stage", "staged file changed during exclusive population"),
        ))
    return content


def _reserved_parent_is_plain(
    target: Path,
    parent: Path,
    witness: _DirectoryWitness,
) -> bool:
    if not _directory_witness_matches(target, witness):
        return False
    try:
        relative = parent.relative_to(target)
    except ValueError:
        return False
    current = target
    for part in relative.parts:
        current = current / part
        try:
            metadata = current.lstat()
        except OSError:
            return False
        if _is_link_or_reparse(current, metadata) or not stat.S_ISDIR(metadata.st_mode):
            return False
    return True


def _populate_reserved_target(
    stage: Path,
    target: Path,
    *,
    staged: _ManagedTargetSnapshot,
    stage_witness: _DirectoryWitness,
    target_witness: _DirectoryWitness,
    revalidate,
) -> None:
    # This is a cooperative-writer boundary, not an adversarial filesystem
    # guarantee. Standard Python has no portable inode-conditional directory
    # rename/population primitive, so every pathname step is identity-checked
    # under the persistent local lock and every created entry is exclusive.
    directories: set[PurePosixPath] = set()
    for relative, _mode, _digest in staged.payload.entries:
        parent = PurePosixPath(relative).parent
        while parent != PurePosixPath("."):
            directories.add(parent)
            parent = parent.parent
    for relative in sorted(directories, key=lambda value: (len(value.parts), value.as_posix())):
        if not _managed_path_matches_witness(
            stage,
            witness=stage_witness,
            expected_target_fingerprint=staged.target_fingerprint,
            skill_id=staged.marker.skill_id,
        ):
            raise _MaterializationAbort(_result(
                "failed",
                "SKILL_MATERIALIZATION_STAGE_PRESERVED",
                "operation stage identity or exact managed content changed during population",
                "Preserve the reported stage pathname and witnessed original for operator inspection.",
            ))
        result = revalidate()
        if isinstance(result, OperationResult):
            raise _MaterializationAbort(result)
        if not _directory_witness_matches(target, target_witness):
            raise _MaterializationAbort(_materialization_failure(
                "SKILL_UNMANAGED_TARGET",
                "reserved local Skill target identity changed during population",
                "Preserve every local entry and recover only from reported operation resources.",
            ))
        _materialization_before_each_population(relative.as_posix(), target)
        directory = target / relative
        if not _reserved_parent_is_plain(target, directory.parent, target_witness):
            raise _MaterializationAbort(_materialization_failure(
                "SKILL_UNMANAGED_TARGET",
                "reserved target parent changed before directory population",
                "Preserve every local entry and recover only from reported operation resources.",
            ))
        directory.mkdir(mode=0o755)
        directory.chmod(0o755)
    for relative, semantic_mode, digest in staged.payload.entries:
        if not _managed_path_matches_witness(
            stage,
            witness=stage_witness,
            expected_target_fingerprint=staged.target_fingerprint,
            skill_id=staged.marker.skill_id,
        ):
            raise _MaterializationAbort(_result(
                "failed",
                "SKILL_MATERIALIZATION_STAGE_PRESERVED",
                "operation stage identity or exact managed content changed during population",
                "Preserve the reported stage pathname and witnessed original for operator inspection.",
            ))
        result = revalidate()
        if isinstance(result, OperationResult):
            raise _MaterializationAbort(result)
        if not _directory_witness_matches(target, target_witness):
            raise _MaterializationAbort(_materialization_failure(
                "SKILL_UNMANAGED_TARGET",
                "reserved local Skill target identity changed during population",
                "Preserve every local entry and recover only from reported operation resources.",
            ))
        _materialization_before_each_population(relative, target)
        content = _stable_stage_file_bytes(stage / relative, expected_digest=digest)
        destination = target / relative
        if not _reserved_parent_is_plain(target, destination.parent, target_witness):
            raise _MaterializationAbort(_materialization_failure(
                "SKILL_UNMANAGED_TARGET",
                "reserved target parent changed before file population",
                "Preserve every local entry and recover only from reported operation resources.",
            ))
        with destination.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        destination.chmod(int(semantic_mode, 8))
    if not _managed_path_matches_witness(
        stage,
        witness=stage_witness,
        expected_target_fingerprint=staged.target_fingerprint,
        skill_id=staged.marker.skill_id,
    ):
        raise _MaterializationAbort(_result(
            "failed",
            "SKILL_MATERIALIZATION_STAGE_PRESERVED",
            "operation stage identity or exact managed content changed before marker population",
            "Preserve the reported stage pathname and witnessed original for operator inspection.",
        ))
    result = revalidate()
    if isinstance(result, OperationResult):
        raise _MaterializationAbort(result)
    if not _directory_witness_matches(target, target_witness):
        raise _MaterializationAbort(_materialization_failure(
            "SKILL_UNMANAGED_TARGET",
            "reserved local Skill target identity changed before marker population",
            "Preserve every local entry and recover only from reported operation resources.",
        ))
    _materialization_before_each_population(_MANAGED_MARKER_NAME, target)
    marker_digest = hashlib.sha256(staged.marker_bytes).hexdigest()
    marker_content = _stable_stage_file_bytes(
        stage / _MANAGED_MARKER_NAME,
        expected_digest=marker_digest,
    )
    marker_path = target / _MANAGED_MARKER_NAME
    if not _reserved_parent_is_plain(target, marker_path.parent, target_witness):
        raise _MaterializationAbort(_materialization_failure(
            "SKILL_UNMANAGED_TARGET",
            "reserved target changed before marker population",
            "Preserve every local entry and recover only from reported operation resources.",
        ))
    with marker_path.open("xb") as handle:
        handle.write(marker_content)
        handle.flush()
        os.fsync(handle.fileno())
    marker_path.chmod(0o644)


def _restore_managed_backup(
    backup: Path,
    target: Path,
    *,
    expected_target_fingerprint: str,
    skill_id: str,
    expected_witness: _DirectoryWitness | None,
) -> bool:
    if _lstat_exists(target) or not _lstat_exists(backup):
        return False
    try:
        if not _managed_path_matches_witness(
            backup,
            witness=expected_witness,
            expected_target_fingerprint=expected_target_fingerprint,
            skill_id=skill_id,
        ):
            return False
        before = _managed_target_snapshot(backup, expected_skill_id=skill_id)
        if before.target_fingerprint != expected_target_fingerprint:
            return False
        os.rename(backup, target)
        if not _directory_witness_matches(target, expected_witness):
            return False
        restored = _managed_target_snapshot(target, expected_skill_id=skill_id)
    except (OSError, SkillLibraryError, ValueError):
        return False
    return restored.target_fingerprint == expected_target_fingerprint


def _remove_verified_managed_target(
    target: Path,
    *,
    expected_target_fingerprint: str,
    skill_id: str,
    expected_witness: _DirectoryWitness,
) -> bool:
    try:
        if not _managed_path_matches_witness(
            target,
            witness=expected_witness,
            expected_target_fingerprint=expected_target_fingerprint,
            skill_id=skill_id,
        ):
            return False
        snapshot = _managed_target_snapshot(target, expected_skill_id=skill_id)
        if snapshot.target_fingerprint != expected_target_fingerprint:
            return False
        entries = sorted(
            target.rglob("*"),
            key=lambda path: (len(path.parts), path.as_posix()),
            reverse=True,
        )
        identities: dict[Path, tuple[int, int, int]] = {}
        for path in entries:
            metadata = path.lstat()
            if _is_link_or_reparse(path, metadata):
                return False
            identities[path] = (metadata.st_dev, metadata.st_ino, stat.S_IFMT(metadata.st_mode))
        for path in entries:
            if not _directory_witness_matches(target, expected_witness):
                return False
            metadata = path.lstat()
            if (
                _is_link_or_reparse(path, metadata)
                or identities[path]
                != (metadata.st_dev, metadata.st_ino, stat.S_IFMT(metadata.st_mode))
            ):
                return False
            if stat.S_ISREG(metadata.st_mode):
                path.unlink()
            elif stat.S_ISDIR(metadata.st_mode):
                path.rmdir()
            else:
                return False
        target.rmdir()
    except (OSError, RuntimeError, SkillLibraryError, ValueError):
        return False
    return True


def _recovery_evidence(
    plan: SkillMaterializationPlan,
    *,
    stage: Path | None,
    backup: Path | None,
    failed_install: Path | None,
    restored: bool,
    stage_witness: _DirectoryWitness | None = None,
    backup_witness: _DirectoryWitness | None = None,
) -> dict[str, object]:
    evidence: dict[str, object] = {
        "skillId": plan.skill_id,
        "revisionId": plan.revision_id,
        "localRootId": plan.local_root_id,
        "targetName": plan.target_name,
        "restoredPrevious": restored,
    }
    if stage is not None:
        evidence["stageName"] = stage.name
        evidence["stagePathIdentityMatched"] = (
            stage_witness is not None
            and _directory_witness_matches(stage, stage_witness)
        )
    if backup is not None:
        evidence["backupName"] = backup.name
        evidence["backupPathIdentityMatched"] = (
            backup_witness is not None
            and _directory_witness_matches(backup, backup_witness)
        )
    if failed_install is not None:
        evidence["failedInstallName"] = failed_install.name
    return evidence


def _recover_materialization_failure(
    plan: SkillMaterializationPlan,
    *,
    local_root: Path,
    target: Path,
    stage: Path | None,
    backup: Path | None,
    backup_moved: bool,
    target_reserved: bool,
    target_witness: _DirectoryWitness | None,
    root_witness: _DirectoryWitness | None,
    stage_witness: _DirectoryWitness | None,
    backup_witness: _DirectoryWitness | None,
    cause: OperationResult,
) -> OperationResult:
    failed_install: Path | None = None
    restored = False
    if (
        (backup_moved or target_reserved)
        and (
            root_witness is None
            or not _directory_witness_matches(local_root, root_witness)
        )
    ):
        return _result(
            "failed",
            "SKILL_MATERIALIZATION_RECOVERY_REQUIRED",
            "local Skill root identity changed before safe automatic recovery",
            "Use only the symbolic Root ID and reported basenames; do not move or delete entries through the changed path.",
            _recovery_evidence(
                plan,
                stage=stage,
                backup=backup,
                failed_install=None,
                restored=False,
                stage_witness=stage_witness,
                backup_witness=backup_witness,
            ),
        )
    if backup_moved and backup is not None and plan.expected_target_fingerprint is not None:
        if target_reserved and _lstat_exists(target):
            failed_install = local_root / f".{plan.target_name}.{uuid.uuid4().hex}.failed"
            try:
                if _lstat_exists(failed_install):
                    raise FileExistsError
                if target_witness is None or not _directory_witness_matches(target, target_witness):
                    raise OSError("reserved target identity changed")
                os.rename(target, failed_install)
            except OSError:
                failed_install = None
        if not _lstat_exists(target):
            restored = _restore_managed_backup(
                backup,
                target,
                expected_target_fingerprint=plan.expected_target_fingerprint,
                skill_id=plan.skill_id,
                expected_witness=backup_witness,
            )
        if not restored:
            return _result(
                "failed",
                "SKILL_MATERIALIZATION_RECOVERY_REQUIRED",
                "managed Skill replacement failed and automatic restoration could not be verified",
                "Use only the symbolic local Root ID and preserved basenames to inspect and restore the verified backup; do not delete unmanaged resources.",
                _recovery_evidence(
                    plan,
                    stage=stage,
                    backup=backup,
                    failed_install=failed_install,
                    restored=False,
                    stage_witness=stage_witness,
                    backup_witness=backup_witness,
                ),
            )
    elif target_reserved:
        return _result(
            "failed",
            "SKILL_MATERIALIZATION_RECOVERY_REQUIRED",
            "first managed installation failed after the candidate reached its target",
            "Preserve the target and inspect it through the symbolic local Root ID; never adopt or delete it implicitly.",
            _recovery_evidence(
                plan,
                stage=stage,
                backup=backup,
                failed_install=None,
                restored=False,
                stage_witness=stage_witness,
                backup_witness=backup_witness,
            ),
        )
    evidence = dict(cause.evidence)
    evidence.update(_recovery_evidence(
        plan,
        stage=stage,
        backup=backup,
        failed_install=failed_install,
        restored=restored,
        stage_witness=stage_witness,
        backup_witness=backup_witness,
    ))
    return OperationResult(
        cause.status,
        cause.code,
        cause.message,
        evidence,
        cause.recovery,
    )


def _apply_skill_materialization_locked(
    plan: SkillMaterializationPlan,
    *,
    library_root: Path,
    policy: WorkspacePolicy,
    machine_config: MachineConfig,
) -> OperationResult:
    context = _materialization_context_for_plan(
        plan,
        library_root=library_root,
        policy=policy,
        machine_config=machine_config,
        require_planned_target=True,
    )
    if isinstance(context, OperationResult):
        return context
    roots, revision_root, _fingerprint = context
    local_root = roots.local_root
    target = roots.target
    target_failure = _target_matches_plan(target, plan)
    if target_failure is not None:
        return target_failure
    root_witness: _DirectoryWitness | None = None
    target_witness: _DirectoryWitness | None = None
    old_target_witness: _DirectoryWitness | None = None
    stage_witness: _DirectoryWitness | None = None
    backup_witness: _DirectoryWitness | None = None
    stage = local_root / f".{plan.target_name}.{uuid.uuid4().hex}.staging"
    backup: Path | None = None
    backup_moved = False
    target_reserved = False
    staged: _ManagedTargetSnapshot | None = None
    marker = ManagedSkillMarker(
        version=1,
        manager=_MANAGED_MANAGER,
        skill_id=plan.skill_id,
        canonical_revision=plan.revision_id,
        tree_digest=plan.tree_digest,
        previous_managed_digest=plan.previous_managed_digest,
    )

    def finish(result: OperationResult) -> OperationResult:
        _close_directory_witness(stage_witness)
        _close_directory_witness(backup_witness)
        return result

    try:
        root_witness = _open_directory_witness(local_root)
        stage.mkdir(mode=0o755)
        stage_witness = _open_directory_witness(stage)
        stage.chmod(0o755)
        _copy_revision_tree(revision_root, stage)
        _write_managed_marker(stage / _MANAGED_MARKER_NAME, marker)
        staged = _managed_target_snapshot(stage, expected_skill_id=plan.skill_id)
        if (
            staged.marker != marker
            or staged.payload.revision_id != plan.revision_id
            or staged.payload.tree_digest != plan.tree_digest
        ):
            raise OSError("staged managed Skill verification failed")
        _materialization_after_stage(stage, target)
        if not _managed_path_matches_witness(
            stage,
            witness=stage_witness,
            expected_target_fingerprint=staged.target_fingerprint,
            skill_id=plan.skill_id,
        ):
            raise _MaterializationAbort(_result(
                "failed",
                "SKILL_MATERIALIZATION_STAGE_PRESERVED",
                "operation stage path identity or exact managed content changed after staging",
                "Preserve the reported stage pathname and witnessed original for operator inspection.",
            ))
        context = _materialization_context_for_plan(
            plan,
            library_root=library_root,
            policy=policy,
            machine_config=machine_config,
            require_planned_target=True,
        )
        if isinstance(context, OperationResult):
            raise _MaterializationAbort(context)
        if not _directory_witness_matches(local_root, root_witness):
            raise _MaterializationAbort(_materialization_failure(
                "SKILL_CHANGED",
                "local Skill root identity changed after staging",
                "Preserve the reported stage basename and create a fresh plan after root repair.",
            ))
        target_failure = _target_matches_plan(target, plan)
        if target_failure is not None:
            raise _MaterializationAbort(target_failure)

        if plan.expected_target_fingerprint is not None:
            backup = local_root / f".{plan.target_name}.{uuid.uuid4().hex}.backup"
            old_target_witness = _open_directory_witness(target)
            _materialization_before_backup_move(stage, target, backup)
            target_failure = _target_matches_plan(target, plan)
            if target_failure is not None:
                raise _MaterializationAbort(target_failure)
            _materialization_after_target_witness(stage, target, backup)
            target_failure = _target_matches_plan(target, plan)
            if target_failure is not None:
                raise _MaterializationAbort(target_failure)
            context = _materialization_context_for_plan(
                plan,
                library_root=library_root,
                policy=policy,
                machine_config=machine_config,
                require_planned_target=True,
            )
            if isinstance(context, OperationResult):
                raise _MaterializationAbort(context)
            if not _directory_witness_matches(target, old_target_witness):
                raise _MaterializationAbort(_managed_target_changed_result(
                    "managed target identity changed at the backup boundary"
                ))
            target_failure = _target_matches_plan(target, plan)
            if target_failure is not None:
                raise _MaterializationAbort(target_failure)
            if not _directory_witness_matches(target, old_target_witness):
                raise _MaterializationAbort(_managed_target_changed_result(
                    "managed target identity changed immediately before backup movement"
                ))
            if _lstat_exists(backup):
                raise FileExistsError("unique backup already exists")
            os.rename(target, backup)
            backup_moved = True
            backup_witness = _open_directory_witness(backup)
            if (
                not _directory_witness_matches(backup, old_target_witness)
                or not _directory_witness_matches(backup, backup_witness)
                or _directory_identity(backup) != plan._target_identity
            ):
                if not _lstat_exists(target):
                    os.rename(backup, target)
                    backup_moved = False
                raise _MaterializationAbort(_materialization_failure(
                    "SKILL_UNMANAGED_TARGET",
                    "moved backup does not have the witnessed managed target identity",
                    "Preserve every local entry and create a fresh plan after operator reconciliation.",
                ))
            previous = _managed_target_snapshot(backup, expected_skill_id=plan.skill_id)
            if previous.target_fingerprint != plan.expected_target_fingerprint:
                raise _MaterializationAbort(_materialization_failure(
                    "SKILL_CHANGED",
                    "moved managed backup no longer matches the planned target",
                    "Preserve the backup and create a fresh plan from current bytes.",
                ))
            _materialization_after_backup_move(stage, target, backup)
            if not _managed_path_matches_witness(
                backup,
                witness=backup_witness,
                expected_target_fingerprint=plan.expected_target_fingerprint,
                skill_id=plan.skill_id,
            ):
                raise _MaterializationAbort(_result(
                    "failed",
                    "SKILL_MATERIALIZATION_RECOVERY_REQUIRED",
                    "managed backup path was replaced or changed after movement",
                    "Preserve the stage, backup pathname, and witnessed original for operator recovery.",
                ))

        _materialization_before_install_move(stage, target, backup)
        context = _materialization_context_for_plan(
            plan,
            library_root=library_root,
            policy=policy,
            machine_config=machine_config,
            require_planned_target=False,
        )
        if isinstance(context, OperationResult):
            raise _MaterializationAbort(context)
        if not _directory_witness_matches(local_root, root_witness):
            raise _MaterializationAbort(_materialization_failure(
                "SKILL_CHANGED",
                "local Skill root identity changed before target reservation",
                "Preserve reported operation resources and create a fresh plan after root repair.",
            ))
        _materialization_before_target_reservation(stage, target, backup)
        if _lstat_exists(target):
            raise _MaterializationAbort(_materialization_failure(
                "SKILL_UNMANAGED_TARGET",
                "a local Skill target appeared at the exclusive reservation boundary",
                "Preserve the raced target byte-for-byte and create a fresh plan.",
            ))
        target.mkdir(mode=0o755)
        target_reserved = True
        target.chmod(0o755)
        target_witness = _open_directory_witness(target)

        def revalidate_population() -> OperationResult | None:
            current = _materialization_context_for_plan(
                plan,
                library_root=library_root,
                policy=policy,
                machine_config=machine_config,
                require_planned_target=False,
            )
            if isinstance(current, OperationResult):
                return current
            if root_witness is None or not _directory_witness_matches(local_root, root_witness):
                return _materialization_failure(
                    "SKILL_CHANGED",
                    "local Skill root identity changed during exclusive target population",
                    "Preserve reported operation resources and create a fresh plan after root repair.",
                )
            return None

        assert staged is not None
        _populate_reserved_target(
            stage,
            target,
            staged=staged,
            stage_witness=stage_witness,
            target_witness=target_witness,
            revalidate=revalidate_population,
        )
        _materialization_after_install_move(target, backup)
        _materialization_before_verification(target, backup)
        installed_snapshot = _managed_target_snapshot(
            target, expected_skill_id=plan.skill_id
        )
        if (
            installed_snapshot.marker != marker
            or installed_snapshot.payload.revision_id != plan.revision_id
            or installed_snapshot.payload.tree_digest != plan.tree_digest
        ):
            raise OSError("installed managed Skill verification failed")
        _materialization_after_verification(target, backup)
    except _MaterializationAbort as error:
        return finish(_recover_materialization_failure(
            plan,
            local_root=local_root,
            target=target,
            stage=stage,
            backup=backup,
            backup_moved=backup_moved,
            target_reserved=target_reserved,
            target_witness=target_witness,
            root_witness=root_witness,
            stage_witness=stage_witness,
            backup_witness=backup_witness,
            cause=error.result,
        ))
    except (OSError, RuntimeError, SkillLibraryError, ValueError):
        return finish(_recover_materialization_failure(
            plan,
            local_root=local_root,
            target=target,
            stage=stage,
            backup=backup,
            backup_moved=backup_moved,
            target_reserved=target_reserved,
            target_witness=target_witness,
            root_witness=root_witness,
            stage_witness=stage_witness,
            backup_witness=backup_witness,
            cause=_result(
                "failed",
                "SKILL_MATERIALIZATION_FAILED",
                "managed Skill materialization failed at a verified local transaction boundary",
                "Preserve reported operation resources and create a fresh plan after inspection.",
            ),
        ))
    finally:
        _close_directory_witness(old_target_witness)
        _close_directory_witness(target_witness)
        _close_directory_witness(root_witness)

    assert staged is not None
    cleanup_context = _materialization_context_for_plan(
        plan,
        library_root=library_root,
        policy=policy,
        machine_config=machine_config,
        require_planned_target=False,
    )
    try:
        installed_identity_matches = (
            target_witness is not None
            and _directory_identity(target) == target_witness.identity
        )
        cleanup_snapshot = _managed_target_snapshot(
            target, expected_skill_id=plan.skill_id
        )
        installed_bytes_match = (
            cleanup_snapshot.marker == marker
            and cleanup_snapshot.payload.revision_id == plan.revision_id
            and cleanup_snapshot.payload.tree_digest == plan.tree_digest
        )
    except (OSError, SkillLibraryError, ValueError):
        installed_identity_matches = False
        installed_bytes_match = False
    if (
        isinstance(cleanup_context, OperationResult)
        or not installed_identity_matches
        or not installed_bytes_match
    ):
        return finish(_result(
            "failed",
            "SKILL_MATERIALIZATION_RECOVERY_REQUIRED",
            "verified target or root identity changed before safe operation-resource cleanup",
            "Preserve the installed target, stage, and any backup; inspect only through symbolic Root IDs and basenames.",
            _recovery_evidence(
                plan,
                stage=stage,
                backup=backup,
                failed_install=None,
                restored=False,
                stage_witness=stage_witness,
                backup_witness=backup_witness,
            ),
        ))
    try:
        _materialization_before_stage_cleanup(stage, target, backup)
    except (OSError, RuntimeError, SkillLibraryError, ValueError):
        return finish(_result(
            "failed",
            "SKILL_MATERIALIZATION_STAGE_PRESERVED",
            "operation stage cleanup hook failed before any stage deletion",
            "Preserve the reported stage pathname and witnessed original for operator inspection.",
            _recovery_evidence(
                plan,
                stage=stage,
                backup=backup,
                failed_install=None,
                restored=False,
                stage_witness=stage_witness,
                backup_witness=backup_witness,
            ),
        ))
    if not _managed_path_matches_witness(
        stage,
        witness=stage_witness,
        expected_target_fingerprint=staged.target_fingerprint,
        skill_id=plan.skill_id,
    ):
        return finish(_result(
            "failed",
            "SKILL_MATERIALIZATION_STAGE_PRESERVED",
            "operation stage pathname no longer identifies the witnessed exact managed stage",
            "Preserve the reported stage pathname and witnessed original for operator inspection.",
            _recovery_evidence(
                plan,
                stage=stage,
                backup=backup,
                failed_install=None,
                restored=False,
                stage_witness=stage_witness,
                backup_witness=backup_witness,
            ),
        ))
    if not _remove_verified_managed_target(
        stage,
        expected_target_fingerprint=staged.target_fingerprint,
        skill_id=plan.skill_id,
        expected_witness=stage_witness,
    ):
        return finish(_result(
            "failed",
            "SKILL_MATERIALIZATION_STAGE_PRESERVED",
            "new managed Skill is verified but the operation-owned verified stage remains",
            "Keep the installed target and inspect the reported stage basename before explicit cleanup.",
            _recovery_evidence(
                plan,
                stage=stage,
                backup=backup,
                failed_install=None,
                restored=False,
                stage_witness=stage_witness,
                backup_witness=backup_witness,
            ),
        ))
    if backup is not None and plan.expected_target_fingerprint is not None:
        cleanup_context = _materialization_context_for_plan(
            plan,
            library_root=library_root,
            policy=policy,
            machine_config=machine_config,
            require_planned_target=False,
        )
        if isinstance(cleanup_context, OperationResult):
            return finish(_result(
                "failed",
                "SKILL_MATERIALIZATION_BACKUP_PRESERVED",
                "new managed Skill is verified but root identity changed before backup cleanup",
                "Keep the installed target and reported backup basename for explicit inspection.",
                _recovery_evidence(
                    plan,
                    stage=stage,
                    backup=backup,
                    failed_install=None,
                    restored=False,
                    stage_witness=stage_witness,
                    backup_witness=backup_witness,
                ),
            ))
        try:
            _materialization_before_backup_cleanup(stage, backup, target)
        except (OSError, RuntimeError, SkillLibraryError, ValueError):
            return finish(_result(
                "failed",
                "SKILL_MATERIALIZATION_BACKUP_PRESERVED",
                "operation backup cleanup hook failed before any backup deletion",
                "Preserve the reported backup pathname and witnessed original for operator inspection.",
                _recovery_evidence(
                    plan,
                    stage=stage,
                    backup=backup,
                    failed_install=None,
                    restored=False,
                    stage_witness=stage_witness,
                    backup_witness=backup_witness,
                ),
            ))
        if not _managed_path_matches_witness(
            backup,
            witness=backup_witness,
            expected_target_fingerprint=plan.expected_target_fingerprint,
            skill_id=plan.skill_id,
        ):
            return finish(_result(
                "failed",
                "SKILL_MATERIALIZATION_BACKUP_PRESERVED",
                "operation backup pathname no longer identifies the witnessed exact managed backup",
                "Preserve the reported backup pathname and witnessed original for operator inspection.",
                _recovery_evidence(
                    plan,
                    stage=stage,
                    backup=backup,
                    failed_install=None,
                    restored=False,
                    stage_witness=stage_witness,
                    backup_witness=backup_witness,
                ),
            ))
        if not _remove_verified_managed_target(
            backup,
            expected_target_fingerprint=plan.expected_target_fingerprint,
            skill_id=plan.skill_id,
            expected_witness=backup_witness,
        ):
            return finish(_result(
                "failed",
                "SKILL_MATERIALIZATION_BACKUP_PRESERVED",
                "new managed Skill is verified but the operation-owned verified backup remains",
                "Keep the installed target and inspect the reported backup basename before explicit cleanup.",
                _recovery_evidence(
                    plan,
                    stage=stage,
                    backup=backup,
                    failed_install=None,
                    restored=False,
                    stage_witness=stage_witness,
                    backup_witness=backup_witness,
                ),
            ))
    return finish(_result(
        "completed",
        "SKILL_MATERIALIZED",
        "approved active Skill revision was installed as verified machine-local managed data",
        "Start a new Codex session before claiming native catalog discovery; installation grants no Script execution permission.",
        {
            "skillId": plan.skill_id,
            "revisionId": plan.revision_id,
            "treeDigest": plan.tree_digest,
            "previousManagedDigest": plan.previous_managed_digest,
            "localRootId": plan.local_root_id,
            "targetName": plan.target_name,
        },
    ))


def apply_skill_materialization(
    plan: SkillMaterializationPlan,
    *,
    library_root: Path,
    policy: WorkspacePolicy,
    machine_config: MachineConfig,
) -> OperationResult:
    """Install for cooperative local writers; no adversarial rename guarantee."""
    if not _valid_materialization_plan(plan):
        return _materialization_failure(
            "SKILL_MATERIALIZATION_PLAN_INVALID",
            "materialization plan is invalid or internally inconsistent",
            "Create a fresh plan through plan_skill_materialization.",
        )
    context = _materialization_context_for_plan(
        plan,
        library_root=library_root,
        policy=policy,
        machine_config=machine_config,
        require_planned_target=True,
    )
    if isinstance(context, OperationResult):
        return context
    return _run_locked(
        plan._local_root,
        lambda: _apply_skill_materialization_locked(
            plan,
            library_root=library_root,
            policy=policy,
            machine_config=machine_config,
        ),
    )
