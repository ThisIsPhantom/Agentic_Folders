from __future__ import annotations

import unittest

from validator.paths import PathContractError, normalize_relative_path


class PathContractTests(unittest.TestCase):
    def test_normalizes_safe_relative_path(self) -> None:
        self.assertEqual(
            normalize_relative_path("project-registry/projects/sample-app/CONTEXT.md"),
            "project-registry/projects/sample-app/CONTEXT.md",
        )

    def test_rejects_unsafe_paths(self) -> None:
        values = (
            "",
            ".",
            "../outside",
            "/absolute/path",
            "C:" + "\\Users\\" + "sample-user\\project",
            "domain//CONTEXT.md",
            "domain/./CONTEXT.md",
            "domain/CON/CONTEXT.md",
            "domain/trailing./CONTEXT.md",
        )
        for value in values:
            with self.subTest(value=value), self.assertRaises(PathContractError):
                normalize_relative_path(value)


if __name__ == "__main__":
    unittest.main()
