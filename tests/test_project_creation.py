from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
from types import MappingProxyType
import unittest
from unittest.mock import patch

from agentic_folders import projects as projects_module
from agentic_folders import windows_security
from agentic_folders.models import IntegrationMode, ProjectKind, ProjectStatus
from agentic_folders.policy import MachineConfig, parse_machine_data, parse_policy_data
from agentic_folders.projects import (
    ProjectCreationError,
    ProjectCreationRequest,
    apply_project_creation,
    plan_project_creation,
    resolve_contained_path,
)
from agentic_folders.registry import load_registry, parse_registry_data, resolve_exact


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
CANONICAL_MEMORY_HEADINGS = (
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


class PathContainmentTests(unittest.TestCase):
    def create_windows_junction(self, link: Path, target: Path) -> None:
        command = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        if command.returncode != 0:
            self.skipTest(
                f"directory-junction fixture unavailable "
                f"(exit {command.returncode})"
            )

    def windows_path_aliases(self, path: Path) -> tuple[Path, Path]:
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL(
                "kernel32",
                use_last_error=True,
            )
            get_long_path = kernel32.GetLongPathNameW
            get_long_path.argtypes = [
                wintypes.LPCWSTR,
                wintypes.LPWSTR,
                wintypes.DWORD,
            ]
            get_long_path.restype = wintypes.DWORD
            get_short_path = kernel32.GetShortPathNameW
            get_short_path.argtypes = [
                wintypes.LPCWSTR,
                wintypes.LPWSTR,
                wintypes.DWORD,
            ]
            get_short_path.restype = wintypes.DWORD
        except (AttributeError, ImportError, OSError):
            self.skipTest("Windows path-alias APIs unavailable")

        long_buffer = ctypes.create_unicode_buffer(32768)
        long_result = get_long_path(str(path), long_buffer, len(long_buffer))
        if long_result == 0 or long_result >= len(long_buffer):
            self.skipTest("Windows long-path form unavailable")
        long_path = Path(long_buffer.value)

        short_buffer = ctypes.create_unicode_buffer(32768)
        short_result = get_short_path(
            str(long_path),
            short_buffer,
            len(short_buffer),
        )
        if short_result == 0 or short_result >= len(short_buffer):
            self.skipTest("Windows short-path alias unavailable")
        short_path = Path(short_buffer.value)
        if os.path.normcase(str(short_path)) == os.path.normcase(str(long_path)):
            self.skipTest("Windows short-path alias unavailable")
        return long_path, short_path

    def test_returns_an_ordinary_contained_real_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "approved"
            candidate = root / "projects" / "field-notes"
            candidate.mkdir(parents=True)

            self.assertEqual(resolve_contained_path(root, candidate), candidate.resolve())

    def test_rejects_dot_dot_escape(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "approved"
            root.mkdir()
            outside = root / ".." / "outside"

            with self.assertRaises(ValueError):
                resolve_contained_path(root, outside)

    def test_rejects_prefix_sibling_escape(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "approved"
            sibling = base / "approved-copy"
            root.mkdir()
            sibling.mkdir()

            with self.assertRaises(ValueError):
                resolve_contained_path(root, sibling)

    def test_rejects_existing_link_that_resolves_outside_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "approved"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            link = root / "linked"
            try:
                os.symlink(outside, link, target_is_directory=True)
            except OSError:
                self.skipTest("directory-link fixture unavailable")

            with self.assertRaises(ValueError):
                resolve_contained_path(root, link / "project")

    def test_accepts_existing_link_that_resolves_inside_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "approved"
            destination = root / "inside"
            root.mkdir()
            destination.mkdir()
            link = root / "linked"
            try:
                os.symlink(destination, link, target_is_directory=True)
            except OSError:
                self.skipTest("directory-link fixture unavailable")

            self.assertEqual(
                resolve_contained_path(root, link / "project"),
                destination.resolve() / "project",
            )

    def test_accepts_missing_leaf_below_nearest_existing_contained_parent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "approved"
            parent = root / "projects"
            parent.mkdir(parents=True)
            candidate = parent / "new-project" / "deliverables"

            self.assertEqual(resolve_contained_path(root, candidate), candidate.resolve())

    @unittest.skipUnless(os.name == "nt", "Windows directory junction test")
    def test_rejects_windows_junction_that_resolves_outside_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "approved"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            junction = root / "junction"
            self.create_windows_junction(junction, outside)

            with self.assertRaises(ValueError):
                resolve_contained_path(root, junction / "project")

    @unittest.skipUnless(os.name == "nt", "Windows directory junction test")
    def test_accepts_windows_junction_that_resolves_inside_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "approved"
            destination = root / "inside"
            root.mkdir()
            destination.mkdir()
            junction = root / "junction"
            self.create_windows_junction(junction, destination)

            self.assertEqual(
                resolve_contained_path(root, junction / "project"),
                destination.resolve() / "project",
            )

    @unittest.skipUnless(os.name == "nt", "Windows short-path containment test")
    def test_long_root_accepts_short_candidate_and_returns_canonical_result(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "approved containment root"
            root.mkdir()
            long_root, short_root = self.windows_path_aliases(root)
            suffix = Path("tasks") / "pending-task" / "state.json"

            result = resolve_contained_path(long_root, short_root / suffix)
            expected = long_root.resolve(strict=True) / suffix

            self.assertTrue(
                os.path.normcase(str(result))
                == os.path.normcase(str(expected))
            )

    @unittest.skipUnless(os.name == "nt", "Windows short-path containment test")
    def test_short_root_accepts_long_candidate_and_returns_canonical_result(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            long_root = Path(temporary) / "approved containment root"
            long_root.mkdir()
            long_root, short_root = self.windows_path_aliases(long_root)
            suffix = Path("projects") / "pending-project" / "CONTEXT.md"

            result = resolve_contained_path(short_root, long_root / suffix)
            expected = short_root.resolve(strict=True) / suffix

            self.assertTrue(
                os.path.normcase(str(result))
                == os.path.normcase(str(expected))
            )

    @unittest.skipUnless(os.name == "nt", "Windows alias suffix rejection")
    def test_short_root_alias_rejects_suffix_junction_outside_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "approved containment root"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            long_root, short_root = self.windows_path_aliases(root)
            self.create_windows_junction(long_root / "escape", outside)

            with self.assertRaisesRegex(
                ValueError,
                "^candidate path is outside the containment root$",
            ):
                resolve_contained_path(
                    long_root,
                    short_root / "escape" / "pending",
                )

    @unittest.skipUnless(os.name == "nt", "Windows junction alias rejection")
    def test_external_junction_alias_to_root_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "approved containment root"
            external = base / "external route"
            root.mkdir()
            external.mkdir()
            alias = external / "root-alias"
            self.create_windows_junction(alias, root)

            with self.assertRaisesRegex(
                ValueError,
                "^path root or candidate is invalid$",
            ) as caught:
                resolve_contained_path(root, alias / "pending")
            self.assertIsNone(caught.exception.__cause__)

    @unittest.skipUnless(os.name == "nt", "Windows symlink alias rejection")
    def test_external_symlink_alias_to_root_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "approved containment root"
            external = base / "external route"
            root.mkdir()
            external.mkdir()
            alias = external / "root-alias"
            try:
                os.symlink(root, alias, target_is_directory=True)
            except OSError:
                self.skipTest("directory-link fixture unavailable")

            with self.assertRaisesRegex(
                ValueError,
                "^path root or candidate is invalid$",
            ) as caught:
                resolve_contained_path(root, alias / "pending")
            self.assertIsNone(caught.exception.__cause__)

    @unittest.skipUnless(os.name == "nt", "Windows parent-junction rejection")
    def test_external_parent_junction_route_to_root_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            container = base / "approved container"
            root = container / "approved containment root"
            external = base / "external route"
            root.mkdir(parents=True)
            external.mkdir()
            alias_parent = external / "container-alias"
            self.create_windows_junction(alias_parent, container)

            with self.assertRaisesRegex(
                ValueError,
                "^path root or candidate is invalid$",
            ) as caught:
                resolve_contained_path(
                    root,
                    alias_parent / root.name / "pending",
                )
            self.assertIsNone(caught.exception.__cause__)

    @unittest.skipUnless(os.name == "nt", "Windows parent-symlink rejection")
    def test_external_parent_symlink_route_to_root_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            container = base / "approved container"
            root = container / "approved containment root"
            external = base / "external route"
            root.mkdir(parents=True)
            external.mkdir()
            alias_parent = external / "container-alias"
            try:
                os.symlink(container, alias_parent, target_is_directory=True)
            except OSError:
                self.skipTest("directory-link fixture unavailable")

            with self.assertRaisesRegex(
                ValueError,
                "^path root or candidate is invalid$",
            ) as caught:
                resolve_contained_path(
                    root,
                    alias_parent / root.name / "pending",
                )
            self.assertIsNone(caught.exception.__cause__)


def _registry_data() -> dict[str, object]:
    return {
        "version": 2,
        "projects": [
            {
                "id": "sample-app",
                "name": "Sample Application",
                "kind": "code",
                "aliases": ["sample app", "demo application"],
                "workspaceContext": "project-registry/projects/sample-app/CONTEXT.md",
                "domainContexts": ["domains/example-labs/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "repository": "git.example.invalid/example-labs/sample-app",
                "cloneUrl": "https://git.example.invalid/example-labs/sample-app.git",
                "localDirectory": "sample-app",
                "defaultBranch": "main",
                "integrationMode": "pull_request",
            },
            {
                "id": "field-notes",
                "name": "Field Notes",
                "kind": "non-code",
                "aliases": ["field notes project"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "syncedPath": "projects/field-notes",
            },
        ],
    }


def _policy_data(*, active: bool = True, approved: tuple[str, ...] = ("sync-projects",)) -> dict[str, object]:
    return {
        "version": 1,
        "active": active,
        "projectCreation": {
            "approvedRootIds": list(approved),
            "autoCreateInsideApprovedRoots": True,
            "requireApprovalWhenAmbiguous": True,
        },
        "git": {
            "readRegisteredRemotes": True,
            "fetchRegisteredRepositories": True,
            "cloneRegisteredRepositories": True,
            "createLocalTaskBranches": True,
            "createLocalTaskWorktrees": True,
            "commitLocalTaskBranches": True,
            "pushBeforeReviewApproval": False,
            "requireApprovalBeforeIntegration": True,
            "defaultIntegrationMode": "pull_request",
            "deleteRemoteTaskBranchAfterIntegration": False,
            "allowForceOperations": False,
        },
        "skills": {
            "canonicalProjectId": "skill-library",
            "localRootId": "local-skills",
            "autoCreateDraftsFromExplicitRequests": False,
            "autoInstallActiveRevisions": False,
            "allowImplicitInvocation": False,
            "requireApprovalBeforeActivation": True,
            "allowReviewedScripts": False,
        },
    }


class _ProjectCreationFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.sync_root = self.base / "sync"
        self.clone_root = self.base / "clones"
        self.task_root = self.base / "tasks"
        self.runtime_root = self.base / "runtime"
        self.skill_root = self.base / "skills"
        for root in (
            self.sync_root,
            self.clone_root,
            self.task_root,
            self.runtime_root,
            self.skill_root,
        ):
            root.mkdir()
        self.registry_data = _registry_data()
        self.registry = parse_registry_data(self.registry_data)
        self.registry_path = self.sync_root / "workspaces.json"
        self.registry_bytes = (
            json.dumps(self.registry_data, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
        self.registry_path.write_bytes(self.registry_bytes)
        self.policy = parse_policy_data(_policy_data())
        self.machine = parse_machine_data({
            "version": 1,
            "roots": {
                "sync-projects": str(self.sync_root),
                "local-clones": str(self.clone_root),
                "local-tasks": str(self.task_root),
                "local-runtime": str(self.runtime_root),
                "local-skills": str(self.skill_root),
            },
        })

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def windows_path_aliases(self, path: Path) -> tuple[Path, Path]:
        return PathContainmentTests.windows_path_aliases(self, path)

    def canonical_existing_path(self, path: Path) -> Path:
        return path.resolve(strict=True)

    def non_code_request(self, **changes: object) -> ProjectCreationRequest:
        request = ProjectCreationRequest(
            id="new-notes",
            name="New Notes",
            kind=ProjectKind.NON_CODE,
            aliases=("new notes project",),
            workspace_context="projects/new-notes/CONTEXT.md",
            domain_contexts=("domains/new-notes/CONTEXT.md",),
            control_root_id="sync-projects",
            project_relative_path="projects/new-notes",
            local_directory=None,
            default_branch=None,
            integration_mode=None,
            durable=True,
            ambiguous=False,
            sensitive_data_resolved=True,
        )
        return replace(request, **changes)

    def code_request(self, **changes: object) -> ProjectCreationRequest:
        request = ProjectCreationRequest(
            id="local-tool",
            name="Local Tool",
            kind=ProjectKind.CODE,
            aliases=("local utility",),
            workspace_context="project-registry/projects/local-tool/CONTEXT.md",
            domain_contexts=("domains/local-tools/CONTEXT.md",),
            control_root_id="sync-projects",
            project_relative_path="project-registry/projects/local-tool",
            local_directory="local-tool",
            default_branch="main",
            integration_mode=IntegrationMode.PULL_REQUEST,
            durable=True,
            ambiguous=False,
            sensitive_data_resolved=True,
        )
        return replace(request, **changes)

    def assert_plan_blocked(
        self,
        code: str,
        request: ProjectCreationRequest,
        *,
        policy=None,
        machine=None,
    ) -> None:
        with self.assertRaises(ProjectCreationError) as raised:
            plan_project_creation(
                request,
                registry=self.registry,
                policy=policy or self.policy,
                machine_config=machine or self.machine,
                registry_path=self.registry_path,
            )
        self.assertEqual(raised.exception.issues[0].code, code)


class ProjectCreationPlanningTests(_ProjectCreationFixture):
    def test_inactive_policy_blocks_creation(self) -> None:
        self.assert_plan_blocked(
            "POLICY_INACTIVE",
            self.non_code_request(),
            policy=parse_policy_data(_policy_data(active=False)),
        )

    def test_unapproved_control_root_blocks_creation(self) -> None:
        self.assert_plan_blocked(
            "PROJECT_ROOT_NOT_APPROVED",
            self.non_code_request(control_root_id="local-clones"),
        )

    def test_existing_stable_id_blocks_creation(self) -> None:
        self.assert_plan_blocked(
            "PROJECT_ID_COLLISION",
            self.non_code_request(id="field-notes"),
        )

    def test_cross_project_name_or_alias_owner_blocks_creation(self) -> None:
        self.assert_plan_blocked(
            "PROJECT_LOOKUP_COLLISION",
            self.non_code_request(name="Field Notes"),
        )

    def test_existing_repository_lookup_owner_blocks_creation(self) -> None:
        self.assert_plan_blocked(
            "PROJECT_LOOKUP_COLLISION",
            self.non_code_request(
                aliases=("git.example.invalid/example-labs/sample-app",)
            ),
        )

    def test_existing_local_directory_blocks_creation(self) -> None:
        self.assert_plan_blocked(
            "PROJECT_LOCAL_DIRECTORY_COLLISION",
            self.code_request(local_directory="sample-app"),
        )

    def test_existing_same_kind_final_folder_blocks_creation(self) -> None:
        (self.sync_root / "projects" / "new-notes").mkdir(parents=True)

        self.assert_plan_blocked(
            "PROJECT_TARGET_EXISTS",
            self.non_code_request(),
        )

    def test_control_path_rejects_git_metadata_components_case_insensitively(self) -> None:
        for project_path in ("projects/.git", "projects/.GIT/child"):
            with self.subTest(project_path=project_path):
                self.assert_plan_blocked(
                    "PROJECT_GIT_PATH_FORBIDDEN",
                    self.non_code_request(
                        project_relative_path=project_path,
                        workspace_context=f"{project_path}/CONTEXT.md",
                    ),
                )

    def test_local_directory_rejects_git_metadata_name(self) -> None:
        self.assert_plan_blocked(
            "PROJECT_GIT_PATH_FORBIDDEN",
            self.code_request(local_directory=".git"),
        )

    def test_workspace_context_case_must_exactly_match_staged_context(self) -> None:
        self.assert_plan_blocked(
            "PROJECT_CONTEXT_MISMATCH",
            self.non_code_request(
                workspace_context="projects/new-notes/context.md",
            ),
        )

    def test_plausible_unregistered_sibling_folder_blocks_creation(self) -> None:
        (self.sync_root / "projects" / "New Notes").mkdir(parents=True)

        self.assert_plan_blocked(
            "AMBIGUOUS_PREPARED_FOLDER",
            self.non_code_request(),
        )

    def test_unresolved_new_project_decision_flags_block_creation(self) -> None:
        cases = (
            ("PROJECT_NOT_DURABLE", {"durable": False}),
            ("AMBIGUOUS_PROJECT", {"ambiguous": True}),
            ("SENSITIVE_DATA_UNRESOLVED", {"sensitive_data_resolved": False}),
        )
        for code, changes in cases:
            with self.subTest(code=code):
                self.assert_plan_blocked(code, self.non_code_request(**changes))

    def test_code_path_inside_synchronized_root_is_blocked(self) -> None:
        unsafe_clone_root = self.sync_root / "clones"
        unsafe_clone_root.mkdir()
        unsafe_machine = MachineConfig(MappingProxyType({
            "sync-projects": self.sync_root.resolve(),
            "local-clones": unsafe_clone_root.resolve(),
            "local-tasks": self.task_root.resolve(),
            "local-runtime": self.runtime_root.resolve(),
            "local-skills": self.skill_root.resolve(),
        }))

        self.assert_plan_blocked(
            "CODE_PATH_INSIDE_SYNC",
            self.code_request(),
            machine=unsafe_machine,
        )

    def test_valid_non_code_plan_is_pure_and_complete(self) -> None:
        plan = plan_project_creation(
            self.non_code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=self.machine,
            registry_path=self.registry_path,
        )

        self.assertEqual(
            plan.control_path,
            self.sync_root.resolve(strict=True) / "projects" / "new-notes",
        )
        self.assertIsNone(plan.local_code_path)
        self.assertEqual(plan.project_record.status, ProjectStatus.ACTIVE)
        self.assertEqual(plan.project_record.synced_path, "projects/new-notes")
        self.assertEqual(
            {name for name, _ in plan.control_files},
            {"CONTEXT.md", "PROJECT_MEMORY.md"},
        )
        self.assertEqual(plan.local_code_files, ())
        self.assertEqual(
            plan.expected_registry_sha256,
            hashlib.sha256(self.registry_bytes).hexdigest(),
        )
        self.assertFalse(plan.control_path.exists())

    def test_valid_local_only_code_plan_separates_control_and_code_skeletons(self) -> None:
        plan = plan_project_creation(
            self.code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=self.machine,
            registry_path=self.registry_path,
        )

        self.assertEqual(
            plan.control_path,
            self.sync_root.resolve(strict=True)
            / "project-registry"
            / "projects"
            / "local-tool",
        )
        self.assertEqual(
            plan.local_code_path,
            self.clone_root.resolve(strict=True) / "local-tool",
        )
        self.assertEqual(plan.project_record.status, ProjectStatus.LOCAL_ONLY)
        self.assertIsNone(plan.project_record.repository)
        self.assertEqual(
            {name for name, _ in plan.control_files},
            {"CONTEXT.md"},
        )
        self.assertEqual(
            {name for name, _ in plan.local_code_files},
            {"AGENTS.md", "PROJECT_MEMORY.md", "README.md", ".gitignore"},
        )
        self.assertFalse(plan.control_path.exists())
        assert plan.local_code_path is not None
        self.assertFalse(plan.local_code_path.exists())

    def test_generated_code_and_non_code_memories_have_canonical_heading_parity(self) -> None:
        non_code = plan_project_creation(
            self.non_code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=self.machine,
            registry_path=self.registry_path,
        )
        code = plan_project_creation(
            self.code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=self.machine,
            registry_path=self.registry_path,
        )
        memory_values = (
            dict(non_code.control_files)["PROJECT_MEMORY.md"],
            dict(code.local_code_files)["PROJECT_MEMORY.md"],
        )

        for memory in memory_values:
            headings = tuple(
                line[3:]
                for line in memory.splitlines()
                if line.startswith("## ")
            )
            self.assertEqual(headings, CANONICAL_MEMORY_HEADINGS)

    def test_generated_repository_agents_exactly_match_deployable_template(self) -> None:
        plan = plan_project_creation(
            self.code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=self.machine,
            registry_path=self.registry_path,
        )
        template = (
            REPOSITORY_ROOT / "templates" / "project" / "AGENTS.md"
        ).read_text(encoding="utf-8")
        deployable = template.split("## Deployable body\n\n", 1)[1]
        expected = (
            deployable
            .replace("<PROJECT_ID>", "local-tool")
            .replace("<PROJECT_NAME>", "Local Tool")
            .replace("<DEFAULT_BRANCH>", "main")
        )

        self.assertEqual(dict(plan.local_code_files)["AGENTS.md"], expected)
        normalized = " ".join(expected.split())
        for required in (
            "one isolated task branch and one isolated task worktree",
            "No remote mutation before concrete Task Authorization",
            "Never force-push, rewrite history, or perform hidden cleanup",
            "when effective Workspace Policy permits",
        ):
            self.assertIn(required, normalized)


class ProjectCreationApplicationTests(_ProjectCreationFixture):
    def non_code_plan(self):
        return plan_project_creation(
            self.non_code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=self.machine,
            registry_path=self.registry_path,
        )

    def code_plan(self):
        return plan_project_creation(
            self.code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=self.machine,
            registry_path=self.registry_path,
        )

    def test_path_mocks_never_compare_against_raw_fixture_roots(self) -> None:
        source = Path(__file__).read_text(encoding="utf-8")
        application_source = source.split(
            "class ProjectCreationApplicationTests",
            1,
        )[1].split('if __name__ == "__main__"', 1)[0]
        fixture_root = (
            r"self\.(?:registry_path|sync_root|clone_root|task_root|"
            r"runtime_root|skill_root)"
        )
        path_argument = (
            r"(?:Path\(\s*(?:source|destination)\s*\)|"
            r"(?:source|destination)_path)"
        )
        forbidden = (
            rf"{path_argument}\s*(?:==|!=)\s*{fixture_root}",
            rf"{fixture_root}\s*(?:==|!=)\s*{path_argument}",
            rf"replace_destinations\s*,\s*\[\s*{fixture_root}\s*\]",
        )

        for pattern in forbidden:
            with self.subTest(pattern=pattern):
                self.assertIsNone(re.search(pattern, application_source))

    @unittest.skipUnless(os.name == "nt", "Windows mixed-alias project apply")
    def test_plan_and_apply_accept_long_root_with_short_registry_path(self) -> None:
        long_sync_root, short_sync_root = self.windows_path_aliases(
            self.sync_root
        )
        mixed_roots = dict(self.machine.roots)
        mixed_roots["sync-projects"] = long_sync_root
        mixed_machine = MachineConfig(MappingProxyType(mixed_roots))
        short_registry_path = short_sync_root / "workspaces.json"

        plan = plan_project_creation(
            self.non_code_request(),
            registry=self.registry,
            policy=self.policy,
            machine_config=mixed_machine,
            registry_path=short_registry_path,
        )
        result = apply_project_creation(plan, short_registry_path)
        expected = (
            long_sync_root.resolve(strict=True) / "projects" / "new-notes"
        )

        self.assertTrue(plan.control_path == expected)
        self.assertEqual(
            (result.status, result.code),
            ("completed", "PROJECT_CREATED"),
        )
        self.assertTrue(expected.is_dir())
        self.assertIsNotNone(
            resolve_exact(load_registry(short_registry_path), "new-notes")
        )

    @unittest.skipUnless(os.name == "nt", "Windows private cleanup test")
    def test_windows_cleanup_uses_native_owner_only_directory_helper(self) -> None:
        plan = self.non_code_plan()
        created: list[Path] = []

        def create_owner_only_directory(path):
            cleanup_root = Path(path)
            cleanup_root.mkdir()
            created.append(cleanup_root)

        with patch.object(
            projects_module,
            "_create_windows_private_cleanup_directory",
            create=True,
            new=create_owner_only_directory,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(
            (result.status, result.code),
            ("completed", "PROJECT_CREATED"),
        )
        self.assertEqual(len(created), 1)
        self.assertFalse(created[0].exists())

    @unittest.skipUnless(os.name == "nt", "Windows private cleanup test")
    def test_windows_cleanup_blocks_when_native_directory_security_fails(self) -> None:
        plan = self.non_code_plan()

        attempted: list[Path] = []

        def fail_owner_only_directory(path):
            attempted.append(Path(path))
            raise OSError("injected Windows DACL failure")

        with patch.object(
            projects_module,
            "_create_windows_private_cleanup_directory",
            create=True,
            new=fail_owner_only_directory,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(len(attempted), 1)
        self.assertEqual(
            (result.status, result.code),
            ("completed", "PROJECT_CREATED_STAGING_PRESERVED"),
        )
        self.assertIn("cleanupRoots", result.evidence)
        self.assertEqual(len(result.evidence["cleanupRoots"]), 1)
        staging_id = result.evidence["cleanupRoots"][0]
        self.assertTrue(staging_id.endswith(".staging"))
        relative_stage = staging_id.split(":", 1)[1]
        self.assertTrue((plan.control_root / Path(relative_stage)).is_dir())
        self.assertFalse(tuple(plan.control_path.parent.glob("*.cleanup")))

    @unittest.skipUnless(os.name == "nt", "Windows private cleanup smoke test")
    def test_windows_native_cleanup_directory_has_owner_only_dacl(self) -> None:
        cleanup_root = self.base / "windows-private-cleanup"
        native_helper = getattr(
            projects_module,
            "_create_windows_private_cleanup_directory",
            None,
        )

        self.assertIsNotNone(native_helper)
        native_helper(cleanup_root)

        self.assertTrue(cleanup_root.is_dir())
        self.assertTrue(windows_security.path_is_owner_only(cleanup_root))
        inherited_directory = self.base / "windows-inherited-cleanup"
        inherited_directory.mkdir()
        self.assertFalse(windows_security.path_is_owner_only(inherited_directory))

    @unittest.skipUnless(os.name == "posix", "POSIX private cleanup mode test")
    def test_posix_cleanup_directory_has_exact_owner_only_mode(self) -> None:
        cleanup_root = self.base / "posix-private-cleanup"
        helper = getattr(
            projects_module,
            "_create_posix_private_cleanup_directory",
            None,
        )

        self.assertIsNotNone(helper)
        helper(cleanup_root)

        self.assertTrue(cleanup_root.is_dir())
        self.assertEqual(stat.S_IMODE(cleanup_root.lstat().st_mode), 0o700)

    def test_validates_sibling_staging_without_replacing_project_directory(self) -> None:
        plan = self.non_code_plan()
        real_validate = projects_module._validate_staged_skeleton
        real_replace = os.replace
        validated_stages: list[Path] = []
        replace_destinations: list[Path] = []

        def observe_validation(stage, expected_files):
            validated_stages.append(Path(stage))
            return real_validate(stage, expected_files)

        def observe_replace(source, destination):
            replace_destinations.append(Path(destination))
            return real_replace(source, destination)

        with (
            patch.object(
                projects_module,
                "_validate_staged_skeleton",
                side_effect=observe_validation,
            ),
            patch.object(projects_module.os, "replace", side_effect=observe_replace),
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual((result.status, result.code), ("completed", "PROJECT_CREATED"))
        self.assertEqual(len(validated_stages), 3)
        self.assertEqual(validated_stages[0], validated_stages[1])
        self.assertEqual(validated_stages[2].name, "payload")
        self.assertTrue(validated_stages[2].parent.name.endswith(".cleanup"))
        self.assertEqual(validated_stages[0].parent, plan.control_path.parent)
        self.assertEqual(
            replace_destinations,
            [self.canonical_existing_path(self.registry_path)],
        )
        self.assertFalse(
            tuple(
                plan.control_path.parent.glob(
                    f".{plan.control_path.name}.*.staging"
                )
            )
        )
        self.assertFalse(tuple(plan.control_path.parent.glob("*.cleanup")))

    def test_replaced_stage_is_preserved_inside_private_cleanup_namespace(self) -> None:
        plan = self.non_code_plan()
        real_rename = os.rename

        def replace_stage_before_cleanup(source, destination):
            source_path = Path(source)
            destination_path = Path(destination)
            if destination_path.name == "payload" and source_path.name.endswith(
                ".staging"
            ):
                preserved_operation_stage = source_path.with_name(
                    source_path.name + ".operation-original"
                )
                real_rename(source_path, preserved_operation_stage)
                source_path.mkdir()
                (source_path / "foreign.bin").write_bytes(b"foreign-stage-bytes")
            real_rename(source, destination)

        with patch.object(
            projects_module.os,
            "rename",
            side_effect=replace_stage_before_cleanup,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(
            (result.status, result.code),
            ("completed", "PROJECT_CREATED_STAGING_PRESERVED"),
        )
        cleanup_name = result.evidence["cleanupRoots"][0].split(":", 1)[1]
        cleanup_root = plan.control_root / Path(cleanup_name)
        self.assertEqual(
            (cleanup_root / "payload" / "foreign.bin").read_bytes(),
            b"foreign-stage-bytes",
        )
        original_stages = tuple(
            plan.control_path.parent.glob("*.staging.operation-original")
        )
        self.assertEqual(len(original_stages), 1)
        self.assertTrue((original_stages[0] / "CONTEXT.md").is_file())

    def test_cleanup_and_lock_release_failures_merge_all_recovery_evidence(self) -> None:
        plan = self.non_code_plan()
        real_validate = projects_module._validate_staged_skeleton
        real_release = projects_module._release_advisory_lock

        def reject_private_payload(stage, expected_files):
            if Path(stage).name == "payload":
                return False
            return real_validate(stage, expected_files)

        def release_with_recovery_failure(lock):
            self.assertIsNone(real_release(lock))
            return projects_module._result(
                "failed",
                "PROJECT_CREATION_LOCK_RELEASE_FAILED",
                "injected persistent lock release failure",
                "Inspect the cooperative writer process.",
                {"lockRecoveryCode": "LOCK_HANDLE_RELEASE_NEEDS_INSPECTION"},
            )

        with (
            patch.object(
                projects_module,
                "_validate_staged_skeleton",
                side_effect=reject_private_payload,
            ),
            patch.object(
                projects_module,
                "_release_advisory_lock",
                side_effect=release_with_recovery_failure,
            ),
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(
            (result.status, result.code),
            ("failed", "PROJECT_CREATION_LOCK_RELEASE_FAILED"),
        )
        self.assertEqual(
            result.evidence.get("operationCode"),
            "PROJECT_CREATED_STAGING_PRESERVED",
        )
        self.assertEqual(
            result.evidence.get("lockRecoveryCode"),
            "LOCK_HANDLE_RELEASE_NEEDS_INSPECTION",
        )
        self.assertIn("preparedRoots", result.evidence)
        self.assertIn("cleanupRoots", result.evidence)
        self.assertEqual(result.evidence.get("projectId"), "new-notes")
        self.assertIn("registrySha256", result.evidence)
        self.assertEqual(tuple(result.evidence), tuple(sorted(result.evidence)))

        reported_roots = {
            *result.evidence["preparedRoots"],
            *result.evidence["cleanupRoots"],
        }
        cleanup_directories = tuple(plan.control_path.parent.glob("*.cleanup"))
        self.assertEqual(len(cleanup_directories), 1)
        expected_roots = {
            "sync-projects:projects/new-notes",
            (
                "sync-projects:"
                + cleanup_directories[0].relative_to(plan.control_root).as_posix()
            ),
        }
        self.assertEqual(reported_roots, expected_roots)
        for identifier in reported_roots:
            root_id, relative = identifier.split(":", 1)
            self.assertEqual(root_id, "sync-projects")
            self.assertTrue((plan.control_root / Path(relative)).exists())

    def test_registry_replace_is_the_only_routable_activation_point(self) -> None:
        plan = self.non_code_plan()
        real_replace = os.replace
        canonical_registry_path = self.canonical_existing_path(self.registry_path)
        observations: list[str] = []

        def observe_replace(source, destination):
            destination_path = Path(destination)
            if destination_path == canonical_registry_path:
                self.assertTrue(plan.control_path.is_dir())
                self.assertIsNone(resolve_exact(load_registry(self.registry_path), "new-notes"))
                observations.append("prepared-unregistered")
            real_replace(source, destination)
            if destination_path == canonical_registry_path:
                self.assertEqual(
                    resolve_exact(load_registry(self.registry_path), "new-notes").id,
                    "new-notes",
                )
                observations.append("registry-active")

        with patch.object(projects_module.os, "replace", side_effect=observe_replace):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "PROJECT_CREATED")
        self.assertEqual(observations, ["prepared-unregistered", "registry-active"])

    def test_concurrent_registry_change_preserves_promoted_unregistered_directory(self) -> None:
        plan = self.non_code_plan()
        real_read = projects_module._read_registry_bytes
        reads = 0
        changed_bytes = self.registry_bytes + b"\n"

        def change_at_reread(path):
            nonlocal reads
            reads += 1
            if reads == 2:
                self.registry_path.write_bytes(changed_bytes)
            return real_read(path)

        with patch.object(
            projects_module, "_read_registry_bytes", side_effect=change_at_reread
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual((result.status, result.code), ("blocked", "REGISTRY_CHANGED"))
        self.assertTrue(plan.control_path.is_dir())
        self.assertEqual(self.registry_path.read_bytes(), changed_bytes)
        self.assertIsNone(resolve_exact(load_registry(self.registry_path), "new-notes"))
        prepared = result.evidence["preparedRoots"]
        self.assertIn("sync-projects:projects/new-notes", prepared)
        self.assertNotIn(str(self.sync_root), repr(result.to_dict()))

    def test_late_registry_mutation_at_replace_boundary_is_not_overwritten(self) -> None:
        plan = self.non_code_plan()
        changed_bytes = self.registry_bytes + b"\n"
        real_boundary = getattr(
            projects_module,
            "_validate_registry_activation_boundary",
            None,
        )

        def mutate_at_boundary(*args, **kwargs):
            self.registry_path.write_bytes(changed_bytes)
            if real_boundary is None:
                return None
            return real_boundary(*args, **kwargs)

        with patch.object(
            projects_module,
            "_validate_registry_activation_boundary",
            create=True,
            side_effect=mutate_at_boundary,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual((result.status, result.code), ("blocked", "REGISTRY_CHANGED"))
        self.assertEqual(self.registry_path.read_bytes(), changed_bytes)
        self.assertTrue(plan.control_path.is_dir())
        self.assertIsNone(resolve_exact(load_registry(self.registry_path), "new-notes"))
        self.assertIn(
            "sync-projects:projects/new-notes",
            result.evidence["preparedRoots"],
        )

    def test_raced_final_target_is_never_replaced_or_removed(self) -> None:
        plan = self.non_code_plan()
        marker = plan.control_path / "keep.bin"
        real_reserve = getattr(projects_module, "_reserve_final_target", None)

        def race_reservation(final_path):
            Path(final_path).mkdir()
            marker.write_bytes(b"foreign-bytes")
            if real_reserve is not None:
                return real_reserve(final_path)
            return None

        with patch.object(
            projects_module,
            "_reserve_final_target",
            create=True,
            side_effect=race_reservation,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual((result.status, result.code), ("blocked", "PROJECT_TARGET_EXISTS"))
        self.assertEqual(marker.read_bytes(), b"foreign-bytes")
        self.assertEqual(self.registry_path.read_bytes(), self.registry_bytes)

    def test_second_code_target_population_failure_preserves_control_pointer(self) -> None:
        plan = self.code_plan()
        real_copy = getattr(projects_module, "_copy_staged_file_exclusive", None)

        def fail_local_population(source, destination):
            destination_path = Path(destination)
            assert plan.local_code_path is not None
            if destination_path.is_relative_to(plan.local_code_path):
                raise OSError("injected local population failure")
            if real_copy is not None:
                return real_copy(source, destination)
            return None

        with patch.object(
            projects_module,
            "_copy_staged_file_exclusive",
            create=True,
            side_effect=fail_local_population,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(
            (result.status, result.code),
            ("failed", "PROJECT_POPULATION_FAILED"),
        )
        self.assertTrue((plan.control_path / "CONTEXT.md").is_file())
        self.assertTrue(
            (plan.control_path / ".agentic-folders-unregistered").is_file()
        )
        self.assertEqual(self.registry_path.read_bytes(), self.registry_bytes)
        self.assertIsNone(resolve_exact(load_registry(self.registry_path), "local-tool"))
        self.assertIn(
            "sync-projects:project-registry/projects/local-tool",
            result.evidence["preparedRoots"],
        )

    def test_registry_replace_failure_preserves_final_unregistered_directory(self) -> None:
        plan = self.non_code_plan()
        real_replace = os.replace
        canonical_registry_path = self.canonical_existing_path(self.registry_path)

        def fail_registry_replace(source, destination):
            if Path(destination) == canonical_registry_path:
                raise OSError("injected Registry replace failure")
            return real_replace(source, destination)

        with patch.object(
            projects_module.os, "replace", side_effect=fail_registry_replace
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(
            (result.status, result.code),
            ("failed", "REGISTRY_REPLACE_FAILED"),
        )
        self.assertTrue(plan.control_path.is_dir())
        self.assertEqual(self.registry_path.read_bytes(), self.registry_bytes)
        self.assertIsNone(resolve_exact(load_registry(self.registry_path), "new-notes"))
        self.assertIn(
            "sync-projects:projects/new-notes", result.evidence["preparedRoots"]
        )
        self.assertNotIn(str(self.sync_root), repr(result.to_dict()))
        self.assertTrue(tuple(self.registry_path.parent.glob(".workspaces.json.*.staging")))

    def test_skeleton_validation_failure_leaves_registry_byte_identical(self) -> None:
        plan = self.non_code_plan()
        real_replace = os.replace
        replace_destinations: list[Path] = []

        def observe_replace(source, destination):
            replace_destinations.append(Path(destination))
            return real_replace(source, destination)

        with (
            patch.object(
                projects_module,
                "_validate_staged_skeleton",
                return_value=False,
            ),
            patch.object(projects_module.os, "replace", side_effect=observe_replace),
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "SKELETON_VALIDATION_FAILED")
        self.assertEqual(self.registry_path.read_bytes(), self.registry_bytes)
        self.assertFalse(plan.control_path.exists())
        self.assertEqual(replace_destinations, [])
        self.assertTrue(
            tuple(
                plan.control_path.parent.glob(
                    f".{plan.control_path.name}.*.staging"
                )
            )
        )
        self.assertFalse(tuple(plan.control_path.parent.glob("*.cleanup")))

    def test_existing_target_is_never_overwritten(self) -> None:
        plan = self.non_code_plan()
        plan.control_path.mkdir(parents=True)
        marker = plan.control_path / "keep.txt"
        marker.write_text("preserve", encoding="utf-8")

        result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "PROJECT_TARGET_EXISTS")
        self.assertEqual(marker.read_text(encoding="utf-8"), "preserve")
        self.assertEqual(self.registry_path.read_bytes(), self.registry_bytes)

    def test_synchronized_skeleton_contains_no_git_metadata(self) -> None:
        plan = self.non_code_plan()

        result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "PROJECT_CREATED")
        self.assertFalse(any(path.name == ".git" for path in plan.control_path.rglob("*")))
        for path in plan.control_path.rglob("*"):
            if path.is_file():
                content = path.read_bytes()
                self.assertNotIn(b"\r", content)
                content.decode("utf-8")

    def test_code_memory_exists_only_in_machine_local_code_skeleton(self) -> None:
        plan = self.code_plan()

        result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "PROJECT_CREATED")
        self.assertEqual(
            {path.name for path in plan.control_path.iterdir()},
            {"CONTEXT.md"},
        )
        assert plan.local_code_path is not None
        self.assertEqual(
            {path.name for path in plan.local_code_path.iterdir()},
            {"AGENTS.md", "PROJECT_MEMORY.md", "README.md", ".gitignore"},
        )
        self.assertFalse((plan.control_path / "PROJECT_MEMORY.md").exists())
        self.assertTrue((plan.local_code_path / "PROJECT_MEMORY.md").is_file())
        self.assertFalse(any(path.name == ".git" for path in self.sync_root.rglob("*")))
        self.assertFalse(any(path.name == ".git" for path in plan.local_code_path.rglob("*")))
        registered = resolve_exact(load_registry(self.registry_path), "local-tool")
        assert registered is not None
        self.assertEqual(registered.status, ProjectStatus.LOCAL_ONLY)

    def test_advisory_contention_retries_after_handle_close_without_witness_leaks(self) -> None:
        plan = self.non_code_plan()
        lock_directory = self.runtime_root / "locks"
        lock_path = lock_directory / "project-creation.lock"
        real_apply = projects_module._apply_project_creation_locked
        contenders = []

        def contend_while_outer_handle_is_held(*args, **kwargs):
            contenders.append(apply_project_creation(plan, self.registry_path))
            contenders.append(apply_project_creation(plan, self.registry_path))
            return projects_module._result(
                "failed",
                "INJECTED_OUTER_FAILURE",
                "injected outer operation failure",
                "Retry after the advisory handle closes.",
            )

        with patch.object(
            projects_module,
            "_apply_project_creation_locked",
            side_effect=contend_while_outer_handle_is_held,
        ):
            outer = apply_project_creation(plan, self.registry_path)

        self.assertEqual(outer.code, "INJECTED_OUTER_FAILURE")
        self.assertEqual(
            [(result.status, result.code) for result in contenders],
            [
                ("blocked", "PROJECT_CREATION_LOCKED"),
                ("blocked", "PROJECT_CREATION_LOCKED"),
            ],
        )
        self.assertTrue(lock_path.is_file())
        self.assertFalse(tuple(lock_directory.glob(".project-creation.owner.*")))
        self.assertFalse(tuple(lock_directory.glob(".project-creation.quarantine.*")))

        retry = apply_project_creation(plan, self.registry_path)

        self.assertEqual(retry.code, "PROJECT_CREATED")
        self.assertTrue(lock_path.is_file())

    def test_persistent_advisory_lock_releases_after_operation_failure(self) -> None:
        plan = self.non_code_plan()
        lock_path = self.runtime_root / "locks" / "project-creation.lock"

        with patch.object(
            projects_module,
            "_validate_staged_skeleton",
            return_value=False,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "SKELETON_VALIDATION_FAILED")
        self.assertTrue(lock_path.is_file())
        self.assertFalse(plan.control_path.exists())
        self.assertEqual(self.registry_path.read_bytes(), self.registry_bytes)

    def test_foreign_path_replacement_after_release_is_never_touched(self) -> None:
        plan = self.non_code_plan()
        lock_path = self.runtime_root / "locks" / "project-creation.lock"
        real_release = getattr(projects_module, "_release_advisory_lock", None)

        def release_then_replace(lock):
            release_failure = real_release(lock) if real_release is not None else None
            replacement = lock_path.with_name("foreign-replacement.tmp")
            replacement.write_bytes(b"foreign-persistent-lock\n")
            os.replace(replacement, lock_path)
            return release_failure

        with patch.object(
            projects_module,
            "_release_advisory_lock",
            create=True,
            side_effect=release_then_replace,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "PROJECT_CREATED")
        self.assertTrue(lock_path.is_file())
        self.assertEqual(lock_path.read_bytes(), b"foreign-persistent-lock\n")

        stale_retry = apply_project_creation(plan, self.registry_path)

        self.assertEqual(stale_retry.code, "REGISTRY_CHANGED")
        self.assertEqual(lock_path.read_bytes(), b"foreign-persistent-lock\n")

    def test_foreign_path_replacement_while_handle_is_held_is_not_deleted(self) -> None:
        plan = self.non_code_plan()
        lock_path = self.runtime_root / "locks" / "project-creation.lock"
        real_apply = projects_module._apply_project_creation_locked
        replacement = lock_path.with_name("foreign-while-held.tmp")
        replacement_rejected = False

        def replace_path_while_held(*args, **kwargs):
            nonlocal replacement_rejected
            replacement.write_bytes(b"foreign-while-held\n")
            try:
                os.replace(replacement, lock_path)
            except PermissionError:
                replacement_rejected = True
            return real_apply(*args, **kwargs)

        with patch.object(
            projects_module,
            "_apply_project_creation_locked",
            side_effect=replace_path_while_held,
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(result.code, "PROJECT_CREATED")
        if replacement_rejected:
            self.assertTrue(lock_path.is_file())
            self.assertEqual(replacement.read_bytes(), b"foreign-while-held\n")
        else:
            self.assertEqual(lock_path.read_bytes(), b"foreign-while-held\n")

    def test_unsupported_advisory_lock_blocks_without_fallback(self) -> None:
        plan = self.non_code_plan()
        lock_path = self.runtime_root / "locks" / "project-creation.lock"

        with patch.object(
            projects_module,
            "_lock_advisory_handle",
            create=True,
            side_effect=NotImplementedError("injected advisory lock unavailable"),
        ):
            result = apply_project_creation(plan, self.registry_path)

        self.assertEqual(
            (result.status, result.code),
            ("blocked", "PROJECT_CREATION_ADVISORY_LOCK_UNAVAILABLE"),
        )
        self.assertTrue(lock_path.is_file())
        self.assertFalse(plan.control_path.exists())
        self.assertNotIn(str(self.runtime_root), repr(result.to_dict()))

if __name__ == "__main__":
    unittest.main()
