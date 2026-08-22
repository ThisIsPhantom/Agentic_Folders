import unittest

from agentic_folders.models import (
    IntegrationMode,
    OperationResult,
    canonical_lookup_key,
    canonical_project_id,
)


class AgenticModelsTests(unittest.TestCase):
    def test_lookup_key_normalizes_prefix_unicode_case_and_separators(self) -> None:
        self.assertEqual(canonical_lookup_key("  project:Sample_App  "), "sample app")
        self.assertEqual(canonical_lookup_key("ＳＡＭＰＬＥ－ＡＰＰ"), "sample app")

    def test_project_id_is_lowercase_kebab_case(self) -> None:
        self.assertEqual(canonical_project_id("Sample App"), "sample-app")
        self.assertEqual(canonical_project_id("sample.app"), "sample-app")

    def test_project_id_rejects_empty_value(self) -> None:
        with self.assertRaisesRegex(ValueError, "project ID cannot be empty"):
            canonical_project_id("   ")

    def test_project_id_rejects_control_character(self) -> None:
        with self.assertRaisesRegex(ValueError, "project ID cannot contain control characters"):
            canonical_project_id("sample\x00app")

    def test_operation_result_serializes_without_secret_payloads(self) -> None:
        result = OperationResult.blocked(
            code="AMBIGUOUS_PROJECT",
            message="project resolution is ambiguous",
            recovery="name one Stable ID",
            evidence={"candidateIds": ["alpha", "beta"]},
        )
        self.assertEqual(
            result.to_dict(),
            {
                "status": "blocked",
                "code": "AMBIGUOUS_PROJECT",
                "message": "project resolution is ambiguous",
                "evidence": {"candidateIds": ["alpha", "beta"]},
                "recovery": "name one Stable ID",
            },
        )
        self.assertEqual(IntegrationMode.PULL_REQUEST.value, "pull_request")


if __name__ == "__main__":
    unittest.main()
