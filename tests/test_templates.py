from __future__ import annotations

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
)
ALLOWED = {
    "SYNC_ROOT",
    "LOCAL_CLONE_ROOT",
    "PROJECT_ID",
    "PROJECT_NAME",
    "DOMAIN_ID",
    "DOMAIN_NAME",
    "OWNER",
    "REPOSITORY",
    "DATE",
}
VARIABLE = re.compile(r"<([A-Z][A-Z0-9_]*)>")
VARIABLE_SECTION = re.compile(
    r"(?ms)^## Template variables\n(?P<section>.*?)(?=^## )"
)


class TemplateContractTests(unittest.TestCase):
    def test_complete_template_surface_exists(self) -> None:
        for relative in TEMPLATE_FILES:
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
                documented = set(VARIABLE.findall(match.group("section")))
                body = text[: match.start()] + text[match.end() :]
                used = set(VARIABLE.findall(body))
                self.assertLessEqual(documented | used, ALLOWED)
                self.assertEqual(documented, used)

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


if __name__ == "__main__":
    unittest.main()
