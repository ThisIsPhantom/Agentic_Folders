from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicMetadataTests(unittest.TestCase):
    def test_required_public_metadata_exists(self) -> None:
        for relative in (
            ".gitattributes",
            ".gitignore",
            "LICENSE",
            "SECURITY.md",
            "CONTRIBUTING.md",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_mit_license_is_explicit(self) -> None:
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", text)
        self.assertIn("Copyright (c) 2026 ThisIsPhantom", text)

    def test_tracked_text_policy_is_lf(self) -> None:
        text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^\* text=auto eol=lf$")

    def test_public_documents_contain_no_contact_secret(self) -> None:
        combined = "\n".join(
            (ROOT / name).read_text(encoding="utf-8")
            for name in ("SECURITY.md", "CONTRIBUTING.md")
        )
        self.assertIsNone(re.search(r"(?i)(password|token|private key)\s*[:=]", combined))
