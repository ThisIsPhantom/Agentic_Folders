"""Windows owner-only security descriptor creation and verification.

The pure fact predicate is importable on every supported platform. Native
helpers load Win32 APIs lazily and fail closed when a descriptor cannot be read
or proved to contain exactly one protected current-user allow ACE.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


ACCESS_ALLOWED_ACE_TYPE = 0x00
FILE_ALL_ACCESS = 0x001F01FF

SE_DACL_PRESENT = 0x0004
SE_DACL_DEFAULTED = 0x0008
SE_DACL_UNTRUSTED = 0x0040
SE_SERVER_SECURITY = 0x0080
SE_DACL_AUTO_INHERIT_REQ = 0x0100
SE_DACL_AUTO_INHERITED = 0x0400
SE_DACL_PROTECTED = 0x1000

_DACL_CONTROL_MASK = (
    SE_DACL_PRESENT
    | SE_DACL_DEFAULTED
    | SE_DACL_UNTRUSTED
    | SE_SERVER_SECURITY
    | SE_DACL_AUTO_INHERIT_REQ
    | SE_DACL_AUTO_INHERITED
    | SE_DACL_PROTECTED
)
_ALLOWED_DACL_CONTROL = (
    SE_DACL_PRESENT
    | SE_DACL_PROTECTED
    | SE_DACL_AUTO_INHERIT_REQ
    | SE_DACL_AUTO_INHERITED
)


@dataclass(frozen=True)
class WindowsAceFacts:
    """Non-identifying semantic facts about one Windows ACL entry."""

    pointer_valid: bool
    ace_type: int
    ace_flags: int
    ace_length_valid: bool
    mask_matches_file_all_access: bool
    trustee_sid_valid: bool
    trustee_matches_current_user: bool


@dataclass(frozen=True)
class WindowsSecurityFacts:
    """Non-identifying semantic facts used by the owner-only predicate."""

    security_descriptor_valid: bool
    owner_sid_valid: bool
    owner_matches_current_user: bool
    dacl_present: bool
    dacl_is_null: bool
    dacl_pointer_valid: bool
    dacl_control: int
    acl_valid: bool
    ace_count: int
    aces: tuple[WindowsAceFacts, ...]


def security_facts_are_owner_only(facts: WindowsSecurityFacts) -> bool:
    """Return whether facts prove one protected current-user full-access ACE."""

    if not isinstance(facts, WindowsSecurityFacts):
        return False
    fact_booleans = (
        facts.security_descriptor_valid,
        facts.owner_sid_valid,
        facts.owner_matches_current_user,
        facts.dacl_present,
        facts.dacl_is_null,
        facts.dacl_pointer_valid,
        facts.acl_valid,
    )
    if (
        any(type(value) is not bool for value in fact_booleans)
        or type(facts.dacl_control) is not int
        or facts.dacl_control < 0
        or type(facts.ace_count) is not int
        or facts.ace_count < 0
        or not isinstance(facts.aces, tuple)
    ):
        return False
    dacl_control = facts.dacl_control
    required_control = SE_DACL_PRESENT | SE_DACL_PROTECTED
    if (
        dacl_control & required_control != required_control
        or dacl_control & ~_ALLOWED_DACL_CONTROL
    ):
        return False
    if not (
        facts.security_descriptor_valid
        and facts.owner_sid_valid
        and facts.owner_matches_current_user
        and facts.dacl_present
        and not facts.dacl_is_null
        and facts.dacl_pointer_valid
        and facts.acl_valid
        and facts.ace_count == 1
        and len(facts.aces) == 1
    ):
        return False
    ace = facts.aces[0]
    if not isinstance(ace, WindowsAceFacts):
        return False
    ace_booleans = (
        ace.pointer_valid,
        ace.ace_length_valid,
        ace.mask_matches_file_all_access,
        ace.trustee_sid_valid,
        ace.trustee_matches_current_user,
    )
    return (
        all(type(value) is bool for value in ace_booleans)
        and type(ace.ace_type) is int
        and 0 <= ace.ace_type <= 0xFF
        and type(ace.ace_flags) is int
        and 0 <= ace.ace_flags <= 0xFF
        and ace.pointer_valid
        and ace.ace_type == ACCESS_ALLOWED_ACE_TYPE
        and ace.ace_flags == 0
        and ace.ace_length_valid
        and ace.mask_matches_file_all_access
        and ace.trustee_sid_valid
        and ace.trustee_matches_current_user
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


def _windows_structures(ctypes, wintypes):
    class _SidAndAttributes(ctypes.Structure):
        _fields_ = [
            ("sid", ctypes.c_void_p),
            ("attributes", wintypes.DWORD),
        ]

    class _TokenUser(ctypes.Structure):
        _fields_ = [("user", _SidAndAttributes)]

    class _Acl(ctypes.Structure):
        _fields_ = [
            ("revision", wintypes.BYTE),
            ("reserved_one", wintypes.BYTE),
            ("size", wintypes.WORD),
            ("ace_count", wintypes.WORD),
            ("reserved_two", wintypes.WORD),
        ]

    class _AclSizeInformation(ctypes.Structure):
        _fields_ = [
            ("ace_count", wintypes.DWORD),
            ("bytes_in_use", wintypes.DWORD),
            ("bytes_free", wintypes.DWORD),
        ]

    class _AceHeader(ctypes.Structure):
        _fields_ = [
            ("ace_type", wintypes.BYTE),
            ("ace_flags", wintypes.BYTE),
            ("ace_size", wintypes.WORD),
        ]

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("length", wintypes.DWORD),
            ("security_descriptor", ctypes.c_void_p),
            ("inherit_handle", wintypes.BOOL),
        ]

    return (
        _TokenUser,
        _Acl,
        _AclSizeInformation,
        _AceHeader,
        _SecurityAttributes,
    )


def _pointer_address(pointer) -> int:
    if pointer is None:
        return 0
    if isinstance(pointer, int):
        return pointer
    value = getattr(pointer, "value", None)
    return int(value or 0)


def _sid_facts_within_region(
    ctypes,
    wintypes,
    advapi32,
    sid,
    *,
    region_start: int,
    region_length: int,
) -> tuple[bool, int]:
    """Return SID validity and exact byte length without reading past its region."""

    sid_address = _pointer_address(sid)
    region_end = region_start + region_length
    minimum_sid_length = 8
    if (
        sid_address < region_start
        or sid_address > region_end - minimum_sid_length
    ):
        return False, 0
    subauthority_count = ctypes.c_ubyte.from_address(sid_address + 1).value
    expected_length = minimum_sid_length + 4 * subauthority_count
    if (
        expected_length < minimum_sid_length
        or sid_address > region_end - expected_length
    ):
        return False, 0

    is_valid_sid = _windows_function(
        advapi32,
        "IsValidSid",
        [ctypes.c_void_p],
        wintypes.BOOL,
    )
    get_length_sid = _windows_function(
        advapi32,
        "GetLengthSid",
        [ctypes.c_void_p],
        wintypes.DWORD,
    )
    if not is_valid_sid(ctypes.c_void_p(sid_address)):
        return False, 0
    actual_length = int(get_length_sid(ctypes.c_void_p(sid_address)))
    if actual_length != expected_length:
        return False, 0
    return True, actual_length


def _current_user_sid_buffer(ctypes, wintypes, kernel32, advapi32):
    _TokenUser, _, _, _, _ = _windows_structures(ctypes, wintypes)
    get_current_process = _windows_function(
        kernel32,
        "GetCurrentProcess",
        [],
        wintypes.HANDLE,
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
            required.value,
            ctypes.byref(required),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        token_user = ctypes.cast(buffer, ctypes.POINTER(_TokenUser)).contents
        sid_address = _pointer_address(token_user.user.sid)
        sid_valid, _ = _sid_facts_within_region(
            ctypes,
            wintypes,
            advapi32,
            sid_address,
            region_start=ctypes.addressof(buffer),
            region_length=len(buffer),
        )
        if not sid_valid:
            raise OSError("Windows token user SID is invalid")
        return buffer, ctypes.c_void_p(sid_address)
    finally:
        close_handle(token)


def _current_user_sid_string_with_libraries(
    ctypes,
    wintypes,
    kernel32,
    advapi32,
) -> str:
    sid_buffer, sid = _current_user_sid_buffer(
        ctypes,
        wintypes,
        kernel32,
        advapi32,
    )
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
    if not convert_sid(sid, ctypes.byref(sid_text)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        value = sid_text.value
        if not value:
            raise OSError("Windows user SID is empty")
        return value
    finally:
        local_free(ctypes.cast(sid_text, ctypes.c_void_p))
        del sid_buffer


def current_user_sid_string() -> str:
    """Return the current token user's SID for internal descriptor creation."""

    libraries = _load_windows_security_libraries()
    return _current_user_sid_string_with_libraries(*libraries)


def _invalid_dacl_facts(
    *,
    owner_sid_valid: bool,
    owner_matches_current_user: bool,
    dacl_present: bool,
    dacl_is_null: bool,
    dacl_pointer_valid: bool,
    dacl_control: int,
) -> WindowsSecurityFacts:
    return WindowsSecurityFacts(
        security_descriptor_valid=True,
        owner_sid_valid=owner_sid_valid,
        owner_matches_current_user=owner_matches_current_user,
        dacl_present=dacl_present,
        dacl_is_null=dacl_is_null,
        dacl_pointer_valid=dacl_pointer_valid,
        dacl_control=dacl_control,
        acl_valid=False,
        ace_count=0,
        aces=(),
    )


def _read_handle_security_facts(handle) -> WindowsSecurityFacts:
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    _, _Acl, _AclSizeInformation, _AceHeader, _ = _windows_structures(
        ctypes,
        wintypes,
    )
    get_security_info = _windows_function(
        advapi32,
        "GetSecurityInfo",
        [
            wintypes.HANDLE,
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
    local_free = _windows_function(
        kernel32,
        "LocalFree",
        [ctypes.c_void_p],
        ctypes.c_void_p,
    )
    is_valid_security_descriptor = _windows_function(
        advapi32,
        "IsValidSecurityDescriptor",
        [ctypes.c_void_p],
        wintypes.BOOL,
    )
    get_security_descriptor_length = _windows_function(
        advapi32,
        "GetSecurityDescriptorLength",
        [ctypes.c_void_p],
        wintypes.DWORD,
    )
    get_security_descriptor_control = _windows_function(
        advapi32,
        "GetSecurityDescriptorControl",
        [
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.WORD),
            ctypes.POINTER(wintypes.DWORD),
        ],
        wintypes.BOOL,
    )
    get_security_descriptor_dacl = _windows_function(
        advapi32,
        "GetSecurityDescriptorDacl",
        [
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.BOOL),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.BOOL),
        ],
        wintypes.BOOL,
    )
    is_valid_acl = _windows_function(
        advapi32,
        "IsValidAcl",
        [ctypes.c_void_p],
        wintypes.BOOL,
    )
    get_acl_information = _windows_function(
        advapi32,
        "GetAclInformation",
        [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_int],
        wintypes.BOOL,
    )
    get_ace = _windows_function(
        advapi32,
        "GetAce",
        [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)],
        wintypes.BOOL,
    )
    equal_sid = _windows_function(
        advapi32,
        "EqualSid",
        [ctypes.c_void_p, ctypes.c_void_p],
        wintypes.BOOL,
    )

    owner_sid = ctypes.c_void_p()
    returned_dacl = ctypes.c_void_p()
    security_descriptor = ctypes.c_void_p()
    requested_information = 0x00000001 | 0x00000004
    status = get_security_info(
        handle,
        1,
        requested_information,
        ctypes.byref(owner_sid),
        None,
        ctypes.byref(returned_dacl),
        None,
        ctypes.byref(security_descriptor),
    )
    if status != 0:
        raise ctypes.WinError(status)
    if not security_descriptor.value:
        raise OSError("Windows security descriptor pointer is invalid")

    try:
        if not is_valid_security_descriptor(security_descriptor):
            raise OSError("Windows security descriptor is invalid")
        descriptor_length = int(
            get_security_descriptor_length(security_descriptor)
        )
        if descriptor_length <= 0:
            raise OSError("Windows security descriptor length is invalid")
        descriptor_start = _pointer_address(security_descriptor)

        control = wintypes.WORD()
        control_revision = wintypes.DWORD()
        if not get_security_descriptor_control(
            security_descriptor,
            ctypes.byref(control),
            ctypes.byref(control_revision),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if control_revision.value != 1:
            raise OSError("Windows security descriptor revision is invalid")
        dacl_control = int(control.value) & _DACL_CONTROL_MASK

        dacl_present_value = wintypes.BOOL()
        descriptor_dacl = ctypes.c_void_p()
        dacl_defaulted = wintypes.BOOL()
        if not get_security_descriptor_dacl(
            security_descriptor,
            ctypes.byref(dacl_present_value),
            ctypes.byref(descriptor_dacl),
            ctypes.byref(dacl_defaulted),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        dacl_present = bool(dacl_present_value.value)
        if bool(dacl_control & SE_DACL_PRESENT) != dacl_present:
            raise OSError("Windows DACL presence facts are inconsistent")
        if bool(dacl_control & SE_DACL_DEFAULTED) != bool(
            dacl_defaulted.value
        ):
            raise OSError("Windows DACL default facts are inconsistent")
        if _pointer_address(descriptor_dacl) != _pointer_address(returned_dacl):
            raise OSError("Windows DACL pointers are inconsistent")

        current_sid_buffer, current_sid = _current_user_sid_buffer(
            ctypes,
            wintypes,
            kernel32,
            advapi32,
        )
        owner_sid_valid, _ = _sid_facts_within_region(
            ctypes,
            wintypes,
            advapi32,
            owner_sid,
            region_start=descriptor_start,
            region_length=descriptor_length,
        )
        owner_matches_current_user = bool(
            owner_sid_valid and equal_sid(owner_sid, current_sid)
        )

        dacl_address = _pointer_address(descriptor_dacl)
        dacl_is_null = dacl_present and dacl_address == 0
        if not dacl_present or dacl_is_null:
            return _invalid_dacl_facts(
                owner_sid_valid=owner_sid_valid,
                owner_matches_current_user=owner_matches_current_user,
                dacl_present=dacl_present,
                dacl_is_null=dacl_is_null,
                dacl_pointer_valid=False,
                dacl_control=dacl_control,
            )

        descriptor_end = descriptor_start + descriptor_length
        dacl_pointer_valid = (
            dacl_address >= descriptor_start
            and dacl_address <= descriptor_end - ctypes.sizeof(_Acl)
        )
        if not dacl_pointer_valid:
            return _invalid_dacl_facts(
                owner_sid_valid=owner_sid_valid,
                owner_matches_current_user=owner_matches_current_user,
                dacl_present=dacl_present,
                dacl_is_null=False,
                dacl_pointer_valid=False,
                dacl_control=dacl_control,
            )

        acl_header = ctypes.cast(
            descriptor_dacl,
            ctypes.POINTER(_Acl),
        ).contents
        acl_size = int(acl_header.size)
        if (
            acl_size < ctypes.sizeof(_Acl)
            or dacl_address > descriptor_end - acl_size
        ):
            return _invalid_dacl_facts(
                owner_sid_valid=owner_sid_valid,
                owner_matches_current_user=owner_matches_current_user,
                dacl_present=dacl_present,
                dacl_is_null=False,
                dacl_pointer_valid=False,
                dacl_control=dacl_control,
            )
        acl_valid = bool(is_valid_acl(descriptor_dacl))
        if not acl_valid:
            return _invalid_dacl_facts(
                owner_sid_valid=owner_sid_valid,
                owner_matches_current_user=owner_matches_current_user,
                dacl_present=dacl_present,
                dacl_is_null=False,
                dacl_pointer_valid=True,
                dacl_control=dacl_control,
            )

        size_information = _AclSizeInformation()
        if not get_acl_information(
            descriptor_dacl,
            ctypes.byref(size_information),
            ctypes.sizeof(size_information),
            2,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        ace_count = int(size_information.ace_count)
        bytes_in_use = int(size_information.bytes_in_use)
        bytes_free = int(size_information.bytes_free)
        if (
            ace_count != int(acl_header.ace_count)
            or bytes_in_use < ctypes.sizeof(_Acl)
            or bytes_in_use > acl_size
            or bytes_free > acl_size
            or bytes_in_use + bytes_free != acl_size
            or ace_count > (bytes_in_use - ctypes.sizeof(_Acl)) // 4
        ):
            raise OSError("Windows ACL size facts are inconsistent")

        aces: list[WindowsAceFacts] = []
        expected_ace_address = dacl_address + ctypes.sizeof(_Acl)
        acl_in_use_end = dacl_address + bytes_in_use
        for index in range(ace_count):
            ace_pointer = ctypes.c_void_p()
            if not get_ace(
                descriptor_dacl,
                index,
                ctypes.byref(ace_pointer),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            ace_address = _pointer_address(ace_pointer)
            if (
                ace_address != expected_ace_address
                or ace_address < dacl_address + ctypes.sizeof(_Acl)
                or ace_address > acl_in_use_end - ctypes.sizeof(_AceHeader)
            ):
                raise OSError("Windows ACE pointer is invalid")
            header = ctypes.cast(
                ace_pointer,
                ctypes.POINTER(_AceHeader),
            ).contents
            ace_size = int(header.ace_size)
            ace_end = ace_address + ace_size
            if (
                ace_size < ctypes.sizeof(_AceHeader)
                or ace_end > acl_in_use_end
            ):
                raise OSError("Windows ACE length is invalid")

            ace_type = int(header.ace_type)
            ace_flags = int(header.ace_flags)
            ace_length_valid = True
            mask_matches = False
            trustee_sid_valid = False
            trustee_matches = False
            if ace_type == ACCESS_ALLOWED_ACE_TYPE:
                sid_offset = ctypes.sizeof(_AceHeader) + ctypes.sizeof(
                    wintypes.DWORD
                )
                if ace_size < sid_offset + 8:
                    ace_length_valid = False
                else:
                    access_mask = wintypes.DWORD.from_address(
                        ace_address + ctypes.sizeof(_AceHeader)
                    ).value
                    trustee_address = ace_address + sid_offset
                    trustee_sid_valid, trustee_length = _sid_facts_within_region(
                        ctypes,
                        wintypes,
                        advapi32,
                        trustee_address,
                        region_start=trustee_address,
                        region_length=ace_end - trustee_address,
                    )
                    ace_length_valid = bool(
                        trustee_sid_valid
                        and trustee_address + trustee_length == ace_end
                    )
                    mask_matches = int(access_mask) == FILE_ALL_ACCESS
                    trustee_matches = bool(
                        trustee_sid_valid
                        and equal_sid(
                            ctypes.c_void_p(trustee_address),
                            current_sid,
                        )
                    )
            aces.append(
                WindowsAceFacts(
                    pointer_valid=True,
                    ace_type=ace_type,
                    ace_flags=ace_flags,
                    ace_length_valid=ace_length_valid,
                    mask_matches_file_all_access=mask_matches,
                    trustee_sid_valid=trustee_sid_valid,
                    trustee_matches_current_user=trustee_matches,
                )
            )
            expected_ace_address = ace_end
        if expected_ace_address != acl_in_use_end:
            raise OSError("Windows ACL used length is inconsistent")

        del current_sid_buffer
        return WindowsSecurityFacts(
            security_descriptor_valid=True,
            owner_sid_valid=owner_sid_valid,
            owner_matches_current_user=owner_matches_current_user,
            dacl_present=dacl_present,
            dacl_is_null=False,
            dacl_pointer_valid=True,
            dacl_control=dacl_control,
            acl_valid=True,
            ace_count=ace_count,
            aces=tuple(aces),
        )
    finally:
        local_free(security_descriptor)


def read_path_security_facts(path: Path) -> WindowsSecurityFacts:
    """Read owner/DACL facts through a non-following Windows path handle."""

    if not isinstance(path, Path):
        raise OSError("Windows security path is invalid")
    ctypes, wintypes, kernel32, _ = _load_windows_security_libraries()
    create_file = _windows_function(
        kernel32,
        "CreateFileW",
        [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ],
        wintypes.HANDLE,
    )
    close_handle = _windows_function(
        kernel32,
        "CloseHandle",
        [wintypes.HANDLE],
        wintypes.BOOL,
    )
    handle = create_file(
        str(path),
        0x00020000 | 0x00000080,
        0x00000001 | 0x00000002 | 0x00000004,
        None,
        3,
        0x02000000 | 0x00200000,
        None,
    )
    invalid_handle = ctypes.c_void_p(-1).value
    if handle in {None, invalid_handle}:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return _read_handle_security_facts(handle)
    finally:
        if not close_handle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def read_descriptor_security_facts(descriptor: int) -> WindowsSecurityFacts:
    """Read owner/DACL facts from an already-open Python file descriptor."""

    if (
        not isinstance(descriptor, int)
        or isinstance(descriptor, bool)
        or descriptor < 0
    ):
        raise OSError("Windows file descriptor is invalid")
    if os.name != "nt":
        raise OSError("Windows security APIs are unavailable")
    try:
        import msvcrt

        handle = msvcrt.get_osfhandle(descriptor)
    except (ImportError, OSError) as error:
        raise OSError("Windows file descriptor handle is unavailable") from error
    if handle == -1:
        raise OSError("Windows file descriptor handle is invalid")
    return _read_handle_security_facts(handle)


def path_is_owner_only(path: Path) -> bool:
    """Return whether a path handle proves the strict owner-only descriptor."""

    return security_facts_are_owner_only(read_path_security_facts(path))


def descriptor_is_owner_only(descriptor: int) -> bool:
    """Return whether an open file descriptor proves the strict owner-only ACL."""

    return security_facts_are_owner_only(
        read_descriptor_security_facts(descriptor)
    )


def _owner_only_security_attributes(ctypes, wintypes, kernel32, advapi32):
    _, _, _, _, _SecurityAttributes = _windows_structures(ctypes, wintypes)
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
    user_sid = _current_user_sid_string_with_libraries(
        ctypes,
        wintypes,
        kernel32,
        advapi32,
    )
    security_descriptor = ctypes.c_void_p()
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
    return security_descriptor, attributes, local_free


def create_owner_only_directory(path: Path) -> None:
    """Atomically create and semantically verify one private directory."""

    if not isinstance(path, Path):
        raise OSError("Windows security path is invalid")
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    create_directory = _windows_function(
        kernel32,
        "CreateDirectoryW",
        [wintypes.LPCWSTR, ctypes.c_void_p],
        wintypes.BOOL,
    )
    descriptor, attributes, local_free = _owner_only_security_attributes(
        ctypes,
        wintypes,
        kernel32,
        advapi32,
    )
    try:
        if not create_directory(str(path), ctypes.byref(attributes)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        local_free(descriptor)
    if not path_is_owner_only(path):
        raise OSError("Windows owner-only directory verification failed")


def open_owner_only_file(path: Path, *, create_new: bool) -> int:
    """Open a lock file, applying the private descriptor only on creation."""

    if not isinstance(path, Path) or not isinstance(create_new, bool):
        raise OSError("Windows lock file request is invalid")
    ctypes, wintypes, kernel32, advapi32 = _load_windows_security_libraries()
    try:
        import msvcrt
    except ImportError as error:
        raise OSError("Windows CRT handle conversion is unavailable") from error

    create_file = _windows_function(
        kernel32,
        "CreateFileW",
        [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ],
        wintypes.HANDLE,
    )
    close_handle = _windows_function(
        kernel32,
        "CloseHandle",
        [wintypes.HANDLE],
        wintypes.BOOL,
    )
    security_descriptor = ctypes.c_void_p()
    attributes = None
    local_free = None
    attributes_pointer = None
    if create_new:
        security_descriptor, attributes, local_free = (
            _owner_only_security_attributes(
                ctypes,
                wintypes,
                kernel32,
                advapi32,
            )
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
        if security_descriptor.value and local_free is not None:
            local_free(security_descriptor)
