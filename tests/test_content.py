from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from validator.content import validate_content


class ContentValidationTests(unittest.TestCase):
    def test_accepts_strict_utf8_without_bom(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "guide.md").write_text("# Café\n", encoding="utf-8")

            self.assertEqual([], validate_content(root))

    def test_rejects_bom_and_invalid_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bom.md").write_bytes(b"\xef\xbb\xbf# Heading\n")
            (root / "invalid.md").write_bytes(b"# Heading\n\xff")

            findings = validate_content(root)

        self.assertEqual(
            {"CONTENT_BOM", "CONTENT_ENCODING"},
            {finding.code for finding in findings},
        )

    def test_redacts_generated_secrets_and_user_paths(self) -> None:
        secret = "gh" + "p_" + "A" * 36
        windows_user_path = "C:" + "\\Users\\" + "sample-user\\private"
        posix_user_path = "/" + "home/" + "sample-user/private"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "unsafe.txt").write_text(
                "\n".join((secret, windows_user_path, posix_user_path)),
                encoding="utf-8",
            )

            findings = validate_content(root)

        codes = {finding.code for finding in findings}
        rendered = "\n".join(finding.render() for finding in findings)
        self.assertIn("CONTENT_SECRET", codes)
        self.assertIn("CONTENT_USER_PATH", codes)
        self.assertNotIn("A" * 36, rendered)
        self.assertNotIn("sample-user", rendered)

    def test_unfinished_markers_only_count_at_markdown_line_start_outside_fences(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "guide.md").write_text(
                "This mentions TODO in finished prose.\n"
                "```text\n"
                "TODO: example command output\n"
                "```\n"
                "TBD: write this section\n",
                encoding="utf-8",
            )

            findings = validate_content(root)

        self.assertEqual(
            ["CONTENT_UNFINISHED"],
            [finding.code for finding in findings],
        )

    def test_shorter_nested_fence_does_not_expose_unfinished_prose(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "guide.md").write_text(
                "````markdown\n"
                "```text\n"
                "TODO: illustrative placeholder\n"
                "[illustrative link](missing.md)\n"
                "```\n"
                "````\n",
                encoding="utf-8",
            )

            self.assertEqual([], validate_content(root))

    def test_skips_root_git_and_ignored_tool_dirs_but_reports_nested_git(
        self,
    ) -> None:
        secret = "gh" + "p_" + "B" * 36
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for ignored in (
                ".git",
                ".superpowers",
                ".worktrees",
                "__pycache__",
                ".venv",
                "venv",
                "htmlcov",
                ".pytest_cache",
                ".mypy_cache",
                ".idea",
                ".vscode",
            ):
                ignored_dir = root / ignored
                ignored_dir.mkdir()
                (ignored_dir / "ignored.md").write_text(secret, encoding="utf-8")
            nested_git = root / "examples" / "control-plane" / ".git"
            nested_git.mkdir(parents=True)

            findings = validate_content(root)

        self.assertEqual(["CONTENT_GIT_DIR"], [finding.code for finding in findings])
        self.assertEqual(
            "examples/control-plane/.git",
            findings[0].path,
        )

    def test_reports_symlink_without_traversing_outside_repository(self) -> None:
        secret = "gh" + "p_" + "C" * 36
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "repo"
            outside = base / "repo-outside"
            root.mkdir()
            outside.mkdir()
            (outside / "unsafe.md").write_text(secret, encoding="utf-8")
            link = root / "external"
            try:
                os.symlink(outside, link, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"symlink creation unavailable: {error}")

            findings = validate_content(root)

        self.assertEqual(["CONTENT_SYMLINK"], [finding.code for finding in findings])
        self.assertEqual("external", findings[0].path)
        self.assertNotIn("CONTENT_SECRET", {finding.code for finding in findings})


if __name__ == "__main__":
    unittest.main()
