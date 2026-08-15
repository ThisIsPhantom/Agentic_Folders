from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from validator.markdown import github_heading_slug, validate_markdown_links


class MarkdownValidationTests(unittest.TestCase):
    def test_accepts_relative_same_page_external_and_encoded_links(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "guide one.md").write_text("# Résumé & Setup!\n", encoding="utf-8")
            (root / "index.md").write_text(
                "# Local Section\n"
                "[relative](guide%20one.md#r%C3%A9sum%C3%A9--setup)\n"
                "[same page](#local-section)\n"
                "[web](https://example.invalid/docs#missing)\n"
                "[plain web](http://example.invalid)\n"
                "[email](mailto:person@example.invalid)\n",
                encoding="utf-8",
            )

            self.assertEqual([], validate_markdown_links(root))

    def test_github_heading_slug_normalizes_case_punctuation_and_spacing(self) -> None:
        self.assertEqual("résumé--setup", github_heading_slug("Résumé & Setup!"))

    def test_reports_missing_files_and_fragments(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "target.md").write_text("# Present\n", encoding="utf-8")
            (root / "index.md").write_text(
                "[missing](absent.md)\n"
                "[fragment](target.md#absent)\n"
                "[same-page fragment](#absent)\n",
                encoding="utf-8",
            )

            findings = validate_markdown_links(root)

        self.assertEqual(
            ["MARKDOWN_FRAGMENT", "MARKDOWN_FRAGMENT", "MARKDOWN_MISSING"],
            [finding.code for finding in findings],
        )

    def test_rejects_escape_and_all_host_independent_absolute_forms(self) -> None:
        drive_forward = "C:" + "/" + "Users/" + "example/private.md"
        drive_backslash = "C:" + "\\Users\\" + "example\\private.md"
        absolute_links = (
            "/etc/passwd",
            drive_forward,
            drive_backslash,
            "\\Users\\example\\private.md",
            "\\\\server\\share\\private.md",
            "file:///etc/passwd",
            "file://server/share/private.md",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lines = ["[escape](../outside.md)"]
            lines.extend(
                f"[absolute {index}]({value})"
                for index, value in enumerate(absolute_links)
            )
            (root / "index.md").write_text("\n".join(lines), encoding="utf-8")

            findings = validate_markdown_links(root)

        self.assertEqual(1, sum(f.code == "MARKDOWN_ESCAPE" for f in findings))
        self.assertEqual(
            len(absolute_links),
            sum(f.code == "MARKDOWN_ABSOLUTE" for f in findings),
        )

    def test_rejects_link_through_prefix_sibling_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            outside = base / "repo-other"
            root.mkdir()
            outside.mkdir()
            (outside / "target.md").write_text("# Target\n", encoding="utf-8")
            try:
                os.symlink(outside, root / "linked", target_is_directory=True)
            except OSError as error:
                self.skipTest(f"symlink creation unavailable: {error}")
            (root / "index.md").write_text(
                "[outside](linked/target.md#target)\n",
                encoding="utf-8",
            )

            findings = validate_markdown_links(root)

        self.assertEqual(["MARKDOWN_ESCAPE"], [finding.code for finding in findings])

    def test_ignores_links_inside_fenced_code_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "index.md").write_text(
                "```markdown\n[example](missing.md)\n```\n",
                encoding="utf-8",
            )

            self.assertEqual([], validate_markdown_links(root))

    def test_shorter_nested_fence_does_not_expose_links(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "index.md").write_text(
                "````markdown\n"
                "```text\n"
                "TODO: illustrative placeholder\n"
                "[illustrative link](missing.md)\n"
                "```\n"
                "````\n",
                encoding="utf-8",
            )

            self.assertEqual([], validate_markdown_links(root))


if __name__ == "__main__":
    unittest.main()
