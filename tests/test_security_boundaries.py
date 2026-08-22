from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentic_folders.locks as locks_module
from agentic_folders.jsonio import JsonDocumentError, loads_strict_json
from agentic_folders.locks import (
    LockContendedError,
    LockSecurityError,
    acquire_machine_lock,
)


class StrictJsonDecoderTests(unittest.TestCase):
    def test_rejects_nested_duplicate_keys_without_echoing_keys_or_values(self) -> None:
        rejected_key = "privateNestedKey"
        rejected_value = "private rejected value"
        document = (
            '{"outer":{"privateNestedKey":1,'
            '"privateNestedKey":"private rejected value"}}'
        )

        with self.assertRaises(JsonDocumentError) as caught:
            loads_strict_json(document)

        message = str(caught.exception)
        self.assertNotIn(rejected_key, message)
        self.assertNotIn(rejected_value, message)
        self.assertEqual(message, "JSON document is invalid")


class SecureMachineLockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.operation = self.root / "canonical" / "operation.json"
        (self.root / "temporary").mkdir()
        self.temp_patch = patch(
            "agentic_folders.locks.tempfile.gettempdir",
            return_value=str(self.root / "temporary"),
        )
        self.temp_patch.start()

    def tearDown(self) -> None:
        self.temp_patch.stop()
        self.temporary.cleanup()

    def test_contention_is_persistent_and_release_allows_the_next_writer(self) -> None:
        first = acquire_machine_lock(self.operation, namespace="test")
        lock_path = first.path
        self.assertTrue(lock_path.is_file())
        with self.assertRaises(LockContendedError):
            acquire_machine_lock(self.operation, namespace="test")
        first.release()

        second = acquire_machine_lock(self.operation, namespace="test")
        self.assertEqual(second.path, lock_path)
        second.release()
        self.assertTrue(lock_path.is_file())

    @unittest.skipUnless(os.name == "posix", "POSIX owner and mode verification")
    def test_posix_lock_directory_and_file_are_exactly_owner_only(self) -> None:
        lock = acquire_machine_lock(self.operation, namespace="test")
        try:
            directory = lock.path.parent.lstat()
            file_metadata = lock.path.lstat()
            self.assertEqual(directory.st_uid, os.getuid())
            self.assertEqual(file_metadata.st_uid, os.getuid())
            self.assertEqual(directory.st_mode & 0o7777, 0o700)
            self.assertEqual(file_metadata.st_mode & 0o7777, 0o600)
        finally:
            lock.release()

    @unittest.skipUnless(os.name == "nt", "Windows owner-only DACL verification")
    def test_windows_lock_directory_has_protected_owner_only_dacl(self) -> None:
        lock = acquire_machine_lock(self.operation, namespace="test")
        try:
            self.assertTrue(
                locks_module._windows_path_is_owner_only(lock.path.parent)
            )
            self.assertTrue(locks_module._windows_path_is_owner_only(lock.path))
        finally:
            lock.release()

    def test_hostile_precreated_lock_directory_is_rejected_unchanged(self) -> None:
        lock_directory = locks_module._lock_directory_path()
        lock_directory.parent.mkdir(parents=True, exist_ok=True)
        lock_directory.mkdir()
        if os.name == "posix":
            lock_directory.chmod(0o755)
        marker = lock_directory / "preserve.txt"
        marker.write_bytes(b"preserve")

        with self.assertRaises(LockSecurityError):
            acquire_machine_lock(self.operation, namespace="test")

        self.assertEqual(marker.read_bytes(), b"preserve")

    def test_hostile_precreated_lock_directory_link_is_rejected(self) -> None:
        lock_directory = locks_module._lock_directory_path()
        lock_directory.parent.mkdir(parents=True, exist_ok=True)
        target = self.root / "foreign-lock-target"
        target.mkdir()
        marker = target / "preserve.txt"
        marker.write_bytes(b"preserve link target")
        try:
            lock_directory.symlink_to(target, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"lock-directory link fixture unavailable: {error}")

        with self.assertRaises(LockSecurityError):
            acquire_machine_lock(self.operation, namespace="test")

        self.assertEqual(marker.read_bytes(), b"preserve link target")
        self.assertTrue(lock_directory.is_symlink())

    def test_hostile_precreated_lock_file_is_not_truncated_or_unlinked(self) -> None:
        first = acquire_machine_lock(self.operation, namespace="test")
        lock_path = first.path
        first.release()
        lock_path.write_bytes(b"foreign lock payload")
        before = lock_path.read_bytes()

        with self.assertRaises(LockSecurityError):
            acquire_machine_lock(self.operation, namespace="test")

        self.assertEqual(lock_path.read_bytes(), before)

    def test_descriptor_is_closed_when_advisory_acquisition_fails(self) -> None:
        real_close = os.close
        closed: list[int] = []

        def close_and_record(descriptor: int) -> None:
            closed.append(descriptor)
            real_close(descriptor)

        with (
            patch(
                "agentic_folders.locks._acquire_advisory",
                side_effect=OSError("injected advisory failure"),
            ),
            patch("agentic_folders.locks.os.close", side_effect=close_and_record),
            self.assertRaises(OSError),
        ):
            acquire_machine_lock(self.operation, namespace="test")

        self.assertEqual(len(closed), 1)


if __name__ == "__main__":
    unittest.main()
