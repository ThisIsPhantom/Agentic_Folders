"""Strict Workspace Policy and machine-local root mapping records."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from types import MappingProxyType
from typing import Mapping

from .jsonio import JsonDocumentError, loads_strict_json
from .models import IntegrationMode, Issue


_POLICY_ROOT_FIELDS = {"version", "active", "projectCreation", "git", "skills"}
_PROJECT_CREATION_FIELDS = {
    "approvedRootIds",
    "autoCreateInsideApprovedRoots",
    "requireApprovalWhenAmbiguous",
}
_GIT_FIELDS = {
    "readRegisteredRemotes",
    "fetchRegisteredRepositories",
    "cloneRegisteredRepositories",
    "createLocalTaskBranches",
    "createLocalTaskWorktrees",
    "commitLocalTaskBranches",
    "pushBeforeReviewApproval",
    "requireApprovalBeforeIntegration",
    "defaultIntegrationMode",
    "deleteRemoteTaskBranchAfterIntegration",
    "allowForceOperations",
}
_SKILL_FIELDS = {
    "canonicalProjectId",
    "localRootId",
    "autoCreateDraftsFromExplicitRequests",
    "autoInstallActiveRevisions",
    "allowImplicitInvocation",
    "requireApprovalBeforeActivation",
    "allowReviewedScripts",
}
_MACHINE_ROOT_FIELDS = {"version", "roots"}
_REQUIRED_ROOT_IDS = {
    "sync-projects",
    "local-clones",
    "local-tasks",
    "local-runtime",
    "local-skills",
}
_LOCAL_ROOT_IDS = (
    "local-clones",
    "local-tasks",
    "local-runtime",
    "local-skills",
)
_ROOT_ID = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")


class PolicyError(ValueError):
    """Raised when a Policy or machine mapping cannot be used safely."""

    def __init__(self, issues: tuple[Issue, ...]) -> None:
        self.issues = issues
        super().__init__("workspace policy validation failed")


@dataclass(frozen=True)
class SkillPolicy:
    """Configured Skill Library identity and standing capabilities."""

    active: bool
    canonical_project_id: str
    local_root_id: str
    configured_auto_create_drafts_from_explicit_requests: bool
    configured_auto_install_active_revisions: bool
    configured_allow_implicit_invocation: bool
    require_approval_before_activation: bool
    configured_allow_reviewed_scripts: bool

    @property
    def auto_create_drafts_from_explicit_requests(self) -> bool:
        return self.active and self.configured_auto_create_drafts_from_explicit_requests

    @property
    def auto_install_active_revisions(self) -> bool:
        return self.active and self.configured_auto_install_active_revisions

    @property
    def allow_implicit_invocation(self) -> bool:
        return self.active and self.configured_allow_implicit_invocation

    @property
    def allow_reviewed_scripts(self) -> bool:
        return self.active and self.configured_allow_reviewed_scripts


@dataclass(frozen=True)
class WorkspacePolicy:
    """A parsed Policy whose permissions are gated by its active flag."""

    active: bool
    configured_approved_root_ids: tuple[str, ...]
    configured_auto_create: bool
    require_approval_when_ambiguous: bool
    configured_read_registered_remotes: bool
    configured_fetch_registered: bool
    configured_clone_registered: bool
    configured_create_local_task_branches: bool
    configured_create_local_task_worktrees: bool
    configured_commit_local_task: bool
    push_before_review_approval: bool
    require_approval_before_integration: bool
    default_integration_mode: IntegrationMode
    configured_delete_remote_task_branch_after_integration: bool
    allow_force_operations: bool
    skills: SkillPolicy

    @property
    def approved_root_ids(self) -> tuple[str, ...]:
        return self.configured_approved_root_ids if self.active else ()

    @property
    def can_auto_create(self) -> bool:
        return self.active and self.configured_auto_create

    @property
    def can_read_registered_remotes(self) -> bool:
        return self.active and self.configured_read_registered_remotes

    @property
    def can_fetch_registered(self) -> bool:
        return self.active and self.configured_fetch_registered

    @property
    def can_clone_registered(self) -> bool:
        return self.active and self.configured_clone_registered

    @property
    def can_create_local_task_branches(self) -> bool:
        return self.active and self.configured_create_local_task_branches

    @property
    def can_create_local_task_worktrees(self) -> bool:
        return self.active and self.configured_create_local_task_worktrees

    @property
    def can_commit_local_task(self) -> bool:
        return self.active and self.configured_commit_local_task

    @property
    def can_delete_remote_task_branch_after_integration(self) -> bool:
        return self.active and self.configured_delete_remote_task_branch_after_integration

    @property
    def can_auto_create_skill_drafts(self) -> bool:
        return self.active and self.skills.auto_create_drafts_from_explicit_requests

    @property
    def can_auto_install_active_revisions(self) -> bool:
        return self.active and self.skills.auto_install_active_revisions

    @property
    def can_invoke_skills_implicitly(self) -> bool:
        return self.active and self.skills.allow_implicit_invocation

    @property
    def can_use_reviewed_skill_scripts(self) -> bool:
        return self.active and self.skills.allow_reviewed_scripts


@dataclass(frozen=True)
class MachineConfig:
    """Resolved machine-local paths for the five named storage roots."""

    roots: Mapping[str, Path]


def _issue(code: str, path: str, message: str) -> Issue:
    return Issue(code=code, path=path, message=message)


def _safe_source_label(value: object, default: str) -> str:
    if isinstance(value, str):
        if re.fullmatch(r"<[A-Za-z0-9_.-]+>", value):
            return value
        leaf = value.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if re.fullmatch(r"[A-Za-z0-9_.-]+", leaf):
            return leaf
    return default


def _is_boolean(value: object) -> bool:
    return type(value) is bool


def _valid_root_id(value: object) -> bool:
    return isinstance(value, str) and _ROOT_ID.fullmatch(value) is not None


def _exact_fields(value: object, expected: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == expected


def validate_policy_data(data: object, source: str = "<memory>") -> tuple[Issue, ...]:
    """Return strict, redacted validation findings for a Policy document."""
    source = _safe_source_label(source, "policy.json")
    findings: list[Issue] = []
    if not _exact_fields(data, _POLICY_ROOT_FIELDS):
        findings.append(_issue(
            "POLICY_ROOT_FIELDS", source, "policy must contain exactly the required root fields"
        ))
        return tuple(findings)
    assert isinstance(data, dict)

    if type(data["version"]) is not int or data["version"] != 1:
        findings.append(_issue("POLICY_VERSION", f"{source}.version", "policy version must be 1"))
    if not _is_boolean(data["active"]):
        findings.append(_issue("POLICY_ACTIVE", f"{source}.active", "policy active must be boolean"))

    project_creation = data["projectCreation"]
    if not _exact_fields(project_creation, _PROJECT_CREATION_FIELDS):
        findings.append(_issue(
            "POLICY_PROJECT_CREATION_FIELDS",
            f"{source}.projectCreation",
            "project creation policy must contain exactly the required fields",
        ))
    else:
        assert isinstance(project_creation, dict)
        root_ids = project_creation["approvedRootIds"]
        if (
            not isinstance(root_ids, list)
            or not root_ids
            or any(not _valid_root_id(root_id) for root_id in root_ids)
            or len({root_id.casefold() for root_id in root_ids if isinstance(root_id, str)})
            != len(root_ids)
        ):
            findings.append(_issue(
                "POLICY_APPROVED_ROOT_IDS",
                f"{source}.projectCreation.approvedRootIds",
                "approved root IDs must be a non-empty unique list of portable root IDs",
            ))
        for field in ("autoCreateInsideApprovedRoots", "requireApprovalWhenAmbiguous"):
            if not _is_boolean(project_creation[field]):
                findings.append(_issue(
                    "POLICY_AUTHORIZATION",
                    f"{source}.projectCreation.{field}",
                    "policy authorization values must be boolean",
                ))

    git = data["git"]
    if not _exact_fields(git, _GIT_FIELDS):
        findings.append(_issue(
            "POLICY_GIT_FIELDS", f"{source}.git", "Git policy must contain exactly the required fields"
        ))
    else:
        assert isinstance(git, dict)
        authorization_fields = _GIT_FIELDS - {"defaultIntegrationMode"}
        for field in sorted(authorization_fields):
            if not _is_boolean(git[field]):
                findings.append(_issue(
                    "POLICY_AUTHORIZATION",
                    f"{source}.git.{field}",
                    "policy authorization values must be boolean",
                ))
        try:
            IntegrationMode(git["defaultIntegrationMode"])
        except (TypeError, ValueError):
            findings.append(_issue(
                "POLICY_INTEGRATION_MODE",
                f"{source}.git.defaultIntegrationMode",
                "default integration mode must be supported",
            ))
        safety_invariants = (
            ("pushBeforeReviewApproval", False),
            ("requireApprovalBeforeIntegration", True),
            ("allowForceOperations", False),
        )
        for field, expected in safety_invariants:
            if _is_boolean(git[field]) and git[field] is not expected:
                findings.append(_issue(
                    "POLICY_SAFETY_INVARIANT",
                    f"{source}.git.{field}",
                    "policy safety invariant cannot be relaxed",
                ))
    skills = data["skills"]
    if not _exact_fields(skills, _SKILL_FIELDS):
        findings.append(_issue(
            "POLICY_SKILL_FIELDS",
            f"{source}.skills",
            "Skill policy must contain exactly the required fields",
        ))
    else:
        assert isinstance(skills, dict)
        if (
            skills["canonicalProjectId"] != "skill-library"
            or skills["localRootId"] != "local-skills"
        ):
            findings.append(_issue(
                "POLICY_SKILL_IDENTITY",
                f"{source}.skills",
                "Skill policy must use the canonical Skill Library project and local root IDs",
            ))
        skill_authorization_fields = _SKILL_FIELDS - {
            "canonicalProjectId",
            "localRootId",
        }
        for field in sorted(skill_authorization_fields):
            if not _is_boolean(skills[field]):
                findings.append(_issue(
                    "POLICY_AUTHORIZATION",
                    f"{source}.skills.{field}",
                    "policy authorization values must be boolean",
                ))
        if (
            _is_boolean(skills["requireApprovalBeforeActivation"])
            and not skills["requireApprovalBeforeActivation"]
        ):
            findings.append(_issue(
                "POLICY_SAFETY_INVARIANT",
                f"{source}.skills.requireApprovalBeforeActivation",
                "Skill activation approval cannot be disabled",
            ))
    return tuple(findings)


def parse_policy_data(data: object, source: str = "<memory>") -> WorkspacePolicy:
    """Parse an exact Policy document after enforcing immutable safety gates."""
    issues = validate_policy_data(data, source)
    if issues:
        raise PolicyError(issues)
    assert isinstance(data, dict)
    project_creation = data["projectCreation"]
    git = data["git"]
    skills = data["skills"]
    assert isinstance(project_creation, dict)
    assert isinstance(git, dict)
    assert isinstance(skills, dict)
    return WorkspacePolicy(
        active=data["active"],
        configured_approved_root_ids=tuple(project_creation["approvedRootIds"]),
        configured_auto_create=project_creation["autoCreateInsideApprovedRoots"],
        require_approval_when_ambiguous=project_creation["requireApprovalWhenAmbiguous"],
        configured_read_registered_remotes=git["readRegisteredRemotes"],
        configured_fetch_registered=git["fetchRegisteredRepositories"],
        configured_clone_registered=git["cloneRegisteredRepositories"],
        configured_create_local_task_branches=git["createLocalTaskBranches"],
        configured_create_local_task_worktrees=git["createLocalTaskWorktrees"],
        configured_commit_local_task=git["commitLocalTaskBranches"],
        push_before_review_approval=git["pushBeforeReviewApproval"],
        require_approval_before_integration=git["requireApprovalBeforeIntegration"],
        default_integration_mode=IntegrationMode(git["defaultIntegrationMode"]),
        configured_delete_remote_task_branch_after_integration=git[
            "deleteRemoteTaskBranchAfterIntegration"
        ],
        allow_force_operations=git["allowForceOperations"],
        skills=SkillPolicy(
            active=data["active"],
            canonical_project_id=skills["canonicalProjectId"],
            local_root_id=skills["localRootId"],
            configured_auto_create_drafts_from_explicit_requests=skills[
                "autoCreateDraftsFromExplicitRequests"
            ],
            configured_auto_install_active_revisions=skills["autoInstallActiveRevisions"],
            configured_allow_implicit_invocation=skills["allowImplicitInvocation"],
            require_approval_before_activation=skills[
                "requireApprovalBeforeActivation"
            ],
            configured_allow_reviewed_scripts=skills["allowReviewedScripts"],
        ),
    )


def load_policy(path: Path) -> WorkspacePolicy:
    """Load a UTF-8 JSON Policy without exposing rejected file contents."""
    source = _safe_source_label(path.name, "policy.json")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise PolicyError((
            _issue("POLICY_ENCODING", source, "policy must be valid UTF-8"),
        )) from None
    except OSError:
        raise PolicyError((
            _issue("POLICY_IO", source, "policy could not be read"),
        )) from None
    try:
        data = loads_strict_json(text)
    except JsonDocumentError:
        raise PolicyError((
            _issue("POLICY_JSON", source, "policy must contain valid JSON"),
        )) from None
    return parse_policy_data(data, source)


def _resolve_root_path(value: object) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        return None
    try:
        return path.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return None


def _is_equal_or_below(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def validate_machine_data(data: object, source: str = "<memory>") -> tuple[Issue, ...]:
    """Return strict, redacted validation findings for a local machine mapping."""
    source = _safe_source_label(source, "machine.json")
    findings: list[Issue] = []
    if not _exact_fields(data, _MACHINE_ROOT_FIELDS):
        return (_issue(
            "MACHINE_CONFIG_FIELDS", source, "machine configuration must contain exactly the required fields"
        ),)
    assert isinstance(data, dict)
    if type(data["version"]) is not int or data["version"] != 1:
        findings.append(_issue("MACHINE_CONFIG_VERSION", f"{source}.version", "machine configuration version must be 1"))
    roots = data["roots"]
    if not _exact_fields(roots, _REQUIRED_ROOT_IDS):
        findings.append(_issue(
            "MACHINE_ROOT_FIELDS", f"{source}.roots", "machine mapping must contain exactly five roots"
        ))
        return tuple(findings)
    assert isinstance(roots, dict)
    resolved: dict[str, Path] = {}
    for root_id in sorted(_REQUIRED_ROOT_IDS):
        root = _resolve_root_path(roots[root_id])
        if root is None:
            findings.append(_issue(
                "MACHINE_ROOT_PATH",
                f"{source}.roots.{root_id}",
                "machine root must be an absolute resolvable path",
            ))
        else:
            resolved[root_id] = root
    if len(resolved) != len(_REQUIRED_ROOT_IDS):
        return tuple(findings)

    sync_root = resolved["sync-projects"]
    for root_id in _LOCAL_ROOT_IDS:
        if (
            _is_equal_or_below(resolved[root_id], sync_root)
            or _is_equal_or_below(sync_root, resolved[root_id])
        ):
            findings.append(_issue(
                "MACHINE_ROOT_BOUNDARY",
                f"{source}.roots.{root_id}",
                "local data roots must remain outside the synchronized projects root",
            ))
    if len({resolved[root_id] for root_id in _LOCAL_ROOT_IDS}) != len(_LOCAL_ROOT_IDS):
        findings.append(_issue(
            "MACHINE_ROOT_DISTINCT",
            f"{source}.roots",
            "local clone, task, runtime, and Skill roots must be distinct",
        ))
    return tuple(findings)


def parse_machine_data(data: object, source: str = "<memory>") -> MachineConfig:
    """Parse and resolve an exact local machine configuration."""
    issues = validate_machine_data(data, source)
    if issues:
        raise PolicyError(issues)
    assert isinstance(data, dict)
    roots = data["roots"]
    assert isinstance(roots, dict)
    resolved = {
        root_id: _resolve_root_path(roots[root_id])
        for root_id in sorted(_REQUIRED_ROOT_IDS)
    }
    assert all(path is not None for path in resolved.values())
    return MachineConfig(MappingProxyType({
        root_id: path for root_id, path in resolved.items() if path is not None
    }))


def load_machine_config(path: Path) -> MachineConfig:
    """Load a UTF-8 JSON local machine mapping without guessing a fallback path."""
    source = _safe_source_label(path.name, "machine.json")
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PolicyError((
            _issue("MACHINE_CONFIG_MISSING", source, "machine configuration is required"),
        )) from None
    except UnicodeDecodeError:
        raise PolicyError((
            _issue("MACHINE_CONFIG_ENCODING", source, "machine configuration must be valid UTF-8"),
        )) from None
    except OSError:
        raise PolicyError((
            _issue("MACHINE_CONFIG_IO", source, "machine configuration could not be read"),
        )) from None
    try:
        data = loads_strict_json(text)
    except JsonDocumentError:
        raise PolicyError((
            _issue("MACHINE_CONFIG_JSON", source, "machine configuration must contain valid JSON"),
        )) from None
    return parse_machine_data(data, source)


def locate_machine_config(
    explicit: Path | None,
    environ: Mapping[str, str],
    host_path: Path | None,
) -> Path:
    """Choose only an explicitly supplied, environment, or verified host path."""
    if explicit is not None:
        return explicit
    environment_path = environ.get("AGENTIC_FOLDERS_MACHINE_CONFIG")
    if isinstance(environment_path, str) and environment_path:
        return Path(environment_path)
    if host_path is not None:
        return host_path
    raise PolicyError((
        _issue(
            "MACHINE_CONFIG_MISSING",
            "machine-config",
            "machine configuration must be supplied explicitly",
        ),
    ))


def resolve_root(config: MachineConfig, root_id: str) -> Path:
    """Resolve a configured root identifier without inferring arbitrary paths."""
    root = config.roots.get(root_id)
    if root is None:
        raise PolicyError((
            _issue("MACHINE_ROOT_NOT_FOUND", "machine-config.roots", "configured root was not found"),
        ))
    return root
