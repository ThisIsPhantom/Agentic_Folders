from __future__ import annotations

import json
import re
import unittest
from collections import Counter
from pathlib import Path

from validator.content import validate_content
from validator.manifest import validate_manifest_file
from validator.markdown import validate_markdown_links


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "fictional-workspace"
EXAMPLE_MANIFEST = EXAMPLE / "project-registry" / "workspaces.json"
REGISTRY_EXAMPLE = ROOT / "templates" / "registry" / "workspaces.example.json"
ABSOLUTE_PATH = re.compile(r"(?im)(?:[A-Z]:[\\/]|^/)")


class FictionalWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads(EXAMPLE_MANIFEST.read_text(encoding="utf-8"))

    def test_manifest_has_one_project_of_each_kind_and_is_valid(self) -> None:
        kinds = Counter(project["kind"] for project in self.manifest["projects"])
        self.assertEqual(kinds, {"code": 1, "non-code": 1})
        self.assertEqual(validate_manifest_file(EXAMPLE_MANIFEST), [])

    def test_manifest_is_semantically_equal_to_the_registry_example(self) -> None:
        registry = json.loads(REGISTRY_EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(self.manifest, registry)

    def test_every_manifest_context_exists_inside_the_example(self) -> None:
        root = EXAMPLE.resolve()
        for project in self.manifest["projects"]:
            contexts = [project["workspaceContext"], *project["domainContexts"]]
            for relative in contexts:
                with self.subTest(project=project["id"], context=relative):
                    target = (EXAMPLE / relative).resolve()
                    self.assertTrue(target.is_relative_to(root))
                    self.assertTrue(target.is_file())

    def test_root_router_contains_the_two_exact_durable_routes(self) -> None:
        text = (EXAMPLE / "CONTEXT.md").read_text(encoding="utf-8")
        expected = (
            "| Build or maintain the sample application | `sample-app` | "
            "`project-registry/projects/sample-app/CONTEXT.md` | Resolve a "
            "machine-local Git worktree through the registry |",
            "| Organize travel observations and field notes | `field-notes` | "
            "`projects/field-notes/CONTEXT.md` | Non-code content stays in "
            "the synchronized control plane |",
        )
        for route in expected:
            with self.subTest(route=route):
                self.assertIn(route, text)

    def test_code_leaf_resolves_only_a_symbolic_local_worktree(self) -> None:
        text = (
            EXAMPLE / "project-registry" / "projects" / "sample-app" / "CONTEXT.md"
        ).read_text(encoding="utf-8")
        self.assertIn("<LOCAL_CLONE_ROOT>/sample-app", text)
        self.assertIn("machine-local data plane", text)
        self.assertIsNone(ABSOLUTE_PATH.search(text))

    def test_non_code_leaf_stays_in_the_synchronized_example(self) -> None:
        text = (EXAMPLE / "projects" / "field-notes" / "CONTEXT.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("projects/field-notes", text)
        self.assertIn("synchronized control plane", text)
        self.assertNotIn("LOCAL_CLONE_ROOT", text)

    def test_leaf_routers_do_not_duplicate_long_paragraphs(self) -> None:
        leaves = (
            EXAMPLE / "project-registry" / "projects" / "sample-app" / "CONTEXT.md",
            EXAMPLE / "projects" / "field-notes" / "CONTEXT.md",
        )
        paragraphs: list[str] = []
        for path in leaves:
            text = path.read_text(encoding="utf-8")
            paragraphs.extend(
                " ".join(paragraph.split())
                for paragraph in re.split(r"\n\s*\n", text)
                if len(" ".join(paragraph.split())) > 80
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
