from __future__ import annotations

import hashlib
import json
import re
import unittest
from collections import Counter
from datetime import date
from pathlib import Path, PurePosixPath

from agentic_folders.policy import load_policy
from agentic_folders.registry import parse_registry_data
from agentic_folders.skills import (
    SkillInvocationMode,
    SkillResolutionKind,
    SkillStatus,
    fingerprint_skill_revision,
    load_skill_metadata,
    parse_skill_frontmatter,
    resolve_skill,
    validate_skill_revision,
)
from validator.content import validate_content
from validator.manifest import validate_manifest_file
from validator.markdown import validate_markdown_links


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "fictional-workspace"
EXAMPLE_MANIFEST = EXAMPLE / "project-registry" / "workspaces.json"
REGISTRY_EXAMPLE = ROOT / "templates" / "registry" / "workspaces-v2.example.json"
POLICY = EXAMPLE / "WORKSPACE_POLICY.json"
SCENARIOS = EXAMPLE / "SCENARIOS.md"
SKILL = EXAMPLE / "projects" / "skill-library" / "skills" / "source-checking"
REVIEW_REPORT = (
    EXAMPLE
    / "projects"
    / "skill-library"
    / "reviews"
    / "source-checking"
    / "20260822-42efce256102.md"
)
ABSOLUTE_PATH = re.compile(
    r"(?im)(?:\b[A-Z]:(?:\\|/(?!/))|^/(?:home|Users|var|tmp)/)"
)
MEMORY_HEADINGS = (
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


def parse_loaded_projects(section: str) -> tuple[str, ...]:
    matches = re.findall(r"(?m)^- Loaded projects: ([^\r\n]+)$", section)
    if len(matches) != 1:
        raise ValueError("scenario must contain exactly one Loaded projects line")
    value = matches[0]
    if value == "none":
        return ()
    project_list = r"`[a-z0-9]+(?:-[a-z0-9]+)*`(?:, `[a-z0-9]+(?:-[a-z0-9]+)*`)*"
    if re.fullmatch(project_list, value) is None:
        raise ValueError("Loaded projects must be none or exact Stable IDs")
    return tuple(
        project_id.casefold()
        for project_id in re.findall(r"`([^`]+)`", value)
    )


class FictionalWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads(EXAMPLE_MANIFEST.read_text(encoding="utf-8"))
        cls.registry = parse_registry_data(cls.manifest, "fictional-registry")
        cls.scenario_text = SCENARIOS.read_text(encoding="utf-8")
        matches = list(re.finditer(r"(?m)^## ([A-Z]) - .+$", cls.scenario_text))
        cls.scenario_heading_ids = tuple(match.group(1) for match in matches)
        if cls.scenario_heading_ids != tuple("ABCDEFGHIJ"):
            raise ValueError("scenario headings must be exactly A through J in order")
        cls.scenarios: dict[str, str] = {}
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(
                cls.scenario_text
            )
            cls.scenarios[match.group(1)] = cls.scenario_text[match.start() : end]

    def test_registry_has_exact_six_project_contract_and_is_valid(self) -> None:
        self.assertEqual(
            [project["id"] for project in self.manifest["projects"]],
            [
                "sample-app",
                "shared-api",
                "field-notes",
                "travel-notes",
                "pocket-tool",
                "skill-library",
            ],
        )
        kinds = Counter(project["kind"] for project in self.manifest["projects"])
        self.assertEqual(kinds, {"code": 3, "non-code": 3})
        self.assertEqual(validate_manifest_file(EXAMPLE_MANIFEST), [])
        sample = self.registry.by_id("sample-app")
        self.assertEqual(sample.depends_on, ("shared-api",))
        self.assertEqual(sample.related_to, ("field-notes",))
        self.assertEqual(self.registry.by_id("pocket-tool").status.value, "local-only")
        self.assertEqual(
            [project.id for project in self.registry.projects if project.id.endswith("-skill")],
            [],
        )

    def test_manifest_is_semantically_equal_to_the_v2_registry_example(self) -> None:
        registry = json.loads(REGISTRY_EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(self.manifest, registry)
        self.assertEqual(parse_registry_data(registry, "v2-example"), self.registry)

    def test_every_context_and_relation_resolves_inside_the_example(self) -> None:
        root = EXAMPLE.resolve()
        known_ids = {project.id for project in self.registry.projects}
        for project in self.registry.projects:
            contexts = [project.workspace_context, *project.domain_contexts]
            for relative in contexts:
                with self.subTest(project=project.id, context=relative):
                    target = (EXAMPLE / relative).resolve()
                    self.assertTrue(target.is_relative_to(root))
                    self.assertTrue(target.is_file())
            for relation in (*project.depends_on, *project.related_to):
                with self.subTest(project=project.id, relation=relation):
                    self.assertIn(relation, known_ids)

    def test_policy_is_valid_active_and_explicitly_simulated(self) -> None:
        policy = load_policy(POLICY)
        self.assertTrue(policy.active)
        self.assertTrue(policy.can_auto_create)
        self.assertTrue(policy.can_fetch_registered)
        self.assertTrue(policy.can_create_local_task_branches)
        self.assertTrue(policy.can_create_local_task_worktrees)
        self.assertTrue(policy.can_commit_local_task)
        self.assertTrue(policy.can_auto_create_skill_drafts)
        self.assertTrue(policy.can_auto_install_active_revisions)
        self.assertTrue(policy.can_invoke_skills_implicitly)
        self.assertTrue(policy.require_approval_before_integration)
        self.assertTrue(policy.skills.require_approval_before_activation)
        self.assertFalse(policy.allow_force_operations)
        rules = (EXAMPLE / "AGENTS.md").read_text(encoding="utf-8")
        normalized_rules = " ".join(rules.split())
        self.assertIn("simulated active Policy fixture", normalized_rules)
        self.assertIn("never authorizes a real external action", normalized_rules)

    def test_root_and_domain_routers_are_dynamic_and_selective(self) -> None:
        root_text = (EXAMPLE / "CONTEXT.md").read_text(encoding="utf-8")
        self.assertIn("project-registry/workspaces.json", root_text)
        self.assertIn("exactly one primary project", root_text)
        self.assertIn("Relations never load context automatically", root_text)
        for relative in ("domains/example-labs/CONTEXT.md", "domains/personal/CONTEXT.md"):
            text = (EXAMPLE / relative).read_text(encoding="utf-8")
            self.assertIn("Consult the Registry dynamically", text)
            self.assertIn("Never load every project", text)

    def test_code_leaves_use_symbolic_local_roots_and_local_only_has_no_remote(self) -> None:
        for project_id in ("sample-app", "shared-api", "pocket-tool"):
            project = self.registry.by_id(project_id)
            text = (EXAMPLE / project.workspace_context).read_text(encoding="utf-8")
            with self.subTest(project=project_id):
                self.assertIn(f"<LOCAL_CLONE_ROOT>/{project.local_directory}", text)
                self.assertIn("machine-local data plane", text)
                self.assertIsNone(ABSOLUTE_PATH.search(text))
        pocket = self.registry.by_id("pocket-tool")
        self.assertIsNone(pocket.repository)
        self.assertIsNone(pocket.clone_url)
        pocket_text = (EXAMPLE / pocket.workspace_context).read_text(encoding="utf-8")
        self.assertIn("No Remote identity exists", pocket_text)

    def test_non_code_leaves_stay_in_the_synchronized_control_plane(self) -> None:
        for project_id in ("field-notes", "travel-notes", "skill-library"):
            project = self.registry.by_id(project_id)
            text = (EXAMPLE / project.workspace_context).read_text(encoding="utf-8")
            with self.subTest(project=project_id):
                self.assertIn(project.synced_path, text)
                self.assertIn("synchronized control plane", text)
                self.assertNotIn("LOCAL_CLONE_ROOT", text)

    def test_scenarios_a_through_j_have_complete_action_boundaries(self) -> None:
        self.assertEqual(self.scenario_heading_ids, tuple("ABCDEFGHIJ"))
        self.assertEqual(tuple(self.scenarios), tuple("ABCDEFGHIJ"))
        required_labels = (
            "Request",
            "Before state",
            "Exact resolution",
            "Selected project",
            "Loaded projects",
            "Policy decision",
            "Permitted action",
            "Filesystem/Git/Skill boundary",
            "Verification",
            "Stop state",
            "Preserved resources",
            "Actions not performed",
        )
        for letter, section in self.scenarios.items():
            for label in required_labels:
                with self.subTest(scenario=letter, label=label):
                    self.assertRegex(section, rf"(?m)^- {re.escape(label)}:")

    def test_scenario_b_reserves_unroutable_directory_and_only_registry_is_atomic(self) -> None:
        normalized = " ".join(self.scenarios["B"].split())
        self.assertIn("exclusively reserve and populate the final directory", normalized)
        self.assertIn("remains unroutable", normalized)
        self.assertIn("atomically activate its Registry record", normalized)
        self.assertIn("No atomic directory-rename guarantee is claimed", normalized)
        self.assertNotIn("atomically promote it", normalized)

    def test_scenarios_load_only_the_exact_required_projects(self) -> None:
        expected = {
            "A": ("field-notes",),
            "B": ("travel-notes",),
            "C": ("sample-app", "shared-api"),
            "D": ("sample-app",),
            "E": (),
            "F": ("sample-app",),
            "G": ("pocket-tool",),
            "H": ("skill-library",),
            "I": ("skill-library",),
            "J": ("field-notes",),
        }
        actual = {
            letter: parse_loaded_projects(section)
            for letter, section in self.scenarios.items()
        }
        self.assertEqual(actual, expected)
        normalized_c = " ".join(self.scenarios["C"].split())
        self.assertIn(
            "the declared `shared-api` dependency is required by this interface change",
            normalized_c,
        )
        self.assertIn("No relation is loaded", self.scenarios["A"])
        self.assertIn("No relation is loaded", " ".join(self.scenarios["J"].split()))

    def test_ambiguous_scenario_asks_once_and_creates_nothing(self) -> None:
        section = self.scenarios["E"]
        self.assertIn('Request: "Sort my expedition observations."', section)
        self.assertEqual(section.count("?"), 1)
        self.assertIn("matches neither exact name nor alias", section)
        self.assertIn("Selected project: none", section)
        self.assertIn("creates no folder, Registry entry, or file", section)

    def test_skill_scenarios_preserve_draft_then_activate_exact_revision(self) -> None:
        metadata = json.loads((SKILL / "skill.json").read_text(encoding="utf-8"))
        revision_id = metadata["activeRevision"]
        self.assertIn(f"Review pointer after H: `{revision_id}`", self.scenarios["H"])
        self.assertIn("Active pointer after H: `null`", self.scenarios["H"])
        self.assertIn("local installation after H: none", self.scenarios["H"])
        self.assertIn("Stop state: `AWAITING_APPROVAL`", self.scenarios["H"])
        self.assertIn(f"Active pointer after I: `{revision_id}`", self.scenarios["I"])
        self.assertIn("Review pointer after I: `null`", self.scenarios["I"])
        self.assertIn("<COMPUTER_A_LOCAL_SKILLS_ROOT>", self.scenarios["I"])
        self.assertIn("<COMPUTER_B_LOCAL_SKILLS_ROOT>", self.scenarios["I"])
        self.assertIn("same revision digest", self.scenarios["I"])
        self.assertIn("without a second activation approval", self.scenarios["I"])
        self.assertIn("unmanaged", self.scenarios["I"])
        self.assertIn("rollback evidence", self.scenarios["I"])
        self.assertIn(
            "reviews/source-checking/20260822-42efce256102.md",
            self.scenarios["H"],
        )

        report = (
            REVIEW_REPORT.read_bytes()
            .decode("utf-8")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
        )
        activation_section = report.split(
            "## Exact activation record for scenario I", maxsplit=1
        )[1]
        activation_fields = dict(
            re.findall(r"(?m)^- ([A-Za-z][A-Za-z -]+): `([^`]+)`$", activation_section)
        )
        self.assertEqual(
            set(activation_fields),
            {
                "Approval ID",
                "Skill ID",
                "Review revision",
                "Revision digest",
                "Invocation mode",
                "Reviewed Scripts allowed",
                "Replaced active revision",
                "Sources digest",
                "Forward-test digest",
            },
        )

        def capture(pattern: str, text: str) -> str:
            match = re.search(pattern, text)
            self.assertIsNotNone(match, pattern)
            assert match is not None
            return match.group(1)

        def nullable(value: str) -> str | None:
            return None if value == "null" else value

        report_dataset = {
            "skill_id": activation_fields["Skill ID"],
            "approval_id": activation_fields["Approval ID"],
            "review_revision": activation_fields["Review revision"],
            "revision_digest": activation_fields["Revision digest"],
            "invocation_mode": activation_fields["Invocation mode"],
            "allow_reviewed_scripts": json.loads(
                activation_fields["Reviewed Scripts allowed"]
            ),
            "replaced_active_revision": nullable(
                activation_fields["Replaced active revision"]
            ),
            "sources_digest": activation_fields["Sources digest"],
            "forward_test_digest": nullable(
                activation_fields["Forward-test digest"]
            ),
        }

        revision_date = date.fromisoformat(
            f"{revision_id[0:4]}-{revision_id[4:6]}-{revision_id[6:8]}"
        )
        revision_root = SKILL / "revisions" / revision_id
        fingerprint = fingerprint_skill_revision(
            revision_root,
            revision_date=revision_date,
        )
        sources_digest = hashlib.sha256(
            (revision_root / "references" / "sources.md").read_bytes()
        ).hexdigest()
        start_marker = "<!-- forward-test-evidence:start -->\n"
        end_marker = "<!-- forward-test-evidence:end -->"
        self.assertEqual(report.count(start_marker), 1)
        self.assertEqual(report.count(end_marker), 1)
        forward_test_evidence = report.split(start_marker, maxsplit=1)[1].split(
            end_marker, maxsplit=1
        )[0]
        self.assertTrue(forward_test_evidence.endswith("\n"))
        self.assertFalse(forward_test_evidence.endswith("\n\n"))
        forward_test_digest = hashlib.sha256(
            forward_test_evidence.encode("utf-8")
        ).hexdigest()
        expected_approval = {
            "skill_id": metadata["id"],
            "approval_id": "approve-source-checking-20260822",
            "review_revision": metadata["activeRevision"],
            "revision_digest": fingerprint.tree_digest,
            "invocation_mode": metadata["invocationMode"],
            "allow_reviewed_scripts": metadata["allowReviewedScripts"],
            "replaced_active_revision": None,
            "sources_digest": sources_digest,
            "forward_test_digest": forward_test_digest,
        }
        normalized_i = " ".join(self.scenarios["I"].split())
        scenario_dataset = {
            "skill_id": capture(
                r'Approve the exact reviewed ([a-z0-9-]+) revision', normalized_i
            ),
            "approval_id": capture(r"revalidates approval `([^`]+)`", normalized_i),
            "review_revision": capture(
                r"Active pointer after I: `([^`]+)`", normalized_i
            ),
            "revision_digest": capture(
                r"same revision digest `([0-9a-f]{64})`", normalized_i
            ),
            "invocation_mode": capture(
                r"\b(automatic|explicit-only) mode\b", normalized_i
            ),
            "allow_reviewed_scripts": json.loads(
                capture(r"mode, `(true|false)` Script flag", normalized_i)
            ),
            "replaced_active_revision": nullable(
                capture(r"Script flag, `([^`]+)` replaced pointer", normalized_i)
            ),
            "sources_digest": capture(
                r"with sources digest `([0-9a-f]{64})`", normalized_i
            ),
            "forward_test_digest": capture(
                r"and forward-test digest `([0-9a-f]{64})`", normalized_i
            ),
        }
        self.assertEqual(report_dataset, expected_approval)
        self.assertEqual(scenario_dataset, expected_approval)

        self.assertEqual(
            capture(r"(?m)^Skill ID: `([^`]+)`$", report),
            report_dataset["skill_id"],
        )
        self.assertEqual(metadata["id"], report_dataset["skill_id"])
        self.assertEqual(
            capture(r"(?m)^Review Revision: `([^`]+)`$", report),
            report_dataset["review_revision"],
        )
        self.assertEqual(
            metadata["activeRevision"], report_dataset["review_revision"]
        )
        self.assertEqual(
            capture(r"(?m)^Review Digest: `([0-9a-f]{64})`$", report),
            expected_approval["revision_digest"],
        )
        self.assertEqual(
            capture(r"(?m)^Sources Digest: `([0-9a-f]{64})`$", report),
            expected_approval["sources_digest"],
        )
        self.assertEqual(
            capture(r"(?m)^Invocation Mode: `([^`]+)`$", report),
            report_dataset["invocation_mode"],
        )
        self.assertEqual(
            metadata["invocationMode"], report_dataset["invocation_mode"]
        )
        self.assertEqual(
            json.loads(
                capture(
                    r"(?m)^Reviewed Scripts Allowed: `(true|false)`$", report
                )
            ),
            report_dataset["allow_reviewed_scripts"],
        )
        self.assertEqual(
            metadata["allowReviewedScripts"],
            report_dataset["allow_reviewed_scripts"],
        )
        self.assertEqual(
            nullable(
                capture(
                    r"(?m)^Current Active Revision at Review: `([^`]+)`$",
                    report,
                )
            ),
            report_dataset["replaced_active_revision"],
        )

        self.assertEqual(
            fingerprint.tree_digest, expected_approval["revision_digest"]
        )

        installations = tuple(
            re.findall(
                r"`(<COMPUTER_[AB]_LOCAL_SKILLS_ROOT>)/([a-z0-9-]+)`",
                self.scenarios["I"],
            )
        )
        self.assertEqual(
            installations,
            (
                ("<COMPUTER_A_LOCAL_SKILLS_ROOT>", report_dataset["skill_id"]),
                ("<COMPUTER_B_LOCAL_SKILLS_ROOT>", report_dataset["skill_id"]),
            ),
        )
        self.assertEqual(len({root for root, _skill_id in installations}), 2)

    def test_scenario_d_uses_only_simulated_provider_evidence(self) -> None:
        section = self.scenarios["D"]
        self.assertIn("simulated provider evidence", section)
        self.assertIn("git.example.invalid", section)
        self.assertIn("No real provider call", section)

    def test_one_off_fact_stays_in_field_notes_memory(self) -> None:
        section = self.scenarios["J"]
        memory = (EXAMPLE / "projects" / "field-notes" / "PROJECT_MEMORY.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("blue triangle wayfinding marks", memory)
        self.assertIn("creates no Skill Draft", section)
        self.assertIn(
            "does not switch to `project:skill-library`",
            " ".join(section.split()),
        )

    def test_source_checking_skill_is_valid_and_content_derived(self) -> None:
        metadata_path = SKILL / "skill.json"
        metadata = load_skill_metadata(metadata_path, source="source-checking/skill.json")
        self.assertEqual(metadata.id, "source-checking")
        self.assertEqual(metadata.status, SkillStatus.ACTIVE)
        self.assertEqual(metadata.invocation_mode, SkillInvocationMode.AUTOMATIC)
        self.assertFalse(metadata.allow_reviewed_scripts)
        self.assertIsNotNone(metadata.active_revision)
        self.assertIsNone(metadata.review_revision)
        self.assertEqual(
            {path.name for path in SKILL.iterdir()},
            {"skill.json", "revisions"},
        )
        revisions = sorted(path for path in (SKILL / "revisions").iterdir() if path.is_dir())
        self.assertEqual(len(revisions), 1)
        revision = revisions[0]
        self.assertEqual(metadata.active_revision, revision.name)
        revision_date = date.fromisoformat(
            f"{revision.name[0:4]}-{revision.name[4:6]}-{revision.name[6:8]}"
        )
        fingerprint = fingerprint_skill_revision(revision, revision_date=revision_date)
        self.assertEqual(fingerprint.revision_id, revision.name)
        self.assertEqual(
            validate_skill_revision(
                revision,
                skill_id="source-checking",
                revision_id=revision.name,
            ),
            (),
        )
        frontmatter = parse_skill_frontmatter(
            (revision / "SKILL.md").read_bytes(),
            expected_skill_id="source-checking",
            source="source-checking/SKILL.md",
        )
        self.assertEqual(frontmatter.name, "source-checking")
        self.assertIn("external factual evidence", frontmatter.description)
        sources_digest = hashlib.sha256(
            (revision / "references" / "sources.md").read_bytes()
        ).hexdigest()
        report = REVIEW_REPORT.read_text(encoding="utf-8")
        self.assertIn(revision.name, report)
        self.assertIn(fingerprint.tree_digest, report)
        self.assertIn(sources_digest, report)
        self.assertIn("PASS", report)
        self.assertIn("Approval to activate this Skill revision?", report)

        library = SKILL.parent
        explicit = resolve_skill(
            library,
            explicit_reference="source-checking",
            implicit_candidate_ids=(),
            allow_implicit_invocation=True,
        )
        automatic = resolve_skill(
            library,
            explicit_reference=None,
            implicit_candidate_ids=("source-checking",),
            allow_implicit_invocation=True,
        )
        self.assertEqual(explicit.kind, SkillResolutionKind.EXPLICIT_ID)
        self.assertEqual(automatic.kind, SkillResolutionKind.IMPLICIT_AUTOMATIC)
        self.assertEqual(explicit.revision_id, revision.name)
        self.assertEqual(automatic.revision_id, revision.name)

    def test_example_paths_and_identities_are_fictional_relative_and_git_free(self) -> None:
        for project in self.manifest["projects"]:
            path_fields = [project["workspaceContext"], *project["domainContexts"]]
            for optional in ("archivePath", "syncedPath"):
                if project.get(optional) is not None:
                    path_fields.append(project[optional])
            for value in path_fields:
                with self.subTest(project=project["id"], path=value):
                    portable = PurePosixPath(value)
                    self.assertFalse(portable.is_absolute())
                    self.assertNotIn("..", portable.parts)
                    self.assertNotIn("\\", value)
            if "repository" in project:
                self.assertIn(".invalid/", project["repository"])
                self.assertIn(".invalid/", project["cloneUrl"])
            if "localDirectory" in project:
                self.assertEqual(len(PurePosixPath(project["localDirectory"]).parts), 1)
        self.assertEqual(list(EXAMPLE.rglob(".git")), [])
        self.assertEqual(list(EXAMPLE.rglob(".agentic-folders-managed.json")), [])
        for path in EXAMPLE.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                self.assertIsNone(ABSOLUTE_PATH.search(text), path.relative_to(EXAMPLE))

    def test_memories_use_approved_headings_and_durable_facts_only(self) -> None:
        memories = (
            EXAMPLE / "PROJECT_MEMORY.md",
            EXAMPLE / "projects" / "field-notes" / "PROJECT_MEMORY.md",
            EXAMPLE / "projects" / "travel-notes" / "PROJECT_MEMORY.md",
            EXAMPLE / "projects" / "skill-library" / "PROJECT_MEMORY.md",
        )
        for path in memories:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.relative_to(EXAMPLE)):
                for heading in MEMORY_HEADINGS:
                    self.assertIn(f"## {heading}", text)
                self.assertNotIn("chat transcript", text.casefold())
                self.assertNotIn("temporary branch list", text.casefold())

    def test_leaf_routers_do_not_duplicate_long_paragraphs(self) -> None:
        leaves = tuple(EXAMPLE / project.workspace_context for project in self.registry.projects)
        paragraphs: list[str] = []
        for path in leaves:
            text = path.read_text(encoding="utf-8")
            paragraphs.extend(
                " ".join(paragraph.split())
                for paragraph in re.split(r"\n\s*\n", text)
                if len(" ".join(paragraph.split())) > 120
            )
        duplicates = [
            paragraph
            for paragraph, count in Counter(paragraphs).items()
            if count > 1
        ]
        self.assertEqual(duplicates, [])

    def test_example_content_and_markdown_links_validate(self) -> None:
        self.assertEqual(validate_content(EXAMPLE), [])
        self.assertEqual(validate_markdown_links(EXAMPLE), [])


if __name__ == "__main__":
    unittest.main()
