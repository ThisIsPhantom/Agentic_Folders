"""Strict, redacted JSON decoding shared by every runtime boundary."""

from __future__ import annotations

import json


class JsonDocumentError(ValueError):
    """Raised without echoing rejected keys, values, paths, or parser offsets."""

    def __init__(self) -> None:
        super().__init__("JSON document is invalid")


class _DuplicateJsonKey(ValueError):
    pass


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJsonKey
        result[key] = value
    return result


def _reject_nonstandard_constant(_value: str) -> object:
    raise JsonDocumentError


def loads_strict_json(document: str | bytes | bytearray) -> object:
    """Decode one UTF-8 JSON value and reject duplicate keys at every depth."""
    try:
        if isinstance(document, str):
            text = document
        elif isinstance(document, (bytes, bytearray)):
            content = bytes(document)
            if content.startswith(b"\xef\xbb\xbf"):
                raise JsonDocumentError
            text = content.decode("utf-8", errors="strict")
        else:
            raise JsonDocumentError
        if text.startswith("\ufeff"):
            raise JsonDocumentError
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_nonstandard_constant,
        )
    except JsonDocumentError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, _DuplicateJsonKey, ValueError):
        raise JsonDocumentError from None


__all__ = ["JsonDocumentError", "loads_strict_json"]
