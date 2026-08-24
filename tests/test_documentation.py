from __future__ import annotations

import re
import unittest
from collections import Counter
from pathlib import Path

from validator.content import validate_content
from validator.markdown import validate_markdown_links


ROOT = Path(__file__).resolve().parents[1]
GUIDES = (
    "architecture.md",
    "implementation-guide.md",
    "routing-and-context.md",
    "multi-computer-workflow.md",
    "migration-safety.md",
    "security-boundaries.md",
    "troubleshooting.md",
)
V2_GUIDES = (
    "task-lifecycle.md",
    "code-project-workflow.md",
    "skill-library.md",
)
PUBLIC_DOCUMENTS = (
    "README.md",
    "QUICKSTART.de.md",
    "IMPLEMENT_WITH_AI.md",
    "OPERATE_WITH_AI.md",
    *(f"docs/{guide}" for guide in GUIDES),
    *(f"docs/{guide}" for guide in V2_GUIDES),
)


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class DocumentationTests(unittest.TestCase):
    def test_complete_documentation_surface_exists(self) -> None:
        for relative in PUBLIC_DOCUMENTS:
            with self.subTest(relative=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_readme_has_required_sections_in_order_and_three_planes(self) -> None:
        text = read("README.md")
        self.assertEqual(
            [
                "What Agentic Folders is",
                "What V2 adds",
                "How daily work runs",
                "Why the design stays reliable",
                "Architecture and storage",
                "Five-minute start",
                "What the kit includes",
                "Safety boundaries",
                "Repository map",
                "Validation",
                "Limitations",
                "Contributing and license",
            ],
            re.findall(r"(?m)^## (.+)$", text),
        )
        for plane in ("Control plane", "Local data plane", "Remote history plane"):
            with self.subTest(plane=plane):
                self.assertIn(plane, text)
        self.assertIn("```mermaid", text)
        self.assertIn("flowchart", text)
        self.assertIn("AWAITING_APPROVAL", text)
        self.assertIn("Registry V1 remains supported", text)
        self.assertIn("filesystem-native project and work coordinator for Codex", text)
        self.assertNotRegex(text, r"(?im)(?:[A-Z]:[\\/]|/(?:home|Users)/)")

    def test_readme_links_every_canonical_guide(self) -> None:
        text = read("README.md")
        for guide in GUIDES:
            with self.subTest(guide=guide):
                self.assertIn(f"](docs/{guide})", text)

    def test_readme_distinguishes_install_daily_and_project_workflows(self) -> None:
        text = read("README.md")
        required_links = (
            "](IMPLEMENT_WITH_AI.md)",
            "](OPERATE_WITH_AI.md)",
            "](docs/code-project-workflow.md)",
            "](docs/task-lifecycle.md)",
            "](docs/skill-library.md)",
        )
        for link in required_links:
            with self.subTest(link=link):
                self.assertIn(link, text)

        self.assertIn("six projects", text)
        self.assertIn("single Skill Library system project", text)
        for workflow in (
            "Install or migrate",
            "Daily use",
            "Existing non-code project",
            "Existing code project",
            "New project",
            "Remote integration",
            "Skill Library",
        ):
            with self.subTest(workflow=workflow):
                self.assertIn(workflow, text)

    def test_ai_prompt_has_exact_opening_and_nine_phases_in_order(self) -> None:
        text = read("IMPLEMENT_WITH_AI.md")
        opening = (
            "# Implement Agentic Folders on this machine\n\n"
            "You are implementing a selective, file-backed context system for the "
            "operator of this machine. Read every file listed under Required reading "
            "before taking action. Do not assume that this repository grants "
            "filesystem, Git-hosting, browser, or operating-system permissions."
        )
        self.assertTrue(text.startswith(opening))
        phases = (
            "### 1. Read the kit",
            "### 2. Read-only discovery",
            "### 3. Proposal",
            "### 4. Checkpoint",
            "### 5. Control-plane creation",
            "### 6. Code-project reconciliation",
            "### 7. Loader or entry-point setup",
            "### 8. Verification",
            "### 9. Handoff",
        )
        positions = [text.index(phase) for phase in phases]
        self.assertEqual(positions, sorted(positions))

    def test_ai_prompt_enforces_discovery_approval_and_safe_stop(self) -> None:
        text = read("IMPLEMENT_WITH_AI.md")
        self.assertIn("read-only discovery before any proposal", text)
        self.assertIn("approval before any write", text)
        self.assertIn(
            "STOP when identity, ownership, sensitivity, destination, or authorization is unclear",
            text,
        )
        self.assertIn(
            "Access or full control alone is never authorization",
            text,
        )
        self.assertIn(
            "A standing authorization is valid only when the operator states its exact scope",
            text,
        )

    def test_ai_prompt_defines_code_non_code_and_unmatched_outcomes(self) -> None:
        text = read("IMPLEMENT_WITH_AI.md")
        code_section = text.split("### Code project outcome", 1)[1].split(
            "### Non-code project outcome", 1
        )[0]
        non_code_section = text.split("### Non-code project outcome", 1)[1].split(
            "### Unmatched work", 1
        )[0]
        unmatched_section = text.split("### Unmatched work", 1)[1].split(
            "## Outcome categories", 1
        )[0]
        self.assertIn("synchronized routing and control files", code_section)
        self.assertIn("machine-local Git worktree", code_section)
        self.assertIn("explicit scoped authorization", code_section)
        self.assertIn("remote repository", code_section)
        self.assertIn("synchronized folder and context", non_code_section)
        self.assertIn("no Git by default", non_code_section)
        self.assertIn("read-only new-project proposal", unmatched_section)
        self.assertIn("approval before creating any folder or context", unmatched_section)

    def test_ai_prompt_never_inferrs_high_risk_authorization(self) -> None:
        text = read("IMPLEMENT_WITH_AI.md")
        for operation in (
            "repository visibility",
            "publishing",
            "later pushes",
            "deployments",
            "deletion",
            "force operations",
        ):
            with self.subTest(operation=operation):
                self.assertIn(operation, text)
        self.assertIn("Never infer authorization", text)

    def test_guides_own_focused_subjects_and_link_implementations(self) -> None:
        owned_headings = {
            "architecture.md": (
                "## Four context layers",
                "## Three storage planes",
                "## Dependency direction",
                "## Ownership",
            ),
            "implementation-guide.md": (
                "## Setup sequence",
                "## Variable mapping",
                "## Template instantiation",
                "## Validation commands",
            ),
            "routing-and-context.md": (
                "## Stable IDs and aliases",
                "## Selective loading",
                "## Leaf routers",
                "## Memory maintenance",
            ),
            "multi-computer-workflow.md": (
                "## Synchronize control first",
                "## Bootstrap independent worktrees",
                "## Reconcile through remote history",
                "## Preserve unpublished state",
            ),
            "migration-safety.md": (
                "## Inventory and classification",
                "## Exclusions and hashing",
                "## Additive copy and verification",
                "## Rollback evidence and retirement",
            ),
            "security-boundaries.md": (
                "## Credentials and privacy",
                "## Tool permissions",
                "## Git-hosting authorization",
                "## Symlinks and reparse points",
                "## Prohibited operations",
            ),
            "troubleshooting.md": ("## Outcome decision table",),
        }
        guide_text = {guide: read(f"docs/{guide}") for guide in GUIDES}
        combined = "\n".join(guide_text.values())
        for owner, headings in owned_headings.items():
            for heading in headings:
                with self.subTest(owner=owner, heading=heading):
                    self.assertIn(heading, guide_text[owner])
                    self.assertEqual(1, combined.count(heading))
        for guide, text in guide_text.items():
            with self.subTest(guide=guide):
                self.assertRegex(text, r"\]\(\.\./(?:templates|validator)/")

    def test_canonical_documents_do_not_duplicate_long_paragraphs(self) -> None:
        paragraphs: list[str] = []
        for relative in PUBLIC_DOCUMENTS:
            for paragraph in re.split(r"\n\s*\n", read(relative)):
                normalized = " ".join(paragraph.split())
                if len(normalized) > 160 and not normalized.startswith(("```", "|")):
                    paragraphs.append(normalized)
        duplicates = [item for item, count in Counter(paragraphs).items() if count > 1]
        self.assertEqual([], duplicates)

    def test_installation_and_daily_operation_have_distinct_owners(self) -> None:
        implementation = read("IMPLEMENT_WITH_AI.md")
        operation = read("OPERATE_WITH_AI.md")
        self.assertIn("# Implement Agentic Folders on this machine", implementation)
        self.assertIn("canonical installation, migration, and first-time bootstrap", operation)
        self.assertIn("](IMPLEMENT_WITH_AI.md)", operation)
        self.assertNotIn("### 1. Read the kit", operation)

    def test_implementation_contract_bootstraps_v2_and_links_long_workflows(self) -> None:
        text = read("IMPLEMENT_WITH_AI.md")
        for link in (
            "](OPERATE_WITH_AI.md)",
            "](docs/skill-library.md)",
        ):
            with self.subTest(link=link):
                self.assertIn(link, text)
        for bootstrap_fact in (
            "`skill-library`",
            "`local-skills`",
            "`<LOCAL_CODEX_SKILL_ROOT>`",
            "inactive public Policy",
            "generated managed native Skill installations",
        ):
            with self.subTest(bootstrap_fact=bootstrap_fact):
                self.assertIn(bootstrap_fact, text)
        self.assertNotIn("## 1. Receive and resolve one scope", text)
        self.assertNotIn("## Canonical layout and immutable revisions", text)

    def test_daily_contract_has_exact_phases_and_focused_links(self) -> None:
        text = read("OPERATE_WITH_AI.md")
        phases = (
            "## 1. Receive and resolve one scope",
            "## 2. Use or create one project",
            "## 3. Prepare non-code or code work",
            "## 4. Work with selective context",
            "## 5. Verify",
            "## 6. Stop at the applicable approval gate",
            "## 7. Re-check and integrate only after concrete approval",
            "## 8. Verify remote state, clean safely, and report",
        )
        positions = [text.index(phase) for phase in phases]
        self.assertEqual(list(positions), sorted(positions))
        self.assertEqual(8, len(re.findall(r"(?m)^## [1-8]\. ", text)))
        for guide in V2_GUIDES:
            with self.subTest(guide=guide):
                self.assertIn(f"](docs/{guide})", text)
        for stop in ("BLOCKED", "CONFLICT", "FAILED", "APPROVAL_INVALIDATED"):
            with self.subTest(stop=stop):
                self.assertIn(stop, text)
        self.assertIn("no hidden cleanup", text.lower())

    def test_task_lifecycle_owns_states_review_and_approval(self) -> None:
        text = read("docs/task-lifecycle.md")
        sequence = (
            "RECEIVED\n"
            "→ RESOLVED or NEW_PROJECT\n"
            "→ PREPARED\n"
            "→ WORKING\n"
            "→ VERIFIED\n"
            "→ AWAITING_APPROVAL\n"
            "→ INTEGRATING\n"
            "→ COMPLETED"
        )
        self.assertIn(sequence, text)
        for state in ("BLOCKED", "CONFLICT", "FAILED", "APPROVAL_INVALIDATED"):
            self.assertRegex(text, rf"(?m)^{state}$")
        for field in (
            "Project:",
            "Repository:",
            "Task Branch:",
            "Basis Commit from origin/default:",
            "Current Task Commit:",
            "Changed Files:",
            "Functional Summary:",
            "Tests and Results:",
            "Checks Not Run:",
            "Risks:",
            "Known Limitations:",
            "Planned Integration:",
        ):
            self.assertIn(field, text)
        self.assertIn("Approval to integrate this change into main?", text)
        self.assertIn("frozen reviewed diff fingerprint", text)
        self.assertIn("stable textual patch fingerprint", text)
        self.assertIn("binary target-blob hashes", text)
        self.assertIn("A new review report and new approval are required", text)

    def test_code_workflow_owns_git_preparation_integration_and_cleanup(self) -> None:
        text = read("docs/code-project-workflow.md")
        for required in (
            "credential-free Repository identity",
            "git fetch origin --prune",
            "never blindly runs `git pull`",
            "dirty or divergent",
            "codex/<task-id>-<short-slug>",
            "git worktree",
            "## Pull request mode",
            "## Direct merge mode",
            "normal non-force push",
            "Force push and force-with-lease are prohibited",
            "remote Default Branch",
            "## Guarded cleanup",
        ):
            with self.subTest(required=required):
                self.assertIn(required, text)
        self.assertNotRegex(text, r"(?i)git\s+push[^\n]*--force")

    def test_code_workflow_defines_exact_test_driven_order(self) -> None:
        text = read("docs/code-project-workflow.md")
        section = text.split("## Implement with test-driven development", 1)[1].split(
            "## Freeze the reviewed task", 1
        )[0]
        ordered_steps = (
            "Write one focused failing test",
            "Run that focused test and confirm the expected RED",
            "Implement the smallest correct change",
            "Rerun the focused test and confirm GREEN",
            "Run the relevant regression suite",
            "Run applicable linters, type checks, builds, and validators",
            "Create a local task commit only when effective Workspace Policy permits",
        )
        positions = [section.index(step) for step in ordered_steps]
        self.assertEqual(list(positions), sorted(positions))

    def test_skill_library_exclusively_owns_durable_skill_workflow(self) -> None:
        skill_text = read("docs/skill-library.md")
        other_new_docs = "\n".join(
            read(relative)
            for relative in (
                "OPERATE_WITH_AI.md",
                "docs/task-lifecycle.md",
                "docs/code-project-workflow.md",
            )
        )
        owned_headings = (
            "## Scope and routing",
            "## Canonical layout and immutable revisions",
            "## Research sources and Draft creation",
            "## Review and activation",
            "## Invocation and precedence",
            "## Script boundaries",
            "## Managed installation",
            "## Current-session fallback",
            "## Multiple computers",
            "## Retirement and rollback",
        )
        for heading in owned_headings:
            with self.subTest(heading=heading):
                self.assertIn(heading, skill_text)
                self.assertNotIn(heading, other_new_docs)
        for required in (
            "project:skill-library",
            "Loading an already active Skill",
            "does not change",
            "Skill creation",
            "YYYYMMDD-<12-hex-content-digest>",
            "references/sources.md",
            "RESEARCH_REQUESTED",
            "SOURCES_COLLECTED",
            "DRAFT",
            "VALIDATED",
            "AWAITING_APPROVAL",
            "ACTIVE",
            "explicit `$skill-name`",
            "scripts/",
            ".agentic-folders-managed.json",
            "new session/catalog refresh",
            "another configured computer",
            "retired",
            "previously valid revision",
            "Approval to activate this Skill revision?",
        ):
            with self.subTest(required=required):
                self.assertIn(required, skill_text)
        self.assertIn("does not authorize activation", skill_text)
        self.assertIn("does not authorize Script execution", skill_text)

    def test_skill_activation_documents_local_atomicity_and_sync_conflicts(self) -> None:
        text = read("docs/skill-library.md")
        for required in (
            "locally atomic",
            "cooperative single-writer lock",
            "does not claim distributed CAS across OneDrive or other synchronization clients",
            "inspect conflict copies and exact bytes",
        ):
            with self.subTest(required=required):
                self.assertIn(required, text)
        changed_bytes_contract = (
            "Changed immutable revision bytes return `SKILL_CHANGED`, preserve every "
            "revision and active-pointer evidence, block activation and installation, "
            "and require operator reconciliation."
        )
        normalized_paragraphs = (
            " ".join(paragraph.split())
            for paragraph in re.split(r"\n\s*\n", text)
        )
        self.assertTrue(
            any(changed_bytes_contract in paragraph for paragraph in normalized_paragraphs)
        )

    def test_skill_sources_and_implicit_cli_policy_contracts_are_exact(self) -> None:
        text = read("docs/skill-library.md")
        for required in (
            "`SKILL.md` is required",
            "ordinary manually authored revision",
            "`references/sources.md` is optional",
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            "research-to-Skill workflow",
            "requires `--policy` whenever automatic candidate IDs are supplied",
            "Exact explicit ID or display-name resolution needs no Policy",
        ):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_operating_guides_do_not_infer_capability_or_remote_authority(self) -> None:
        combined = "\n".join(
            read(relative)
            for relative in (
                "OPERATE_WITH_AI.md",
                *(f"docs/{guide}" for guide in V2_GUIDES),
            )
        )
        self.assertIn("Capability is never authorization", combined)
        self.assertIn("Task Authorization", combined)
        self.assertIn("host", combined.lower())
        self.assertNotRegex(combined, r"(?i)provider access (?:is|means) (?:permission|authorization)")

    def test_german_quickstart_is_short_linked_and_valid_utf8(self) -> None:
        path = ROOT / "QUICKSTART.de.md"
        data = path.read_bytes()
        text = data.decode("utf-8")
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))
        self.assertLess(len(text.splitlines()), 80)
        self.assertIn("](README.md)", text)
        self.assertIn("](IMPLEMENT_WITH_AI.md)", text)
        self.assertIn("](OPERATE_WITH_AI.md)", text)
        self.assertIn("](docs/skill-library.md)", text)
        self.assertIn("Kontrollebene", text)
        self.assertIn("lokale Git- und Skill-Datenebene", text)
        self.assertIn("prüfen", text)
        self.assertNotIn("ß", text)
        self.assertNotIn("Ã", text)

    def test_architecture_documents_v2_layers_planes_and_skill_materialization(self) -> None:
        text = read("docs/architecture.md")
        self.assertEqual(4, len(re.findall(r"(?m)^\| [0-3] \|", text)))
        for plane in (
            "Synchronized control plane",
            "Machine-local data plane",
            "Remote history plane",
        ):
            with self.subTest(plane=plane):
                self.assertEqual(1, len(re.findall(rf"(?m)^\| {re.escape(plane)} \|", text)))
        for required in (
            "`agentic_folders` package",
            "Workspace Policy",
            "five machine-local root mappings",
            "immutable Skill revisions",
            "generated managed Skill copies",
            "Registry code record owns the portable `localDirectory`",
            "machine configuration owns the `local-clones` root",
        ):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_routing_documents_precedence_relations_and_skill_scope(self) -> None:
        text = read("docs/routing-and-context.md")
        precedence = (
            "explicitly named Stable ID, repository identity, or project path",
            "verified current project",
            "exact Registry project name or alias",
            "unique domain-and-context match",
            "new-project evaluation",
        )
        positions = [text.index(item) for item in precedence]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("`dependsOn`", text)
        self.assertIn("`relatedTo`", text)
        self.assertIn("one registered `skill-library` project", text)
        self.assertIn("does not change the primary project scope", text)
        self.assertIn(
            "join its portable `localDirectory` to the current machine configuration's "
            "`local-clones` root",
            text,
        )
        self.assertNotIn("machine manifest", text.lower())

    def test_multi_computer_keeps_task_and_skill_installations_local(self) -> None:
        text = read("docs/multi-computer-workflow.md")
        for local_root in (
            "`local-clones`",
            "`local-tasks`",
            "`local-runtime`",
            "`local-skills`",
        ):
            with self.subTest(local_root=local_root):
                self.assertIn(local_root, text)
        self.assertIn("same approved revision digest", text)
        self.assertIn("Task state", text)
        self.assertIn("installed Skill copies", text)
        self.assertIn("do not synchronize", text)
        self.assertIn(
            "](../templates/registry/workspaces-v2.example.json)",
            text,
        )
        if "](../templates/registry/workspaces.example.json)" in text:
            self.assertRegex(
                text,
                r"V1 compatibility[^\n]+\]\(\.\./templates/registry/workspaces\.example\.json\)",
            )

    def test_migration_is_additive_reversible_and_preserves_unmanaged_skills(self) -> None:
        text = read("docs/migration-safety.md")
        for required in (
            "V1 adapter",
            "V2 candidate",
            "explicit atomic promotion",
            "additive Skill Library",
            "original V1 document",
            "unmanaged local Skills",
        ):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_approved_spec_names_registry_as_the_only_atomic_project_activation(self) -> None:
        text = read("docs/superpowers/specs/2026-08-20-agentic-folders-v2-design.md")
        self.assertIn("Exclusively reserve the final directory", text)
        self.assertIn("unregistered and unroutable", text)
        self.assertIn("only atomic routing-activation point", text)
        self.assertNotIn("Atomically rename the staged directory", text)

    def test_security_separates_authorization_and_skill_script_boundaries(self) -> None:
        text = read("docs/security-boundaries.md")
        for heading in (
            "## Capability",
            "## Workspace Policy",
            "## Task Authorization",
            "## Skill activation and Script execution",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, text)
        self.assertIn("revision-specific", text)
        self.assertIn("subordinate", text)
        self.assertIn("does not authorize Script execution", text)

    def test_troubleshooting_maps_stable_codes_to_safe_recovery(self) -> None:
        text = read("docs/troubleshooting.md")
        recoveries: dict[str, str] = {}
        for line in text.splitlines():
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) != 3 or not re.fullmatch(r"`[A-Z][A-Z0-9_]+`", cells[0]):
                continue
            recoveries[cells[0].strip("`")] = cells[2]

        required_fragments = {
            "AMBIGUOUS_PROJECT": ("Preserve scope", "exact Stable ID, identity, or path"),
            "POLICY_INACTIVE": (
                "deliberately configure and activate a valid Workspace Policy",
                "Task Authorization cannot substitute",
                "separate task approval may still be required",
            ),
            "PATH_OUTSIDE_ROOT": ("correct the mapping", "approved contained destination"),
            "IDENTITY_MISMATCH": ("reconcile credential-free identity", "fresh preflight"),
            "REGISTRY_CHANGED": ("Preserve both versions", "new preview"),
            "REGISTRY_PROMOTION_LOCKED": ("Preserve all files", "re-read and review"),
            "DIRTY_WORKTREE_BLOCKED": ("Preserve the dirty worktree", "verified separate worktree"),
            "APPROVAL_REQUIRED": ("Stop before remote actions", "exact review report"),
            "APPROVAL_INVALIDATED": ("Preserve stale approval", "freeze a new review"),
            "REMOTE_VERIFICATION_FAILED": ("Preserve task resources", "actual remote result"),
            "SKILL_APPROVAL_REQUIRED": ("Keep the review revision inactive", "pointer change"),
            "SKILL_CHANGED": ("Preserve every revision", "reconcile the digest or pointer"),
            "SKILL_REVISION_INVALID": ("Leave referenced bytes untouched", "new immutable revision"),
            "SKILL_UNMANAGED_TARGET": ("Leave the unmanaged target byte-identical", "separate target"),
            "SKILL_LOCK_FAILED": ("Preserve canonical and local Skill data", "repair ownership"),
        }
        self.assertEqual(set(required_fragments), set(recoveries))
        for code, fragments in required_fragments.items():
            with self.subTest(code=code):
                self.assertIn(code, recoveries)
                for fragment in fragments:
                    self.assertIn(fragment, recoveries[code])
        policy_recovery = recoveries["POLICY_INACTIVE"]
        self.assertNotIn("obtain exact Task Authorization or", policy_recovery)

    def test_all_content_and_internal_links_validate(self) -> None:
        self.assertEqual([], validate_content(ROOT))
        self.assertEqual([], validate_markdown_links(ROOT))


if __name__ == "__main__":
    unittest.main()
