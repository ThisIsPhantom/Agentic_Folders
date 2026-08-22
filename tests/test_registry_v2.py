from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

from agentic_folders import registry as registry_module
import agentic_folders.locks as locks_module
from agentic_folders.models import IntegrationMode, ProjectStatus
from agentic_folders.registry import (
    Registry,
    RegistryError,
    load_registry,
    parse_registry_data,
    validate_registry_data,
)


def valid_v1_registry() -> dict[str, object]:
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
            }
        ],
    }


def valid_v2_registry() -> dict[str, object]:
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
                "aliases": ["field notes"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "status": "active",
                "archivePath": None,
                "syncedPath": "projects/field-notes",
            },
        ],
    }


def registry_codes(data: object) -> set[str]:
    return {issue.code for issue in validate_registry_data(data)}


class RegistryResolutionTests(unittest.TestCase):
    def test_exact_resolution_accepts_id_prefix_name_alias_and_repository(self) -> None:
        registry = parse_registry_data(valid_v2_registry())

        self.assertEqual(registry_module.resolve_exact(registry, "project:sample-app").id, "sample-app")
        self.assertEqual(registry_module.resolve_exact(registry, "Sample Application").id, "sample-app")
        self.assertEqual(registry_module.resolve_exact(registry, "demo_application").id, "sample-app")
        self.assertEqual(
            registry_module.resolve_exact(
                registry, "git.example.invalid/example-labs/sample-app"
            ).id,
            "sample-app",
        )

    def test_exact_resolution_never_uses_fuzzy_matching(self) -> None:
        registry = parse_registry_data(valid_v2_registry())

        self.assertIsNone(registry_module.resolve_exact(registry, "sample applic"))

    def test_one_lookup_key_may_not_belong_to_two_projects(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        second = projects[1]
        assert isinstance(second, dict)
        aliases = second["aliases"]
        assert isinstance(aliases, list)
        aliases.append("sample_app")

        self.assertIn("REGISTRY_DUPLICATE_LOOKUP", registry_codes(data))

    def test_non_code_path_uses_longest_component_aware_containment(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        nested = copy.deepcopy(projects[1])
        assert isinstance(nested, dict)
        nested.update(
            {
                "id": "field-notes-drafts",
                "name": "Field Notes Drafts",
                "aliases": ["field drafts"],
                "workspaceContext": "projects/field-notes/drafts/CONTEXT.md",
                "domainContexts": ["domains/personal/drafts/CONTEXT.md"],
                "syncedPath": "projects/field-notes/drafts",
            }
        )
        projects.append(nested)
        registry = parse_registry_data(data)

        with tempfile.TemporaryDirectory() as temporary:
            sync_root = Path(temporary)
            current = sync_root / "projects" / "field-notes" / "drafts" / "today"
            current.mkdir(parents=True)
            sibling = sync_root / "projects" / "field-notes-copy"
            sibling.mkdir(parents=True)

            self.assertEqual(
                registry_module.resolve_non_code_path(
                    registry, sync_root=sync_root, current_path=current
                ).id,
                "field-notes-drafts",
            )
            self.assertIsNone(
                registry_module.resolve_non_code_path(
                    registry, sync_root=sync_root, current_path=sibling
                )
            )

    def test_non_code_path_ignores_code_project_pointer_and_outside_paths(self) -> None:
        registry = parse_registry_data(valid_v2_registry())

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sync_root = root / "sync"
            code_pointer = sync_root / "sample-app"
            outside = root / "outside"
            code_pointer.mkdir(parents=True)
            outside.mkdir()

            self.assertIsNone(
                registry_module.resolve_non_code_path(
                    registry, sync_root=sync_root, current_path=code_pointer
                )
            )
            self.assertIsNone(
                registry_module.resolve_non_code_path(
                    registry, sync_root=sync_root, current_path=outside
                )
            )

    def test_non_code_path_rejects_equal_ambiguous_canonical_paths(self) -> None:
        parsed = parse_registry_data(valid_v2_registry())
        original = parsed.by_id("field-notes")
        duplicate = replace(
            original,
            id="other-notes",
            name="Other Notes",
            aliases=("other notes",),
        )
        registry = Registry(parsed.source_version, parsed.projects + (duplicate,))

        with tempfile.TemporaryDirectory() as temporary:
            sync_root = Path(temporary)
            current = sync_root / "projects" / "field-notes"
            current.mkdir(parents=True)

            with self.assertRaises(RegistryError) as raised:
                registry_module.resolve_non_code_path(
                    registry, sync_root=sync_root, current_path=current
                )

        self.assertEqual(raised.exception.issues[0].code, "AMBIGUOUS_PROJECT")


class RegistryRelationTests(unittest.TestCase):
    def test_rejects_noncanonical_relation_project_ids(self) -> None:
        for field in ("dependsOn", "relatedTo"):
            for value in ("field_notes", "Field-Notes"):
                with self.subTest(field=field, value=value):
                    data = valid_v2_registry()
                    projects = data["projects"]
                    assert isinstance(projects, list)
                    first = projects[0]
                    assert isinstance(first, dict)
                    first[field] = [value]

                    self.assertIn("REGISTRY_RELATION", registry_codes(data))

    def test_rejects_missing_dependency_reference(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["dependsOn"] = ["missing-project"]

        self.assertIn("REGISTRY_RELATION", registry_codes(data))

    def test_rejects_self_dependency(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["dependsOn"] = ["sample-app"]

        self.assertIn("REGISTRY_RELATION", registry_codes(data))

    def test_rejects_multi_project_dependency_cycle(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        first, second = projects
        assert isinstance(first, dict)
        assert isinstance(second, dict)
        first["dependsOn"] = ["field-notes"]
        second["dependsOn"] = ["sample-app"]

        self.assertIn("REGISTRY_DEPENDENCY_CYCLE", registry_codes(data))

    def test_rejects_self_related_project(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        second = projects[1]
        assert isinstance(second, dict)
        second["relatedTo"] = ["field-notes"]

        self.assertIn("REGISTRY_RELATION", registry_codes(data))

    def test_related_project_lookup_is_symmetric(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["relatedTo"] = ["field-notes"]
        registry = parse_registry_data(data)

        self.assertEqual(
            registry_module.project_relation_ids(
                registry, "field-notes", {"sample-app"}
            ),
            ("sample-app",),
        )

    def test_relation_lookup_loads_only_declared_relevant_projects(self) -> None:
        data = valid_v2_registry()
        projects = data["projects"]
        assert isinstance(projects, list)
        first = projects[0]
        assert isinstance(first, dict)
        first["dependsOn"] = ["field-notes"]
        registry = parse_registry_data(data)

        self.assertEqual(
            registry_module.project_relation_ids(
                registry,
                "sample-app",
                {"field-notes", "undeclared-project"},
            ),
            ("field-notes",),
        )
        self.assertEqual(
            registry_module.project_relation_ids(
                registry, "sample-app", {"undeclared-project"}
            ),
            (),
        )


class RegistryMigrationTests(unittest.TestCase):
    def test_v1_migration_candidate_is_additive_and_valid_v2(self) -> None:
        registry = parse_registry_data(valid_v1_registry())

        candidate = registry_module.propose_v2_data(
            registry,
            default_branches={"sample-app": "main"},
        )

        self.assertEqual(candidate["version"], 2)
        self.assertEqual(validate_registry_data(candidate), ())
        projects = candidate["projects"]
        assert isinstance(projects, list)
        project = projects[0]
        assert isinstance(project, dict)
        self.assertEqual(project["id"], "sample-app")
        self.assertEqual(project["name"], "sample-app")
        self.assertEqual(project["aliases"], ["sample app", "demo application"])
        self.assertEqual(project["status"], "active")
        self.assertEqual(project["dependsOn"], [])
        self.assertEqual(project["relatedTo"], [])
        self.assertEqual(project["defaultBranch"], "main")
        self.assertEqual(project["integrationMode"], "pull_request")

    def test_v1_migration_preview_does_not_modify_source_data(self) -> None:
        source = valid_v1_registry()
        original = copy.deepcopy(source)
        registry = parse_registry_data(source)

        registry_module.propose_v2_data(
            registry,
            default_branches={"sample-app": "main"},
            default_integration_mode=IntegrationMode.DIRECT_MERGE,
        )

        self.assertEqual(source, original)

    def test_v1_migration_requires_explicit_default_branch_mapping(self) -> None:
        registry = parse_registry_data(valid_v1_registry())

        with self.assertRaises(RegistryError) as raised:
            registry_module.propose_v2_data(registry, default_branches={})

        self.assertEqual(
            raised.exception.issues[0].code,
            "MIGRATION_DEFAULT_BRANCH_REQUIRED",
        )

    def test_candidate_write_refuses_existing_destination(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "workspaces.json"
            destination = root / "workspaces.v2.json"
            source.write_text(json.dumps(valid_v1_registry()), encoding="utf-8")
            destination.write_text("preserve", encoding="utf-8")

            result = registry_module.write_migration_candidate(
                source,
                destination,
                default_branches={"sample-app": "main"},
            )

            self.assertEqual(result.code, "MIGRATION_DESTINATION_EXISTS")
            self.assertEqual(destination.read_text(encoding="utf-8"), "preserve")

    def test_candidate_write_is_additive_and_preserves_source_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "workspaces.json"
            destination = root / "workspaces.v2.json"
            source.write_text(json.dumps(valid_v1_registry()), encoding="utf-8")
            source_bytes = source.read_bytes()

            result = registry_module.write_migration_candidate(
                source,
                destination,
                default_branches={"sample-app": "main"},
            )

            self.assertEqual(result.status, "completed")
            self.assertEqual(result.code, "MIGRATION_CANDIDATE_WRITTEN")
            self.assertEqual(source.read_bytes(), source_bytes)
            self.assertEqual(load_registry(destination).source_version, 2)

    def test_candidate_write_reports_missing_default_branch_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "workspaces.json"
            destination = root / "workspaces.v2.json"
            source.write_text(json.dumps(valid_v1_registry()), encoding="utf-8")

            result = registry_module.write_migration_candidate(
                source,
                destination,
                default_branches={},
            )

            self.assertEqual(result.code, "MIGRATION_DEFAULT_BRANCH_REQUIRED")
            self.assertFalse(destination.exists())


class RegistryPromotionTests(unittest.TestCase):
    def _write_valid_pair(self, root: Path) -> tuple[Path, Path, bytes, bytes]:
        canonical = root / "workspaces.json"
        candidate = root / "workspaces.v2.json"
        canonical_bytes = json.dumps(valid_v1_registry(), indent=2).encode("utf-8")
        candidate_data = registry_module.propose_v2_data(
            parse_registry_data(valid_v1_registry()),
            default_branches={"sample-app": "main"},
        )
        candidate_bytes = json.dumps(candidate_data, indent=2).encode("utf-8")
        canonical.write_bytes(canonical_bytes)
        candidate.write_bytes(candidate_bytes)
        return canonical, candidate, canonical_bytes, candidate_bytes

    def test_promotion_rejects_invalid_candidate_without_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical = root / "workspaces.json"
            candidate = root / "workspaces.v2.json"
            backups = root / "backups"
            canonical.write_text(json.dumps(valid_v1_registry()), encoding="utf-8")
            candidate.write_text('{"version": 2}', encoding="utf-8")
            canonical_bytes = canonical.read_bytes()
            candidate_bytes = candidate.read_bytes()

            result = registry_module.promote_registry_candidate(
                canonical,
                candidate,
                backups,
                expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
            )

            self.assertEqual(result.code, "MIGRATION_CANDIDATE_INVALID")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertFalse(backups.exists())

    def test_promotion_rejects_canonical_fingerprint_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            backups = root / "backups"

            result = registry_module.promote_registry_candidate(
                canonical,
                candidate,
                backups,
                expected_canonical_sha256="0" * 64,
            )

            self.assertEqual(result.code, "REGISTRY_CHANGED")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertFalse(backups.exists())

    def test_promotion_rejects_sync_conflict_copy_and_preserves_every_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            conflict = root / "workspaces (conflicted copy).json"
            conflict.write_bytes(b"preserve conflict copy")
            backups = root / "backups"

            result = registry_module.promote_registry_candidate(
                canonical,
                candidate,
                backups,
                expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
            )

            self.assertEqual(result.code, "REGISTRY_CHANGED")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertEqual(conflict.read_bytes(), b"preserve conflict copy")
            self.assertFalse(backups.exists())

    def test_promotion_rejects_hostile_local_lock_namespace_without_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            backups = root / "backups"
            lock_temp = root / "lock-temp"
            lock_temp.mkdir()
            with patch(
                "agentic_folders.locks.tempfile.gettempdir",
                return_value=str(lock_temp),
            ):
                lock_directory = locks_module._lock_directory_path()
                lock_directory.mkdir()
                if os.name == "posix":
                    lock_directory.chmod(0o755)
                marker = lock_directory / "preserve.txt"
                marker.write_bytes(b"preserve hostile Registry lock")

                result = registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
                )

            self.assertEqual(result.code, "REGISTRY_PROMOTION_LOCK_FAILED")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertEqual(marker.read_bytes(), b"preserve hostile Registry lock")
            self.assertFalse(backups.exists())

    def test_promotion_revalidates_canonical_as_exact_v1(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, _, candidate_bytes = self._write_valid_pair(root)
            canonical.write_bytes(candidate_bytes)
            canonical_bytes = canonical.read_bytes()
            backups = root / "backups"

            result = registry_module.promote_registry_candidate(
                canonical,
                candidate,
                backups,
                expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
            )

            self.assertEqual(result.code, "MIGRATION_CANONICAL_NOT_V1")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertFalse(backups.exists())

    def test_promotion_rejects_valid_v2_that_replaces_v1_project(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, _ = self._write_valid_pair(root)
            replacement_data = valid_v2_registry()
            replacement_projects = replacement_data["projects"]
            assert isinstance(replacement_projects, list)
            replacement_data["projects"] = [replacement_projects[1]]
            candidate_bytes = json.dumps(replacement_data, indent=2).encode("utf-8")
            candidate.write_bytes(candidate_bytes)
            backups = root / "backups"

            result = registry_module.promote_registry_candidate(
                canonical,
                candidate,
                backups,
                expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
            )

            self.assertEqual(result.code, "MIGRATION_CANDIDATE_MISMATCH")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertFalse(backups.exists())

    def test_promotion_rejects_changed_v1_fields_or_nonconservative_v2_additions(self) -> None:
        mutations = {
            "aliases": lambda project: project.update({"aliases": ["changed alias"]}),
            "archive omitted": lambda project: project.pop("archivePath"),
            "name": lambda project: project.update({"name": "Changed Name"}),
            "status": lambda project: project.update({"status": "paused"}),
            "integration": lambda project: project.update(
                {"integrationMode": "direct_merge"}
            ),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                canonical, candidate, canonical_bytes, _ = self._write_valid_pair(root)
                candidate_data = registry_module.propose_v2_data(
                    parse_registry_data(valid_v1_registry()),
                    default_branches={"sample-app": "main"},
                )
                projects = candidate_data["projects"]
                assert isinstance(projects, list)
                project = projects[0]
                assert isinstance(project, dict)
                mutate(project)
                candidate_bytes = json.dumps(candidate_data, indent=2).encode("utf-8")
                candidate.write_bytes(candidate_bytes)
                backups = root / "backups"

                result = registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
                )

                self.assertEqual(result.code, "MIGRATION_CANDIDATE_MISMATCH")
                self.assertEqual(canonical.read_bytes(), canonical_bytes)
                self.assertEqual(candidate.read_bytes(), candidate_bytes)
                self.assertFalse(backups.exists())

    def test_promotion_rejects_nonempty_relation_additions(self) -> None:
        source_data = valid_v1_registry()
        source_projects = source_data["projects"]
        assert isinstance(source_projects, list)
        source_projects.append(
            {
                "id": "field-notes",
                "kind": "non-code",
                "syncedPath": "projects/field-notes",
                "aliases": ["field notes"],
                "workspaceContext": "projects/field-notes/CONTEXT.md",
                "domainContexts": ["domains/personal/CONTEXT.md"],
                "archivePath": None,
            }
        )
        for field in ("dependsOn", "relatedTo"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                canonical = root / "workspaces.json"
                candidate = root / "workspaces.v2.json"
                canonical_bytes = json.dumps(source_data, indent=2).encode("utf-8")
                candidate_data = registry_module.propose_v2_data(
                    parse_registry_data(source_data),
                    default_branches={"sample-app": "main"},
                )
                candidate_projects = candidate_data["projects"]
                assert isinstance(candidate_projects, list)
                first = candidate_projects[0]
                assert isinstance(first, dict)
                first[field] = ["field-notes"]
                candidate_bytes = json.dumps(candidate_data, indent=2).encode("utf-8")
                canonical.write_bytes(canonical_bytes)
                candidate.write_bytes(candidate_bytes)
                backups = root / "backups"

                result = registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
                )

                self.assertEqual(result.code, "MIGRATION_CANDIDATE_MISMATCH")
                self.assertEqual(canonical.read_bytes(), canonical_bytes)
                self.assertEqual(candidate.read_bytes(), candidate_bytes)
                self.assertFalse(backups.exists())

    def test_canonical_change_before_backup_is_rejected_without_new_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            backups = root / "backups"
            backups.mkdir()
            existing_backup = backups / "existing.bak"
            existing_backup.write_bytes(b"preserve")
            changed_canonical = canonical_bytes + b"\n"
            original_parse = registry_module._parse_registry_bytes
            call_count = 0

            def parse_and_mutate(content: bytes, source: str):
                nonlocal call_count
                parsed = original_parse(content, source)
                call_count += 1
                if call_count == 2:
                    canonical.write_bytes(changed_canonical)
                return parsed

            with patch(
                "agentic_folders.registry._parse_registry_bytes",
                side_effect=parse_and_mutate,
            ):
                result = registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
                )

            self.assertEqual(result.code, "REGISTRY_CHANGED")
            self.assertEqual(canonical.read_bytes(), changed_canonical)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertEqual(list(backups.iterdir()), [existing_backup])
            self.assertEqual(existing_backup.read_bytes(), b"preserve")

    def test_candidate_change_before_backup_is_rejected_without_new_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            backups = root / "backups"
            backups.mkdir()
            existing_backup = backups / "existing.bak"
            existing_backup.write_bytes(b"preserve")
            changed_candidate = candidate_bytes + b"\n"
            original_parse = registry_module._parse_registry_bytes
            call_count = 0

            def parse_and_mutate(content: bytes, source: str):
                nonlocal call_count
                parsed = original_parse(content, source)
                call_count += 1
                if call_count == 2:
                    candidate.write_bytes(changed_candidate)
                return parsed

            with patch(
                "agentic_folders.registry._parse_registry_bytes",
                side_effect=parse_and_mutate,
            ):
                result = registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
                )

            self.assertEqual(result.code, "MIGRATION_CANDIDATE_CHANGED")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertEqual(candidate.read_bytes(), changed_candidate)
            self.assertEqual(list(backups.iterdir()), [existing_backup])
            self.assertEqual(existing_backup.read_bytes(), b"preserve")

    def test_promotion_keeps_timestamped_byte_identical_backup_and_replaces_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            backups = root / "backups"

            with patch("agentic_folders.registry.os.replace", wraps=os.replace) as replace_call:
                result = registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
                )

            backup_files = list(backups.iterdir())
            self.assertEqual(result.status, "completed")
            self.assertEqual(result.code, "MIGRATION_PROMOTED")
            self.assertEqual(replace_call.call_count, 1)
            self.assertEqual(canonical.read_bytes(), candidate_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertEqual(len(backup_files), 1)
            self.assertIn("workspaces.v1.", backup_files[0].name)
            self.assertTrue(backup_files[0].name.endswith(".bak"))
            self.assertEqual(backup_files[0].read_bytes(), canonical_bytes)

    def test_concurrent_promotions_share_one_secure_machine_local_lock(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            backups = root / "backups"
            lock_temp = root / "lock-temp"
            lock_temp.mkdir()
            expected = hashlib.sha256(canonical_bytes).hexdigest()
            first_entered = threading.Event()
            release_first = threading.Event()
            gate = threading.Lock()
            blocked_once = False
            original_parse = registry_module._parse_registry_bytes

            def slow_first_parse(content: bytes, source: str):
                nonlocal blocked_once
                should_block = False
                with gate:
                    if not blocked_once:
                        blocked_once = True
                        should_block = True
                if should_block:
                    first_entered.set()
                    self.assertTrue(release_first.wait(timeout=10))
                return original_parse(content, source)

            def promote():
                return registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=expected,
                )

            with (
                patch(
                    "agentic_folders.locks.tempfile.gettempdir",
                    return_value=str(lock_temp),
                ),
                patch(
                    "agentic_folders.registry._parse_registry_bytes",
                    side_effect=slow_first_parse,
                ),
                ThreadPoolExecutor(max_workers=2) as executor,
            ):
                first = executor.submit(promote)
                self.assertTrue(first_entered.wait(timeout=10))
                second = executor.submit(promote)
                second_result = second.result(timeout=10)
                release_first.set()
                first_result = first.result(timeout=10)

            self.assertEqual(first_result.code, "MIGRATION_PROMOTED")
            self.assertEqual(second_result.code, "REGISTRY_PROMOTION_LOCKED")
            self.assertEqual(canonical.read_bytes(), candidate_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            backup_files = list(backups.iterdir())
            self.assertEqual(len(backup_files), 1)
            self.assertEqual(backup_files[0].read_bytes(), canonical_bytes)

    def test_replace_failure_preserves_canonical_candidate_and_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            canonical, candidate, canonical_bytes, candidate_bytes = self._write_valid_pair(root)
            backups = root / "backups"

            with patch(
                "agentic_folders.registry.os.replace",
                side_effect=OSError("injected replacement failure"),
            ):
                result = registry_module.promote_registry_candidate(
                    canonical,
                    candidate,
                    backups,
                    expected_canonical_sha256=hashlib.sha256(canonical_bytes).hexdigest(),
                )

            backup_files = list(backups.iterdir())
            self.assertEqual(result.code, "MIGRATION_PROMOTION_FAILED")
            self.assertEqual(canonical.read_bytes(), canonical_bytes)
            self.assertEqual(candidate.read_bytes(), candidate_bytes)
            self.assertEqual(len(backup_files), 1)
            self.assertEqual(backup_files[0].read_bytes(), canonical_bytes)


class RegistryV2Tests(unittest.TestCase):
    def test_v1_parses_without_disk_migration(self) -> None:
        source = valid_v1_registry()
        registry = parse_registry_data(source)
        self.assertEqual(registry.source_version, 1)
        self.assertEqual(registry.projects[0].name, registry.projects[0].id)
        self.assertIs(registry.projects[0].status, ProjectStatus.ACTIVE)
        self.assertIsNone(registry.projects[0].default_branch)
        self.assertEqual(registry.projects[0].integration_mode.value, "pull_request")
        self.assertEqual(source, valid_v1_registry())

    def test_v2_parses_exact_code_and_non_code_contracts(self) -> None:
        registry = parse_registry_data(valid_v2_registry())
        self.assertEqual(registry.source_version, 2)
        self.assertEqual(registry.by_id("sample-app").default_branch, "main")
        self.assertEqual(registry.by_id("field-notes").synced_path, "projects/field-notes")

    def test_rejects_unknown_v2_root_field(self) -> None:
        registry = valid_v2_registry()
        registry["unexpected"] = True
        self.assertIn("REGISTRY_ROOT_FIELDS", registry_codes(registry))

    def test_rejects_unknown_v2_project_field(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[0]
        assert isinstance(project, dict)
        project["unexpected"] = True
        self.assertIn("REGISTRY_PROJECT_FIELDS", registry_codes(registry))

    def test_rejects_v2_name_alias_lookup_collision(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[1]
        assert isinstance(project, dict)
        project["name"] = "sample app"
        self.assertIn("REGISTRY_DUPLICATE_LOOKUP_KEY", registry_codes(registry))

    def test_rejects_v2_stable_ids_outside_lowercase_kebab_case(self) -> None:
        for project_id in ("team/app", "team@prod"):
            with self.subTest(project_id=project_id):
                registry = valid_v2_registry()
                projects = registry["projects"]
                assert isinstance(projects, list)
                project = projects[0]
                assert isinstance(project, dict)
                project["id"] = project_id
                self.assertIn("REGISTRY_PROJECT_ID", registry_codes(registry))

    def test_rejects_v2_aliases_without_lookup_content(self) -> None:
        for alias in ("___", "..."):
            with self.subTest(alias=alias):
                registry = valid_v2_registry()
                projects = registry["projects"]
                assert isinstance(projects, list)
                project = projects[0]
                assert isinstance(project, dict)
                project["aliases"] = [alias]
                self.assertIn("REGISTRY_ALIAS", registry_codes(registry))

    def test_rejects_code_fields_on_non_code_project(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[1]
        assert isinstance(project, dict)
        project["repository"] = "git.example.invalid/example-labs/field-notes"
        self.assertIn("REGISTRY_PROJECT_FIELDS", registry_codes(registry))

    def test_rejects_synced_path_on_code_project(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[0]
        assert isinstance(project, dict)
        project["syncedPath"] = "projects/sample-app"
        self.assertIn("REGISTRY_PROJECT_FIELDS", registry_codes(registry))

    def test_rejects_active_code_project_without_remote_identity(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[0]
        assert isinstance(project, dict)
        del project["repository"]
        del project["cloneUrl"]
        self.assertIn("REGISTRY_PROJECT_FIELDS", registry_codes(registry))

    def test_allows_local_only_code_project_without_remote_identity(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[0]
        assert isinstance(project, dict)
        project["status"] = "local-only"
        del project["repository"]
        del project["cloneUrl"]
        self.assertEqual(validate_registry_data(registry), ())

    def test_allows_local_only_code_project_with_remote_identity(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[0]
        assert isinstance(project, dict)
        project["status"] = "local-only"
        self.assertEqual(validate_registry_data(registry), ())

    def test_rejects_unsafe_default_branch(self) -> None:
        unsafe_branches = (
            "",
            "release candidate",
            "release\u0091candidate",
            "release..candidate",
            "release@{candidate",
            "release\\candidate",
            "/release",
            "release/",
            "release.",
            "@",
        )
        for branch in unsafe_branches:
            with self.subTest(branch=branch.encode("unicode_escape")):
                registry = valid_v2_registry()
                projects = registry["projects"]
                assert isinstance(projects, list)
                project = projects[0]
                assert isinstance(project, dict)
                project["defaultBranch"] = branch
                self.assertIn("REGISTRY_DEFAULT_BRANCH", registry_codes(registry))

    def test_rejects_git_check_ref_format_branch_values(self) -> None:
        unsafe_branches = (
            ".topic",
            "topic.lock",
            "topic~1",
            "topic^2",
            "topic:next",
            "topic?",
            "topic*",
            "topic[1]",
            "topic//next",
            "-topic",
            "topic/.hidden",
            "topic/end.",
        )
        for branch in unsafe_branches:
            with self.subTest(branch=branch):
                registry = valid_v2_registry()
                projects = registry["projects"]
                assert isinstance(projects, list)
                project = projects[0]
                assert isinstance(project, dict)
                project["defaultBranch"] = branch
                self.assertIn("REGISTRY_DEFAULT_BRANCH", registry_codes(registry))

    def test_rejects_unsupported_integration_mode(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[0]
        assert isinstance(project, dict)
        project["integrationMode"] = "rebase"
        self.assertIn("REGISTRY_INTEGRATION_MODE", registry_codes(registry))

    def test_rejects_local_only_status_on_non_code_project(self) -> None:
        registry = valid_v2_registry()
        projects = registry["projects"]
        assert isinstance(projects, list)
        project = projects[1]
        assert isinstance(project, dict)
        project["status"] = "local-only"
        self.assertIn("REGISTRY_PROJECT_STATUS", registry_codes(registry))

    def test_load_registry_redacts_invalid_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "workspaces.json"
            path.write_bytes(b"{\xff}")
            with self.assertRaises(RegistryError) as raised:
                load_registry(path)
        self.assertEqual(raised.exception.issues[0].code, "REGISTRY_ENCODING")
        self.assertNotIn("\\xff", str(raised.exception))

    def test_load_registry_redacts_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "workspaces.json"
            path.write_text('{"secret-like-value":', encoding="utf-8")
            with self.assertRaises(RegistryError) as raised:
                load_registry(path)
        self.assertEqual(raised.exception.issues[0].code, "REGISTRY_JSON")
        self.assertNotIn("secret-like-value", str(raised.exception))

    def test_load_registry_rejects_nested_duplicate_identity_without_path_leakage(self) -> None:
        data = json.dumps(valid_v2_registry())
        original = '"repository": "git.example.invalid/example-labs/sample-app"'
        rejected = "private.invalid/rejected/identity"
        duplicate = data.replace(
            original,
            original + f', "repository": "{rejected}"',
            1,
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "private-registry.json"
            path.write_text(duplicate, encoding="utf-8")
            with self.assertRaises(RegistryError) as raised:
                load_registry(path)

            issues = raised.exception.issues
            self.assertEqual({issue.code for issue in issues}, {"REGISTRY_JSON"})
            for issue in issues:
                self.assertNotIn(str(Path(temporary)), issue.path)
                self.assertNotIn(rejected, issue.path)
                self.assertNotIn(rejected, issue.message)

    def test_public_issue_paths_sanitize_direct_absolute_source_labels(self) -> None:
        private_source = str(Path(tempfile.gettempdir()) / "private" / "registry.json")
        issues = validate_registry_data([], private_source)
        self.assertTrue(issues)
        for issue in issues:
            self.assertNotIn(private_source, issue.path)
            self.assertFalse(Path(issue.path.split(".", 1)[0]).is_absolute())


if __name__ == "__main__":
    unittest.main()
