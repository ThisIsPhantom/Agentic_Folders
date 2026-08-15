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
PUBLIC_DOCUMENTS = (
    "README.md",
    "QUICKSTART.de.md",
    "IMPLEMENT_WITH_AI.md",
    *(f"docs/{guide}" for guide in GUIDES),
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
                "Why agentic folders?",
                "Architecture",
                "Five-minute start",
                "What the kit creates",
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
        self.assertNotRegex(text, r"(?im)(?:[A-Z]:[\\/]|/(?:home|Users)/)")

    def test_readme_links_every_canonical_guide(self) -> None:
        text = read("README.md")
        for guide in GUIDES:
            with self.subTest(guide=guide):
                self.assertIn(f"](docs/{guide})", text)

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
        for relative in ("README.md", "IMPLEMENT_WITH_AI.md", *(f"docs/{g}" for g in GUIDES)):
            for paragraph in re.split(r"\n\s*\n", read(relative)):
                normalized = " ".join(paragraph.split())
                if len(normalized) > 160 and not normalized.startswith(("```", "|")):
                    paragraphs.append(normalized)
        duplicates = [item for item, count in Counter(paragraphs).items() if count > 1]
        self.assertEqual([], duplicates)

    def test_german_quickstart_is_short_linked_and_valid_utf8(self) -> None:
        path = ROOT / "QUICKSTART.de.md"
        data = path.read_bytes()
        text = data.decode("utf-8")
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))
        self.assertLess(len(text.splitlines()), 120)
        self.assertIn("](README.md)", text)
        self.assertIn("](IMPLEMENT_WITH_AI.md)", text)
        self.assertIn("prüfen", text)
        self.assertNotIn("Ã", text)

    def test_all_content_and_internal_links_validate(self) -> None:
        self.assertEqual([], validate_content(ROOT))
        self.assertEqual([], validate_markdown_links(ROOT))


if __name__ == "__main__":
    unittest.main()
