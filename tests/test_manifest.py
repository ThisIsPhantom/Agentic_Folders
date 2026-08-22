from __future__ import annotations

import copy
from datetime import date, datetime, timezone
import hashlib
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from agentic_folders.policy import parse_machine_data, parse_policy_data
from agentic_folders.registry import parse_registry_data
from agentic_folders.skills import (
    SkillLibraryError,
    fingerprint_skill_revision,
    parse_managed_skill_marker_data,
    parse_skill_metadata_data,
    validate_skill_revision,
)
from agentic_folders.tasks import CheckRecord, ReviewEvidence, load_task_state
from validator.manifest import validate_manifest_data, validate_manifest_file

from tests.test_registry_v2 import valid_v2_registry


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "templates" / "registry" / "workspaces.example.json"
V2_EXAMPLE = ROOT / "templates" / "registry" / "workspaces-v2.example.json"
SCHEMA = ROOT / "templates" / "registry" / "workspaces.schema.json"
POLICY = ROOT / "templates" / "root" / "WORKSPACE_POLICY.json"
POLICY_SCHEMA = ROOT / "templates" / "root" / "WORKSPACE_POLICY.schema.json"
MACHINE_EXAMPLE = ROOT / "templates" / "local" / "machine.example.json"
MACHINE_SCHEMA = ROOT / "templates" / "local" / "machine.schema.json"
TASK_EXAMPLE = ROOT / "templates" / "local" / "task-state.example.json"
TASK_SCHEMA = ROOT / "templates" / "local" / "task-state.schema.json"
MANAGED_SKILL_EXAMPLE = ROOT / "templates" / "local" / "managed-skill.example.json"
MANAGED_SKILL_SCHEMA = ROOT / "templates" / "local" / "managed-skill.schema.json"
SKILL_EXAMPLE = ROOT / "templates" / "skills" / "skill.example.json"
SKILL_SCHEMA = ROOT / "templates" / "skills" / "skill.schema.json"
REVISION_TEMPLATE = ROOT / "templates" / "skills" / "revision"

V1_EXAMPLE_SHA256 = "19721b42fddd68d01afb990850577661088133f13c48e7e9f219784ef09cf897"
PLACEHOLDER = re.compile(r"<([A-Z][A-Z0-9_]*)>")
TEMPLATE_VARIABLE_SECTION = re.compile(
    r"(?ms)^## Template variables\n(?P<section>.*?)(?=^## |\Z)"
)


def valid_manifest() -> dict[str, object]:
    return {
        "version": 1,
        "projects": [
            {
                "id": "sample-app",
                "kind": "code",
                "repository": "git.example.invalid/example-labs/sample-app",
                "cloneUrl": "https://git.example.invalid/example-labs/sample-app.git",
                "localDirectory": "sample-app",
                "aliases": ["sample app", "demo application"],
                "workspaceContext": "project-registry/projects/sample-app/CONTEXT.md",
                "domainContexts": ["domains/example-labs/CONTEXT.md"],
                "archivePath": None,
            },
            {
                "id": "field-notes",
                "kind": "non-code",
                "syncedPath": "projects/field-notes",
                "aliases": ["field notes", "trip notes"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "archivePath": None,
            },
        ],
    }


def finding_codes(data: object) -> set[str]:
    return {finding.code for finding in validate_manifest_data(data)}


class ManifestValidationTests(unittest.TestCase):
    def test_accepts_valid_manifest(self) -> None:
        self.assertEqual(validate_manifest_data(valid_manifest()), [])

    def test_accepts_valid_v2_registry(self) -> None:
        self.assertEqual(validate_manifest_data(valid_v2_registry()), [])

    def test_rejects_wrong_version_type(self) -> None:
        manifest = valid_manifest()
        manifest["version"] = "1"
        self.assertIn("MANIFEST_VERSION", finding_codes(manifest))

    def test_preserves_legacy_non_object_root_finding_code(self) -> None:
        findings = validate_manifest_data(["not a manifest"])
        self.assertEqual([finding.code for finding in findings], ["MANIFEST_ROOT_TYPE"])

    def test_rejects_unknown_root_field(self) -> None:
        manifest = valid_manifest()
        manifest["unexpected"] = True
        self.assertIn("MANIFEST_ROOT_FIELDS", finding_codes(manifest))

    def test_rejects_case_insensitive_duplicate_ids(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        project = copy.deepcopy(projects[1])
        assert isinstance(project, dict)
        project["id"] = "SAMPLE-APP"
        projects.append(project)
        self.assertIn("MANIFEST_DUPLICATE_ID", finding_codes(manifest))

    def test_rejects_case_insensitive_duplicate_aliases(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        second = projects[1]
        assert isinstance(second, dict)
        second["aliases"] = ["DEMO APPLICATION", "trip notes"]
        self.assertIn("MANIFEST_DUPLICATE_ALIAS", finding_codes(manifest))

    def test_rejects_slash_equivalent_duplicate_contexts(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        second = projects[1]
        assert isinstance(second, dict)
        second["workspaceContext"] = (
            "project-registry\\projects\\sample-app\\CONTEXT.md"
        )
        self.assertIn("MANIFEST_DUPLICATE_PATH", finding_codes(manifest))

    def test_rejects_non_code_project_with_git_fields(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        second = projects[1]
        assert isinstance(second, dict)
        second.update(
            {
                "repository": "git.example.invalid/example-labs/field-notes",
                "cloneUrl": (
                    "https://git.example.invalid/example-labs/field-notes.git"
                ),
                "localDirectory": "field-notes",
            }
        )
        self.assertIn("MANIFEST_PROJECT_FIELDS", finding_codes(manifest))

    def test_rejects_code_project_without_git_fields(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        del first["repository"]
        del first["cloneUrl"]
        del first["localDirectory"]
        self.assertIn("MANIFEST_PROJECT_FIELDS", finding_codes(manifest))

    def test_rejects_credential_bearing_clone_url(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["cloneUrl"] = (
            "https://example-user:example-password@"
            "git.example.invalid/example-labs/sample-app.git"
        )
        self.assertIn("MANIFEST_CLONE_URL", finding_codes(manifest))

    def test_accepts_clone_urls_with_explicit_valid_ports(self) -> None:
        clone_urls = (
            "https://git.example.invalid:443/example-labs/sample-app.git",
            "ssh://git@git.example.invalid:2222/example-labs/sample-app.git",
        )
        for clone_url in clone_urls:
            with self.subTest(scheme=clone_url.split(":", 1)[0]):
                manifest = valid_manifest()
                projects = manifest["projects"]
                assert isinstance(projects, list)
                first = projects[0]
                assert isinstance(first, dict)
                first["cloneUrl"] = clone_url
                self.assertEqual(validate_manifest_data(manifest), [])

    def test_rejects_clone_url_with_doubled_leading_path_separator(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["cloneUrl"] = (
            "https://git.example.invalid//example-labs/sample-app.git"
        )
        self.assertIn("MANIFEST_CLONE_URL", finding_codes(manifest))

    def test_rejects_mismatched_repository_identity(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["cloneUrl"] = (
            "https://git.example.invalid/example-labs/other-app.git"
        )
        self.assertIn("MANIFEST_REPOSITORY_MISMATCH", finding_codes(manifest))

    def test_rejects_unsafe_local_directory(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["localDirectory"] = "../sample-app"
        self.assertIn("MANIFEST_PATH", finding_codes(manifest))

    def test_rejects_traversal_in_each_context_field(self) -> None:
        for field in ("workspaceContext", "domainContexts"):
            with self.subTest(field=field):
                manifest = valid_manifest()
                projects = manifest["projects"]
                assert isinstance(projects, list)
                first = projects[0]
                assert isinstance(first, dict)
                first[field] = (
                    ["domains/../outside/CONTEXT.md"]
                    if field == "domainContexts"
                    else "project-registry/../outside/CONTEXT.md"
                )
                self.assertIn("MANIFEST_PATH", finding_codes(manifest))

    def test_rejects_archive_path_colliding_with_canonical_path(self) -> None:
        manifest = valid_manifest()
        projects = manifest["projects"]
        assert isinstance(projects, list)
        second = projects[1]
        assert isinstance(second, dict)
        second["archivePath"] = "PROJECTS\\FIELD-NOTES"
        self.assertIn("MANIFEST_DUPLICATE_PATH", finding_codes(manifest))

    def test_file_reports_invalid_json_without_exposing_input(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "workspaces.json"
            path.write_text('{"secret-like-value":', encoding="utf-8")
            findings = validate_manifest_file(path)
        self.assertEqual({finding.code for finding in findings}, {"MANIFEST_JSON"})
        self.assertNotIn("secret-like-value", findings[0].render())

    def test_validator_rejects_nested_duplicate_registry_identity_like_runtime(self) -> None:
        original = json.dumps(valid_v2_registry())
        field = '"repository": "git.example.invalid/example-labs/sample-app"'
        rejected = "private.invalid/rejected/identity"
        duplicate = original.replace(
            field,
            field + f', "repository": "{rejected}"',
            1,
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "workspaces.json"
            path.write_text(duplicate, encoding="utf-8")
            findings = validate_manifest_file(path)

        self.assertEqual({finding.code for finding in findings}, {"MANIFEST_JSON"})
        self.assertNotIn(rejected, findings[0].render())

    def test_file_reports_invalid_utf8_without_exposing_input(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "workspaces.json"
            path.write_bytes(b"{\xff}")
            findings = validate_manifest_file(path)
        self.assertEqual({finding.code for finding in findings}, {"MANIFEST_ENCODING"})
        self.assertNotIn("\\xff", findings[0].render())

    def test_example_manifest_has_zero_semantic_findings(self) -> None:
        self.assertEqual(validate_manifest_file(EXAMPLE), [])


class ManifestSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    def registry_branches(self) -> dict[int, dict[str, object]]:
        branches = {}
        for branch in self.schema["oneOf"]:
            version = branch["properties"]["version"]["const"]
            branches[version] = branch
        return branches

    def test_schema_declares_draft_2020_12_and_exact_v1_v2_roots(self) -> None:
        self.assertEqual(
            self.schema["$schema"],
            "https://json-schema.org/draft/2020-12/schema",
        )
        branches = self.registry_branches()
        self.assertEqual(set(branches), {1, 2})
        for version, branch in branches.items():
            with self.subTest(version=version):
                self.assertEqual(branch["type"], "object")
                self.assertEqual(branch["required"], ["version", "projects"])
                self.assertFalse(branch["additionalProperties"])
                self.assertEqual(set(branch["properties"]), {"version", "projects"})

    def test_schema_pins_version_and_requires_projects(self) -> None:
        for version, branch in self.registry_branches().items():
            with self.subTest(version=version):
                self.assertEqual(branch["properties"]["version"]["const"], version)
                self.assertEqual(branch["properties"]["projects"]["minItems"], 1)

    def test_schema_allows_string_or_null_archive_path(self) -> None:
        for definition in ("v1CodeProject", "v1NonCodeProject", "v2CodeProject", "v2NonCodeProject"):
            with self.subTest(definition=definition):
                project = self.schema["$defs"][definition]
                self.assertEqual(
                    project["properties"]["archivePath"],
                    {"oneOf": [{"$ref": "#/$defs/portablePath"}, {"type": "null"}]},
                )

    def test_schema_has_exact_v1_code_and_non_code_contracts(self) -> None:
        shared = {
            "id",
            "kind",
            "aliases",
            "workspaceContext",
            "domainContexts",
            "archivePath",
        }
        code = self.schema["$defs"]["v1CodeProject"]
        non_code = self.schema["$defs"]["v1NonCodeProject"]
        self.assertFalse(code["additionalProperties"])
        self.assertFalse(non_code["additionalProperties"])
        self.assertEqual(
            set(code["required"]),
            shared | {"repository", "cloneUrl", "localDirectory"},
        )
        self.assertEqual(
            set(non_code["required"]), shared | {"syncedPath"}
        )

    def test_schema_has_exact_v2_runtime_fields_and_enums(self) -> None:
        shared_required = {
            "id",
            "name",
            "kind",
            "aliases",
            "workspaceContext",
            "domainContexts",
            "status",
        }
        shared_optional = {"archivePath", "dependsOn", "relatedTo"}
        code = self.schema["$defs"]["v2CodeProject"]
        non_code = self.schema["$defs"]["v2NonCodeProject"]
        self.assertFalse(code["additionalProperties"])
        self.assertFalse(non_code["additionalProperties"])
        self.assertEqual(
            set(code["properties"]),
            shared_required
            | shared_optional
            | {"repository", "cloneUrl", "localDirectory", "defaultBranch", "integrationMode"},
        )
        self.assertEqual(
            set(non_code["properties"]),
            shared_required | shared_optional | {"syncedPath"},
        )
        self.assertEqual(code["properties"]["kind"], {"const": "code"})
        self.assertEqual(non_code["properties"]["kind"], {"const": "non-code"})
        self.assertEqual(
            code["properties"]["status"]["enum"],
            ["active", "paused", "archived", "local-only"],
        )
        self.assertEqual(
            non_code["properties"]["status"]["enum"],
            ["active", "paused", "archived"],
        )
        self.assertEqual(
            code["properties"]["integrationMode"]["enum"],
            ["pull_request", "direct_merge"],
        )
        self.assertEqual(
            set(code["required"]),
            shared_required | {"localDirectory", "defaultBranch", "integrationMode"},
        )
        self.assertEqual(set(non_code["required"]), shared_required | {"syncedPath"})

    def test_v1_example_is_byte_preserved_and_v2_example_is_exact_runtime_input(self) -> None:
        self.assertEqual(hashlib.sha256(EXAMPLE.read_bytes()).hexdigest(), V1_EXAMPLE_SHA256)
        self.assertEqual(validate_manifest_file(EXAMPLE), [])
        v2_data = json.loads(V2_EXAMPLE.read_text(encoding="utf-8"))
        parsed = parse_registry_data(v2_data, V2_EXAMPLE.as_posix())
        self.assertEqual(parsed.source_version, 2)
        self.assertEqual(
            [project.id for project in parsed.projects],
            [
                "sample-app",
                "shared-api",
                "field-notes",
                "travel-notes",
                "pocket-tool",
                "skill-library",
            ],
        )
        sample = parsed.by_id("sample-app")
        self.assertEqual(sample.depends_on, ("shared-api",))
        self.assertEqual(sample.related_to, ("field-notes",))
        pocket = parsed.by_id("pocket-tool")
        self.assertEqual(pocket.status.value, "local-only")
        self.assertIsNone(pocket.repository)
        self.assertIsNone(pocket.clone_url)
        skill_projects = [project for project in parsed.projects if project.id == "skill-library"]
        self.assertEqual(len(skill_projects), 1)
        self.assertEqual(skill_projects[0].kind.value, "non-code")
        self.assertEqual(skill_projects[0].synced_path, "projects/skill-library")
        self.assertNotIn("skills", v2_data)
        self.assertFalse(any(project.id.endswith("-skill") for project in parsed.projects))


class PolicyAndLocalTemplateParityTests(unittest.TestCase):
    def load_json(self, path: Path) -> dict[str, object]:
        value = json.loads(path.read_text(encoding="utf-8"))
        self.assertIsInstance(value, dict)
        return value

    def test_public_policy_is_exact_inactive_and_conservative(self) -> None:
        data = self.load_json(POLICY)
        parsed = parse_policy_data(data, POLICY.as_posix())
        self.assertFalse(parsed.active)
        self.assertEqual(set(data), {"version", "active", "projectCreation", "git", "skills"})
        project_creation = data["projectCreation"]
        git = data["git"]
        skills = data["skills"]
        assert isinstance(project_creation, dict)
        assert isinstance(git, dict)
        assert isinstance(skills, dict)
        self.assertFalse(project_creation["autoCreateInsideApprovedRoots"])
        for field in (
            "readRegisteredRemotes",
            "fetchRegisteredRepositories",
            "cloneRegisteredRepositories",
            "createLocalTaskBranches",
            "createLocalTaskWorktrees",
            "commitLocalTaskBranches",
            "deleteRemoteTaskBranchAfterIntegration",
        ):
            with self.subTest(field=field):
                self.assertFalse(git[field])
        for field in (
            "autoCreateDraftsFromExplicitRequests",
            "autoInstallActiveRevisions",
            "allowImplicitInvocation",
            "allowReviewedScripts",
        ):
            with self.subTest(field=field):
                self.assertFalse(skills[field])
        self.assertFalse(git["pushBeforeReviewApproval"])
        self.assertTrue(git["requireApprovalBeforeIntegration"])
        self.assertFalse(git["allowForceOperations"])
        self.assertTrue(skills["requireApprovalBeforeActivation"])
        self.assertEqual(skills["canonicalProjectId"], "skill-library")
        self.assertEqual(skills["localRootId"], "local-skills")

    def test_all_standalone_schemas_are_draft_2020_12_and_strict(self) -> None:
        for path in (
            POLICY_SCHEMA,
            MACHINE_SCHEMA,
            TASK_SCHEMA,
            MANAGED_SKILL_SCHEMA,
            SKILL_SCHEMA,
        ):
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                schema = self.load_json(path)
                self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
                self.assertEqual(schema["type"], "object")
                self.assertFalse(schema["additionalProperties"])

    def test_machine_example_has_exact_five_declared_placeholder_roots(self) -> None:
        data = self.load_json(MACHINE_EXAMPLE)
        roots = data["roots"]
        assert isinstance(roots, dict)
        self.assertEqual(
            set(roots),
            {"sync-projects", "local-clones", "local-tasks", "local-runtime", "local-skills"},
        )
        self.assertEqual(
            set(roots.values()),
            {
                "<SYNC_PROJECTS_ROOT>",
                "<LOCAL_CLONE_ROOT>",
                "<LOCAL_TASK_ROOT>",
                "<LOCAL_RUNTIME_ROOT>",
                "<LOCAL_CODEX_SKILL_ROOT>",
            },
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            substituted = copy.deepcopy(data)
            substituted_roots = substituted["roots"]
            assert isinstance(substituted_roots, dict)
            for root_id in substituted_roots:
                substituted_roots[root_id] = str(root / root_id)
            parsed = parse_machine_data(substituted)
            self.assertEqual(set(parsed.roots), set(roots))
            self.assertTrue(parsed.roots["local-skills"].is_absolute())
            self.assertNotEqual(parsed.roots["local-skills"], parsed.roots["local-clones"])

    def test_task_binary_hash_schema_requires_lowercase_sha256(self) -> None:
        schema = self.load_json(TASK_SCHEMA)
        definitions = schema["$defs"]
        assert isinstance(definitions, dict)
        sha256 = definitions["sha256"]
        path_hash = definitions["pathHash"]
        assert isinstance(sha256, dict)
        assert isinstance(path_hash, dict)
        properties = path_hash["properties"]
        assert isinstance(properties, dict)
        self.assertEqual(sha256["pattern"], "^[0-9a-f]{64}$")
        self.assertEqual(properties["hash"], {"$ref": "#/$defs/sha256"})

    def test_task_example_uses_exact_runtime_fields_and_rejects_log_extensions(self) -> None:
        data = self.load_json(TASK_EXAMPLE)
        properties = self.load_json(TASK_SCHEMA)["properties"]
        assert isinstance(properties, dict)
        self.assertEqual(set(data), set(properties))
        self.assertNotIn("transcript", properties)
        self.assertNotIn("log", properties)
        with tempfile.TemporaryDirectory() as temporary:
            runtime_root = Path(temporary).resolve() / "runtime"
            task_id = data["taskId"]
            assert isinstance(task_id, str)
            worktree = Path(temporary).resolve() / "tasks" / task_id
            substituted = copy.deepcopy(data)
            substituted["worktreePath"] = str(worktree)
            state_path = runtime_root / "tasks" / task_id / "state.json"
            state_path.parent.mkdir(parents=True)
            state_path.write_text(json.dumps(substituted), encoding="utf-8")
            state = load_task_state(state_path, local_runtime_root=runtime_root)
            self.assertEqual(state.task_id, task_id)
            substituted["transcript"] = "not permitted"
            state_path.write_text(json.dumps(substituted), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_task_state(state_path, local_runtime_root=runtime_root)

    def test_task_schema_matches_absolute_review_and_status_runtime_invariants(self) -> None:
        schema = self.load_json(TASK_SCHEMA)
        properties = schema["properties"]
        definitions = schema["$defs"]
        assert isinstance(properties, dict)
        assert isinstance(definitions, dict)
        self.assertIn("runtime semantic validation remains authoritative", schema["description"])
        self.assertEqual(
            properties["worktreePath"]["$ref"], "#/$defs/nullableAbsolutePath"
        )
        self.assertIn("<LOCAL_TASK_WORKTREE>", properties["worktreePath"]["description"])
        absolute = definitions["absolutePath"]
        patterns = [branch["pattern"] for branch in absolute["oneOf"]]
        for value in (
            "C:\\",
            r"C:\tasks\sample",
            r"\\server\share",
            r"\\server\share\sample",
            "/",
            "/var/tmp/sample",
        ):
            with self.subTest(absolute=value):
                self.assertTrue(any(re.fullmatch(pattern, value) for pattern in patterns))
        for value in ("relative/task", "C:relative", r"\relative"):
            with self.subTest(relative=value):
                self.assertFalse(any(re.fullmatch(pattern, value) for pattern in patterns))

        review = definitions["review"]
        review_properties = review["properties"]
        self.assertEqual(review_properties["worktreeClean"], {"const": True})
        self.assertEqual(review_properties["headCommitted"], {"const": True})
        self.assertEqual(review_properties["changedFiles"]["minItems"], 1)
        self.assertEqual(review_properties["checks"]["minItems"], 1)
        self.assertEqual(review_properties["remoteActions"]["maxItems"], 0)

        conditionals = {
            branch["if"]["properties"]["status"].get("const", "normal"):
            branch["then"]
            for branch in schema["allOf"]
        }
        self.assertEqual(
            conditionals["AWAITING_APPROVAL"]["properties"]["review"],
            {"$ref": "#/$defs/review"},
        )
        self.assertEqual(
            conditionals["AWAITING_APPROVAL"]["properties"]["remoteActions"],
            {"type": "array", "maxItems": 0},
        )
        self.assertEqual(
            conditionals["INTEGRATING"]["required"], ["review", "approval"]
        )
        self.assertEqual(
            conditionals["INTEGRATING"]["properties"],
            {
                "review": {"$ref": "#/$defs/review"},
                "approval": {"$ref": "#/$defs/approval"},
            },
        )
        self.assertEqual(
            conditionals["normal"]["properties"],
            {"recoveryTarget": {"type": "null"}, "recoveryReason": {"type": "null"}},
        )

    def test_representative_task_schema_constraints_match_runtime_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            runtime_root = root / "runtime"
            task_id = "20260822-01234567"
            state_path = runtime_root / "tasks" / task_id / "state.json"
            state_path.parent.mkdir(parents=True)
            reviewed_at = datetime(2026, 8, 22, 12, 0, tzinfo=timezone.utc)
            review = ReviewEvidence(
                repository="git.example.invalid/example-labs/sample-app",
                task_id=task_id,
                task_branch=f"codex/{task_id}-update-routing",
                reviewed_at=reviewed_at,
                worktree_clean=True,
                head_committed=True,
                basis_sha="a" * 40,
                head_sha="b" * 40,
                tree_sha="c" * 40,
                changed_files=(("README.md", "100644"),),
                stable_patch_id="d" * 40,
                binary_hashes=(),
                checks=(CheckRecord("unit", "passed"),),
                remote_actions=(),
            )
            review_data = {
                "repository": review.repository,
                "taskId": review.task_id,
                "taskBranch": review.task_branch,
                "reviewedAt": review.reviewed_at.isoformat(),
                "worktreeClean": review.worktree_clean,
                "headCommitted": review.head_committed,
                "basisSha": review.basis_sha,
                "headSha": review.head_sha,
                "treeSha": review.tree_sha,
                "changedFiles": [{"path": "README.md", "mode": "100644"}],
                "stablePatchId": review.stable_patch_id,
                "binaryHashes": [],
                "checks": [{"name": "unit", "outcome": "passed"}],
                "remoteActions": [],
                "fingerprint": review.fingerprint,
            }
            valid = {
                "version": 1,
                "taskId": task_id,
                "projectId": "sample-app",
                "projectKind": "code",
                "status": "AWAITING_APPROVAL",
                "repository": review.repository,
                "defaultBranch": "main",
                "integrationMode": "pull_request",
                "taskBranch": review.task_branch,
                "worktreePath": str(root / "tasks" / task_id),
                "basisRef": "origin/main",
                "basisSha": review.basis_sha,
                "headSha": review.head_sha,
                "treeSha": review.tree_sha,
                "changedPaths": ["README.md"],
                "fileModes": [{"path": "README.md", "mode": "100644"}],
                "stablePatchId": review.stable_patch_id,
                "binaryHashes": [],
                "checks": [{"name": "unit", "outcome": "passed"}],
                "review": review_data,
                "staleReview": None,
                "approval": None,
                "remoteActions": [],
                "recoveryTarget": None,
                "recoveryReason": None,
            }
            state_path.write_text(json.dumps(valid), encoding="utf-8")
            self.assertEqual(
                load_task_state(state_path, local_runtime_root=runtime_root).status.value,
                "AWAITING_APPROVAL",
            )

            invalid_cases: list[tuple[str, dict[str, object]]] = []
            relative = copy.deepcopy(valid)
            relative["worktreePath"] = "relative/task"
            invalid_cases.append(("relative-worktree", relative))
            for field, value in (
                ("worktreeClean", False),
                ("headCommitted", False),
                ("changedFiles", []),
                ("checks", []),
                ("remoteActions", ["push"]),
            ):
                changed = copy.deepcopy(valid)
                changed_review = changed["review"]
                assert isinstance(changed_review, dict)
                changed_review[field] = value
                invalid_cases.append((field, changed))
            missing_review = copy.deepcopy(valid)
            missing_review["review"] = None
            invalid_cases.append(("awaiting-review", missing_review))
            integrating = copy.deepcopy(valid)
            integrating["status"] = "INTEGRATING"
            invalid_cases.append(("integrating-approval", integrating))
            normal_recovery = json.loads(TASK_EXAMPLE.read_text(encoding="utf-8"))
            normal_recovery["worktreePath"] = str(root / "tasks" / task_id)
            normal_recovery["recoveryTarget"] = "WORKING"
            normal_recovery["recoveryReason"] = "not a side state"
            invalid_cases.append(("normal-recovery", normal_recovery))

            for label, invalid in invalid_cases:
                with self.subTest(label=label):
                    state_path.write_text(json.dumps(invalid), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_task_state(state_path, local_runtime_root=runtime_root)

    def test_managed_skill_example_matches_exact_runtime_marker(self) -> None:
        data = self.load_json(MANAGED_SKILL_EXAMPLE)
        properties = self.load_json(MANAGED_SKILL_SCHEMA)["properties"]
        assert isinstance(properties, dict)
        expected = {
            "version",
            "manager",
            "skillId",
            "canonicalRevision",
            "treeDigest",
            "previousManagedDigest",
        }
        self.assertEqual(set(data), expected)
        self.assertEqual(set(properties), expected)
        self.assertNotIn("transcript", properties)
        self.assertNotIn("log", properties)
        substituted = copy.deepcopy(data)
        substituted["canonicalRevision"] = "20260822-0123456789ab"
        substituted["treeDigest"] = "0" * 64
        marker = parse_managed_skill_marker_data(substituted)
        self.assertEqual(marker.manager, "agentic-folders")
        extended = dict(substituted, log="not permitted")
        with self.assertRaises(SkillLibraryError):
            parse_managed_skill_marker_data(extended)

    def test_skill_metadata_example_matches_exact_runtime_parser(self) -> None:
        data = self.load_json(SKILL_EXAMPLE)
        metadata = parse_skill_metadata_data(data, "skill.json")
        self.assertEqual(metadata.status.value, "draft")
        self.assertIsNone(metadata.active_revision)
        self.assertIsNotNone(metadata.review_revision)
        self.assertFalse(metadata.allow_reviewed_scripts)
        properties = self.load_json(SKILL_SCHEMA)["properties"]
        assert isinstance(properties, dict)
        self.assertEqual(set(data), set(properties))
        self.assertEqual(
            properties["status"]["enum"], ["draft", "active", "retired"]
        )
        self.assertEqual(
            properties["invocationMode"]["enum"], ["automatic", "explicit-only"]
        )

    def test_skill_schema_display_name_and_gregorian_revision_patterns_match_runtime(self) -> None:
        skill_schema = self.load_json(SKILL_SCHEMA)
        managed_schema = self.load_json(MANAGED_SKILL_SCHEMA)
        display = skill_schema["properties"]["displayName"]
        self.assertEqual((display["minLength"], display["maxLength"]), (1, 128))
        display_pattern = re.compile(display["pattern"])
        for value in ("Example Skill", "Évidence Review"):
            with self.subTest(valid_display=value):
                self.assertIsNotNone(display_pattern.fullmatch(value))
        for value in (" Example", "Example ", "Bad\x00Name", "Bad\x7fName"):
            with self.subTest(invalid_display=repr(value)):
                self.assertIsNone(display_pattern.fullmatch(value))
                invalid = self.load_json(SKILL_EXAMPLE)
                invalid["displayName"] = value
                with self.assertRaises(SkillLibraryError):
                    parse_skill_metadata_data(invalid, "skill.json")

        skill_revision_pattern = skill_schema["$defs"]["revisionId"]["pattern"]
        managed_revision_pattern = managed_schema["$defs"]["revisionId"]["pattern"]
        self.assertEqual(skill_revision_pattern, managed_revision_pattern)
        cases = {
            "20260229-0123456789ab": False,
            "20260230-0123456789ab": False,
            "20251301-0123456789ab": False,
            "20000229-0123456789ab": True,
            "21000229-0123456789ab": False,
        }
        for revision_id, accepted in cases.items():
            with self.subTest(revision_id=revision_id):
                self.assertEqual(
                    re.fullmatch(skill_revision_pattern, revision_id) is not None,
                    accepted,
                )
                metadata = self.load_json(SKILL_EXAMPLE)
                metadata["reviewRevision"] = revision_id
                if accepted:
                    self.assertEqual(
                        parse_skill_metadata_data(metadata, "skill.json").review_revision,
                        revision_id,
                    )
                else:
                    with self.assertRaises(SkillLibraryError):
                        parse_skill_metadata_data(metadata, "skill.json")

    def test_json_example_placeholders_are_declared_once_in_paired_schema_descriptions(self) -> None:
        pairs = (
            (MACHINE_EXAMPLE, MACHINE_SCHEMA),
            (TASK_EXAMPLE, TASK_SCHEMA),
            (MANAGED_SKILL_EXAMPLE, MANAGED_SKILL_SCHEMA),
            (POLICY, POLICY_SCHEMA),
            (SKILL_EXAMPLE, SKILL_SCHEMA),
        )

        def strings(value: object) -> list[str]:
            if isinstance(value, str):
                return [value]
            if isinstance(value, list):
                return [item for child in value for item in strings(child)]
            if isinstance(value, dict):
                return [item for child in value.values() for item in strings(child)]
            return []

        def descriptions(value: object) -> list[str]:
            if isinstance(value, list):
                return [item for child in value for item in descriptions(child)]
            if isinstance(value, dict):
                found = [value["description"]] if isinstance(value.get("description"), str) else []
                return found + [
                    item
                    for key, child in value.items()
                    if key != "description"
                    for item in descriptions(child)
                ]
            return []

        for example_path, schema_path in pairs:
            with self.subTest(example=example_path.relative_to(ROOT).as_posix()):
                example = self.load_json(example_path)
                schema = self.load_json(schema_path)
                used = PLACEHOLDER.findall("\n".join(strings(example)))
                declared = PLACEHOLDER.findall("\n".join(descriptions(schema)))
                self.assertEqual(sorted(used), sorted(declared))
                self.assertTrue(all(used.count(name) == 1 for name in set(used)))
                self.assertTrue(all(declared.count(name) == 1 for name in set(declared)))

    def test_revision_templates_form_a_valid_content_derived_native_revision(self) -> None:
        replacements = {
            "<SKILL_ID>": "source-checking",
            "<SKILL_DESCRIPTION>": "Check source evidence when a reusable answer needs traceable support.",
            "<SOURCE_URL>": "https://example.invalid/reference",
            "<DATE>": "2026-08-22",
            "<SUPPORTED_STATEMENT>": "Defines the fictional source-checking workflow.",
        }
        with tempfile.TemporaryDirectory() as temporary:
            revisions = Path(temporary) / "revisions"
            source = revisions / "candidate"
            shutil.copytree(REVISION_TEMPLATE, source)
            for path in source.rglob("*"):
                if not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8")
                variable_section = TEMPLATE_VARIABLE_SECTION.search(text)
                if variable_section is not None:
                    text = text[: variable_section.start()] + text[variable_section.end() :]
                for old, new in replacements.items():
                    text = text.replace(old, new)
                path.write_text(text, encoding="utf-8", newline="\n")
            fingerprint = fingerprint_skill_revision(
                source, revision_date=date(2026, 8, 22)
            )
            canonical = revisions / fingerprint.revision_id
            source.rename(canonical)
            self.assertEqual(
                validate_skill_revision(
                    canonical,
                    skill_id="source-checking",
                    revision_id=fingerprint.revision_id,
                ),
                (),
            )


if __name__ == "__main__":
    unittest.main()
