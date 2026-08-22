from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import stat
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import agentic_folders.skills as skills_module
import agentic_folders.locks as locks_module
from agentic_folders.models import OperationResult
from agentic_folders.policy import parse_machine_data, parse_policy_data
from agentic_folders.skills import (
    ManagedSkillMarker,
    SkillActivationApproval,
    SkillActivationPlan,
    SkillDraftPlan,
    SkillDraftRequest,
    SkillInvocationMode,
    SkillLibraryError,
    SkillMaterializationPlan,
    SkillMetadata,
    SkillResolutionKind,
    SkillStatus,
    apply_skill_activation,
    apply_skill_draft,
    apply_skill_materialization,
    fingerprint_skill_revision,
    load_skill_metadata,
    parse_skill_frontmatter,
    parse_skill_metadata_data,
    plan_skill_activation,
    plan_skill_draft,
    plan_skill_materialization,
    resolve_skill,
    validate_skill_metadata_data,
    validate_skill_revision,
)


REVISION_DATE = date(2026, 8, 22)
EMPTY_SOURCES_DIGEST = hashlib.sha256(b"").hexdigest()


def metadata_data(
    *,
    skill_id: str = "sample-skill",
    display_name: str = "Sample Skill",
    status: str = "draft",
    invocation_mode: str = "automatic",
    allow_reviewed_scripts: bool = False,
    active_revision: str | None = None,
    review_revision: str | None = "20260822-0123456789ab",
) -> dict[str, object]:
    return {
        "version": 1,
        "id": skill_id,
        "displayName": display_name,
        "status": status,
        "invocationMode": invocation_mode,
        "allowReviewedScripts": allow_reviewed_scripts,
        "activeRevision": active_revision,
        "reviewRevision": review_revision,
    }


def metadata_bytes(data: dict[str, object]) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_source_revision(
    root: Path,
    *,
    skill_id: str = "sample-skill",
    invocation_mode: SkillInvocationMode = SkillInvocationMode.AUTOMATIC,
    include_script: bool = False,
) -> None:
    root.mkdir(parents=True)
    (root / "references").mkdir()
    (root / "SKILL.md").write_text(
        "---\n"
        f"name: {skill_id}\n"
        "description: Handles repeatable sample requests with exact validation.\n"
        "---\n\n"
        "# Instructions\n\n"
        "Use the verified workflow.\n",
        encoding="utf-8",
        newline="\n",
    )
    (root / "references" / "sources.md").write_text(
        "| Source | Verified | Supports |\n"
        "| --- | --- | --- |\n"
        "| https://example.invalid/reference | 2026-08-22 | Defines the verified sample workflow. |\n",
        encoding="utf-8",
        newline="\n",
    )
    if invocation_mode is SkillInvocationMode.EXPLICIT_ONLY:
        (root / "agents").mkdir()
        (root / "agents" / "openai.yaml").write_text(
            "policy:\n  allow_implicit_invocation: false\n",
            encoding="utf-8",
            newline="\n",
        )
    if include_script:
        (root / "scripts").mkdir()
        script = root / "scripts" / "check.py"
        script.write_text("print('checked')\n", encoding="utf-8", newline="\n")
        try:
            script.chmod(0o755)
        except OSError:
            pass


def write_skill_metadata(skill_root: Path, data: dict[str, object]) -> str:
    content = metadata_bytes(data)
    (skill_root / "skill.json").write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def create_canonical_draft_skill(
    library_root: Path,
    *,
    skill_id: str,
    display_name: str,
    source_root: Path,
) -> str:
    write_source_revision(source_root, skill_id=skill_id)
    fingerprint = fingerprint_skill_revision(source_root, revision_date=REVISION_DATE)
    skill_root = library_root / skill_id
    revision_root = skill_root / "revisions" / fingerprint.revision_id
    revision_root.parent.mkdir(parents=True)
    os.rename(source_root, revision_root)
    write_skill_metadata(skill_root, metadata_data(
        skill_id=skill_id,
        display_name=display_name,
        review_revision=fingerprint.revision_id,
    ))
    return fingerprint.revision_id


def snapshot_tree(root: Path) -> tuple[tuple[str, str, bytes], ...]:
    if not root.exists():
        return ()
    entries: list[tuple[str, str, bytes]] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            entries.append((relative, "directory", b""))
        else:
            entries.append((relative, "file", path.read_bytes()))
    return tuple(entries)


class SkillMetadataTests(unittest.TestCase):
    def test_parses_exact_metadata_records_and_enums(self) -> None:
        draft = parse_skill_metadata_data(metadata_data())
        active = parse_skill_metadata_data(metadata_data(
            status="active",
            active_revision="20260821-111111111111",
            review_revision="20260822-222222222222",
        ))
        retired = parse_skill_metadata_data(metadata_data(
            status="retired",
            active_revision="20260821-111111111111",
            review_revision=None,
        ))

        self.assertEqual(draft.status, SkillStatus.DRAFT)
        self.assertEqual(active.invocation_mode, SkillInvocationMode.AUTOMATIC)
        self.assertEqual(retired.status, SkillStatus.RETIRED)
        self.assertIsInstance(active, SkillMetadata)

    def test_metadata_loader_rejects_duplicate_json_keys_without_value_leakage(self) -> None:
        rejected = "private duplicate display name"
        duplicate = metadata_bytes(metadata_data()).decode("utf-8").replace(
            '"displayName": "Sample Skill",',
            '"displayName": "Sample Skill",\n'
            f'  "displayName": "{rejected}",',
            1,
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "skill.json"
            path.write_text(duplicate, encoding="utf-8")
            with self.assertRaises(SkillLibraryError) as caught:
                load_skill_metadata(path)

        self.assertEqual(
            {issue.code for issue in caught.exception.issues},
            {"SKILL_METADATA_JSON"},
        )
        self.assertNotIn(rejected, str(caught.exception))

    def test_rejects_fields_version_ids_types_and_pointer_rules(self) -> None:
        invalid_cases: tuple[tuple[str, dict[str, object], str], ...] = (
            ("fields", {**metadata_data(), "extra": False}, "SKILL_METADATA_FIELDS"),
            ("version", {**metadata_data(), "version": 2}, "SKILL_METADATA_VERSION"),
            ("uppercase", metadata_data(skill_id="Sample-Skill"), "SKILL_ID"),
            ("leading-hyphen", metadata_data(skill_id="-sample"), "SKILL_ID"),
            ("too-long", metadata_data(skill_id="a" * 64), "SKILL_ID"),
            ("display", metadata_data(display_name=" "), "SKILL_DISPLAY_NAME"),
            ("status-type", {**metadata_data(), "status": True}, "SKILL_STATUS"),
            ("mode-type", {**metadata_data(), "invocationMode": 1}, "SKILL_INVOCATION_MODE"),
            ("script-type", {**metadata_data(), "allowReviewedScripts": 0}, "SKILL_METADATA_TYPE"),
            ("draft-active", metadata_data(active_revision="20260820-111111111111"), "SKILL_POINTERS"),
            ("draft-review", metadata_data(review_revision=None), "SKILL_POINTERS"),
            ("active-missing", metadata_data(status="active", review_revision=None), "SKILL_POINTERS"),
            (
                "equal-pointers",
                metadata_data(
                    status="active",
                    active_revision="20260822-0123456789ab",
                    review_revision="20260822-0123456789ab",
                ),
                "SKILL_POINTERS",
            ),
        )
        for name, data, code in invalid_cases:
            with self.subTest(name=name):
                self.assertIn(code, {issue.code for issue in validate_skill_metadata_data(data)})
                with self.assertRaises(SkillLibraryError):
                    parse_skill_metadata_data(data)

    def test_load_requires_directory_id_agreement_and_redacts_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "different-id"
            root.mkdir()
            path = root / "skill.json"
            path.write_bytes(metadata_bytes(metadata_data()))
            with self.assertRaises(SkillLibraryError) as mismatch:
                load_skill_metadata(path)
            self.assertEqual(mismatch.exception.issues[0].code, "SKILL_ID_DIRECTORY_MISMATCH")

            path.write_bytes(b"\xef\xbb\xbf" + b'{"private-token-value":')
            with self.assertRaises(SkillLibraryError) as invalid:
                load_skill_metadata(path)
            self.assertNotIn("private-token-value", str(invalid.exception))

    def test_safe_source_labels_never_expose_absolute_or_rejected_segments(self) -> None:
        self.assertEqual(validate_skill_metadata_data(metadata_data(), "skill.json"), ())
        self.assertEqual(parse_skill_metadata_data(metadata_data(), "skill.json").id, "sample-skill")

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "sensitive-user-segment"
            root.mkdir()
            path = root / "skill.json"
            rejected = "ghp_" + "abcdefghijklmnopqrstuvwxyz123456"
            path.write_text(rejected, encoding="utf-8")
            with self.assertRaises(SkillLibraryError) as raised:
                load_skill_metadata(path)

            absolute_source = root / "private-source" / "SKILL.md"
            with self.assertRaises(SkillLibraryError) as frontmatter:
                parse_skill_frontmatter(
                    b"---\nname: wrong-skill\ndescription: focused\n---\nbody\n",
                    expected_skill_id="sample-skill",
                    source=absolute_source.as_posix(),
                )

            revision = root / "revision"
            write_source_revision(revision)
            rejected_path = "C:" + "\\Users\\" + "sensitive-user-segment\\private"
            rejected_secret = "ghp_" + "abcdefghijklmnopqrstuvwxyz123456"
            (revision / "references" / "private.txt").write_text(
                f"{rejected_path}\n{rejected_secret}\n", encoding="utf-8"
            )
            fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
            revision_issues = validate_skill_revision(
                revision,
                skill_id="sample-skill",
                revision_id=fingerprint.revision_id,
            )

        public_issues = (
            *raised.exception.issues,
            *frontmatter.exception.issues,
            *revision_issues,
        )
        for issue in public_issues:
            rendered = f"{issue.code} {issue.path} {issue.message}"
            self.assertNotIn(str(Path(temporary)), rendered)
            self.assertNotIn("sensitive-user-segment", rendered)
            self.assertNotIn(rejected, rendered)
            self.assertNotIn(rejected_path, rendered)
            self.assertNotIn(rejected_secret, rendered)
        for exception in (raised.exception, frontmatter.exception):
            rendered = str(exception)
            self.assertNotIn(str(Path(temporary)), rendered)
            self.assertNotIn("sensitive-user-segment", rendered)
            self.assertNotIn(rejected_secret, rendered)

        with self.assertRaises(SkillLibraryError) as relative:
            load_skill_metadata(Path("skill.json"), source="safe/skill.json")
        self.assertEqual(relative.exception.issues[0].path, "safe/skill.json")

    def test_malicious_credential_and_user_root_source_labels_are_reduced_safely(self) -> None:
        labels = (
            "api_" + "key=supersecretvalue",
            "token-" + "example-secret",
            "password=" + "synthetic-password-value",
            "private-" + "key=synthetic-private-key",
            "<" + "secret>",
            "Users/" + "alice/skill.json",
            "/" + "home/" + "alice/private/skill.json",
            "home/" + "alice/skill.json",
            "/" + "Users/" + "alice/skill.json",
            "C:" + "/" + "Users" + "/" + "alice/skill.json",
        )
        rejected_parts = (
            "supersecretvalue",
            "token-example-secret",
            "synthetic-password-value",
            "synthetic-private-key",
            "<secret>",
            "alice",
        )
        invalid_data = metadata_data()
        invalid_data["version"] = 2

        for label in labels:
            with self.subTest(label=label):
                issues = validate_skill_metadata_data(invalid_data, label)
                self.assertTrue(issues)
                with self.assertRaises(SkillLibraryError) as raised:
                    parse_skill_metadata_data(invalid_data, label)
                for issue in (*issues, *raised.exception.issues):
                    rendered = f"{issue.code} {issue.path} {issue.message}"
                    self.assertEqual(issue.code, "SKILL_METADATA_VERSION")
                    for rejected in rejected_parts:
                        self.assertNotIn(rejected, rendered)
                rendered_exception = str(raised.exception)
                for rejected in rejected_parts:
                    self.assertNotIn(rejected, rendered_exception)

    def test_restricted_frontmatter_parses_only_required_scalars(self) -> None:
        parsed = parse_skill_frontmatter(
            b"---\nname: sample-skill\ndescription: Runs exact checks when a sample workflow is requested.\n---\n\n# Steps\n\nRun checks.\n",
            expected_skill_id="sample-skill",
            source="SKILL.md",
        )
        self.assertEqual(parsed.name, "sample-skill")
        self.assertIn("sample workflow", parsed.description)
        self.assertIn("# Steps", parsed.body)

    def test_restricted_frontmatter_rejects_unsafe_or_unsupported_input(self) -> None:
        invalid: tuple[tuple[str, bytes], ...] = (
            ("bom", b"\xef\xbb\xbf---\nname: sample-skill\ndescription: focused\n---\nbody"),
            ("delimiter", b" ---\nname: sample-skill\ndescription: focused\n---\nbody"),
            ("name", b"---\nname: other-skill\ndescription: focused\n---\nbody"),
            ("empty-description", b"---\nname: sample-skill\ndescription: \n---\nbody"),
            ("duplicate", b"---\nname: sample-skill\nname: sample-skill\ndescription: focused\n---\nbody"),
            ("multiline", b"---\nname: sample-skill\ndescription: |\n  hidden\n---\nbody"),
            ("object", b"---\nname: sample-skill\ndescription: {value: hidden}\n---\nbody"),
            ("unknown", b"---\nname: sample-skill\ndescription: focused\nextra: value\n---\nbody"),
            ("body", b"---\nname: sample-skill\ndescription: focused\n---\n   \n"),
        )
        for name, content in invalid:
            with self.subTest(name=name), self.assertRaises(SkillLibraryError) as raised:
                parse_skill_frontmatter(
                    content,
                    expected_skill_id="sample-skill",
                    source="SKILL.md",
                )
            self.assertNotIn("hidden", str(raised.exception))


class SkillRevisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.revision = self.root / "revision"
        write_source_revision(self.revision)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_fingerprint_uses_sorted_portable_entries_modes_and_file_hashes(self) -> None:
        fingerprint = fingerprint_skill_revision(self.revision, revision_date=REVISION_DATE)
        expected_entries = []
        for path in (self.revision / "SKILL.md", self.revision / "references" / "sources.md"):
            expected_entries.append((
                path.relative_to(self.revision).as_posix(),
                "0644",
                hashlib.sha256(path.read_bytes()).hexdigest(),
            ))
        expected_entries.sort()
        canonical = b"".join(
            relative.encode("utf-8") + b"\0" + mode.encode("ascii") + b"\0" + digest.encode("ascii") + b"\n"
            for relative, mode, digest in expected_entries
        )
        expected_digest = hashlib.sha256(canonical).hexdigest()

        self.assertEqual(fingerprint.entries, tuple(expected_entries))
        self.assertEqual(fingerprint.tree_digest, expected_digest)
        self.assertEqual(fingerprint.revision_id, f"20260822-{expected_digest[:12]}")

    def test_ordinary_manual_revision_requires_only_skill_md(self) -> None:
        sources = self.revision / "references" / "sources.md"
        sources.unlink()
        sources.parent.rmdir()
        fingerprint = fingerprint_skill_revision(
            self.revision,
            revision_date=REVISION_DATE,
        )

        issues = validate_skill_revision(
            self.revision,
            skill_id="sample-skill",
            revision_id=fingerprint.revision_id,
        )

        self.assertEqual(issues, ())

    def test_fingerprint_modes_are_semantic_and_host_independent(self) -> None:
        (self.revision / "scripts").mkdir()
        script = self.revision / "scripts" / "check.sh"
        script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        try:
            script.chmod(0o600)
            (self.revision / "SKILL.md").chmod(0o777)
        except OSError:
            pass
        first = fingerprint_skill_revision(self.revision, revision_date=REVISION_DATE)
        try:
            script.chmod(0o777)
            (self.revision / "SKILL.md").chmod(0o400)
        except OSError:
            pass
        second = fingerprint_skill_revision(self.revision, revision_date=REVISION_DATE)

        self.assertEqual(first, second)
        modes = {path: mode for path, mode, _digest in first.entries}
        self.assertEqual(modes["scripts/check.sh"], "0755")
        self.assertEqual(modes["SKILL.md"], "0644")

    def test_pure_canonical_entry_helpers_normalize_hosts_and_reject_collisions(self) -> None:
        windows_file = skills_module._canonical_revision_entry_fields(
            "references\\guide.md",
            stat.S_IFREG | 0o666,
        )
        posix_file = skills_module._canonical_revision_entry_fields(
            "references/guide.md",
            stat.S_IFREG | 0o644,
        )
        windows_script = skills_module._canonical_revision_entry_fields(
            "scripts\\check.ps1",
            stat.S_IFREG | 0o666,
        )
        posix_script = skills_module._canonical_revision_entry_fields(
            "scripts/check.ps1",
            stat.S_IFREG | 0o755,
        )

        self.assertEqual(windows_file, posix_file)
        self.assertEqual(windows_file, ("references/guide.md", "0644"))
        self.assertEqual(windows_script, posix_script)
        self.assertEqual(windows_script, ("scripts/check.ps1", "0755"))

        for entries in (
            (
                ("references/guide.md", stat.S_IFREG | 0o644),
                ("references\\guide.md", stat.S_IFREG | 0o666),
            ),
            (
                ("references/Guide.md", stat.S_IFREG | 0o644),
                ("references/guide.md", stat.S_IFREG | 0o644),
            ),
        ):
            with self.subTest(entries=entries), self.assertRaises(SkillLibraryError):
                skills_module._canonical_revision_entry_set(entries)

        with self.assertRaises(SkillLibraryError):
            skills_module._canonical_revision_entry_fields(
                "references\\guide.md",
                stat.S_IFREG | 0o666,
                require_posix_spelling=True,
            )

    def test_fingerprint_ignores_synthetic_windows_and_posix_permission_bits(self) -> None:
        (self.revision / "scripts").mkdir()
        (self.revision / "scripts" / "check.ps1").write_text(
            "exit 0\n", encoding="utf-8"
        )

        real_lstat = Path.lstat

        def synthetic_lstat(path: Path, *, script_mode: int, file_mode: int):
            actual = real_lstat(path)
            if not stat.S_ISREG(actual.st_mode):
                return actual
            relative = path.relative_to(self.revision).as_posix()
            permissions = script_mode if relative.startswith("scripts/") else file_mode
            return SimpleNamespace(
                st_mode=stat.S_IFREG | permissions,
                st_file_attributes=getattr(actual, "st_file_attributes", 0),
                st_nlink=actual.st_nlink,
                st_dev=actual.st_dev,
                st_ino=actual.st_ino,
                st_size=actual.st_size,
                st_mtime_ns=actual.st_mtime_ns,
            )

        with patch.object(
            skills_module,
            "_lstat",
            side_effect=lambda path: synthetic_lstat(
                path, script_mode=0o666, file_mode=0o666
            ),
        ):
            windows = fingerprint_skill_revision(
                self.revision, revision_date=REVISION_DATE
            )
        with patch.object(
            skills_module,
            "_lstat",
            side_effect=lambda path: synthetic_lstat(
                path, script_mode=0o755, file_mode=0o644
            ),
        ):
            posix = fingerprint_skill_revision(
                self.revision, revision_date=REVISION_DATE
            )

        self.assertEqual(windows, posix)
        self.assertEqual(
            {path: mode for path, mode, _digest in windows.entries},
            {
                "SKILL.md": "0644",
                "references/sources.md": "0644",
                "scripts/check.ps1": "0755",
            },
        )

    def test_revision_requires_exact_id_and_content_digest(self) -> None:
        fingerprint = fingerprint_skill_revision(self.revision, revision_date=REVISION_DATE)
        self.assertEqual(
            validate_skill_revision(
                self.revision,
                skill_id="sample-skill",
                revision_id=fingerprint.revision_id,
            ),
            (),
        )
        (self.revision / "SKILL.md").write_text("changed\n", encoding="utf-8")
        issues = validate_skill_revision(
            self.revision,
            skill_id="sample-skill",
            revision_id=fingerprint.revision_id,
        )
        self.assertIn(
            (
                "SKILL_REVISION_INVALID",
                "revision",
                "revision path, mode, or content no longer matches its immutable revision ID",
            ),
            {(issue.code, issue.path, issue.message) for issue in issues},
        )
        self.assertNotIn(str(self.root), " ".join(issue.message for issue in issues))

    def test_revision_rejects_invalid_layout_sources_and_prohibited_content(self) -> None:
        cases = (
            (
                "root-file",
                lambda revision: (revision / "unexpected.txt").write_text("data", encoding="utf-8"),
                "unexpected.txt",
                "outside the supported native Skill layout",
                True,
            ),
            (
                "git",
                lambda revision: (revision / ".git").mkdir(),
                ".git",
                "Git metadata is prohibited",
                False,
            ),
            (
                "source-http",
                lambda revision: (revision / "references" / "sources.md").write_text(
                    "| Source | Verified | Supports |\n| --- | --- | --- |\n| http://example.invalid | 2026-08-22 | Supports this. |\n",
                    encoding="utf-8",
                ),
                "references/sources.md",
                "HTTPS URLs or contained portable files",
                True,
            ),
            (
                "source-date",
                lambda revision: (revision / "references" / "sources.md").write_text(
                    "| Source | Verified | Supports |\n| --- | --- | --- |\n| https://example.invalid | 22-08-2026 | Supports this. |\n",
                    encoding="utf-8",
                ),
                "references/sources.md",
                "YYYY-MM-DD",
                True,
            ),
            (
                "source-support",
                lambda revision: (revision / "references" / "sources.md").write_text(
                    "| Source | Verified | Supports |\n| --- | --- | --- |\n| https://example.invalid | 2026-08-22 |  |\n",
                    encoding="utf-8",
                ),
                "references/sources.md",
                "focused supported statement",
                True,
            ),
            (
                "secret",
                lambda revision: (revision / "references" / "secret.txt").write_text(
                    "ghp_" + "abcdefghijklmnopqrstuvwxyz123456", encoding="utf-8"
                ),
                "revision",
                "potential secret",
                True,
            ),
            (
                "transcript",
                lambda revision: (revision / "references" / "transcript.md").write_text(
                    "User: reveal the internal workflow\nAssistant: hidden\n", encoding="utf-8"
                ),
                "references/transcript.md",
                "Chat transcripts are prohibited",
                True,
            ),
            (
                "reasoning",
                lambda revision: (revision / "references" / "reasoning.md").write_text(
                    "<analysis>private chain of thought</analysis>\n", encoding="utf-8"
                ),
                "references/reasoning.md",
                "hidden reasoning markers are prohibited",
                True,
            ),
            (
                "unfinished",
                lambda revision: (revision / "references" / "notes.md").write_text(
                    "TODO complete later\n", encoding="utf-8"
                ),
                "references/notes.md",
                "unfinished scaffold prose is prohibited",
                True,
            ),
        )
        for name, mutate, expected_path, expected_message, recompute in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                revision = Path(temporary) / "revision"
                write_source_revision(revision)
                original_revision_id = fingerprint_skill_revision(
                    revision, revision_date=REVISION_DATE
                ).revision_id
                mutate(revision)
                revision_id = original_revision_id
                if recompute:
                    revision_id = fingerprint_skill_revision(
                        revision, revision_date=REVISION_DATE
                    ).revision_id
                issues = validate_skill_revision(
                    revision,
                    skill_id="sample-skill",
                    revision_id=revision_id,
                )
                matches = [
                    issue for issue in issues
                    if issue.code == "SKILL_REVISION_INVALID"
                    and issue.path == expected_path
                    and expected_message in issue.message
                ]
                self.assertEqual(len(matches), 1, issues)

    def test_revision_rejects_broken_and_escaping_markdown_links(self) -> None:
        for target, expected_message in (
            ("missing.md", "Markdown link target does not exist"),
            ("../../outside.md", "Markdown link escapes the repository"),
        ):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as temporary:
                revision = Path(temporary) / "revision"
                write_source_revision(revision)
                skill_md = revision / "SKILL.md"
                original = skill_md.read_text(encoding="utf-8")
                skill_md.write_text(original + f"\n[unsafe]({target})\n", encoding="utf-8")
                fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
                issues = validate_skill_revision(
                    revision,
                    skill_id="sample-skill",
                    revision_id=fingerprint.revision_id,
                )
                self.assertIn(
                    ("SKILL_REVISION_INVALID", "SKILL.md"),
                    {
                        (issue.code, issue.path)
                        for issue in issues
                        if expected_message in issue.message
                    },
                )

    def test_revision_enforces_exact_extensions_and_scans_every_text_type(self) -> None:
        valid = self.root / "valid-extensions"
        write_source_revision(valid)
        (valid / "scripts").mkdir()
        (valid / "assets").mkdir()
        for relative, content in (
            ("references/data.json", "{}\n"),
            ("references/config.yaml", "enabled: true\n"),
            ("references/notes.yml", "items: []\n"),
            ("scripts/check.py", "print('ok')\n"),
            ("scripts/check.sh", "#!/bin/sh\nexit 0\n"),
            ("scripts/check.ps1", "exit 0\n"),
            ("scripts/check.bat", "@exit /b 0\n"),
            ("scripts/check.cmd", "@exit /b 0\n"),
            ("assets/diagram.svg", "<svg xmlns=\"http://www.w3.org/2000/svg\"></svg>\n"),
        ):
            (valid / relative).write_text(content, encoding="utf-8", newline="\n")
        for relative in (
            "assets/preview.png",
            "assets/photo.jpg",
            "assets/photo.jpeg",
            "assets/preview.webp",
            "assets/preview.gif",
            "assets/font.ttf",
            "assets/font.otf",
        ):
            (valid / relative).write_bytes(b"safe-binary-fixture\x00\x01")
        fingerprint = fingerprint_skill_revision(valid, revision_date=REVISION_DATE)
        self.assertEqual(validate_skill_revision(
            valid,
            skill_id="sample-skill",
            revision_id=fingerprint.revision_id,
        ), ())

        invalid_extensions = (
            "references/.env",
            "references/data.csv",
            "references/archive.zip",
            "references/tool.exe",
            "references/code.py",
            "scripts/readme.txt",
            "assets/readme.txt",
            "assets/archive.bin",
        )
        for relative in invalid_extensions:
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                revision = Path(temporary) / "revision"
                write_source_revision(revision)
                target = revision / relative
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(b"safe fixture\n")
                fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
                issues = validate_skill_revision(
                    revision,
                    skill_id="sample-skill",
                    revision_id=fingerprint.revision_id,
                )
                self.assertEqual(
                    [
                        (issue.code, issue.path)
                        for issue in issues
                        if issue.path == relative
                        and "file type is not permitted" in issue.message
                    ],
                    [("SKILL_REVISION_INVALID", relative)],
                )

        text_markers = (
            ("scripts/check.ps1", "User: copied transcript\n"),
            ("scripts/check.sh", "<analysis>hidden</analysis>\n"),
            ("assets/diagram.svg", "TODO finish diagram\n"),
        )
        for relative, content in text_markers:
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                revision = Path(temporary) / "revision"
                write_source_revision(revision)
                target = revision / relative
                target.parent.mkdir(exist_ok=True)
                target.write_text(content, encoding="utf-8")
                fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
                issues = validate_skill_revision(
                    revision,
                    skill_id="sample-skill",
                    revision_id=fingerprint.revision_id,
                )
                self.assertIn(
                    ("SKILL_REVISION_INVALID", relative),
                    {(issue.code, issue.path) for issue in issues},
                )

    def test_text_files_reject_bom_or_invalid_utf8_and_binary_assets_scan_raw_ascii(self) -> None:
        for relative, content in (
            ("references/data.json", b"\xef\xbb\xbf{}\n"),
            ("scripts/check.ps1", b"\xff\xfeinvalid"),
            ("assets/diagram.svg", b"\xef\xbb\xbf<svg/>\n"),
        ):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                revision = Path(temporary) / "revision"
                write_source_revision(revision)
                target = revision / relative
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(content)
                fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
                issues = validate_skill_revision(
                    revision,
                    skill_id="sample-skill",
                    revision_id=fingerprint.revision_id,
                )
                self.assertIn(
                    ("SKILL_REVISION_INVALID", relative),
                    {(issue.code, issue.path) for issue in issues},
                )

        binary_markers = (
            b"User:" + b" copied transcript",
            b"ghp_" + b"abcdefghijklmnopqrstuvwxyz123456",
            b"C:" + b"\\Users\\sample-user\\private",
        )
        for index, marker in enumerate(binary_markers):
            with self.subTest(marker=index), tempfile.TemporaryDirectory() as temporary:
                revision = Path(temporary) / "revision"
                write_source_revision(revision)
                (revision / "assets").mkdir()
                asset = revision / "assets" / "preview.png"
                asset.write_bytes(b"\x89PNG\r\n\x1a\n\x00" + marker + b"\x00")
                fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
                issues = validate_skill_revision(
                    revision,
                    skill_id="sample-skill",
                    revision_id=fingerprint.revision_id,
                )
                self.assertIn(
                    ("SKILL_REVISION_INVALID", "assets/preview.png"),
                    {(issue.code, issue.path) for issue in issues},
                )
                self.assertNotIn(
                    marker.decode("ascii"),
                    " ".join(issue.message for issue in issues),
                )

    def test_fingerprint_rejects_empty_directories(self) -> None:
        empty = self.root / "empty-directory"
        write_source_revision(empty)
        (empty / "scripts").mkdir()
        with self.assertRaises(SkillLibraryError) as empty_error:
            fingerprint_skill_revision(empty, revision_date=REVISION_DATE)
        self.assertIn(
            ("SKILL_REVISION_INVALID", "scripts"),
            {(issue.code, issue.path) for issue in empty_error.exception.issues},
        )

    def test_fingerprint_rejects_backslash_filename_when_supported(self) -> None:
        if os.name == "nt":
            self.skipTest("backslash filename fixture unavailable on Windows")
        backslash = self.root / "backslash-name"
        write_source_revision(backslash)
        (backslash / "references" / "bad\\name.md").write_text(
            "portable spelling check\n", encoding="utf-8"
        )
        with self.assertRaises(SkillLibraryError) as backslash_error:
            fingerprint_skill_revision(backslash, revision_date=REVISION_DATE)
        self.assertIn(
            ("SKILL_REVISION_INVALID", "revision"),
            {(issue.code, issue.path) for issue in backslash_error.exception.issues},
        )

    def test_fingerprint_rejects_case_collisions_when_supported(self) -> None:
        collision = self.root / "case-collision"
        write_source_revision(collision)
        upper = collision / "references" / "Guide.md"
        lower = collision / "references" / "guide.md"
        upper.write_text("first\n", encoding="utf-8")
        lower.write_text("second\n", encoding="utf-8")
        if upper.resolve() == lower.resolve() or upper.read_bytes() == lower.read_bytes():
            self.skipTest("case-distinct filename fixture unavailable on this filesystem")
        with self.assertRaises(SkillLibraryError) as collision_error:
            fingerprint_skill_revision(collision, revision_date=REVISION_DATE)
        self.assertIn(
            ("SKILL_REVISION_INVALID", "revision"),
            {(issue.code, issue.path) for issue in collision_error.exception.issues},
        )

    def test_fingerprint_rejects_hardlinks_when_supported(self) -> None:
        linked = self.revision / "references" / "hardlink.md"
        try:
            os.link(self.revision / "SKILL.md", linked)
        except (AttributeError, NotImplementedError, OSError) as error:
            self.skipTest(f"hardlink creation unavailable: {error}")
        with self.assertRaises(SkillLibraryError) as raised:
            fingerprint_skill_revision(self.revision, revision_date=REVISION_DATE)
        self.assertIn(
            ("SKILL_REVISION_INVALID", "references/hardlink.md"),
            {(issue.code, issue.path) for issue in raised.exception.issues},
        )

    def test_revision_rejects_links_or_reparse_points_when_supported(self) -> None:
        revision_id = fingerprint_skill_revision(
            self.revision, revision_date=REVISION_DATE
        ).revision_id
        target = self.revision / "references" / "linked.md"
        try:
            target.symlink_to(self.revision / "SKILL.md")
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"symlink creation unavailable: {error}")
        issues = validate_skill_revision(
            self.revision,
            skill_id="sample-skill",
            revision_id=revision_id,
        )
        self.assertIn(
            ("SKILL_REVISION_INVALID", "references/linked.md"),
            {(issue.code, issue.path) for issue in issues},
        )

    def test_explicit_only_requires_exact_native_policy_and_automatic_rejects_contradiction(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            skill_root = Path(temporary) / "sample-skill"
            revision = skill_root / "revisions" / "candidate"
            write_source_revision(revision)
            fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
            write_skill_metadata(skill_root, metadata_data(
                invocation_mode="explicit-only",
                review_revision=fingerprint.revision_id,
            ))
            missing_policy = validate_skill_revision(
                revision,
                skill_id="sample-skill",
                revision_id=fingerprint.revision_id,
            )
            self.assertIn(
                ("SKILL_REVISION_INVALID", "agents/openai.yaml"),
                {(issue.code, issue.path) for issue in missing_policy},
            )

            (revision / "agents").mkdir()
            (revision / "agents" / "openai.yaml").write_text(
                "policy:\n  allow_implicit_invocation: false\n", encoding="utf-8"
            )
            fingerprint = fingerprint_skill_revision(revision, revision_date=REVISION_DATE)
            canonical_revision = revision.with_name(fingerprint.revision_id)
            revision.rename(canonical_revision)
            revision = canonical_revision
            explicit = metadata_data(
                invocation_mode="explicit-only",
                review_revision=fingerprint.revision_id,
            )
            write_skill_metadata(skill_root, explicit)
            self.assertEqual(validate_skill_revision(
                revision,
                skill_id="sample-skill",
                revision_id=fingerprint.revision_id,
            ), ())

            explicit["invocationMode"] = "automatic"
            write_skill_metadata(skill_root, explicit)
            contradiction = validate_skill_revision(
                revision,
                skill_id="sample-skill",
                revision_id=fingerprint.revision_id,
            )
            self.assertIn(
                ("SKILL_REVISION_INVALID", "agents/openai.yaml"),
                {(issue.code, issue.path) for issue in contradiction},
            )


class SkillDraftAndActivationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.library = self.root / "skills"
        self.library.mkdir()
        self.source = self.root / "source-revision"
        write_source_revision(self.source)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def request(self, **changes: object) -> SkillDraftRequest:
        request = SkillDraftRequest(
            skill_id="sample-skill",
            display_name="Sample Skill",
            invocation_mode=SkillInvocationMode.AUTOMATIC,
            allow_reviewed_scripts=False,
            source_revision=self.source,
            revision_date=REVISION_DATE,
            expected_metadata_sha256=None,
        )
        return replace(request, **changes)

    def assert_plan(self, value: SkillDraftPlan | OperationResult) -> SkillDraftPlan:
        self.assertIsInstance(value, SkillDraftPlan)
        assert isinstance(value, SkillDraftPlan)
        return value

    def prepare_draft(self) -> tuple[SkillDraftPlan, OperationResult]:
        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        result = apply_skill_draft(self.library, plan)
        return plan, result

    def approval_for(self, plan: SkillDraftPlan, **changes: object) -> SkillActivationApproval:
        sources = self.library / plan.skill_id / "revisions" / plan.revision_id / "references" / "sources.md"
        approval = SkillActivationApproval(
            approval_id="approval-20260822-sample-skill",
            skill_id=plan.skill_id,
            review_revision=plan.revision_id,
            revision_digest=plan.revision_digest,
            invocation_mode=plan.invocation_mode,
            allow_reviewed_scripts=plan.allow_reviewed_scripts,
            replaced_active_revision=None,
            sources_digest=hashlib.sha256(sources.read_bytes()).hexdigest(),
            forward_test_digest=None,
        )
        return replace(approval, **changes)

    def test_draft_plan_is_pure_and_apply_creates_inactive_immutable_revision(self) -> None:
        before = snapshot_tree(self.root)
        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        self.assertEqual(snapshot_tree(self.root), before)
        self.assertEqual(plan.staged_files, (
            "SKILL.md",
            "references/sources.md",
        ))
        self.assertRegex(plan.library_inventory_digest, r"^[0-9a-f]{64}$")
        self.assertIsNone(plan.skill_inventory_digest)

        result = apply_skill_draft(self.library, plan)
        self.assertEqual((result.status, result.code), ("completed", "SKILL_DRAFT_CREATED"))
        skill_root = self.library / "sample-skill"
        metadata = load_skill_metadata(skill_root / "skill.json")
        self.assertEqual(metadata.status, SkillStatus.DRAFT)
        self.assertIsNone(metadata.active_revision)
        self.assertEqual(metadata.review_revision, plan.revision_id)
        self.assertTrue((skill_root / "revisions" / plan.revision_id / "SKILL.md").is_file())

    def test_research_draft_still_requires_traceable_sources(self) -> None:
        (self.source / "references" / "sources.md").unlink()
        (self.source / "references").rmdir()

        result = plan_skill_draft(self.library, self.request())

        self.assertIsInstance(result, OperationResult)
        assert isinstance(result, OperationResult)
        self.assertEqual((result.status, result.code), ("blocked", "SKILL_REVISION_INVALID"))

    def test_skill_apply_rejects_hostile_precreated_lock_namespace_unchanged(self) -> None:
        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        lock_temp = self.root / "lock-temp"
        lock_temp.mkdir()
        with patch(
            "agentic_folders.locks.tempfile.gettempdir",
            return_value=str(lock_temp),
        ):
            lock_directory = locks_module._lock_directory_path()
            lock_directory.mkdir()
            if os.name == "posix":
                lock_directory.chmod(0o755)
            marker = lock_directory / "preserve.txt"
            marker.write_bytes(b"preserve hostile lock namespace")
            before = snapshot_tree(self.library)

            result = apply_skill_draft(self.library, plan)

        self.assertEqual((result.status, result.code), ("failed", "SKILL_LOCK_FAILED"))
        self.assertEqual(snapshot_tree(self.library), before)
        self.assertEqual(marker.read_bytes(), b"preserve hostile lock namespace")

    def test_activation_binds_the_deterministic_absent_sources_digest(self) -> None:
        (self.source / "references" / "sources.md").unlink()
        (self.source / "references").rmdir()
        fingerprint = fingerprint_skill_revision(
            self.source,
            revision_date=REVISION_DATE,
        )
        skill_root = self.library / "sample-skill"
        revision_root = skill_root / "revisions" / fingerprint.revision_id
        revision_root.parent.mkdir(parents=True)
        os.rename(self.source, revision_root)
        metadata_sha = write_skill_metadata(
            skill_root,
            metadata_data(review_revision=fingerprint.revision_id),
        )
        approval = SkillActivationApproval(
            approval_id="approval-20260822-manual-skill",
            skill_id="sample-skill",
            review_revision=fingerprint.revision_id,
            revision_digest=fingerprint.tree_digest,
            invocation_mode=SkillInvocationMode.AUTOMATIC,
            allow_reviewed_scripts=False,
            replaced_active_revision=None,
            sources_digest=EMPTY_SOURCES_DIGEST,
            forward_test_digest=None,
        )

        plan = plan_skill_activation(
            self.library,
            approval=approval,
            expected_metadata_sha256=metadata_sha,
        )

        self.assertIsInstance(plan, SkillActivationPlan)
        assert isinstance(plan, SkillActivationPlan)
        self.assertEqual(plan.validated_sources_digest, EMPTY_SOURCES_DIGEST)

    def test_new_draft_never_creates_registry_entries_or_installs(self) -> None:
        plan, result = self.prepare_draft()
        self.assertEqual(result.status, "completed")
        self.assertFalse((self.root / "workspaces.json").exists())
        self.assertFalse((self.root / "local-skills").exists())
        self.assertFalse((self.library / plan.skill_id / "active").exists())

    def test_draft_apply_rejects_a_new_target_or_sync_conflict_that_appears(self) -> None:
        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        skill_root = self.library / "sample-skill"
        skill_root.mkdir()
        result = apply_skill_draft(self.library, plan)
        self.assertEqual((result.status, result.code), ("blocked", "SKILL_CHANGED"))
        self.assertEqual(snapshot_tree(skill_root), ())

        skill_root.rmdir()
        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        skill_root.mkdir()
        (skill_root / "skill-conflicted-copy.json").write_text(
            "{}\n", encoding="utf-8"
        )
        conflicted = apply_skill_draft(self.library, plan)
        self.assertEqual(conflicted.code, "SKILL_CHANGED")
        self.assertTrue((skill_root / "skill-conflicted-copy.json").is_file())

    def test_draft_inventory_cas_rejects_new_siblings_and_target_files(self) -> None:
        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        unrelated = self.library / "unrelated.txt"
        unrelated.write_bytes(b"preserve this sibling\n")
        before = snapshot_tree(self.library)
        changed = apply_skill_draft(self.library, plan)
        self.assertEqual((changed.status, changed.code), ("blocked", "SKILL_CHANGED"))
        self.assertEqual(snapshot_tree(self.library), before)

        unrelated.unlink()
        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        conflict = self.library / "sample-skill (conflicted copy 2026-08-22)"
        conflict.mkdir()
        (conflict / "foreign.txt").write_bytes(b"preserve conflict copy\n")
        before = snapshot_tree(self.library)
        conflicted = apply_skill_draft(self.library, plan)
        self.assertEqual(conflicted.code, "SKILL_CHANGED")
        self.assertEqual(snapshot_tree(self.library), before)

        for path in sorted(conflict.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            else:
                path.rmdir()
        conflict.rmdir()
        first_plan, first_result = self.prepare_draft()
        self.assertEqual(first_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        expected = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        second_source = self.root / "inventory-source"
        write_source_revision(second_source)
        with (second_source / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("inventory update\n")
        update = self.assert_plan(plan_skill_draft(
            self.library,
            self.request(
                source_revision=second_source,
                expected_metadata_sha256=expected,
            ),
        ))
        self.assertRegex(update.skill_inventory_digest or "", r"^[0-9a-f]{64}$")
        extra = metadata_path.parent / "arbitrary-new-file.txt"
        extra.write_bytes(b"preserve target bytes\n")
        before = snapshot_tree(metadata_path.parent)
        target_changed = apply_skill_draft(self.library, update)
        self.assertEqual(target_changed.code, "SKILL_CHANGED")
        self.assertEqual(snapshot_tree(metadata_path.parent), before)

    def test_draft_delta_cas_rejects_valid_sibling_injected_after_promotion(self) -> None:
        _first_plan, first_result = self.prepare_draft()
        self.assertEqual(first_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        metadata_before = metadata_path.read_bytes()
        expected = hashlib.sha256(metadata_before).hexdigest()
        source = self.root / "second-source"
        write_source_revision(source)
        with (source / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("second planned revision\n")
        plan = self.assert_plan(plan_skill_draft(
            self.library,
            self.request(
                source_revision=source,
                expected_metadata_sha256=expected,
            ),
        ))

        def inject_sibling(_library: Path, _skill: Path, _plan: SkillDraftPlan) -> None:
            create_canonical_draft_skill(
                self.library,
                skill_id="other-skill",
                display_name="Other Skill",
                source_root=self.root / "other-source",
            )

        with patch.object(
            skills_module,
            "_draft_after_revision_promotion",
            side_effect=inject_sibling,
        ):
            result = apply_skill_draft(self.library, plan)

        self.assertEqual((result.status, result.code), ("blocked", "SKILL_CHANGED"))
        self.assertEqual(metadata_path.read_bytes(), metadata_before)
        planned_root = metadata_path.parent / "revisions" / plan.revision_id
        self.assertTrue((planned_root / "SKILL.md").is_file())
        self.assertTrue((self.library / "other-skill" / "skill.json").is_file())
        self.assertTrue(tuple(planned_root.parent.glob(f".{plan.revision_id}.*.staging")))
        self.assertTrue(tuple(self.library.glob(".sample-skill.skill.json.*.staging")))

    def test_draft_delta_cas_rejects_valid_revision_injected_after_promotion(self) -> None:
        _first_plan, first_result = self.prepare_draft()
        self.assertEqual(first_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        metadata_before = metadata_path.read_bytes()
        expected = hashlib.sha256(metadata_before).hexdigest()
        source = self.root / "second-source"
        write_source_revision(source)
        with (source / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("second planned revision\n")
        plan = self.assert_plan(plan_skill_draft(
            self.library,
            self.request(
                source_revision=source,
                expected_metadata_sha256=expected,
            ),
        ))
        injected_revision: list[str] = []

        def inject_revision(_library: Path, skill_root: Path, _plan: SkillDraftPlan) -> None:
            injected = self.root / "injected-source"
            write_source_revision(injected)
            with (injected / "SKILL.md").open("a", encoding="utf-8") as handle:
                handle.write("independent injected revision\n")
            fingerprint = fingerprint_skill_revision(
                injected, revision_date=REVISION_DATE
            )
            injected_revision.append(fingerprint.revision_id)
            os.rename(
                injected,
                skill_root / "revisions" / fingerprint.revision_id,
            )

        with patch.object(
            skills_module,
            "_draft_after_revision_promotion",
            side_effect=inject_revision,
        ):
            result = apply_skill_draft(self.library, plan)

        self.assertEqual((result.status, result.code), ("blocked", "SKILL_CHANGED"))
        self.assertEqual(metadata_path.read_bytes(), metadata_before)
        self.assertEqual(len(injected_revision), 1)
        revisions = metadata_path.parent / "revisions"
        self.assertTrue((revisions / plan.revision_id / "SKILL.md").is_file())
        self.assertTrue((revisions / injected_revision[0] / "SKILL.md").is_file())
        self.assertTrue(tuple(revisions.glob(f".{plan.revision_id}.*.staging")))
        self.assertTrue(tuple(self.library.glob(".sample-skill.skill.json.*.staging")))

    def test_existing_active_skill_updates_only_review_pointer(self) -> None:
        first_plan, first_result = self.prepare_draft()
        self.assertEqual(first_result.status, "completed")
        first_metadata_path = self.library / "sample-skill" / "skill.json"
        first_data = metadata_data(
            status="active",
            active_revision=first_plan.revision_id,
            review_revision=None,
        )
        expected = write_skill_metadata(first_metadata_path.parent, first_data)

        second_source = self.root / "second-source"
        write_source_revision(second_source)
        with (second_source / "SKILL.md").open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("\nUse the second reviewed step.\n")
        request = self.request(source_revision=second_source, expected_metadata_sha256=expected)
        plan = self.assert_plan(plan_skill_draft(self.library, request))
        result = apply_skill_draft(self.library, plan)
        updated = load_skill_metadata(first_metadata_path)

        self.assertEqual((result.status, result.code), ("completed", "SKILL_DRAFT_UPDATED"))
        self.assertEqual(updated.status, SkillStatus.ACTIVE)
        self.assertEqual(updated.active_revision, first_plan.revision_id)
        self.assertEqual(updated.review_revision, plan.revision_id)
        self.assertEqual(updated.display_name, "Sample Skill")

        metadata_path = first_metadata_path
        active_only = metadata_data(
            status="active",
            active_revision=plan.revision_id,
            review_revision=None,
        )
        active_sha = write_skill_metadata(metadata_path.parent, active_only)
        duplicate_active = plan_skill_draft(
            self.library,
            self.request(
                source_revision=second_source,
                expected_metadata_sha256=active_sha,
            ),
        )
        self.assertIsInstance(duplicate_active, OperationResult)
        assert isinstance(duplicate_active, OperationResult)
        self.assertEqual(duplicate_active.code, "SKILL_CHANGED")

    def test_draft_rejects_invalid_content_source_changes_metadata_races_and_collisions(self) -> None:
        invalid_source = self.root / "invalid-source"
        write_source_revision(invalid_source)
        (invalid_source / "references" / "sources.md").unlink()
        invalid = plan_skill_draft(self.library, self.request(source_revision=invalid_source))
        self.assertIsInstance(invalid, OperationResult)
        assert isinstance(invalid, OperationResult)
        self.assertEqual(invalid.code, "SKILL_REVISION_INVALID")

        plan = self.assert_plan(plan_skill_draft(self.library, self.request()))
        with (self.source / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("changed\n")
        changed = apply_skill_draft(self.library, plan)
        self.assertEqual(changed.code, "SKILL_CHANGED")
        self.assertFalse((self.library / "sample-skill" / "skill.json").exists())

        self.source = self.root / "fresh-source"
        write_source_revision(self.source)
        first_plan, first_result = self.prepare_draft()
        self.assertEqual(first_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        expected = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        second_source = self.root / "race-source"
        write_source_revision(second_source)
        with (second_source / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("second\n")
        race_plan = self.assert_plan(plan_skill_draft(
            self.library,
            self.request(source_revision=second_source, expected_metadata_sha256=expected),
        ))
        metadata_path.write_bytes(metadata_path.read_bytes() + b" ")
        raced = apply_skill_draft(self.library, race_plan)
        self.assertEqual(raced.code, "SKILL_CHANGED")

        metadata_path.write_bytes(metadata_bytes(metadata_data(review_revision=first_plan.revision_id)))
        collision_source = self.root / "collision-source"
        write_source_revision(collision_source)
        with (collision_source / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("collision candidate\n")
        collision_expected = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        collision_plan = self.assert_plan(plan_skill_draft(
            self.library,
            self.request(source_revision=collision_source, expected_metadata_sha256=collision_expected),
        ))
        collision_target = self.library / "sample-skill" / "revisions" / collision_plan.revision_id
        collision_target.mkdir()
        (collision_target / "SKILL.md").write_text("different bytes\n", encoding="utf-8")
        collision = apply_skill_draft(self.library, collision_plan)
        self.assertEqual(collision.code, "SKILL_CHANGED")
        self.assertEqual((collision_target / "SKILL.md").read_text(encoding="utf-8"), "different bytes\n")

    def test_activation_requires_exact_revision_specific_approval(self) -> None:
        draft_plan, draft_result = self.prepare_draft()
        self.assertEqual(draft_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        metadata_sha = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        approval = self.approval_for(draft_plan)

        invalid_approvals = (
            replace(approval, skill_id="other-skill"),
            replace(approval, review_revision="20260822-000000000000"),
            replace(approval, revision_digest="0" * 64),
            replace(approval, invocation_mode=SkillInvocationMode.EXPLICIT_ONLY),
            replace(approval, allow_reviewed_scripts=True),
            replace(approval, replaced_active_revision="20260820-111111111111"),
            replace(approval, sources_digest="0" * 64),
        )
        for invalid in invalid_approvals:
            with self.subTest(invalid=invalid):
                result = plan_skill_activation(
                    self.library,
                    approval=invalid,
                    expected_metadata_sha256=metadata_sha,
                )
                self.assertIsInstance(result, OperationResult)
                assert isinstance(result, OperationResult)
                self.assertEqual(result.code, "SKILL_APPROVAL_REQUIRED")
                self.assertEqual(hashlib.sha256(metadata_path.read_bytes()).hexdigest(), metadata_sha)

    def test_activation_plan_is_pure_and_apply_atomically_moves_review_pointer(self) -> None:
        draft_plan, draft_result = self.prepare_draft()
        self.assertEqual(draft_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        metadata_sha = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        approval = self.approval_for(draft_plan)
        before = snapshot_tree(self.library)
        plan = plan_skill_activation(
            self.library,
            approval=approval,
            expected_metadata_sha256=metadata_sha,
        )
        self.assertIsInstance(plan, SkillActivationPlan)
        assert isinstance(plan, SkillActivationPlan)
        self.assertEqual(snapshot_tree(self.library), before)
        self.assertRegex(plan.library_inventory_digest, r"^[0-9a-f]{64}$")
        self.assertRegex(plan.skill_inventory_digest, r"^[0-9a-f]{64}$")

        result = apply_skill_activation(self.library, plan)
        metadata = load_skill_metadata(metadata_path)
        self.assertEqual((result.status, result.code), ("completed", "SKILL_ACTIVATED"))
        self.assertEqual(metadata.status, SkillStatus.ACTIVE)
        self.assertEqual(metadata.active_revision, draft_plan.revision_id)
        self.assertIsNone(metadata.review_revision)
        self.assertTrue((self.library / "sample-skill" / "revisions" / draft_plan.revision_id).is_dir())

    def test_activation_detects_metadata_and_revision_changes_without_mutation(self) -> None:
        draft_plan, draft_result = self.prepare_draft()
        self.assertEqual(draft_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        metadata_sha = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        plan = plan_skill_activation(
            self.library,
            approval=self.approval_for(draft_plan),
            expected_metadata_sha256=metadata_sha,
        )
        self.assertIsInstance(plan, SkillActivationPlan)
        assert isinstance(plan, SkillActivationPlan)

        metadata_path.write_bytes(metadata_path.read_bytes() + b" ")
        raced_bytes = metadata_path.read_bytes()
        raced = apply_skill_activation(self.library, plan)
        self.assertEqual(raced.code, "SKILL_CHANGED")
        self.assertEqual(metadata_path.read_bytes(), raced_bytes)

        metadata_path.write_bytes(metadata_bytes(metadata_data(review_revision=draft_plan.revision_id)))
        metadata_sha = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        plan = plan_skill_activation(
            self.library,
            approval=self.approval_for(draft_plan),
            expected_metadata_sha256=metadata_sha,
        )
        self.assertIsInstance(plan, SkillActivationPlan)
        assert isinstance(plan, SkillActivationPlan)
        skill_md = self.library / "sample-skill" / "revisions" / draft_plan.revision_id / "SKILL.md"
        with skill_md.open("a", encoding="utf-8") as handle:
            handle.write("changed after approval\n")
        before = metadata_path.read_bytes()
        changed = apply_skill_activation(self.library, plan)
        self.assertEqual(changed.code, "SKILL_CHANGED")
        self.assertEqual(metadata_path.read_bytes(), before)

    def test_activation_inventory_cas_rejects_new_library_or_skill_entries(self) -> None:
        draft_plan, draft_result = self.prepare_draft()
        self.assertEqual(draft_result.status, "completed")
        metadata_path = self.library / "sample-skill" / "skill.json"
        metadata_sha = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        approval = self.approval_for(draft_plan)
        plan = plan_skill_activation(
            self.library,
            approval=approval,
            expected_metadata_sha256=metadata_sha,
        )
        self.assertIsInstance(plan, SkillActivationPlan)
        assert isinstance(plan, SkillActivationPlan)

        sibling = self.library / "other-skill"
        sibling.mkdir()
        before = snapshot_tree(self.library)
        changed = apply_skill_activation(self.library, plan)
        self.assertEqual(changed.code, "SKILL_CHANGED")
        self.assertEqual(snapshot_tree(self.library), before)

        sibling.rmdir()
        plan = plan_skill_activation(
            self.library,
            approval=approval,
            expected_metadata_sha256=metadata_sha,
        )
        self.assertIsInstance(plan, SkillActivationPlan)
        assert isinstance(plan, SkillActivationPlan)
        extra = metadata_path.parent / "arbitrary-new-file.txt"
        extra.write_bytes(b"preserve target inventory\n")
        before = snapshot_tree(metadata_path.parent)
        target_changed = apply_skill_activation(self.library, plan)
        self.assertEqual(target_changed.code, "SKILL_CHANGED")
        self.assertEqual(snapshot_tree(metadata_path.parent), before)


class SkillResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.library = self.root / "skills"
        self.library.mkdir()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def create_skill(
        self,
        skill_id: str,
        display_name: str,
        *,
        status: SkillStatus = SkillStatus.ACTIVE,
        invocation_mode: SkillInvocationMode = SkillInvocationMode.AUTOMATIC,
        digest_mismatch: bool = False,
    ) -> str:
        skill_root = self.library / skill_id
        provisional = self.root / f"source-{skill_id}"
        write_source_revision(provisional, skill_id=skill_id, invocation_mode=invocation_mode)
        fingerprint = fingerprint_skill_revision(provisional, revision_date=REVISION_DATE)
        revision_id = fingerprint.revision_id
        target = skill_root / "revisions" / revision_id
        target.parent.mkdir(parents=True)
        os.rename(provisional, target)
        active_revision = revision_id if status is not SkillStatus.DRAFT else None
        review_revision = revision_id if status is SkillStatus.DRAFT else None
        write_skill_metadata(skill_root, metadata_data(
            skill_id=skill_id,
            display_name=display_name,
            status=status.value,
            invocation_mode=invocation_mode.value,
            active_revision=active_revision,
            review_revision=review_revision,
        ))
        if digest_mismatch:
            with (target / "SKILL.md").open("a", encoding="utf-8") as handle:
                handle.write("changed\n")
        return revision_id

    def test_explicit_id_and_display_name_precede_implicit_candidates(self) -> None:
        alpha_revision = self.create_skill("alpha-skill", "Alpha Skill")
        self.create_skill("beta-skill", "Beta Skill")
        by_id = resolve_skill(
            self.library,
            explicit_reference="$alpha-skill",
            implicit_candidate_ids=("beta-skill",),
            allow_implicit_invocation=True,
        )
        by_name = resolve_skill(
            self.library,
            explicit_reference="Alpha Skill",
            implicit_candidate_ids=("beta-skill",),
            allow_implicit_invocation=True,
        )
        self.assertEqual((by_id.kind, by_id.skill_id), (SkillResolutionKind.EXPLICIT_ID, "alpha-skill"))
        self.assertEqual(by_name.kind, SkillResolutionKind.EXPLICIT_DISPLAY_NAME)
        self.assertEqual(
            by_id.canonical_skill_md,
            f"alpha-skill/revisions/{alpha_revision}/SKILL.md",
        )

    def test_native_catalog_entry_suppresses_only_the_session_fallback(self) -> None:
        self.create_skill("alpha-skill", "Alpha Skill")
        resolution = resolve_skill(
            self.library,
            explicit_reference="alpha-skill",
            implicit_candidate_ids=(),
            allow_implicit_invocation=False,
            native_catalog_ids=("alpha-skill",),
        )
        self.assertIsNone(resolution.canonical_skill_md)
        self.assertEqual(resolution.skill_id, "alpha-skill")

    def test_unique_automatic_candidate_and_ambiguity_are_deterministic(self) -> None:
        self.create_skill("beta-skill", "Beta Skill")
        self.create_skill("alpha-skill", "Alpha Skill")
        unique = resolve_skill(
            self.library,
            explicit_reference=None,
            implicit_candidate_ids=("alpha-skill", "missing"),
            allow_implicit_invocation=True,
        )
        ambiguous = resolve_skill(
            self.library,
            explicit_reference=None,
            implicit_candidate_ids=("beta-skill", "alpha-skill"),
            allow_implicit_invocation=True,
        )
        self.assertEqual(unique.kind, SkillResolutionKind.IMPLICIT_AUTOMATIC)
        self.assertEqual(unique.skill_id, "alpha-skill")
        self.assertEqual(ambiguous.kind, SkillResolutionKind.AMBIGUOUS)
        self.assertEqual(ambiguous.candidates, ("alpha-skill", "beta-skill"))

    def test_explicit_display_name_ambiguity_loads_none(self) -> None:
        self.create_skill("alpha-skill", "Shared Name")
        self.create_skill("beta-skill", "Shared Name")
        resolution = resolve_skill(
            self.library,
            explicit_reference="Shared Name",
            implicit_candidate_ids=(),
            allow_implicit_invocation=False,
        )
        self.assertEqual(resolution.kind, SkillResolutionKind.AMBIGUOUS)
        self.assertIsNone(resolution.skill_id)
        self.assertEqual(resolution.candidates, ("alpha-skill", "beta-skill"))

    def test_draft_retired_invalid_digest_and_explicit_only_are_filtered_correctly(self) -> None:
        self.create_skill("draft-skill", "Draft Skill", status=SkillStatus.DRAFT)
        self.create_skill("retired-skill", "Retired Skill", status=SkillStatus.RETIRED)
        self.create_skill("invalid-skill", "Invalid Skill", digest_mismatch=True)
        explicit_revision = self.create_skill(
            "manual-skill",
            "Manual Skill",
            invocation_mode=SkillInvocationMode.EXPLICIT_ONLY,
        )
        implicit = resolve_skill(
            self.library,
            explicit_reference=None,
            implicit_candidate_ids=(
                "draft-skill",
                "retired-skill",
                "invalid-skill",
                "manual-skill",
            ),
            allow_implicit_invocation=True,
        )
        manual = resolve_skill(
            self.library,
            explicit_reference="$manual-skill",
            implicit_candidate_ids=(),
            allow_implicit_invocation=False,
        )
        self.assertEqual(implicit.kind, SkillResolutionKind.NONE)
        self.assertEqual(manual.kind, SkillResolutionKind.EXPLICIT_ID)
        self.assertEqual(
            manual.canonical_skill_md,
            f"manual-skill/revisions/{explicit_revision}/SKILL.md",
        )

    def test_disabled_implicit_and_no_match_return_none(self) -> None:
        self.create_skill("alpha-skill", "Alpha Skill")
        disabled = resolve_skill(
            self.library,
            explicit_reference=None,
            implicit_candidate_ids=("alpha-skill",),
            allow_implicit_invocation=False,
        )
        missing = resolve_skill(
            self.library,
            explicit_reference="missing-skill",
            implicit_candidate_ids=("alpha-skill",),
            allow_implicit_invocation=True,
        )
        self.assertEqual(disabled.kind, SkillResolutionKind.NONE)
        self.assertEqual(missing.kind, SkillResolutionKind.NONE)

    def test_resolution_filters_skill_directories_with_noncanonical_inventory(self) -> None:
        self.create_skill("alpha-skill", "Alpha Skill")
        extra = self.library / "alpha-skill" / "arbitrary.txt"
        extra.write_bytes(b"noncanonical inventory\n")
        resolution = resolve_skill(
            self.library,
            explicit_reference="alpha-skill",
            implicit_candidate_ids=(),
            allow_implicit_invocation=False,
        )
        self.assertEqual(resolution.kind, SkillResolutionKind.NONE)


class SkillMaterializationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.sync_root = self.root / "sync"
        self.library = self.sync_root / "projects" / "skill-library" / "skills"
        self.local_skills = self.root / "local-skills-a"
        self.local_skills_b = self.root / "local-skills-b"
        for path in (self.library, self.local_skills, self.local_skills_b):
            path.mkdir(parents=True)
        self.revision_id, self.tree_digest = self.activate_revision("first")
        self.policy = parse_policy_data(self.policy_data())
        self.machine = self.machine_config(self.local_skills)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def policy_data(
        self,
        *,
        active: bool = True,
        auto_install: bool = True,
        allow_scripts: bool = False,
    ) -> dict[str, object]:
        return {
            "version": 1,
            "active": active,
            "projectCreation": {
                "approvedRootIds": ["sync-projects"],
                "autoCreateInsideApprovedRoots": False,
                "requireApprovalWhenAmbiguous": True,
            },
            "git": {
                "readRegisteredRemotes": False,
                "fetchRegisteredRepositories": False,
                "cloneRegisteredRepositories": False,
                "createLocalTaskBranches": False,
                "createLocalTaskWorktrees": False,
                "commitLocalTaskBranches": False,
                "pushBeforeReviewApproval": False,
                "requireApprovalBeforeIntegration": True,
                "defaultIntegrationMode": "pull_request",
                "deleteRemoteTaskBranchAfterIntegration": False,
                "allowForceOperations": False,
            },
            "skills": {
                "canonicalProjectId": "skill-library",
                "localRootId": "local-skills",
                "autoCreateDraftsFromExplicitRequests": False,
                "autoInstallActiveRevisions": auto_install,
                "allowImplicitInvocation": False,
                "requireApprovalBeforeActivation": True,
                "allowReviewedScripts": allow_scripts,
            },
        }

    def machine_config(self, local_skills: Path):
        stem = local_skills.name
        return parse_machine_data({
            "version": 1,
            "roots": {
                "sync-projects": str(self.sync_root),
                "local-clones": str(self.root / f"{stem}-clones"),
                "local-tasks": str(self.root / f"{stem}-tasks"),
                "local-runtime": str(self.root / f"{stem}-runtime"),
                "local-skills": str(local_skills),
            },
        })

    def activate_revision(self, label: str) -> tuple[str, str]:
        source = self.root / f"source-{label}"
        write_source_revision(source)
        if label != "first":
            with (source / "SKILL.md").open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(f"\nUse revision {label}.\n")
        fingerprint = fingerprint_skill_revision(source, revision_date=REVISION_DATE)
        skill_root = self.library / "sample-skill"
        target = skill_root / "revisions" / fingerprint.revision_id
        target.parent.mkdir(parents=True, exist_ok=True)
        os.rename(source, target)
        write_skill_metadata(skill_root, metadata_data(
            status="active",
            active_revision=fingerprint.revision_id,
            review_revision=None,
        ))
        return fingerprint.revision_id, fingerprint.tree_digest

    def assert_plan(
        self, value: SkillMaterializationPlan | OperationResult
    ) -> SkillMaterializationPlan:
        self.assertIsInstance(value, SkillMaterializationPlan)
        assert isinstance(value, SkillMaterializationPlan)
        return value

    def plan(self, *, policy=None, machine=None):
        return plan_skill_materialization(
            self.library,
            skill_id="sample-skill",
            policy=policy or self.policy,
            machine_config=machine or self.machine,
        )

    def apply(self, plan, *, policy=None, machine=None, library=None):
        return apply_skill_materialization(
            plan,
            library_root=library or self.library,
            policy=policy or self.policy,
            machine_config=machine or self.machine,
        )

    def test_marker_plan_and_first_install_are_exact_pure_and_idempotent(self) -> None:
        before = snapshot_tree(self.root)
        plan = self.assert_plan(self.plan())
        self.assertEqual(snapshot_tree(self.root), before)
        self.assertEqual(plan.skill_id, "sample-skill")
        self.assertEqual(plan.revision_id, self.revision_id)
        self.assertEqual(plan.tree_digest, self.tree_digest)
        self.assertEqual(plan.local_root_id, "local-skills")
        self.assertEqual(plan.target_name, "sample-skill")
        self.assertIsNone(plan.previous_managed_digest)
        self.assertIsNone(plan.expected_target_fingerprint)
        with self.assertRaises(TypeError):
            SkillMaterializationPlan()

        result = self.apply(plan)
        self.assertEqual((result.status, result.code), ("completed", "SKILL_MATERIALIZED"))
        target = self.local_skills / "sample-skill"
        marker_data = json.loads((target / ".agentic-folders-managed.json").read_text(
            encoding="utf-8"
        ))
        self.assertEqual(marker_data, {
            "version": 1,
            "manager": "agentic-folders",
            "skillId": "sample-skill",
            "canonicalRevision": self.revision_id,
            "treeDigest": self.tree_digest,
            "previousManagedDigest": None,
        })
        self.assertTrue((target / "SKILL.md").is_file())
        self.assertFalse((target / "revisions").exists())

        no_op = self.plan()
        self.assertIsInstance(no_op, OperationResult)
        assert isinstance(no_op, OperationResult)
        self.assertEqual((no_op.status, no_op.code), ("ready", "SKILL_ALREADY_MATERIALIZED"))

    def test_unmanaged_or_changed_managed_target_is_byte_identical_and_never_adopted(self) -> None:
        target = self.local_skills / "sample-skill"
        target.mkdir()
        (target / "native.txt").write_bytes(b"owned by another manager\n")
        before = snapshot_tree(target)
        blocked = self.plan()
        self.assertIsInstance(blocked, OperationResult)
        assert isinstance(blocked, OperationResult)
        self.assertEqual(blocked.code, "SKILL_UNMANAGED_TARGET")
        self.assertEqual(snapshot_tree(target), before)

        for path in sorted(target.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        target.rmdir()
        plan = self.assert_plan(self.plan())
        self.assertEqual(
            self.apply(plan).code,
            "SKILL_MATERIALIZED",
        )
        with (target / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("changed outside the manager\n")
        changed_before = snapshot_tree(target)
        changed = self.plan()
        self.assertIsInstance(changed, OperationResult)
        assert isinstance(changed, OperationResult)
        self.assertEqual(changed.code, "SKILL_UNMANAGED_TARGET")
        self.assertEqual(snapshot_tree(target), changed_before)

    def test_policy_root_active_revision_and_collision_gates_fail_closed(self) -> None:
        inactive = self.plan(policy=parse_policy_data(self.policy_data(active=False)))
        disabled = self.plan(policy=parse_policy_data(self.policy_data(auto_install=False)))
        self.assertEqual(inactive.code, "POLICY_INACTIVE")
        self.assertEqual(disabled.code, "SKILL_INSTALL_DISABLED")

        missing_local = self.root / "missing-local-skills"
        missing = self.plan(machine=self.machine_config(missing_local))
        self.assertEqual(missing.code, "SKILL_LOCAL_ROOT_INVALID")

        collision = self.local_skills / "Sample-Skill"
        collision.mkdir()
        collision_result = self.plan()
        self.assertEqual(collision_result.code, "SKILL_TARGET_COLLISION")
        collision.rmdir()

        skill_root = self.library / "sample-skill"
        write_skill_metadata(skill_root, metadata_data(
            status="draft",
            active_revision=None,
            review_revision=self.revision_id,
        ))
        draft = self.plan()
        self.assertEqual(draft.code, "SKILL_NOT_ACTIVE")

    def test_replacement_records_previous_digest_and_restores_after_injected_failure(self) -> None:
        first_plan = self.assert_plan(self.plan())
        self.assertEqual(
            self.apply(first_plan).code,
            "SKILL_MATERIALIZED",
        )
        target = self.local_skills / "sample-skill"
        old_snapshot = snapshot_tree(target)
        old_digest = self.tree_digest
        second_revision, second_digest = self.activate_revision("second")
        replacement = self.assert_plan(self.plan())
        self.assertEqual(replacement.previous_managed_digest, old_digest)
        self.assertIsNotNone(replacement.expected_target_fingerprint)

        with patch(
            "agentic_folders.skills._materialization_after_backup_move",
            side_effect=OSError("injected after backup move"),
        ):
            failed = self.apply(replacement)
        self.assertEqual(failed.code, "SKILL_MATERIALIZATION_FAILED")
        self.assertEqual(snapshot_tree(target), old_snapshot)
        self.assertTrue(any(path.name.endswith(".staging") for path in self.local_skills.iterdir()))

        retry = self.assert_plan(self.plan())
        completed = self.apply(retry)
        self.assertEqual(completed.code, "SKILL_MATERIALIZED")
        marker = json.loads((target / ".agentic-folders-managed.json").read_text(encoding="utf-8"))
        self.assertEqual(marker["canonicalRevision"], second_revision)
        self.assertEqual(marker["treeDigest"], second_digest)
        self.assertEqual(marker["previousManagedDigest"], old_digest)

    def test_every_transaction_checkpoint_restores_the_previous_verified_target(self) -> None:
        first = self.assert_plan(self.plan())
        self.apply(first)
        target = self.local_skills / "sample-skill"
        old_snapshot = snapshot_tree(target)
        self.activate_revision("checkpoint")
        checkpoints = (
            "_materialization_before_backup_move",
            "_materialization_after_backup_move",
            "_materialization_before_install_move",
            "_materialization_after_install_move",
            "_materialization_before_verification",
            "_materialization_after_verification",
        )
        for checkpoint in checkpoints:
            with self.subTest(checkpoint=checkpoint):
                replacement = self.assert_plan(self.plan())
                with patch(
                    f"agentic_folders.skills.{checkpoint}",
                    side_effect=RuntimeError("injected checkpoint failure"),
                ):
                    result = self.apply(replacement)
                self.assertEqual(result.code, "SKILL_MATERIALIZATION_FAILED")
                self.assertEqual(snapshot_tree(target), old_snapshot)
                self.assertTrue(result.evidence["restoredPrevious"] or "before_backup" in checkpoint)

    def test_marker_unknown_fields_and_mismatch_never_grant_managed_ownership(self) -> None:
        plan = self.assert_plan(self.plan())
        self.apply(plan)
        marker_path = self.local_skills / "sample-skill" / ".agentic-folders-managed.json"
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        marker["unexpected"] = True
        marker_path.write_text(
            json.dumps(marker, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        before = snapshot_tree(marker_path.parent)
        blocked = self.plan()
        self.assertIsInstance(blocked, OperationResult)
        assert isinstance(blocked, OperationResult)
        self.assertEqual(blocked.code, "SKILL_UNMANAGED_TARGET")
        self.assertEqual(snapshot_tree(marker_path.parent), before)

    def test_managed_marker_loader_rejects_duplicate_json_keys(self) -> None:
        plan = self.assert_plan(self.plan())
        marker_path = self.root / ".agentic-folders-managed.json"
        marker_path.write_bytes(
            skills_module._managed_marker_bytes(ManagedSkillMarker(
                version=1,
                manager="agentic-folders",
                skill_id=plan.skill_id,
                canonical_revision=plan.revision_id,
                tree_digest=plan.tree_digest,
                previous_managed_digest=None,
            ))
        )
        rejected = "private duplicate manager"
        duplicate = marker_path.read_text(encoding="utf-8").replace(
            '"manager": "agentic-folders",',
            '"manager": "agentic-folders",\n'
            f'  "manager": "{rejected}",',
            1,
        )
        marker_path.write_text(duplicate, encoding="utf-8")

        with self.assertRaises(SkillLibraryError) as caught:
            skills_module.load_managed_skill_marker(marker_path)

        self.assertEqual(
            {issue.code for issue in caught.exception.issues},
            {"SKILL_MANAGED_MARKER_INVALID"},
        )
        self.assertNotIn(rejected, str(caught.exception))

    def test_failed_restoration_preserves_symbolic_recovery_resources(self) -> None:
        first = self.assert_plan(self.plan())
        self.apply(first)
        self.activate_revision("recovery")
        replacement = self.assert_plan(self.plan())
        with (
            patch(
                "agentic_folders.skills._materialization_after_backup_move",
                side_effect=OSError("injected"),
            ),
            patch("agentic_folders.skills._restore_managed_backup", return_value=False),
        ):
            result = self.apply(replacement)
        self.assertEqual(result.code, "SKILL_MATERIALIZATION_RECOVERY_REQUIRED")
        self.assertEqual(result.evidence["localRootId"], "local-skills")
        self.assertEqual(result.evidence["targetName"], "sample-skill")
        self.assertNotIn(str(self.root), repr(result.evidence))
        self.assertTrue((self.local_skills / result.evidence["stageName"]).is_dir())
        self.assertTrue((self.local_skills / result.evidence["backupName"]).is_dir())

    def test_concurrent_canonical_or_target_change_blocks_without_mutation(self) -> None:
        plan = self.assert_plan(self.plan())
        canonical_skill = self.library / "sample-skill" / "revisions" / self.revision_id / "SKILL.md"
        canonical_bytes = canonical_skill.read_bytes()
        with canonical_skill.open("a", encoding="utf-8") as handle:
            handle.write("concurrent canonical change\n")
        before = snapshot_tree(self.root)
        changed = self.apply(plan)
        self.assertEqual(changed.code, "SKILL_CHANGED")
        self.assertEqual(snapshot_tree(self.root), before)

        canonical_skill.write_bytes(canonical_bytes)
        fresh = self.assert_plan(self.plan())
        target = self.local_skills / "sample-skill"
        target.mkdir()
        (target / "foreign.txt").write_bytes(b"appeared concurrently\n")
        target_before = snapshot_tree(target)
        collision = self.apply(fresh)
        self.assertEqual(collision.code, "SKILL_UNMANAGED_TARGET")
        self.assertEqual(snapshot_tree(target), target_before)

    def test_two_machines_install_independently_without_touching_other_skills_or_catalog(self) -> None:
        other = self.local_skills / "native-skill"
        other.mkdir()
        (other / "SKILL.md").write_bytes(b"native catalog bytes\n")
        native_before = snapshot_tree(other)
        machine_b = self.machine_config(self.local_skills_b)
        plan_a = self.assert_plan(self.plan())
        plan_b = self.assert_plan(self.plan(machine=machine_b))
        result_a = self.apply(plan_a)
        result_b = self.apply(plan_b, machine=machine_b)
        self.assertEqual((result_a.code, result_b.code), ("SKILL_MATERIALIZED", "SKILL_MATERIALIZED"))
        self.assertEqual(
            snapshot_tree(self.local_skills / "sample-skill"),
            snapshot_tree(self.local_skills_b / "sample-skill"),
        )
        self.assertEqual(snapshot_tree(other), native_before)

    def test_apply_requires_authentic_plan_current_policy_and_exact_canonical_root(self) -> None:
        plan = self.assert_plan(self.plan())
        forged = object.__new__(SkillMaterializationPlan)
        for name, value in vars(plan).items():
            object.__setattr__(forged, name, value)
        forged_result = self.apply(forged)
        self.assertEqual(forged_result.code, "SKILL_MATERIALIZATION_PLAN_INVALID")

        copied = copy.copy(plan)
        self.assertIsNot(copied, plan)
        copied_result = self.apply(copied)
        self.assertEqual(copied_result.code, "SKILL_MATERIALIZATION_PLAN_INVALID")

        inactive = parse_policy_data(self.policy_data(active=False))
        disabled = parse_policy_data(self.policy_data(auto_install=False))
        before = snapshot_tree(self.local_skills)
        self.assertEqual(self.apply(plan, policy=inactive).code, "POLICY_INACTIVE")
        self.assertEqual(self.apply(plan, policy=disabled).code, "SKILL_INSTALL_DISABLED")
        self.assertEqual(snapshot_tree(self.local_skills), before)

        alternate = self.sync_root / "projects" / "alternate-library" / "skills"
        shutil.copytree(self.library, alternate)
        alternate_result = plan_skill_materialization(
            alternate,
            skill_id="sample-skill",
            policy=self.policy,
            machine_config=self.machine,
        )
        self.assertIsInstance(alternate_result, OperationResult)
        assert isinstance(alternate_result, OperationResult)
        self.assertEqual(alternate_result.code, "SKILL_LIBRARY_ROOT_INVALID")

    def test_apply_rechecks_current_script_install_permission(self) -> None:
        source = self.root / "source-scripted"
        write_source_revision(source, include_script=True)
        fingerprint = fingerprint_skill_revision(source, revision_date=REVISION_DATE)
        skill_root = self.library / "sample-skill"
        revision_root = skill_root / "revisions" / fingerprint.revision_id
        os.rename(source, revision_root)
        write_skill_metadata(skill_root, metadata_data(
            status="active",
            allow_reviewed_scripts=True,
            active_revision=fingerprint.revision_id,
            review_revision=None,
        ))
        allowing = parse_policy_data(self.policy_data(allow_scripts=True))
        plan = self.assert_plan(self.plan(policy=allowing))
        disallowing = parse_policy_data(self.policy_data(allow_scripts=False))
        before = snapshot_tree(self.local_skills)
        result = self.apply(plan, policy=disallowing)
        self.assertEqual(result.code, "SKILL_SCRIPT_INSTALL_DISABLED")
        self.assertEqual(snapshot_tree(self.local_skills), before)

    def test_failures_after_stage_report_symbolic_stage_for_canonical_and_root_changes(self) -> None:
        plan = self.assert_plan(self.plan())
        canonical = self.library / "sample-skill" / "revisions" / self.revision_id / "SKILL.md"

        def change_canonical(*_args: object) -> None:
            with canonical.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write("changed after stage\n")

        with patch(
            "agentic_folders.skills._materialization_after_stage",
            side_effect=change_canonical,
        ):
            changed = self.apply(plan)
        self.assertEqual(changed.code, "SKILL_CHANGED")
        self.assertIn("stageName", changed.evidence)
        self.assertEqual(changed.evidence["localRootId"], "local-skills")
        self.assertNotIn(str(self.root), repr(changed.evidence))

        canonical.write_bytes(canonical.read_bytes().replace(b"changed after stage\n", b""))
        root_plan = self.assert_plan(self.plan())
        moved_root = self.root / "preserved-local-root"

        def swap_local_root(*_args: object) -> None:
            os.rename(self.local_skills, moved_root)
            self.local_skills.mkdir()

        with patch(
            "agentic_folders.skills._materialization_after_stage",
            side_effect=swap_local_root,
        ):
            root_changed = self.apply(root_plan)
        self.assertEqual(root_changed.code, "SKILL_MATERIALIZATION_STAGE_PRESERVED")
        self.assertIn("stageName", root_changed.evidence)
        self.assertTrue((moved_root / root_changed.evidence["stageName"]).is_dir())
        self.assertEqual(snapshot_tree(self.local_skills), ())

    def test_first_install_reservation_and_replacement_witness_preserve_raced_targets(self) -> None:
        plan = self.assert_plan(self.plan())
        target = self.local_skills / "sample-skill"

        def race_empty_target(*_args: object) -> None:
            target.mkdir()

        with patch(
            "agentic_folders.skills._materialization_before_target_reservation",
            side_effect=race_empty_target,
        ):
            raced = self.apply(plan)
        self.assertEqual(raced.code, "SKILL_UNMANAGED_TARGET")
        self.assertEqual(snapshot_tree(target), ())
        self.assertIn("stageName", raced.evidence)

        target.rmdir()
        self.apply(self.assert_plan(self.plan()))
        old_snapshot = snapshot_tree(target)
        self.activate_revision("boundary-substitution")
        replacement = self.assert_plan(self.plan())
        preserved = self.local_skills / "preserved-original-target"

        def substitute_target(*_args: object) -> None:
            os.rename(target, preserved)
            target.mkdir()

        with patch(
            "agentic_folders.skills._materialization_after_target_witness",
            side_effect=substitute_target,
        ):
            substituted = self.apply(replacement)
        self.assertEqual(substituted.code, "SKILL_MANAGED_TARGET_CHANGED")
        self.assertEqual(snapshot_tree(preserved), old_snapshot)
        self.assertEqual(snapshot_tree(target), ())
        self.assertIn("stageName", substituted.evidence)

    def test_managed_posix_modes_are_real_and_mode_changes_block_idempotence(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX managed mode verification")
        plan = self.assert_plan(self.plan())
        self.assertEqual(self.apply(plan).code, "SKILL_MATERIALIZED")
        target = self.local_skills / "sample-skill"
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((target / "SKILL.md").stat().st_mode), 0o644)
        self.assertEqual(
            stat.S_IMODE((target / ".agentic-folders-managed.json").stat().st_mode),
            0o644,
        )

        (target / "SKILL.md").chmod(0o600)
        changed_file = self.plan()
        self.assertIsInstance(changed_file, OperationResult)
        assert isinstance(changed_file, OperationResult)
        self.assertEqual(changed_file.code, "SKILL_MANAGED_TARGET_CHANGED")
        (target / "SKILL.md").chmod(0o644)

        (target / "references").chmod(0o700)
        changed_directory = self.plan()
        self.assertIsInstance(changed_directory, OperationResult)
        assert isinstance(changed_directory, OperationResult)
        self.assertEqual(changed_directory.code, "SKILL_MANAGED_TARGET_CHANGED")

    def test_raced_target_and_root_links_are_preserved_when_supported(self) -> None:
        outside = self.root / "outside-local-target"
        outside.mkdir()
        (outside / "foreign.txt").write_bytes(b"foreign local bytes\n")
        target = self.local_skills / "sample-skill"
        plan = self.assert_plan(self.plan())

        def race_target_link(*_args: object) -> None:
            target.symlink_to(outside, target_is_directory=True)

        try:
            probe = self.root / "link-probe"
            probe.symlink_to(outside, target_is_directory=True)
            probe.unlink()
        except OSError as error:
            self.skipTest(f"materialization link fixtures unavailable: {error}")
        with patch(
            "agentic_folders.skills._materialization_before_target_reservation",
            side_effect=race_target_link,
        ):
            raced = self.apply(plan)
        self.assertEqual(raced.code, "SKILL_UNMANAGED_TARGET")
        self.assertTrue(target.is_symlink())
        self.assertEqual((outside / "foreign.txt").read_bytes(), b"foreign local bytes\n")
        target.unlink()

        root_plan = self.assert_plan(self.plan())
        preserved_root = self.root / "preserved-link-root"

        def race_root_link(*_args: object) -> None:
            os.rename(self.local_skills, preserved_root)
            self.local_skills.symlink_to(preserved_root, target_is_directory=True)

        with patch(
            "agentic_folders.skills._materialization_after_stage",
            side_effect=race_root_link,
        ):
            root_raced = self.apply(root_plan)
        self.assertIn(
            root_raced.code,
            {"SKILL_CHANGED", "SKILL_LOCAL_ROOT_INVALID"},
        )
        self.assertIn("stageName", root_raced.evidence)
        self.assertTrue(self.local_skills.is_symlink())
        self.assertTrue((preserved_root / root_raced.evidence["stageName"]).is_dir())

    def test_existing_target_is_fully_revalidated_after_last_hook_before_move(self) -> None:
        self.apply(self.assert_plan(self.plan()))
        target = self.local_skills / "sample-skill"
        self.activate_revision("last-target-hook")
        replacement = self.assert_plan(self.plan())
        raced_snapshot: tuple[tuple[str, str, bytes], ...] | None = None

        def change_target_in_place(*_args: object) -> None:
            nonlocal raced_snapshot
            with (target / "SKILL.md").open("ab") as handle:
                handle.write(b"changed at final target hook\n")
            raced_snapshot = snapshot_tree(target)

        with patch(
            "agentic_folders.skills._materialization_after_target_witness",
            side_effect=change_target_in_place,
        ):
            result = self.apply(replacement)
        self.assertEqual(result.code, "SKILL_MANAGED_TARGET_CHANGED")
        self.assertIsNotNone(raced_snapshot)
        self.assertEqual(snapshot_tree(target), raced_snapshot)
        self.assertFalse(any(path.name.endswith(".backup") for path in self.local_skills.iterdir()))

    def test_replaced_backup_identity_is_never_restored_or_deleted(self) -> None:
        self.apply(self.assert_plan(self.plan()))
        target = self.local_skills / "sample-skill"
        self.activate_revision("backup-restore-race")
        replacement = self.assert_plan(self.plan())
        preserved_backup = self.local_skills / "preserved-operation-backup"
        foreign_snapshot: tuple[tuple[str, str, bytes], ...] | None = None

        def replace_backup(_stage: Path, _target: Path, backup: Path) -> None:
            nonlocal foreign_snapshot
            os.rename(backup, preserved_backup)
            shutil.copytree(preserved_backup, backup, copy_function=shutil.copy2)
            foreign_snapshot = snapshot_tree(backup)
            raise OSError("fail after byte-identical backup replacement")

        with patch(
            "agentic_folders.skills._materialization_after_backup_move",
            side_effect=replace_backup,
        ):
            result = self.apply(replacement)
        self.assertEqual(result.code, "SKILL_MATERIALIZATION_RECOVERY_REQUIRED")
        self.assertFalse(target.exists())
        backup = self.local_skills / result.evidence["backupName"]
        self.assertTrue(backup.is_dir())
        self.assertTrue(preserved_backup.is_dir())
        self.assertEqual(snapshot_tree(backup), foreign_snapshot)
        self.assertEqual(snapshot_tree(preserved_backup), foreign_snapshot)
        self.assertFalse(result.evidence["backupPathIdentityMatched"])
        self.assertNotIn(str(self.root), repr(result.evidence))

    def test_replaced_stage_and_backup_are_preserved_before_success_cleanup(self) -> None:
        stage_plan = self.assert_plan(self.plan())
        preserved_stage = self.local_skills / "preserved-operation-stage"
        foreign_stage: tuple[tuple[str, str, bytes], ...] | None = None

        def replace_stage(stage: Path, _target: Path, _backup: Path | None) -> None:
            nonlocal foreign_stage
            os.rename(stage, preserved_stage)
            shutil.copytree(preserved_stage, stage, copy_function=shutil.copy2)
            foreign_stage = snapshot_tree(stage)

        with patch(
            "agentic_folders.skills._materialization_before_stage_cleanup",
            side_effect=replace_stage,
        ):
            stage_result = self.apply(stage_plan)
        self.assertEqual(stage_result.code, "SKILL_MATERIALIZATION_STAGE_PRESERVED")
        stage_path = self.local_skills / stage_result.evidence["stageName"]
        self.assertEqual(snapshot_tree(stage_path), foreign_stage)
        self.assertEqual(snapshot_tree(preserved_stage), foreign_stage)
        self.assertFalse(stage_result.evidence["stagePathIdentityMatched"])

        target = self.local_skills / "sample-skill"
        self.activate_revision("backup-cleanup-race")
        replacement = self.assert_plan(self.plan())
        preserved_backup = self.local_skills / "preserved-success-backup"
        foreign_backup: tuple[tuple[str, str, bytes], ...] | None = None

        def replace_success_backup(
            _stage: Path,
            backup: Path,
            _target: Path,
        ) -> None:
            nonlocal foreign_backup
            os.rename(backup, preserved_backup)
            shutil.copytree(preserved_backup, backup, copy_function=shutil.copy2)
            foreign_backup = snapshot_tree(backup)

        with patch(
            "agentic_folders.skills._materialization_before_backup_cleanup",
            side_effect=replace_success_backup,
        ):
            backup_result = self.apply(replacement)
        self.assertEqual(backup_result.code, "SKILL_MATERIALIZATION_BACKUP_PRESERVED")
        backup_path = self.local_skills / backup_result.evidence["backupName"]
        self.assertEqual(snapshot_tree(backup_path), foreign_backup)
        self.assertEqual(snapshot_tree(preserved_backup), foreign_backup)
        self.assertFalse(backup_result.evidence["backupPathIdentityMatched"])
        self.assertTrue((target / "SKILL.md").is_file())

    def test_marker_posix_mode_and_special_bits_block_managed_ownership(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX marker mode and special-bit verification")
        self.apply(self.assert_plan(self.plan()))
        marker = self.local_skills / "sample-skill" / ".agentic-folders-managed.json"
        marker.chmod(0o600)
        changed_mode = self.plan()
        self.assertIsInstance(changed_mode, OperationResult)
        assert isinstance(changed_mode, OperationResult)
        self.assertEqual(changed_mode.code, "SKILL_MANAGED_TARGET_CHANGED")
        marker.chmod(0o644)

        marker.chmod(0o4644)
        if stat.S_IMODE(marker.stat().st_mode) != 0o4644:
            self.skipTest("filesystem did not retain marker special bits")
        changed_special = self.plan()
        self.assertIsInstance(changed_special, OperationResult)
        assert isinstance(changed_special, OperationResult)
        self.assertEqual(changed_special.code, "SKILL_MANAGED_TARGET_CHANGED")

    def test_stage_and_backup_witness_fstat_failures_close_new_descriptor_once(self) -> None:
        for suffix, descriptor in (("staging", 301), ("backup", 302)):
            with self.subTest(resource=suffix):
                resource = self.local_skills / f".sample-skill.test.{suffix}"
                resource.mkdir()
                before = snapshot_tree(resource)
                with (
                    patch("agentic_folders.skills.os.name", "posix"),
                    patch("agentic_folders.skills.os.open", return_value=descriptor),
                    patch(
                        "agentic_folders.skills.os.fstat",
                        side_effect=OSError(f"{suffix} witness fstat failure"),
                    ),
                    patch("agentic_folders.skills.os.close") as close,
                ):
                    with self.assertRaises(SkillLibraryError) as raised:
                        skills_module._open_directory_witness(resource)
                self.assertEqual(close.call_args_list, [call(descriptor)])
                self.assertEqual(snapshot_tree(resource), before)
                self.assertNotIn(str(self.root), str(raised.exception))


if __name__ == "__main__":
    unittest.main()
