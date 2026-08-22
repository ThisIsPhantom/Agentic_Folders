from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from validator.content import validate_content


ROOT = Path(__file__).resolve().parents[1]


class ContentValidationTests(unittest.TestCase):
    def assert_values_redacted(
        self, findings, *rejected_values: str
    ) -> None:
        for finding in findings:
            for surface in (finding.path, finding.message, finding.render()):
                for value in rejected_values:
                    with self.subTest(code=finding.code, value=value, surface=surface):
                        self.assertNotIn(value, surface)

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
        self.assert_values_redacted(
            findings, secret, windows_user_path, posix_user_path
        )

    def test_scans_every_text_based_skill_script_suffix_and_redacts_values(
        self,
    ) -> None:
        secret = "gh" + "p_" + "D" * 36
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scripts = root / "projects" / "skill-library" / "skills" / "sample" / "scripts"
            scripts.mkdir(parents=True)
            for suffix in (".sh", ".ps1", ".bat", ".cmd"):
                (scripts / f"unsafe{suffix}").write_text(secret, encoding="utf-8")

            findings = validate_content(root)

        secret_findings = [
            finding for finding in findings if finding.code == "CONTENT_SECRET"
        ]
        self.assertEqual(4, len(secret_findings))
        self.assertEqual(
            {f"projects/skill-library/skills/sample/scripts/unsafe{suffix}" for suffix in (".sh", ".ps1", ".bat", ".cmd")},
            {finding.path for finding in secret_findings},
        )
        self.assertNotIn(secret, "\n".join(finding.render() for finding in findings))
        self.assert_values_redacted(findings, secret)

    def test_rejects_generic_secret_assignments_in_json_and_markdown(self) -> None:
        generated = "synthetic-" + "E" * 24
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "unsafe.json").write_text(
                '{"api_key": "' + generated + '"}\n', encoding="utf-8"
            )
            (root / "unsafe.md").write_text(
                "access_token = " + generated + "\n", encoding="utf-8"
            )

            findings = validate_content(root)

        self.assertEqual(
            {"unsafe.json", "unsafe.md"},
            {
                finding.path
                for finding in findings
                if finding.code == "CONTENT_SECRET"
            },
        )
        self.assertNotIn(generated, "\n".join(finding.render() for finding in findings))
        self.assert_values_redacted(findings, generated)

    def test_rejects_private_absolute_paths_beyond_user_homes(self) -> None:
        windows = "D:" + "\\Clients\\Private\\project"
        unc = "\\\\" + "private-server\\restricted-share\\project"
        posix_paths = tuple(
            "/" + root_name + "/private-project"
            for root_name in ("srv", "mnt", "media", "private")
        )
        traversal = "C:" + "\\Windows\\" + "..\\Users\\Private"
        windows_lookalike = "C:" + "\\Windows.old\\Private"
        program_files_lookalike = "C:" + "\\Program Files-old\\Private"
        safe_then_private = (
            "C:\\Windows\\System32\\cmd.exe " + windows
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rejected = (
                windows,
                unc,
                *posix_paths,
                traversal,
                windows_lookalike,
                program_files_lookalike,
                safe_then_private,
            )
            for index, value in enumerate(rejected):
                (root / f"unsafe-{index}.txt").write_text(
                    value + "\n", encoding="utf-8"
                )
            json_unc_value = unc + "\\decoded-value"
            json_unc_key = unc + "\\decoded-key"
            (root / "unsafe-json-value.json").write_text(
                json.dumps({"path": json_unc_value}), encoding="utf-8"
            )
            (root / "unsafe-json-key.json").write_text(
                json.dumps({json_unc_key: "value"}), encoding="utf-8"
            )
            (root / "safe.txt").write_text(
                "https://example.invalid/srv/private-project\n"
                "https://example.invalid/C:/docs?next=/srv/private-project\n"
                "file:///srv/private-project\n"
                "custom+scheme://example.invalid/path?next=/mnt/private\n"
                "C:\\Windows\\System32\\cmd.exe\n"
                "C:\\Windows\\System32\\..\\Temp\\log.txt\n"
                "C:\\Program Files\\Example\\application.exe\n"
                "C:\\Program Files\\Example\\..\\Shared\\application.exe\n"
                "C:\\Program Files (x86)\\Example\\application.exe\n"
                "/usr/bin/python --version\n"
                "/bin/sh -c true\n"
                "<SYNC_ROOT>/projects/sample\n",
                encoding="utf-8",
            )
            (root / "safe.json").write_text(
                json.dumps(
                    {
                        "https://example.invalid/?next=/srv/private": "file:///srv/x",
                        "system": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
                        "portable": "<LOCAL_CLONE_ROOT>/sample",
                    }
                ),
                encoding="utf-8",
            )

            findings = validate_content(root)

        path_findings = [
            finding for finding in findings if finding.code == "CONTENT_USER_PATH"
        ]
        self.assertEqual(len(rejected) + 2, len(path_findings))
        self.assertTrue(
            {"safe.txt", "safe.json"}.isdisjoint(
                {finding.path for finding in path_findings}
            )
        )
        self.assert_values_redacted(
            findings, *rejected, json_unc_value, json_unc_key
        )

    def test_tokenizes_every_windows_drive_path_before_command_delimiters(
        self,
    ) -> None:
        private = "D:" + "\\Clients\\Private"
        private_forward = "E:" + "/Clients/Private"
        rejected = (
            "C:\\Windows\\System32;" + private,
            "C:\\Windows\\System32," + private,
            "C:\\Windows\\System32" + private,
            "C:\\Windows\\System32|" + private,
            "C:\\Windows\\System32\"" + private,
            "C:\\Windows\\System32'" + private,
            "C:\\Windows\\System32<" + private,
            "C:\\Windows\\System32?" + private,
            "C:\\Windows\\System32*" + private,
            "C:\\Windows\\System32&" + private,
            "C:\\Windows\\System32^" + private,
            "C:\\Windows\\System32;" + private_forward,
        )
        traversal = "C:" + "\\Windows\\..\\Users\\Private"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for index, value in enumerate((*rejected, traversal)):
                (root / f"unsafe-drive-{index}.txt").write_text(
                    value + "\n", encoding="utf-8"
                )
            (root / "safe-system-paths.txt").write_text(
                "C:\\Windows\\System32\\cmd.exe\n"
                "C:\\Windows\\System32\\..\\Temp\\log.txt\n",
                encoding="utf-8",
            )

            findings = validate_content(root)

        path_findings = [
            finding for finding in findings if finding.code == "CONTENT_USER_PATH"
        ]
        self.assertEqual(len(rejected) + 1, len(path_findings))
        self.assertNotIn(
            "safe-system-paths.txt", {finding.path for finding in path_findings}
        )
        self.assert_values_redacted(
            findings, *rejected, traversal, private, private_forward
        )

    def test_rejects_managed_install_marker_in_synchronized_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = (
                root
                / "projects"
                / "skill-library"
                / "skills"
                / "sample"
                / ".agentic-folders-managed.json"
            )
            marker.parent.mkdir(parents=True)
            marker.write_text("{}\n", encoding="utf-8")

            findings = validate_content(root)

        self.assertIn(
            "CONTENT_MANAGED_MARKER", {finding.code for finding in findings}
        )

    def test_rejects_unlisted_markdown_template_variables(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template = root / "templates" / "sample" / "CONTEXT.md"
            template.parent.mkdir(parents=True)
            template.write_text(
                "# Template: sample\n\n"
                "## Template variables\n\n"
                "- `<DECLARED>`: declared value.\n\n"
                "## Deployable body\n\n"
                "Use <UNLISTED>.\n",
                encoding="utf-8",
            )

            findings = validate_content(root)

        self.assertIn(
            "CONTENT_TEMPLATE_VARIABLES", {finding.code for finding in findings}
        )
        self.assertNotIn("UNLISTED", "\n".join(finding.render() for finding in findings))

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

    def test_rejects_every_case_insensitive_git_name_and_ignores_tool_dirs(
        self,
    ) -> None:
        secret = "gh" + "p_" + "I" * 36
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for ignored in (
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
            (root / ".git").write_text(secret, encoding="utf-8")
            upper = root / "examples" / "upper" / ".GIT"
            upper.parent.mkdir(parents=True)
            upper.write_text(secret, encoding="utf-8")
            nested_file = root / "examples" / "nested-file" / ".git"
            nested_file.parent.mkdir(parents=True)
            nested_file.write_text(secret, encoding="utf-8")
            nested_git = root / "examples" / "control-plane" / ".git"
            nested_git.mkdir(parents=True)

            findings = validate_content(root)

        self.assertEqual(
            {
                ".git",
                "examples/control-plane/.git",
                "examples/nested-file/.git",
                "examples/upper/.GIT",
            },
            {
                finding.path
                for finding in findings
                if finding.code == "CONTENT_GIT_DIR"
            },
        )
        self.assertEqual(
            {"CONTENT_GIT_DIR"}, {finding.code for finding in findings}
        )
        self.assert_values_redacted(findings, secret)

    def test_rejects_git_named_symlink_without_reading_its_target(self) -> None:
        secret = "gh" + "p_" + "J" * 36
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "sync-root"
            outside = base / "outside.txt"
            root.mkdir()
            outside.write_text(secret, encoding="utf-8")
            link = root / ".git"
            try:
                os.symlink(outside, link)
            except OSError as error:
                self.skipTest(f"file symlink creation unavailable: {error}")

            findings = validate_content(root, allow_root_git=True)

        self.assertEqual(["CONTENT_GIT_DIR"], [item.code for item in findings])
        self.assertEqual(".git", findings[0].path)
        self.assert_values_redacted(findings, secret)

    def test_allow_root_git_does_not_exempt_temporary_git_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            git_directory = root / ".git"
            git_directory.mkdir()
            (git_directory / "objects").mkdir()
            (git_directory / "refs").mkdir()
            (git_directory / "HEAD").write_text(
                "ref: refs/heads/main\n", encoding="utf-8"
            )

            findings = validate_content(root, allow_root_git=True)

        self.assertEqual(["CONTENT_GIT_DIR"], [item.code for item in findings])
        self.assertEqual(".git", findings[0].path)

    def test_current_repository_git_metadata_is_verified_before_exemption(self) -> None:
        git_entry = ROOT / ".git"
        if not git_entry.exists():
            self.skipTest("current checkout has no root Git metadata entry")

        findings = validate_content(ROOT, allow_root_git=True)

        self.assertNotIn(
            ("CONTENT_GIT_DIR", ".git"),
            {(finding.code, finding.path) for finding in findings},
        )

    def test_repository_mode_accepts_verified_ordinary_root_git_directory(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            git_directory = root / ".git"
            git_directory.mkdir()
            (git_directory / "objects").mkdir()
            (git_directory / "refs").mkdir()
            (git_directory / "HEAD").write_text(
                "ref: refs/heads/main\n", encoding="utf-8"
            )

            with patch("validator.content._REFERENCE_REPOSITORY_ROOT", root):
                findings = validate_content(root, allow_root_git=True)

        self.assertNotIn(
            ("CONTENT_GIT_DIR", ".git"),
            {(finding.code, finding.path) for finding in findings},
        )

    def test_repository_mode_rejects_crafted_and_malformed_git_pointers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            common = base / "common.git"
            admin = common / "worktrees" / "crafted"
            root = base / "repository"
            root.mkdir()
            admin.mkdir(parents=True)
            (common / "objects").mkdir()
            (common / "refs").mkdir()
            (common / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
            (admin / "commondir").write_text("../..\n", encoding="utf-8")
            (admin / "gitdir").write_text(str(root / ".git") + "\n", encoding="utf-8")
            pointer = root / ".git"
            valid = f"gitdir: {admin}\n"
            invalid_cases = (
                f"gitdir: {admin}\nsecond line\n",
                "gitdir: missing-admin\n",
                "not-a-git-pointer\n",
            )
            with patch("validator.content._REFERENCE_REPOSITORY_ROOT", root):
                pointer.write_text(valid, encoding="utf-8")
                valid_findings = validate_content(root, allow_root_git=True)
                self.assertNotIn(
                    ("CONTENT_GIT_DIR", ".git"),
                    {(finding.code, finding.path) for finding in valid_findings},
                )

                for content in invalid_cases:
                    with self.subTest(content=content.splitlines()[0]):
                        pointer.write_text(content, encoding="utf-8")
                        findings = validate_content(root, allow_root_git=True)
                        self.assertIn(
                            ("CONTENT_GIT_DIR", ".git"),
                            {(finding.code, finding.path) for finding in findings},
                        )

                pointer.write_text(valid, encoding="utf-8")
                (admin / "gitdir").write_text(
                    str(base / "different.git") + "\n", encoding="utf-8"
                )
                mismatched = validate_content(root, allow_root_git=True)
                self.assertIn(
                    ("CONTENT_GIT_DIR", ".git"),
                    {(finding.code, finding.path) for finding in mismatched},
                )

    def test_repository_mode_rejects_pointer_target_through_directory_symlink(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            common = base / "common.git"
            admin = common / "worktrees" / "linked"
            root = base / "repository"
            root.mkdir()
            admin.mkdir(parents=True)
            (common / "objects").mkdir()
            (common / "refs").mkdir()
            (common / "HEAD").write_text(
                "ref: refs/heads/main\n", encoding="utf-8"
            )
            (admin / "commondir").write_text("../..\n", encoding="utf-8")
            (admin / "gitdir").write_text(
                str(root / ".git") + "\n", encoding="utf-8"
            )
            alias = base / "common-link"
            try:
                os.symlink(common, alias, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlink creation unavailable: {error}")
            (root / ".git").write_text(
                f"gitdir: {alias / 'worktrees' / 'linked'}\n", encoding="utf-8"
            )

            with patch("validator.content._REFERENCE_REPOSITORY_ROOT", root):
                findings = validate_content(root, allow_root_git=True)

        self.assertIn(
            ("CONTENT_GIT_DIR", ".git"),
            {(finding.code, finding.path) for finding in findings},
        )

    @unittest.skipUnless(os.name == "nt", "Windows junction fixture")
    def test_repository_mode_rejects_pointer_target_through_junction(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            common = base / "common.git"
            admin = common / "worktrees" / "linked"
            root = base / "repository"
            root.mkdir()
            admin.mkdir(parents=True)
            (common / "objects").mkdir()
            (common / "refs").mkdir()
            (common / "HEAD").write_text(
                "ref: refs/heads/main\n", encoding="utf-8"
            )
            (admin / "commondir").write_text("../..\n", encoding="utf-8")
            (admin / "gitdir").write_text(
                str(root / ".git") + "\n", encoding="utf-8"
            )
            alias = base / "common-junction"
            completed = subprocess.run(
                ["cmd.exe", "/d", "/c", "mklink", "/J", str(alias), str(common)],
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode != 0:
                detail = completed.stderr.strip() or completed.stdout.strip()
                self.skipTest(f"junction creation unavailable: {detail}")
            (root / ".git").write_text(
                f"gitdir: {alias / 'worktrees' / 'linked'}\n", encoding="utf-8"
            )

            with patch("validator.content._REFERENCE_REPOSITORY_ROOT", root):
                findings = validate_content(root, allow_root_git=True)

        self.assertIn(
            ("CONTENT_GIT_DIR", ".git"),
            {(finding.code, finding.path) for finding in findings},
        )

    def test_repository_mode_rejects_commondir_path_through_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            common = base / "common.git"
            admin = common / "worktrees" / "linked"
            root = base / "repository"
            root.mkdir()
            admin.mkdir(parents=True)
            (common / "objects").mkdir()
            (common / "refs").mkdir()
            (common / "HEAD").write_text(
                "ref: refs/heads/main\n", encoding="utf-8"
            )
            common_link = common / "worktrees" / "common-link"
            try:
                os.symlink(common, common_link, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlink creation unavailable: {error}")
            (admin / "commondir").write_text(
                "../common-link\n", encoding="utf-8"
            )
            (admin / "gitdir").write_text(
                str(root / ".git") + "\n", encoding="utf-8"
            )
            (root / ".git").write_text(
                f"gitdir: {admin}\n", encoding="utf-8"
            )

            with patch("validator.content._REFERENCE_REPOSITORY_ROOT", root):
                findings = validate_content(root, allow_root_git=True)

        self.assertIn(
            ("CONTENT_GIT_DIR", ".git"),
            {(finding.code, finding.path) for finding in findings},
        )

    def test_repository_mode_rejects_backpointer_path_through_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            common = base / "common.git"
            admin = common / "worktrees" / "linked"
            root = base / "repository"
            root.mkdir()
            admin.mkdir(parents=True)
            (common / "objects").mkdir()
            (common / "refs").mkdir()
            (common / "HEAD").write_text(
                "ref: refs/heads/main\n", encoding="utf-8"
            )
            pointer = root / ".git"
            pointer.write_text(f"gitdir: {admin}\n", encoding="utf-8")
            backpointer_link = base / "git-pointer-link"
            try:
                os.symlink(pointer, backpointer_link)
            except OSError as error:
                self.skipTest(f"file symlink creation unavailable: {error}")
            (admin / "commondir").write_text("../..\n", encoding="utf-8")
            (admin / "gitdir").write_text(
                str(backpointer_link) + "\n", encoding="utf-8"
            )

            with patch("validator.content._REFERENCE_REPOSITORY_ROOT", root):
                findings = validate_content(root, allow_root_git=True)

        self.assertIn(
            ("CONTENT_GIT_DIR", ".git"),
            {(finding.code, finding.path) for finding in findings},
        )

    def test_scandir_and_lstat_failures_are_redacted_io_findings(self) -> None:
        secret = "syn" + "thetic-io-detail-" + "N" * 24
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            blocked_directory = root / "blocked-directory"
            blocked_directory.mkdir()
            (blocked_directory / "outside.txt").write_text(secret, encoding="utf-8")
            blocked_file = root / "blocked-file.txt"
            blocked_file.write_text(secret, encoding="utf-8")
            original_scandir = os.scandir

            def failing_scandir(path):
                if Path(path) == blocked_directory:
                    raise OSError(secret)
                return original_scandir(path)

            with patch("validator.content.os.scandir", side_effect=failing_scandir):
                scandir_findings = validate_content(root)

            original_lstat = Path.lstat

            def failing_lstat(path):
                if Path(path) == blocked_file:
                    raise OSError(secret)
                return original_lstat(path)

            with patch.object(Path, "lstat", new=failing_lstat):
                lstat_findings = validate_content(root)

        for findings, expected_path in (
            (scandir_findings, "blocked-directory"),
            (lstat_findings, "blocked-file.txt"),
        ):
            with self.subTest(expected_path=expected_path):
                self.assertIn(
                    ("CONTENT_IO", expected_path),
                    {(finding.code, finding.path) for finding in findings},
                )
                self.assert_values_redacted(findings, secret)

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
        self.assert_values_redacted(findings, secret)


if __name__ == "__main__":
    unittest.main()
