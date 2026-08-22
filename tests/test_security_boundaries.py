from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentic_folders.locks as locks_module
import agentic_folders.windows_security as windows_security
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


class WindowsOwnerOnlySecurityFactTests(unittest.TestCase):
    def secure_ace(self) -> windows_security.WindowsAceFacts:
        return windows_security.WindowsAceFacts(
            pointer_valid=True,
            ace_type=windows_security.ACCESS_ALLOWED_ACE_TYPE,
            ace_flags=0,
            ace_length_valid=True,
            mask_matches_file_all_access=True,
            trustee_sid_valid=True,
            trustee_matches_current_user=True,
        )

    def secure_facts(
        self,
        *,
        dacl_control: int | None = None,
    ) -> windows_security.WindowsSecurityFacts:
        ace = self.secure_ace()
        return windows_security.WindowsSecurityFacts(
            security_descriptor_valid=True,
            owner_sid_valid=True,
            owner_matches_current_user=True,
            dacl_present=True,
            dacl_is_null=False,
            dacl_pointer_valid=True,
            dacl_control=(
                windows_security.SE_DACL_PRESENT
                | windows_security.SE_DACL_PROTECTED
                if dacl_control is None
                else dacl_control
            ),
            acl_valid=True,
            ace_count=1,
            aces=(ace,),
        )

    def test_accepts_only_harmless_auto_inherit_control_variants(self) -> None:
        protected = (
            windows_security.SE_DACL_PRESENT
            | windows_security.SE_DACL_PROTECTED
        )
        accepted = {
            "P": protected,
            "P+AI": protected | windows_security.SE_DACL_AUTO_INHERITED,
            "P+AR+AI": (
                protected
                | windows_security.SE_DACL_AUTO_INHERIT_REQ
                | windows_security.SE_DACL_AUTO_INHERITED
            ),
        }

        for variant, control in accepted.items():
            with self.subTest(variant=variant):
                self.assertTrue(
                    windows_security.security_facts_are_owner_only(
                        self.secure_facts(dacl_control=control)
                    )
                )

    def test_rejects_insecure_descriptor_owner_and_dacl_facts(self) -> None:
        secure = self.secure_facts()
        rejected = {
            "invalid descriptor": replace(
                secure,
                security_descriptor_valid=False,
            ),
            "invalid owner SID": replace(secure, owner_sid_valid=False),
            "wrong owner": replace(secure, owner_matches_current_user=False),
            "absent DACL": replace(
                secure,
                dacl_present=False,
                dacl_control=0,
            ),
            "NULL DACL": replace(secure, dacl_is_null=True),
            "invalid DACL pointer": replace(secure, dacl_pointer_valid=False),
            "unprotected DACL": replace(
                secure,
                dacl_control=windows_security.SE_DACL_PRESENT,
            ),
            "defaulted DACL": replace(
                secure,
                dacl_control=(
                    secure.dacl_control | windows_security.SE_DACL_DEFAULTED
                ),
            ),
            "untrusted DACL": replace(
                secure,
                dacl_control=(
                    secure.dacl_control | windows_security.SE_DACL_UNTRUSTED
                ),
            ),
            "unknown DACL control": replace(
                secure,
                dacl_control=secure.dacl_control | 0x10000,
            ),
            "invalid ACL": replace(secure, acl_valid=False),
        }

        for variant, facts in rejected.items():
            with self.subTest(variant=variant):
                self.assertFalse(
                    windows_security.security_facts_are_owner_only(facts)
                )

    def test_rejects_every_additional_ace(self) -> None:
        secure = self.secure_facts()
        extra = replace(
            self.secure_ace(),
            trustee_matches_current_user=False,
        )

        for trustee in ("SYSTEM", "BA", "Everyone"):
            with self.subTest(trustee=trustee):
                facts = replace(
                    secure,
                    ace_count=2,
                    aces=(secure.aces[0], extra),
                )
                self.assertFalse(
                    windows_security.security_facts_are_owner_only(facts)
                )

    def test_rejects_wrong_or_invalid_ace_facts(self) -> None:
        secure = self.secure_facts()
        ace = secure.aces[0]
        rejected = {
            "invalid ACE pointer": replace(ace, pointer_valid=False),
            "wrong type": replace(ace, ace_type=1),
            "inherited flag": replace(ace, ace_flags=0x10),
            "inherit-only flag": replace(ace, ace_flags=0x08),
            "other flag": replace(ace, ace_flags=0x01),
            "wrong mask": replace(ace, mask_matches_file_all_access=False),
            "invalid trustee SID": replace(ace, trustee_sid_valid=False),
            "wrong trustee": replace(
                ace,
                trustee_matches_current_user=False,
            ),
            "invalid ACE length": replace(ace, ace_length_valid=False),
        }

        for variant, rejected_ace in rejected.items():
            with self.subTest(variant=variant):
                facts = replace(secure, aces=(rejected_ace,))
                self.assertFalse(
                    windows_security.security_facts_are_owner_only(facts)
                )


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

    @unittest.skipUnless(os.name == "nt", "Windows structured DACL fact read")
    def test_windows_structured_facts_cover_directory_and_open_file(self) -> None:
        lock = acquire_machine_lock(self.operation, namespace="test")
        try:
            directory_facts = windows_security.read_path_security_facts(
                lock.path.parent
            )
            file_facts = windows_security.read_descriptor_security_facts(
                lock.descriptor
            )
            for facts in (directory_facts, file_facts):
                self.assertTrue(
                    windows_security.security_facts_are_owner_only(facts)
                )
                self.assertTrue(facts.security_descriptor_valid)
                self.assertTrue(facts.owner_sid_valid)
                self.assertTrue(facts.owner_matches_current_user)
                self.assertTrue(facts.dacl_present)
                self.assertFalse(facts.dacl_is_null)
                self.assertTrue(facts.dacl_pointer_valid)
                self.assertTrue(
                    facts.dacl_control & windows_security.SE_DACL_PROTECTED
                )
                self.assertTrue(facts.acl_valid)
                self.assertEqual(facts.ace_count, 1)
                self.assertEqual(len(facts.aces), 1)
                self.assertEqual(
                    facts.aces[0].ace_type,
                    windows_security.ACCESS_ALLOWED_ACE_TYPE,
                )
                self.assertEqual(facts.aces[0].ace_flags, 0)
                self.assertTrue(
                    facts.aces[0].mask_matches_file_all_access
                )
        finally:
            lock.release()

    @unittest.skipUnless(os.name == "nt", "Windows short-path identity test")
    def test_windows_short_and_long_aliases_have_identical_security_facts(self) -> None:
        try:
            import ctypes
            from ctypes import wintypes

            get_short_path = ctypes.WinDLL(
                "kernel32",
                use_last_error=True,
            ).GetShortPathNameW
            get_short_path.argtypes = [
                wintypes.LPCWSTR,
                wintypes.LPWSTR,
                wintypes.DWORD,
            ]
            get_short_path.restype = wintypes.DWORD
        except (AttributeError, ImportError, OSError):
            self.skipTest("Windows short-path API unavailable")

        lock = acquire_machine_lock(self.operation, namespace="test")
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            result = get_short_path(
                str(lock.path.parent),
                buffer,
                len(buffer),
            )
            if result == 0 or result >= len(buffer):
                self.skipTest("Windows short-path alias unavailable")
            short_path = Path(buffer.value)
            if os.path.normcase(str(short_path)) == os.path.normcase(
                str(lock.path.parent)
            ):
                self.skipTest("Windows short-path alias unavailable")

            self.assertEqual(
                windows_security.read_path_security_facts(lock.path.parent),
                windows_security.read_path_security_facts(short_path),
            )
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
        except OSError:
            self.skipTest("lock-directory link fixture unavailable")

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
