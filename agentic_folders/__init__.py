"""Public shared types and CLI entry point for Agentic Folders."""

from collections.abc import Sequence

from .models import (
    IntegrationMode,
    Issue,
    OperationResult,
    ProjectKind,
    ProjectStatus,
    canonical_lookup_key,
    canonical_project_id,
)
from .skills import (
    ManagedSkillMarker,
    SkillMaterializationPlan,
    apply_skill_materialization,
    load_managed_skill_marker,
    parse_managed_skill_marker_data,
    plan_skill_materialization,
    validate_skill_library,
)


def main(argv: Sequence[str] | None = None) -> int:
    """Load and run the deterministic CLI without eager package side effects."""
    from .cli import main as cli_main

    return cli_main(argv)

__all__ = [
    "IntegrationMode",
    "Issue",
    "ManagedSkillMarker",
    "OperationResult",
    "ProjectKind",
    "ProjectStatus",
    "SkillMaterializationPlan",
    "apply_skill_materialization",
    "canonical_lookup_key",
    "canonical_project_id",
    "load_managed_skill_marker",
    "main",
    "parse_managed_skill_marker_data",
    "plan_skill_materialization",
    "validate_skill_library",
]
