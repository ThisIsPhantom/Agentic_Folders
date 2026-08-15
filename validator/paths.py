from __future__ import annotations

import re
import unicodedata


_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")
_DEVICE_NAMES = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{number}"
    for prefix in ("com", "lpt")
    for number in range(1, 10)
}
_FORBIDDEN_CHARACTERS = frozenset('<>:"|?*')


class PathContractError(ValueError):
    pass


def normalize_relative_path(value: str) -> str:
    """Return a slash-normalized safe relative path or raise PathContractError."""
    if not isinstance(value, str) or not value:
        raise PathContractError("path must be a non-empty string")
    if any(unicodedata.category(character) == "Cc" for character in value):
        raise PathContractError("path must not contain control characters")
    if value.startswith(("/", "\\")) or _DRIVE_PREFIX.match(value):
        raise PathContractError("path must be relative")

    segments = value.replace("\\", "/").split("/")
    for segment in segments:
        if segment in {"", ".", ".."}:
            raise PathContractError("path contains an empty or traversal segment")
        if any(character in _FORBIDDEN_CHARACTERS for character in segment):
            raise PathContractError("path contains a non-portable character")
        if segment.endswith((".", " ")):
            raise PathContractError("path segment has a non-portable suffix")
        device_stem = segment.split(".", 1)[0].casefold()
        if device_stem in _DEVICE_NAMES:
            raise PathContractError("path contains a reserved device name")

    return "/".join(segments)
