from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"


class WorkflowPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_for_pushes_and_pull_requests(self) -> None:
        self.assertRegex(self.text, r"(?m)^on:\n  push:\n  pull_request:$")

    def test_uses_read_only_repository_permissions(self) -> None:
        self.assertRegex(
            self.text,
            r"(?m)^permissions:\n  contents: read$",
        )
        self.assertIsNone(re.search(r"(?im)^\s*[a-z-]+:\s*write\s*$", self.text))

    def test_runs_supported_python_on_ubuntu_and_windows(self) -> None:
        self.assertIn("ubuntu-latest", self.text)
        self.assertIn("windows-latest", self.text)
        self.assertRegex(self.text, r'(?m)^\s+python-version: "3\.11"$')

    def test_runs_the_complete_local_verification_entry_points(self) -> None:
        self.assertIn("python -m unittest discover -s tests -v", self.text)
        self.assertIn("python -m validator", self.text)

    def test_contains_no_external_write_or_secret_capability(self) -> None:
        self.assertNotIn("${{ secrets.", self.text)
        forbidden = (
            r"(?i)\bdeploy(?:ment)?\b",
            r"(?i)\brelease\b",
            r"(?i)\bpublish(?:ing)?\b",
            r"(?i)\bpackages?\s*:\s*write\b",
            r"(?i)\b(?:curl|wget|scp|rsync)\b",
            r"(?i)\b(?:npm|twine)\s+publish\b",
            r"(?i)\bdocker\s+push\b",
            r"(?i)\bgh\s+release\b",
            r"(?i)\bupload(?:-artifact)?\b",
        )
        for pattern in forbidden:
            with self.subTest(pattern=pattern):
                self.assertIsNone(re.search(pattern, self.text))


if __name__ == "__main__":
    unittest.main()
