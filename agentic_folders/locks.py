"""Secure persistent machine-local cooperative locks."""

from __future__ import annotations

from dataclasses import dataclass, field
import errno
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile


_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_NAMESPACE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")


class MachineLockError(OSError):
    """Base class for redacted secure-lock failures."""


class LockSecurityError(MachineLockError):
    """The persistent lock namespace or file failed identity/ownership checks."""


class LockContendedError(MachineLockError):
    """Another cooperative writer currently owns the advisory lock."""


class LockUnavailableError(MachineLockError):
    """The host cannot provide the required secure advisory-lock capability."""


class LockReleaseError(MachineLockError):
    """The advisory lock or descriptor did not release cleanly."""


@dataclass
class MachineLock:
    descriptor: int
    path: Path
    _released: bool = field(default=False, init=False, repr=False)

    def release(self) -> None:
        if self._released:
            return
        failed = False
        try:
            _release_advisory(self.descriptor)
        except (ImportError, NotImplementedError, OSError):
            failed = True
        try:
            os.close(self.descriptor)
        except OSError:
            failed = True
        self._released = True
        if failed:
            raise LockReleaseError("machine-local lock release failed")

    def __enter__(self) -> "MachineLock":
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.release()


def _is_link_or_reparse(path: Path, metadata: os.stat_result) -> bool:
    return (
        stat.S_ISLNK(metadata.st_mode)
        or path.is_symlink()
        or bool(getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT)
    )


def _load_windows_security_libraries():
    if os.name != "nt":
        raise OSError("Windows security APIs are unavailable")
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    except (AttributeError, ImportError, OSError) as error:
        raise OSError("Windows security APIs are unavailable") from error
    return ctypes, wintypes, kernel32, advapi32


def _windows_function(library, name: str, argtypes: list[object], restype):
    try:
        function = getattr(library, name)
    except AttributeError as error:
        raise OSError("required Windows security API is unavailable") from error
    function.argtypes = argtypes
    function.restype = restype
    return function


def _windows_sid_to_string(sid) -> str:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    convert_sid = _windows_function(
        advapi32,
        "ConvertSidToStringSidW",
        [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)],
        wintypes.BOOL,
    )
    local_free = _windows_function(
        kernel32,
        "LocalFree",
        [ctypes.c_void_p],
        ctypes.c_void_p,
    )
    sid_text = wintypes.LPWSTR()
    if not sid or not convert_sid(sid, ctypes.byref(sid_text)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        value = sid_text.value
        if not value:
            raise OSError("Windows user SID is empty")
        return value
    finally:
        local_free(ctypes.cast(sid_text, ctypes.c_void_p))


def _windows_current_user_sid_string() -> str:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()

    class _SidAndAttributes(ctypes.Structure):
        _fields_ = [
            ("sid", ctypes.c_void_p),
            ("attributes", wintypes.DWORD),
        ]

    class _TokenUser(ctypes.Structure):
        _fields_ = [("user", _SidAndAttributes)]

    get_current_process = _windows_function(
        kernel32, "GetCurrentProcess", [], wintypes.HANDLE
    )
    open_process_token = _windows_function(
        advapi32,
        "OpenProcessToken",
        [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)],
        wintypes.BOOL,
    )
    get_token_information = _windows_function(
        advapi32,
        "GetTokenInformation",
        [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ],
        wintypes.BOOL,
    )
    close_handle = _windows_function(
        kernel32,
        "CloseHandle",
        [wintypes.HANDLE],
        wintypes.BOOL,
    )
    token = wintypes.HANDLE()
    if not open_process_token(get_current_process(), 0x0008, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        required = wintypes.DWORD()
        ctypes.set_last_error(0)
        if get_token_information(token, 1, None, 0, ctypes.byref(required)):
            raise OSError("Windows token size query unexpectedly succeeded")
        if ctypes.get_last_error() != 122 or required.value == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_string_buffer(required.value)
        if not get_token_information(
            token,
            1,
            buffer,
            required,
            ctypes.byref(required),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        token_user = ctypes.cast(buffer, ctypes.POINTER(_TokenUser)).contents
        return _windows_sid_to_string(token_user.user.sid)
    finally:
        close_handle(token)


def _windows_path_security_sddl(path: Path) -> str:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    get_named_security_info = _windows_function(
        advapi32,
        "GetNamedSecurityInfoW",
        [
            wintypes.LPWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
        ],
        wintypes.DWORD,
    )
    convert_descriptor = _windows_function(
        advapi32,
        "ConvertSecurityDescriptorToStringSecurityDescriptorW",
        [
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(wintypes.DWORD),
        ],
        wintypes.BOOL,
    )
    local_free = _windows_function(
        kernel32,
        "LocalFree",
        [ctypes.c_void_p],
        ctypes.c_void_p,
    )
    owner_sid = ctypes.c_void_p()
    dacl = ctypes.c_void_p()
    security_descriptor = ctypes.c_void_p()
    requested_information = 0x00000001 | 0x00000004
    status = get_named_security_info(
        str(path),
        1,
        requested_information,
        ctypes.byref(owner_sid),
        None,
        ctypes.byref(dacl),
        None,
        ctypes.byref(security_descriptor),
    )
    if status != 0:
        raise ctypes.WinError(status)
    sddl_text = wintypes.LPWSTR()
    try:
        if not owner_sid.value or not dacl.value:
            raise OSError("Windows security descriptor is incomplete")
        if not convert_descriptor(
            security_descriptor,
            1,
            requested_information,
            ctypes.byref(sddl_text),
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        value = sddl_text.value
        if not value:
            raise OSError("Windows security descriptor is empty")
        return value
    finally:
        if sddl_text:
            local_free(ctypes.cast(sddl_text, ctypes.c_void_p))
        if security_descriptor:
            local_free(security_descriptor)


def _windows_path_is_owner_only(path: Path) -> bool:
    user_sid = _windows_current_user_sid_string()
    expected = f"O:{user_sid}D:P(A;;FA;;;{user_sid})"
    return _windows_path_security_sddl(path) == expected


def _create_windows_owner_only_directory(path: Path) -> None:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("length", wintypes.DWORD),
            ("security_descriptor", ctypes.c_void_p),
            ("inherit_handle", wintypes.BOOL),
        ]

    convert_descriptor = _windows_function(
        advapi32,
        "ConvertStringSecurityDescriptorToSecurityDescriptorW",
        [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.DWORD),
        ],
        wintypes.BOOL,
    )
    create_directory = _windows_function(
        kernel32,
        "CreateDirectoryW",
        [wintypes.LPCWSTR, ctypes.POINTER(_SecurityAttributes)],
        wintypes.BOOL,
    )
    local_free = _windows_function(
        kernel32,
        "LocalFree",
        [ctypes.c_void_p],
        ctypes.c_void_p,
    )
    user_sid = _windows_current_user_sid_string()
    descriptor = ctypes.c_void_p()
    sddl = f"O:{user_sid}D:P(A;;FA;;;{user_sid})"
    if not convert_descriptor(sddl, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attributes = _SecurityAttributes(
            ctypes.sizeof(_SecurityAttributes),
            descriptor,
            False,
        )
        if not create_directory(str(path), ctypes.byref(attributes)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        local_free(descriptor)


def _user_namespace() -> str:
    if os.name == "posix":
        return f"uid-{os.getuid()}"
    if os.name == "nt":
        sid = _windows_current_user_sid_string().encode("utf-8")
        return "sid-" + hashlib.sha256(sid).hexdigest()[:24]
    raise LockUnavailableError("secure machine-local locks are unavailable")


def _lock_directory_path() -> Path:
    return Path(tempfile.gettempdir()) / f"agentic-folders-locks-v2-{_user_namespace()}"


def _verify_private_lock_directory(path: Path) -> None:
    try:
        metadata = path.lstat()
    except OSError as error:
        raise LockSecurityError("machine-local lock directory is unsafe") from error
    if _is_link_or_reparse(path, metadata) or not stat.S_ISDIR(metadata.st_mode):
        raise LockSecurityError("machine-local lock directory is unsafe")
    if os.name == "posix":
        if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
            raise LockSecurityError("machine-local lock directory is unsafe")
    elif os.name == "nt":
        try:
            owner_only = _windows_path_is_owner_only(path)
        except OSError as error:
            raise LockSecurityError("machine-local lock directory is unsafe") from error
        if not owner_only:
            raise LockSecurityError("machine-local lock directory is unsafe")
    else:
        raise LockUnavailableError("secure machine-local locks are unavailable")


def _ensure_private_lock_directory() -> Path:
    path = _lock_directory_path()
    try:
        if os.name == "posix":
            path.mkdir(mode=0o700)
        elif os.name == "nt":
            _create_windows_owner_only_directory(path)
        else:
            raise LockUnavailableError("secure machine-local locks are unavailable")
    except FileExistsError:
        pass
    except LockUnavailableError:
        raise
    except OSError as error:
        if not path.exists():
            raise LockUnavailableError(
                "machine-local lock directory could not be created"
            ) from error
    _verify_private_lock_directory(path)
    return path


def _canonical_operation_key(operation_path: Path, namespace: str) -> str:
    if not isinstance(operation_path, Path) or _NAMESPACE.fullmatch(namespace) is None:
        raise LockSecurityError("machine-local lock identity is invalid")
    try:
        canonical = operation_path.resolve(strict=False)
        normalized = os.path.normcase(os.path.normpath(str(canonical)))
    except (OSError, RuntimeError, ValueError) as error:
        raise LockSecurityError("machine-local lock identity is invalid") from error
    payload = namespace.encode("ascii") + b"\0" + normalized.encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _validate_lock_file(path: Path, descriptor: int) -> None:
    try:
        handle_metadata = os.fstat(descriptor)
        path_metadata = path.lstat()
    except OSError as error:
        raise LockSecurityError("machine-local lock file is unsafe") from error
    if (
        _is_link_or_reparse(path, path_metadata)
        or not stat.S_ISREG(handle_metadata.st_mode)
        or not stat.S_ISREG(path_metadata.st_mode)
        or handle_metadata.st_nlink != 1
        or path_metadata.st_nlink != 1
        or not os.path.samestat(handle_metadata, path_metadata)
        or handle_metadata.st_size != 1
        or path_metadata.st_size != 1
    ):
        raise LockSecurityError("machine-local lock file is unsafe")
    if os.name == "posix" and (
        handle_metadata.st_uid != os.getuid()
        or path_metadata.st_uid != os.getuid()
        or stat.S_IMODE(handle_metadata.st_mode) != 0o600
        or stat.S_IMODE(path_metadata.st_mode) != 0o600
    ):
        raise LockSecurityError("machine-local lock file is unsafe")
    if os.name == "nt":
        try:
            owner_only = _windows_path_is_owner_only(path)
        except OSError as error:
            raise LockSecurityError("machine-local lock file is unsafe") from error
        if not owner_only:
            raise LockSecurityError("machine-local lock file is unsafe")


def _windows_open_lock_file(path: Path, *, create_new: bool) -> int:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    try:
        import msvcrt
    except ImportError as error:
        raise OSError("Windows CRT handle conversion is unavailable") from error

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("length", wintypes.DWORD),
            ("security_descriptor", ctypes.c_void_p),
            ("inherit_handle", wintypes.BOOL),
        ]

    create_file = _windows_function(
        kernel32,
        "CreateFileW",
        [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(_SecurityAttributes),
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ],
        wintypes.HANDLE,
    )
    convert_descriptor = _windows_function(
        advapi32,
        "ConvertStringSecurityDescriptorToSecurityDescriptorW",
        [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.DWORD),
        ],
        wintypes.BOOL,
    )
    local_free = _windows_function(
        kernel32,
        "LocalFree",
        [ctypes.c_void_p],
        ctypes.c_void_p,
    )
    close_handle = _windows_function(
        kernel32,
        "CloseHandle",
        [wintypes.HANDLE],
        wintypes.BOOL,
    )
    security_descriptor = ctypes.c_void_p()
    attributes_pointer = None
    attributes = None
    if create_new:
        user_sid = _windows_current_user_sid_string()
        sddl = f"O:{user_sid}D:P(A;;FA;;;{user_sid})"
        if not convert_descriptor(
            sddl,
            1,
            ctypes.byref(security_descriptor),
            None,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        attributes = _SecurityAttributes(
            ctypes.sizeof(_SecurityAttributes),
            security_descriptor,
            False,
        )
        attributes_pointer = ctypes.byref(attributes)
    try:
        handle = create_file(
            str(path),
            0x80000000 | 0x40000000,
            0x00000001 | 0x00000002,
            attributes_pointer,
            1 if create_new else 3,
            0x00000080 | 0x00200000,
            None,
        )
        invalid_handle = ctypes.c_void_p(-1).value
        if handle in {None, invalid_handle}:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return msvcrt.open_osfhandle(
                int(handle),
                os.O_RDWR | getattr(os, "O_BINARY", 0),
            )
        except BaseException:
            close_handle(handle)
            raise
    finally:
        if security_descriptor:
            local_free(security_descriptor)


def _open_lock_file(path: Path) -> int:
    base_flags = os.O_RDWR | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)
    no_follow = getattr(os, "O_NOFOLLOW", 0)
    created = False
    try:
        try:
            descriptor = (
                _windows_open_lock_file(path, create_new=True)
                if os.name == "nt"
                else os.open(
                    path,
                    base_flags | no_follow | os.O_CREAT | os.O_EXCL,
                    0o600,
                )
            )
            created = True
        except FileExistsError:
            before = path.lstat()
            if (
                _is_link_or_reparse(path, before)
                or not stat.S_ISREG(before.st_mode)
                or before.st_nlink != 1
            ):
                raise LockSecurityError("machine-local lock file is unsafe")
            descriptor = (
                _windows_open_lock_file(path, create_new=False)
                if os.name == "nt"
                else os.open(path, base_flags | no_follow)
            )
    except LockSecurityError:
        raise
    except OSError as error:
        raise LockSecurityError("machine-local lock file is unsafe") from error
    try:
        if created:
            if os.name == "posix":
                os.fchmod(descriptor, 0o600)
            if os.write(descriptor, b"\0") != 1:
                raise OSError("lock file initialization was incomplete")
            os.fsync(descriptor)
        _validate_lock_file(path, descriptor)
        return descriptor
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise


def _acquire_advisory(descriptor: int) -> None:
    if os.name == "posix":
        try:
            import fcntl
        except ImportError as error:
            raise NotImplementedError from error
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    if os.name == "nt":
        try:
            import msvcrt
        except ImportError as error:
            raise NotImplementedError from error
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        return
    raise NotImplementedError


def _release_advisory(descriptor: int) -> None:
    if os.name == "posix":
        import fcntl

        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return
    if os.name == "nt":
        import msvcrt

        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        return
    raise NotImplementedError


def acquire_machine_lock(
    operation_path: Path,
    *,
    namespace: str,
) -> MachineLock:
    """Open and hold one persistent advisory lock for a canonical operation path."""
    directory = _ensure_private_lock_directory()
    key = _canonical_operation_key(operation_path, namespace)
    lock_path = directory / f"{key}.lock"
    descriptor = _open_lock_file(lock_path)
    try:
        _acquire_advisory(descriptor)
    except NotImplementedError as error:
        try:
            os.close(descriptor)
        finally:
            raise LockUnavailableError(
                "cooperative advisory locks are unavailable"
            ) from error
    except OSError as error:
        try:
            os.close(descriptor)
        finally:
            if isinstance(error, BlockingIOError) or error.errno in {
                errno.EACCES,
                errno.EAGAIN,
                errno.EDEADLK,
            }:
                raise LockContendedError(
                    "another cooperative writer holds the lock"
                ) from None
            raise LockUnavailableError(
                "cooperative advisory lock acquisition failed"
            ) from error
    return MachineLock(descriptor, lock_path)


__all__ = [
    "LockContendedError",
    "LockReleaseError",
    "LockSecurityError",
    "LockUnavailableError",
    "MachineLock",
    "MachineLockError",
    "acquire_machine_lock",
]
