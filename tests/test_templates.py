from __future__ import annotations

from collections import Counter
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
TEMPLATE_FILES = (
    "root/AGENTS.md",
    "root/CONTEXT.md",
    "root/PROJECT_MEMORY.md",
    "domain/CONTEXT.md",
    "project/CODE_CONTEXT.md",
    "project/NON_CODE_CONTEXT.md",
    "project/AGENTS.md",
    "project/PROJECT_MEMORY.md",
    "project/NON_CODE_PROJECT_MEMORY.md",
    "project/SKILL_LIBRARY_CONTEXT.md",
    "skills/SKILL_REVIEW_REPORT.md",
)
NATIVE_SKILL_TEMPLATE_FILES = (
    "skills/revision/SKILL.md",
    "skills/revision/references/sources.md",
)
ALLOWED = {
    "SYNC_ROOT",
    "LOCAL_CLONE_ROOT",
    "LOCAL_TASK_ROOT",
    "LOCAL_RUNTIME_ROOT",
    "LOCAL_CODEX_SKILL_ROOT",
    "PROJECT_ID",
    "PROJECT_NAME",
    "DOMAIN_ID",
    "DOMAIN_NAME",
    "OWNER",
    "REPOSITORY",
    "DEFAULT_BRANCH",
    "INTEGRATION_MODE",
    "DATE",
    "DECISION_ID",
    "SKILL_ID",
    "SKILL_NAME",
    "SKILL_DESCRIPTION",
    "SOURCE_URL",
    "SUPPORTED_STATEMENT",
    "REVIEW_REVISION",
    "REVIEW_DIGEST",
    "SOURCES_DIGEST",
    "ACTIVE_REVISION",
    "INVOCATION_MODE",
    "ALLOW_REVIEWED_SCRIPTS",
    "SOURCE_SUMMARY",
    "BEHAVIOR_TESTS",
    "RISKS",
    "PLANNED_ACTIVATION",
}
VARIABLE = re.compile(r"<([A-Z][A-Z0-9_]*)>")
VARIABLE_SECTION = re.compile(
    r"(?ms)^## Template variables\n(?P<section>.*?)(?=^## |\Z)"
)


class TemplateContractTests(unittest.TestCase):
    def test_complete_template_surface_exists(self) -> None:
        for relative in TEMPLATE_FILES + NATIVE_SKILL_TEMPLATE_FILES:
            with self.subTest(relative=relative):
                self.assertTrue((TEMPLATES / relative).is_file())

    def test_templates_declare_only_the_variables_their_body_uses(self) -> None:
        for relative in TEMPLATE_FILES:
            with self.subTest(relative=relative):
                text = (TEMPLATES / relative).read_text(encoding="utf-8")
                self.assertTrue(text.startswith("# Template: "))
                match = VARIABLE_SECTION.search(text)
                self.assertIsNotNone(match)
                assert match is not None
                declarations = VARIABLE.findall(match.group("section"))
                documented = set(declarations)
                body = text[: match.start()] + text[match.end() :]
                used = set(VARIABLE.findall(body))
                self.assertLessEqual(documented | used, ALLOWED)
                self.assertEqual(documented, used)
                self.assertTrue(declarations)
                self.assertTrue(all(count == 1 for count in Counter(declarations).values()))

    def test_native_skill_templates_declare_each_body_variable_once(self) -> None:
        for relative in NATIVE_SKILL_TEMPLATE_FILES:
            with self.subTest(relative=relative):
                text = (TEMPLATES / relative).read_text(encoding="utf-8")
                match = VARIABLE_SECTION.search(text)
                self.assertIsNotNone(match)
                assert match is not None
                declarations = VARIABLE.findall(match.group("section"))
                body = text[: match.start()] + text[match.end() :]
                used = VARIABLE.findall(body)
                self.assertEqual(Counter(declarations), Counter(used))
                self.assertTrue(all(count == 1 for count in Counter(declarations).values()))
                self.assertLessEqual(set(declarations), ALLOWED)
        skill = (TEMPLATES / "skills" / "revision" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertEqual(skill.splitlines()[0], "---")

    def test_root_templates_define_the_four_context_layers(self) -> None:
        combined = "\n".join(
            (TEMPLATES / relative).read_text(encoding="utf-8")
            for relative in TEMPLATE_FILES
            if relative.startswith("root/")
        )
        for layer in range(4):
            with self.subTest(layer=layer):
                self.assertIn(f"Layer {layer}", combined)

    def test_root_rules_define_all_three_storage_planes(self) -> None:
        root_rules = (
            TEMPLATES / "root" / "AGENTS.md",
            ROOT / "examples" / "fictional-workspace" / "AGENTS.md",
        )
        for path in root_rules:
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                text = " ".join(path.read_text(encoding="utf-8").split())
                self.assertIn("synchronized control plane", text)
                self.assertIn("machine-local data plane", text)
                self.assertIn("remote history plane", text)
                self.assertIn("canonical Git history", text)
                self.assertIn("transport between independent local worktrees", text)
                self.assertIn("does not authorize publishing", text)

    def test_code_templates_keep_active_git_out_of_the_control_plane(self) -> None:
        for relative in ("project/CODE_CONTEXT.md", "project/AGENTS.md"):
            with self.subTest(relative=relative):
                text = (TEMPLATES / relative).read_text(encoding="utf-8")
                self.assertIn("active `.git`", text)
                self.assertIn("synchronized control plane", text)
                self.assertIn("machine-local data plane", text)

    def test_non_code_template_does_not_require_a_git_remote(self) -> None:
        text = (TEMPLATES / "project/NON_CODE_CONTEXT.md").read_text(
            encoding="utf-8"
        )
        lowered = text.casefold()
        for requirement in ("git remote", "clone url", "repository remote"):
            with self.subTest(requirement=requirement):
                self.assertNotIn(requirement, lowered)

    def test_root_rules_distinguish_capability_policy_and_task_authorization(self) -> None:
        text = (TEMPLATES / "root" / "AGENTS.md").read_text(encoding="utf-8")
        for term in ("Capability", "Policy", "Task Authorization"):
            with self.subTest(term=term):
                self.assertIn(term, text)
        self.assertIn("Capability is never authorization", text)

    def test_root_router_prefers_current_project_and_consults_registry_dynamically(self) -> None:
        text = (TEMPLATES / "root" / "CONTEXT.md").read_text(encoding="utf-8")
        normalized = " ".join(text.split()).casefold()
        self.assertIn("current project", normalized)
        self.assertIn("explicit reference", normalized)
        self.assertLess(normalized.index("explicit reference"), normalized.index("current project"))
        self.assertIn("consult the registry dynamically", normalized)
        self.assertIn("exactly one primary project", normalized)

    def test_domain_router_never_auto_loads_every_project(self) -> None:
        text = (TEMPLATES / "domain" / "CONTEXT.md").read_text(encoding="utf-8")
        normalized = " ".join(text.split()).casefold()
        self.assertIn("never load every project", normalized)
        self.assertIn("consult the registry dynamically", normalized)
        self.assertIn("one selected project", normalized)

    def test_code_context_has_complete_ordered_daily_lifecycle(self) -> None:
        text = (TEMPLATES / "project" / "CODE_CONTEXT.md").read_text(encoding="utf-8")
        normalized = " ".join(text.split()).casefold()
        steps = (
            "resolve",
            "fetch",
            "isolate",
            "edit",
            "verify",
            "review",
            "approval",
            "re-fetch",
            "integrate",
            "verify remote",
            "cleanup",
        )
        offsets = [normalized.index(f"{index}. {step}") for index, step in enumerate(steps, 1)]
        self.assertEqual(offsets, sorted(offsets))

    def test_every_local_commit_instruction_requires_effective_policy_permission(self) -> None:
        for relative in ("project/CODE_CONTEXT.md", "project/AGENTS.md"):
            with self.subTest(relative=relative):
                text = (TEMPLATES / relative).read_text(encoding="utf-8")
                normalized = " ".join(text.split())
                self.assertIn("effective Workspace Policy", normalized)
                self.assertIn("`commitLocalTaskBranches`", normalized)
                self.assertIn("permits", normalized)
        code = (TEMPLATES / "project" / "CODE_CONTEXT.md").read_text(encoding="utf-8")
        self.assertNotIn("commit locally and freeze", code)

    def test_non_code_context_has_sync_task_verification_and_memory_contract(self) -> None:
        text = (TEMPLATES / "project" / "NON_CODE_CONTEXT.md").read_text(encoding="utf-8")
        normalized = " ".join(text.split()).casefold()
        for phrase in (
            "synchronization conflict",
            "task authorizes ordinary non-destructive edits",
            "verify the deliverable",
            "durable verified facts or decisions",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, normalized)

    def test_non_code_context_uses_exact_registry_synced_path_without_fixed_projects_derivation(self) -> None:
        text = (TEMPLATES / "project" / "NON_CODE_CONTEXT.md").read_text(encoding="utf-8")
        normalized = " ".join(text.split())
        arbitrary_record = {"id": "field-notes", "syncedPath": "areas/field-notes-data"}
        self.assertIn("exact `syncedPath`", normalized)
        self.assertIn("approved synchronized root", normalized)
        self.assertIn("safe real-path containment", normalized)
        self.assertIn("block", normalized.casefold())
        self.assertNotIn("projects/<PROJECT_ID>", text)
        self.assertNotIn(f"projects/{arbitrary_record['id']}", text)
        self.assertNotEqual(arbitrary_record["syncedPath"], f"projects/{arbitrary_record['id']}")

    def test_repository_rules_prohibit_default_branch_work_and_preapproval_remote_mutation(self) -> None:
        text = (TEMPLATES / "project" / "AGENTS.md").read_text(encoding="utf-8")
        normalized = " ".join(text.split()).casefold()
        self.assertIn("never work on the configured default branch", normalized)
        self.assertIn("no remote mutation before concrete task authorization", normalized)
        self.assertIn("isolated task branch", normalized)
        self.assertIn("isolated task worktree", normalized)

    def test_code_and_non_code_memory_templates_use_standard_durable_structure(self) -> None:
        headings = (
            "Last Verified",
            "Project Overview",
            "Current State",
            "Architecture and Key Paths",
            "Commands and Verification",
            "Decisions",
            "Dependencies",
            "Important Findings",
            "Known Pitfalls",
            "Open Issues and Risks",
            "Recent Material Changes",
        )
        for relative in (
            "project/PROJECT_MEMORY.md",
            "project/NON_CODE_PROJECT_MEMORY.md",
        ):
            with self.subTest(relative=relative):
                text = (TEMPLATES / relative).read_text(encoding="utf-8")
                for heading in headings:
                    self.assertIn(f"## {heading}", text)
                for field in (
                    "Decision ID",
                    "Date",
                    "Status",
                    "Decision",
                    "Rationale",
                    "Sources",
                ):
                    self.assertIn(f"- {field}:", text)
                self.assertIn("repo-relative or public source references", text)
                self.assertIn("Do not store chat transcripts", text)
                self.assertIn("reasoning traces", text)
                self.assertIn("execution logs", text)
                self.assertIn("temporary branch lists", text)

    def test_root_memory_has_standard_headings_and_workspace_wide_boundary(self) -> None:
        text = (TEMPLATES / "root" / "PROJECT_MEMORY.md").read_text(encoding="utf-8")
        self.assertIn("## Dependencies", text)
        self.assertIn("verified workspace-wide architecture", text)

    def test_skill_library_context_keeps_one_system_project_and_skills_out_of_registry(self) -> None:
        text = (TEMPLATES / "project" / "SKILL_LIBRARY_CONTEXT.md").read_text(encoding="utf-8")
        normalized = " ".join(text.split()).casefold()
        self.assertIn("project:skill-library", normalized)
        for task in ("research", "revision", "activation", "retirement", "rollback"):
            self.assertIn(task, normalized)
        self.assertIn("individual skills are never registry projects", normalized)
        self.assertIn("does not change the current primary project", normalized)

    def test_skill_templates_define_revision_invocation_review_and_script_boundaries(self) -> None:
        combined = "\n".join(
            (TEMPLATES / relative).read_text(encoding="utf-8")
            for relative in (
                "project/SKILL_LIBRARY_CONTEXT.md",
                "skills/revision/SKILL.md",
                "skills/revision/references/sources.md",
                "skills/SKILL_REVIEW_REPORT.md",
            )
        )
        normalized = " ".join(combined.split()).casefold()
        for phrase in (
            "immutable revision",
            "source | verified | supports",
            "automatic",
            "explicit-only",
            "draft",
            "review-gated activation",
            "script task authorization",
            "managed local copies",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, normalized)
        self.assertIn("does not activate", normalized)
        self.assertIn("does not authorize script execution", normalized)

    def test_skill_review_report_has_exact_gate_fields_and_question(self) -> None:
        text = (TEMPLATES / "skills" / "SKILL_REVIEW_REPORT.md").read_text(
            encoding="utf-8"
        )
        for label in (
            "Skill ID:",
            "Review Revision:",
            "Review Digest:",
            "Current Active Revision:",
            "Invocation Mode:",
            "Reviewed Scripts Allowed:",
            "Sources:",
            "Behavior Tests:",
            "Risks:",
            "Planned Activation:",
        ):
            with self.subTest(label=label):
                self.assertIn(label, text)
        self.assertIn("Approval to activate this Skill revision?", text)


if __name__ == "__main__":
    unittest.main()
