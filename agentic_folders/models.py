"""Shared immutable records and canonical project-key helpers."""

from dataclasses import dataclass
from enum import Enum
import re
import unicodedata
from typing import Mapping


class ProjectKind(str, Enum):
    CODE = "code"
    NON_CODE = "non-code"


class ProjectStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"
    LOCAL_ONLY = "local-only"


class IntegrationMode(str, Enum):
    PULL_REQUEST = "pull_request"
    DIRECT_MERGE = "direct_merge"


@dataclass(frozen=True, order=True)
class Issue:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class OperationResult:
    status: str
    code: str
    message: str
    evidence: Mapping[str, object]
    recovery: str

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "code": self.code,
            "message": self.message,
            "evidence": dict(self.evidence),
            "recovery": self.recovery,
        }

    @classmethod
    def blocked(
        cls,
        *,
        code: str,
        message: str,
        recovery: str,
        evidence: Mapping[str, object],
    ) -> "OperationResult":
        return cls("blocked", code, message, evidence, recovery)


_SEPARATORS = re.compile(r"[\s._-]+")


def _has_control_character(value: str) -> bool:
    return any(unicodedata.category(character) == "Cc" for character in value)


def canonical_lookup_key(value: str) -> str:
    """Return the exact-match key used for names and aliases."""
    normalized = unicodedata.normalize("NFKC", value).strip()
    if normalized[:8].casefold() == "project:":
        normalized = normalized[8:]
    normalized = normalized.casefold()
    return _SEPARATORS.sub(" ", normalized).strip()


def canonical_project_id(value: str) -> str:
    """Return a portable lowercase kebab-case Stable ID."""
    normalized = unicodedata.normalize("NFKC", value)
    if _has_control_character(normalized):
        raise ValueError("project ID cannot contain control characters")
    key = canonical_lookup_key(normalized)
    if not key:
        raise ValueError("project ID cannot be empty")
    return "-".join(key.split())
