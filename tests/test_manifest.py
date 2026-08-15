from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from validator.manifest import validate_manifest_data, validate_manifest_file


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "templates" / "registry" / "workspaces.example.json"
SCHEMA = ROOT / "templates" / "registry" / "workspaces.schema.json"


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

    def test_rejects_wrong_version_type(self) -> None:
        manifest = valid_manifest()
        manifest["version"] = "1"
        self.assertIn("MANIFEST_VERSION", finding_codes(manifest))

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

    def test_schema_declares_draft_2020_12_and_strict_root(self) -> None:
        self.assertEqual(
            self.schema["$schema"],
            "https://json-schema.org/draft/2020-12/schema",
        )
        self.assertEqual(self.schema["type"], "object")
        self.assertEqual(self.schema["required"], ["version", "projects"])
        self.assertFalse(self.schema["additionalProperties"])
        self.assertEqual(set(self.schema["properties"]), {"version", "projects"})

    def test_schema_pins_version_and_requires_projects(self) -> None:
        self.assertEqual(self.schema["properties"]["version"]["const"], 1)
        self.assertEqual(self.schema["properties"]["projects"]["minItems"], 1)

    def test_schema_allows_string_or_null_archive_path(self) -> None:
        project = self.schema["$defs"]["project"]
        self.assertEqual(
            project["properties"]["archivePath"],
            {"oneOf": [{"$ref": "#/$defs/path"}, {"type": "null"}]},
        )

    def test_schema_has_distinct_code_and_non_code_contracts(self) -> None:
        project = self.schema["$defs"]["project"]
        branches = {
            branch["properties"]["kind"]["const"]: branch
            for branch in project["oneOf"]
        }
        self.assertEqual(set(branches), {"code", "non-code"})

        shared = {
            "id",
            "kind",
            "aliases",
            "workspaceContext",
            "domainContexts",
            "archivePath",
        }
        self.assertEqual(
            set(branches["code"]["required"]),
            shared | {"repository", "cloneUrl", "localDirectory"},
        )
        self.assertEqual(branches["code"]["not"]["required"], ["syncedPath"])
        self.assertEqual(
            set(branches["non-code"]["required"]), shared | {"syncedPath"}
        )
        self.assertEqual(
            branches["non-code"]["not"]["anyOf"],
            [
                {"required": ["repository"]},
                {"required": ["cloneUrl"]},
                {"required": ["localDirectory"]},
            ],
        )


if __name__ == "__main__":
    unittest.main()
