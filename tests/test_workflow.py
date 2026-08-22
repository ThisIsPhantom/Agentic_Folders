from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"
SECRET_REFERENCE = re.compile(
    r"(?i)\$\{\{\s*secrets\s*(?:"
    r"\.\s*[A-Za-z_][A-Za-z0-9_]*|"
    r"\[\s*(?:'[^']+'|\"[^\"]+\")\s*\])\s*\}\}"
)
FORBIDDEN_WORKFLOW_CAPABILITIES = (
    r"(?i)\bdeploy(?:ment)?\b",
    r"(?i)\brelease\b",
    r"(?i)\bpublish(?:ing)?\b",
    r"(?i)\bpackages?\s*:\s*write\b",
    r"(?i)\b(?:curl|wget|scp|rsync)\b",
    r"(?i)\bInvoke-(?:WebRequest|RestMethod)\b",
    r"(?i)\bgit\b[^\r\n]*\bpush\b",
    r"(?i)\bgh\b[^\r\n]*\bapi\b",
    r"(?i)\b(?:npm|twine)\s+publish\b",
    r"(?i)\bdocker\s+push\b",
    r"(?i)\bgh\s+release\b",
    r"(?i)\bupload(?:-artifact)?\b",
    r"(?i)\bwrite(?:r|s)?(?:[-_/]|$)",
)


BLOCK_SCALAR_HEADER = re.compile(
    r"^[|>](?:(?:[+-][1-9]?|[1-9][+-]?))?(?:[ \t]+#.*)?$"
)
EXECUTABLE_KEY = re.compile(
    r"^(?P<indent> *)(?:(?P<sequence>-\s+))?"
    r"(?P<key>run|uses):\s*(?P<value>.*)$"
)


def workflow_executable_values(
    text: str, *, keys: frozenset[str]
) -> tuple[str, ...]:
    values: list[str] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        match = EXECUTABLE_KEY.match(lines[index])
        if match is None or match.group("key") not in keys:
            index += 1
            continue
        value = match.group("value").strip()
        sequence = match.group("sequence") or ""
        key_indent = len(match.group("indent")) + len(sequence)
        if BLOCK_SCALAR_HEADER.fullmatch(value) is None:
            if value:
                values.append(value)
            index += 1
            continue
        block: list[str] = []
        index += 1
        while index < len(lines):
            line = lines[index]
            stripped = line.lstrip(" ")
            if stripped and len(line) - len(stripped) <= key_indent:
                break
            if stripped:
                block.append(stripped)
            index += 1
        values.append("\n".join(block))
    return tuple(values)


def workflow_run_commands(text: str) -> tuple[str, ...]:
    return workflow_executable_values(text, keys=frozenset({"run"}))


def workflow_executable_surfaces(text: str) -> tuple[str, ...]:
    return workflow_executable_values(text, keys=frozenset({"run", "uses"}))


def valid_block_scalar_headers() -> tuple[str, ...]:
    headers: list[str] = []
    for style in ("|", ">"):
        headers.extend((style, style + "+", style + "-"))
        for indentation in "123456789":
            headers.extend(
                (
                    style + indentation,
                    style + "+" + indentation,
                    style + "-" + indentation,
                    style + indentation + "+",
                    style + indentation + "-",
                )
            )
    return tuple(headers)


class WorkflowPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_for_pushes_and_pull_requests(self) -> None:
        self.assertRegex(self.text, r"(?m)^on:\n  push:\n  pull_request:$")
        self.assertNotIn("pull_request_target", self.text)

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
        self.assertEqual(
            1, self.text.count("python -m unittest discover -s tests -v")
        )
        self.assertEqual(1, self.text.count("python -m validator"))
        self.assertLess(
            self.text.index("python -m unittest discover -s tests -v"),
            self.text.index("python -m validator"),
        )

    def test_contains_no_external_write_or_secret_capability(self) -> None:
        self.assertIsNone(SECRET_REFERENCE.search(self.text))
        commands = "\n".join(workflow_executable_surfaces(self.text))
        for pattern in FORBIDDEN_WORKFLOW_CAPABILITIES:
            with self.subTest(pattern=pattern):
                self.assertIsNone(re.search(pattern, commands))

    def test_security_patterns_cover_spacing_and_mutation_variants(self) -> None:
        for value in (
            "${{secrets.TOKEN}}",
            "${{ secrets.TOKEN }}",
            "${{   Secrets . TOKEN }}",
            "${{ secrets['TOKEN'] }}",
            '${{secrets["TOKEN"]}}',
        ):
            with self.subTest(secret=value):
                self.assertIsNotNone(SECRET_REFERENCE.search(value))
        for command in (
            "git -c safe.directory=. --no-pager push origin main",
            "gh --hostname example.invalid api repos/example -X DELETE",
            "curl https://example.invalid",
            "wget https://example.invalid",
            "Invoke-WebRequest https://example.invalid",
            "Invoke-RestMethod https://example.invalid",
            "npm publish",
            "docker push example/image",
            "gh release create v1",
        ):
            with self.subTest(command=command):
                hostile = (
                    "name: harmless explanation about git push and release\n"
                    "jobs:\n"
                    "  test:\n"
                    "    steps:\n"
                    f"      - run: {command}\n"
                )
                run_commands = "\n".join(workflow_executable_surfaces(hostile))
                self.assertTrue(
                    any(
                        re.search(pattern, run_commands)
                        for pattern in FORBIDDEN_WORKFLOW_CAPABILITIES
                    )
                )

        for action in (
            "actions/upload-artifact@v4",
            "example/deploy-action@v1",
            "example/publish-action@v1",
            "example/release-action@v1",
            "example/write-action@v1",
        ):
            with self.subTest(action=action):
                hostile = (
                    "name: harmless explanation\n"
                    "jobs:\n"
                    "  test:\n"
                    "    steps:\n"
                    f"      - uses: {action}\n"
                )
                surfaces = "\n".join(workflow_executable_surfaces(hostile))
                self.assertTrue(
                    any(
                        re.search(pattern, surfaces)
                        for pattern in FORBIDDEN_WORKFLOW_CAPABILITIES
                    )
                )

        for action in (
            "actions/upload-artifact@v4",
            "example/release-action@v1",
        ):
            with self.subTest(named_multiline_action=action):
                hostile = (
                    "name: harmless explanation\n"
                    "jobs:\n"
                    "  test:\n"
                    "    steps:\n"
                    "      - name: Named external action\n"
                    f"        uses: {action}\n"
                )
                surfaces = "\n".join(workflow_executable_surfaces(hostile))
                self.assertTrue(
                    any(
                        re.search(pattern, surfaces)
                        for pattern in FORBIDDEN_WORKFLOW_CAPABILITIES
                    )
                )

        harmless = (
            "name: Documentation mentions git push, gh api, curl, deploy, release, and upload\n"
            "jobs:\n"
            "  test:\n"
            "    steps:\n"
            "      - run: |\n"
            "          python -m unittest discover -s tests -v\n"
            "          python -m validator\n"
        )
        harmless_commands = "\n".join(workflow_executable_surfaces(harmless))
        for pattern in FORBIDDEN_WORKFLOW_CAPABILITIES:
            with self.subTest(harmless_pattern=pattern):
                self.assertIsNone(re.search(pattern, harmless_commands))

    def test_scans_run_and_uses_bodies_for_every_valid_block_scalar_header(
        self,
    ) -> None:
        for header in valid_block_scalar_headers():
            indentation = int(next((char for char in header if char.isdigit()), "2"))
            body_indent = " " * (8 + indentation)
            for key, harmless, forbidden in (
                ("run", "python -m validator", "git push origin main"),
                ("uses", "actions/checkout@v4", "actions/upload-artifact@v4"),
            ):
                with self.subTest(header=header, key=key):
                    hostile = (
                        "jobs:\n"
                        "  test:\n"
                        "    steps:\n"
                        f"      - {key}: {header}\n"
                        f"{body_indent}{harmless}\n"
                        f"{body_indent}{forbidden}\n"
                    )
                    surfaces = "\n".join(workflow_executable_surfaces(hostile))
                    self.assertIn(forbidden, surfaces)
                    self.assertTrue(
                        any(
                            re.search(pattern, surfaces)
                            for pattern in FORBIDDEN_WORKFLOW_CAPABILITIES
                        )
                    )


if __name__ == "__main__":
    unittest.main()
