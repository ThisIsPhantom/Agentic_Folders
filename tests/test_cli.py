from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from validator.cli import main
from validator.findings import Finding


class CliTests(unittest.TestCase):
    def test_success_is_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            before = tuple(root.iterdir())
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch("validator.cli.validate_repository", return_value=[]):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    result = main([str(root)])
            self.assertEqual(0, result)
            self.assertEqual("Agentic Folders validation passed.\n", stdout.getvalue())
            self.assertEqual("", stderr.getvalue())
            self.assertEqual(before, tuple(root.iterdir()))

    def test_findings_are_sorted_and_redacted(self) -> None:
        findings = [
            Finding("Z_CODE", "z.md", "generic failure"),
            Finding("A_CODE", "a.md", "generic failure"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch("validator.cli.validate_repository", return_value=findings):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    result = main([directory])
        self.assertEqual(1, result)
        self.assertEqual("", stdout.getvalue())
        self.assertEqual(
            ["A_CODE a.md: generic failure", "Z_CODE z.md: generic failure"],
            stderr.getvalue().splitlines(),
        )

    def test_missing_root_is_usage_error(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = main(["path-that-does-not-exist"])
        self.assertEqual(2, result)
        self.assertEqual("", stdout.getvalue())
        self.assertIn("VALIDATOR_ROOT", stderr.getvalue())

    def test_default_root_is_repository_parent_of_package(self) -> None:
        expected = Path(__file__).resolve().parents[1]
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("validator.cli.validate_repository", return_value=[]) as validate:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                result = main([])
        self.assertEqual(0, result)
        validate.assert_called_once_with(expected)


if __name__ == "__main__":
    unittest.main()
