from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from agentic_folders.policy import (
    PolicyError,
    load_machine_config,
    load_policy,
    locate_machine_config,
    parse_machine_data,
    parse_policy_data,
    resolve_root,
    validate_machine_data,
    validate_policy_data,
)
from agentic_folders.registry import parse_registry_data


def inactive_policy() -> dict[str, object]:
    return {
        "version": 1,
        "active": False,
        "projectCreation": {
            "approvedRootIds": ["sync-projects"],
            "autoCreateInsideApprovedRoots": False,
            "requireApprovalWhenAmbiguous": True,
        },
        "git": {
            "readRegisteredRemotes": False,
            "fetchRegisteredRepositories": False,
            "cloneRegisteredRepositories": False,
            "createLocalTaskBranches": False,
            "createLocalTaskWorktrees": False,
            "commitLocalTaskBranches": False,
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


def operator_policy() -> dict[str, object]:
    policy = inactive_policy()
    policy["active"] = True
    project_creation = policy["projectCreation"]
    assert isinstance(project_creation, dict)
    project_creation["autoCreateInsideApprovedRoots"] = True
    git = policy["git"]
    assert isinstance(git, dict)
    for field in (
        "readRegisteredRemotes",
        "fetchRegisteredRepositories",
        "cloneRegisteredRepositories",
        "createLocalTaskBranches",
        "createLocalTaskWorktrees",
        "commitLocalTaskBranches",
    ):
        git[field] = True
    skills = policy["skills"]
    assert isinstance(skills, dict)
    for field in (
        "autoCreateDraftsFromExplicitRequests",
        "autoInstallActiveRevisions",
        "allowImplicitInvocation",
        "allowReviewedScripts",
    ):
        skills[field] = True
    return policy


def machine_data(root: Path) -> dict[str, object]:
    return {
        "version": 1,
        "roots": {
            "sync-projects": str(root / "sync-projects"),
            "local-clones": str(root / "local-clones"),
            "local-tasks": str(root / "local-tasks"),
            "local-runtime": str(root / "local-runtime"),
            "local-skills": str(root / "local-skills"),
        },
    }


def registry_data() -> dict[str, object]:
    return {
        "version": 2,
        "projects": [
            {
                "id": "sample-app",
                "name": "Sample App",
                "kind": "code",
                "aliases": ["sample app"],
                "workspaceContext": "projects/sample-app/CONTEXT.md",
                "domainContexts": ["domains/example/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "repository": "git.example.invalid/example/sample-app",
                "cloneUrl": "https://git.example.invalid/example/sample-app.git",
                "localDirectory": "sample-app",
                "defaultBranch": "main",
                "integrationMode": "pull_request",
            }
        ],
    }


class WorkspacePolicyTests(unittest.TestCase):
    def test_inactive_policy_grants_no_standing_authorization(self) -> None:
        data = inactive_policy()
        project_creation = data["projectCreation"]
        assert isinstance(project_creation, dict)
        project_creation["autoCreateInsideApprovedRoots"] = True
        git = data["git"]
        assert isinstance(git, dict)
        for field in (
            "readRegisteredRemotes",
            "fetchRegisteredRepositories",
            "cloneRegisteredRepositories",
            "createLocalTaskBranches",
            "createLocalTaskWorktrees",
            "commitLocalTaskBranches",
            "deleteRemoteTaskBranchAfterIntegration",
        ):
            git[field] = True
        skills = data["skills"]
        assert isinstance(skills, dict)
        for field in (
            "autoCreateDraftsFromExplicitRequests",
            "autoInstallActiveRevisions",
            "allowImplicitInvocation",
            "allowReviewedScripts",
        ):
            skills[field] = True
        policy = parse_policy_data(data)

        self.assertFalse(policy.active)
        self.assertFalse(policy.can_auto_create)
        self.assertFalse(policy.can_fetch_registered)
        self.assertFalse(policy.can_commit_local_task)
        self.assertEqual(policy.approved_root_ids, ())
        self.assertFalse(policy.can_auto_create_skill_drafts)
        self.assertFalse(policy.can_auto_install_active_revisions)
        self.assertFalse(policy.can_invoke_skills_implicitly)
        self.assertFalse(policy.can_use_reviewed_skill_scripts)
        self.assertFalse(policy.skills.auto_create_drafts_from_explicit_requests)
        self.assertFalse(policy.skills.auto_install_active_revisions)
        self.assertFalse(policy.skills.allow_implicit_invocation)
        self.assertFalse(policy.skills.allow_reviewed_scripts)
        self.assertTrue(
            policy.skills.configured_auto_create_drafts_from_explicit_requests
        )

    def test_operator_mode_allows_safe_local_work_but_not_remote_or_force(self) -> None:
        policy = parse_policy_data(operator_policy())

        self.assertTrue(policy.can_auto_create)
        self.assertTrue(policy.can_fetch_registered)
        self.assertTrue(policy.can_commit_local_task)
        self.assertFalse(policy.push_before_review_approval)
        self.assertTrue(policy.require_approval_before_integration)
        self.assertFalse(policy.allow_force_operations)
        self.assertEqual(policy.skills.canonical_project_id, "skill-library")
        self.assertEqual(policy.skills.local_root_id, "local-skills")
        self.assertTrue(policy.can_auto_create_skill_drafts)
        self.assertTrue(policy.can_auto_install_active_revisions)
        self.assertTrue(policy.can_invoke_skills_implicitly)
        self.assertTrue(policy.can_use_reviewed_skill_scripts)
        self.assertTrue(policy.skills.require_approval_before_activation)

    def test_policy_rejects_safety_invariant_breaks_even_when_inactive(self) -> None:
        for field, invalid_value in (
            ("pushBeforeReviewApproval", True),
            ("requireApprovalBeforeIntegration", False),
            ("allowForceOperations", True),
        ):
            with self.subTest(field=field):
                policy = inactive_policy()
                git = policy["git"]
                assert isinstance(git, dict)
                git[field] = invalid_value

                self.assertIn("POLICY_SAFETY_INVARIANT", policy_codes(policy))

    def test_policy_rejects_unknown_fields_and_non_boolean_authorizations(self) -> None:
        unknown = inactive_policy()
        unknown["unexpected"] = True
        self.assertIn("POLICY_ROOT_FIELDS", policy_codes(unknown))

        non_boolean = inactive_policy()
        git = non_boolean["git"]
        assert isinstance(git, dict)
        git["fetchRegisteredRepositories"] = 1
        self.assertIn("POLICY_AUTHORIZATION", policy_codes(non_boolean))

    def test_skill_policy_is_exact_typed_and_uses_fixed_roots(self) -> None:
        unknown = inactive_policy()
        skills = unknown["skills"]
        assert isinstance(skills, dict)
        skills["unexpected"] = False
        self.assertIn("POLICY_SKILL_FIELDS", policy_codes(unknown))

        for field in (
            "autoCreateDraftsFromExplicitRequests",
            "autoInstallActiveRevisions",
            "allowImplicitInvocation",
            "requireApprovalBeforeActivation",
            "allowReviewedScripts",
        ):
            with self.subTest(field=field):
                wrong_type = inactive_policy()
                skill_values = wrong_type["skills"]
                assert isinstance(skill_values, dict)
                skill_values[field] = 1
                self.assertIn("POLICY_AUTHORIZATION", policy_codes(wrong_type))

        wrong_project = inactive_policy()
        skill_values = wrong_project["skills"]
        assert isinstance(skill_values, dict)
        skill_values["canonicalProjectId"] = "another-library"
        self.assertIn("POLICY_SKILL_IDENTITY", policy_codes(wrong_project))

        wrong_root = inactive_policy()
        skill_values = wrong_root["skills"]
        assert isinstance(skill_values, dict)
        skill_values["localRootId"] = "another-root"
        self.assertIn("POLICY_SKILL_IDENTITY", policy_codes(wrong_root))

        relaxed_approval = inactive_policy()
        skill_values = relaxed_approval["skills"]
        assert isinstance(skill_values, dict)
        skill_values["requireApprovalBeforeActivation"] = False
        self.assertIn("POLICY_SAFETY_INVARIANT", policy_codes(relaxed_approval))

    def test_load_policy_redacts_invalid_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "WORKSPACE_POLICY.json"
            path.write_text('{"secret-like-value":', encoding="utf-8")

            with self.assertRaises(PolicyError) as raised:
                load_policy(path)

        self.assertEqual(raised.exception.issues[0].code, "POLICY_JSON")
        self.assertNotIn("secret-like-value", str(raised.exception))

    def test_load_policy_rejects_nested_duplicate_skill_permission(self) -> None:
        original = json.dumps(inactive_policy())
        field = '"allowImplicitInvocation": false'
        rejected = "private duplicate permission"
        duplicate = original.replace(
            field,
            field + f', "allowImplicitInvocation": "{rejected}"',
            1,
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "WORKSPACE_POLICY.json"
            path.write_text(duplicate, encoding="utf-8")
            with self.assertRaises(PolicyError) as raised:
                load_policy(path)

            self.assertEqual(
                {issue.code for issue in raised.exception.issues},
                {"POLICY_JSON"},
            )
            for issue in raised.exception.issues:
                self.assertNotIn(str(Path(temporary)), issue.path)
                self.assertNotIn(rejected, issue.message)


class MachineConfigTests(unittest.TestCase):
    def test_explicit_machine_config_path_has_precedence(self) -> None:
        explicit = Path("C:/machine/explicit.json")
        discovered = locate_machine_config(
            explicit,
            {"AGENTIC_FOLDERS_MACHINE_CONFIG": "C:/machine/environment.json"},
            Path("C:/machine/host.json"),
        )

        self.assertEqual(discovered, explicit)

    def test_environment_machine_config_path_has_second_precedence(self) -> None:
        environment = Path("C:/machine/environment.json")
        discovered = locate_machine_config(
            None,
            {"AGENTIC_FOLDERS_MACHINE_CONFIG": str(environment)},
            Path("C:/machine/host.json"),
        )

        self.assertEqual(discovered, environment)

    def test_verified_host_machine_config_path_has_third_precedence(self) -> None:
        host_path = Path("C:/machine/host.json")

        self.assertEqual(locate_machine_config(None, {}, host_path), host_path)

    def test_machine_config_is_never_inferred_from_home(self) -> None:
        with self.assertRaises(PolicyError) as raised:
            locate_machine_config(None, {}, None)

        self.assertEqual(raised.exception.issues[0].code, "MACHINE_CONFIG_MISSING")

    def test_missing_machine_config_file_is_reported_without_guessing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "machine.json"
            with self.assertRaises(PolicyError) as raised:
                load_machine_config(missing)

        self.assertEqual(raised.exception.issues[0].code, "MACHINE_CONFIG_MISSING")

    def test_machine_loader_rejects_nested_duplicate_root_id(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            original = json.dumps(machine_data(root))
            field = f'"local-skills": "{str(root / "local-skills").replace(chr(92), chr(92) * 2)}"'
            rejected = "private duplicate machine root"
            duplicate = original.replace(
                field,
                field + f', "local-skills": "{rejected}"',
                1,
            )
            path = root / "machine.json"
            path.write_text(duplicate, encoding="utf-8")
            with self.assertRaises(PolicyError) as raised:
                load_machine_config(path)

            self.assertEqual(
                {issue.code for issue in raised.exception.issues},
                {"MACHINE_CONFIG_JSON"},
            )
            for issue in raised.exception.issues:
                self.assertNotIn(str(root), issue.path)
                self.assertNotIn(rejected, issue.message)

    def test_machine_config_rejects_relative_root_paths(self) -> None:
        data = machine_data(Path(tempfile.gettempdir()).resolve())
        roots = data["roots"]
        assert isinstance(roots, dict)
        roots["local-clones"] = "relative/clones"

        self.assertIn("MACHINE_ROOT_PATH", machine_codes(data))

    def test_machine_config_rejects_equal_sync_and_clone_roots(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            data = machine_data(Path(temporary))
            roots = data["roots"]
            assert isinstance(roots, dict)
            roots["local-clones"] = roots["sync-projects"]

            self.assertIn("MACHINE_ROOT_BOUNDARY", machine_codes(data))

    def test_machine_config_rejects_sync_root_nested_under_a_local_root(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            data = machine_data(Path(temporary))
            roots = data["roots"]
            assert isinstance(roots, dict)
            local_root = Path(str(roots["local-clones"]))
            roots["sync-projects"] = str(local_root / "synchronized")

            self.assertIn("MACHINE_ROOT_BOUNDARY", machine_codes(data))

    def test_machine_config_rejects_each_local_root_nested_under_sync_root(self) -> None:
        for root_id in (
            "local-clones",
            "local-tasks",
            "local-runtime",
            "local-skills",
        ):
            with self.subTest(root_id=root_id), tempfile.TemporaryDirectory() as temporary:
                data = machine_data(Path(temporary))
                roots = data["roots"]
                assert isinstance(roots, dict)
                sync_root = Path(str(roots["sync-projects"]))
                roots[root_id] = str(sync_root / root_id)

                self.assertIn("MACHINE_ROOT_BOUNDARY", machine_codes(data))

    def test_machine_config_rejects_unknown_or_missing_root_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            data = machine_data(Path(temporary))
            roots = data["roots"]
            assert isinstance(roots, dict)
            del roots["local-runtime"]
            roots["unexpected-root"] = str(Path(temporary) / "unexpected")

            self.assertIn("MACHINE_ROOT_FIELDS", machine_codes(data))

    def test_machine_config_requires_all_four_local_roots_to_be_distinct(self) -> None:
        local_root_ids = (
            "local-clones",
            "local-tasks",
            "local-runtime",
            "local-skills",
        )
        for left_index, left in enumerate(local_root_ids):
            for right in local_root_ids[left_index + 1 :]:
                with self.subTest(left=left, right=right), tempfile.TemporaryDirectory() as temporary:
                    data = machine_data(Path(temporary))
                    roots = data["roots"]
                    assert isinstance(roots, dict)
                    roots[right] = roots[left]
                    self.assertIn("MACHINE_ROOT_DISTINCT", machine_codes(data))

    def test_resolve_root_rejects_missing_root_id(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            config = parse_machine_data(machine_data(Path(temporary)))

            with self.assertRaises(PolicyError) as raised:
                resolve_root(config, "missing-root")

        self.assertEqual(raised.exception.issues[0].code, "MACHINE_ROOT_NOT_FOUND")

    def test_two_computers_resolve_one_registry_project_to_independent_local_paths(self) -> None:
        registry = parse_registry_data(registry_data())
        project = registry.by_id("sample-app")
        assert project.local_directory is not None
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first_data = machine_data(root / "computer-one")
            second_data = machine_data(root / "computer-one")
            second_roots = second_data["roots"]
            assert isinstance(second_roots, dict)
            second_roots["local-clones"] = str(root / "computer-two" / "local-clones")
            second_roots["local-tasks"] = str(root / "computer-two" / "local-tasks")
            second_roots["local-runtime"] = str(root / "computer-two" / "local-runtime")
            second_roots["local-skills"] = str(root / "computer-two" / "local-skills")
            first = parse_machine_data(first_data)
            second = parse_machine_data(second_data)

            self.assertEqual(
                resolve_root(first, "sync-projects"),
                resolve_root(second, "sync-projects"),
            )
            first_project = resolve_root(first, "local-clones") / project.local_directory
            second_project = resolve_root(second, "local-clones") / project.local_directory
            self.assertNotEqual(first_project, second_project)
            self.assertEqual(first_project.name, second_project.name)
            for local_root_id in (
                "local-clones",
                "local-tasks",
                "local-runtime",
                "local-skills",
            ):
                self.assertNotEqual(
                    resolve_root(first, local_root_id),
                    resolve_root(second, local_root_id),
                )


def policy_codes(data: object) -> set[str]:
    return {issue.code for issue in validate_policy_data(data)}


def machine_codes(data: object) -> set[str]:
    return {issue.code for issue in validate_machine_data(data)}


if __name__ == "__main__":
    unittest.main()
