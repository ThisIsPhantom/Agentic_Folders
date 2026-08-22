from __future__ import annotations

import ntpath
import os
import re
import stat
from collections.abc import Iterator
from itertools import chain
from pathlib import Path

from agentic_folders.jsonio import JsonDocumentError, loads_strict_json
from .findings import Finding


CONTROLLED_SUFFIXES = {
    ".bat",
    ".cmd",
    ".json",
    ".md",
    ".ps1",
    ".py",
    ".sh",
    ".txt",
    ".yaml",
    ".yml",
}

_ROOT_IGNORED_DIRS = {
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
}
_SECRET_PATTERNS = (
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|"
        r"client[_-]?secret|password|secret)['\"]?\s*[:=]\s*['\"]?"
        r"(?!<)[^\s'\",}\]]{8,}"
    ),
)
_WINDOWS_DRIVE_START = re.compile(r"(?i)[A-Z]:[\\/]")
_WINDOWS_DRIVE_CANDIDATE = re.compile(
    r"(?i)[A-Z]:[\\/]+(?:"
    r"(?:Program Files(?: \(x86\))?(?=$|[\\/])|[^\\/\s<>:\"'`,;|?*&^]+)"
    r"(?:[\\/]+[^\\/\s<>:\"'`,;|?*&^]+)*)?"
)
_WINDOWS_UNC_PATH = re.compile(
    r"(?i)(?<![\\A-Za-z0-9])(?P<path>\\\\[^\\/\s<>\"'`|]+"
    r"[\\/][^\\/\s<>\"'`|]+(?:[\\/][^\s<>\"'`|]*)?)"
)
_POSIX_PRIVATE_PATH = re.compile(
    r"(?i)(?<![A-Za-z0-9:])(?P<path>/(?:home|Users|srv|mnt|media|private)/"
    r"[^\s<>\"'`)]+)"
)
_URI_SPAN = re.compile(
    r"(?i)(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"'`,;|]+"
)
_SELF_VALIDATION_WINDOWS_EXAMPLES = {
    "c:\\",
    "c:\\machine\\environment.json",
    "c:\\machine\\explicit.json",
    "c:\\machine\\host.json",
    "c:\\tasks\\sample",
    "\\\\server\\share",
    "\\\\server\\share\\sample",
}
_UNFINISHED = re.compile(
    r"^\s*(?:(?:[-*+]\s+)|(?:\d+[.)]\s+))?(?:TODO|TBD|PLACEHOLDER)\b",
    re.IGNORECASE,
)
_FENCE = re.compile(r"^ {0,3}(?P<run>`{3,}|~{3,})(?P<rest>.*)$")
_TEMPLATE_VARIABLE = re.compile(r"<([A-Z][A-Z0-9_]*)>")
_TEMPLATE_VARIABLE_SECTION = re.compile(
    r"(?ms)^## Template variables\n(?P<section>.*?)(?=^## |\Z)"
)
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_REFERENCE_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _is_link_or_reparse(metadata: os.stat_result) -> bool:
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT
    )


def _plain_file_metadata(path: Path, *, single_link: bool) -> os.stat_result | None:
    try:
        metadata = path.lstat()
    except OSError:
        return None
    if (
        _is_link_or_reparse(metadata)
        or not stat.S_ISREG(metadata.st_mode)
        or (single_link and metadata.st_nlink != 1)
    ):
        return None
    return metadata


def _is_plain_directory(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return False
    return not _is_link_or_reparse(metadata) and stat.S_ISDIR(metadata.st_mode)


def _read_plain_single_line(path: Path) -> str | None:
    before = _plain_file_metadata(path, single_link=True)
    if before is None or before.st_size > 4096:
        return None
    try:
        content = path.read_bytes()
        after = path.lstat()
    except OSError:
        return None
    if (
        _is_link_or_reparse(after)
        or not stat.S_ISREG(after.st_mode)
        or after.st_nlink != 1
        or not os.path.samestat(before, after)
        or before.st_mtime_ns != after.st_mtime_ns
        or after.st_size != len(content)
        or content.startswith(b"\xef\xbb\xbf")
    ):
        return None
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None
    match = re.fullmatch(r"(?P<line>[^\r\n]+)(?:\r?\n)?", text)
    return match.group("line") if match is not None else None


def _resolve_git_metadata_path(anchor: Path, value: str) -> Path | None:
    """Resolve one existing Git path only after a componentwise no-follow walk."""
    supplied = Path(value)
    if supplied.is_absolute():
        current = Path(supplied.anchor)
        components = supplied.parts[1:]
    else:
        current = Path(os.path.abspath(anchor))
        components = supplied.parts

    try:
        metadata = current.lstat()
    except (OSError, RuntimeError, ValueError):
        return None
    if _is_link_or_reparse(metadata) or not stat.S_ISDIR(metadata.st_mode):
        return None

    for index, component in enumerate(components):
        if component in {"", "."}:
            continue
        current = current / component
        try:
            metadata = current.lstat()
        except (OSError, RuntimeError, ValueError):
            return None
        if _is_link_or_reparse(metadata):
            return None
        if index < len(components) - 1 and not stat.S_ISDIR(metadata.st_mode):
            return None

    try:
        return current.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left)) == os.path.normcase(str(right))


def _is_git_common_directory(path: Path) -> bool:
    return (
        _is_plain_directory(path)
        and _plain_file_metadata(path / "HEAD", single_link=False) is not None
        and _is_plain_directory(path / "objects")
        and _is_plain_directory(path / "refs")
    )


def _is_verified_worktree_pointer(root: Path, pointer: Path) -> bool:
    pointer_line = _read_plain_single_line(pointer)
    if pointer_line is None:
        return False
    match = re.fullmatch(r"gitdir: (?P<target>.+)", pointer_line)
    if match is None:
        return False
    administrative = _resolve_git_metadata_path(root, match.group("target"))
    if administrative is None or not _is_plain_directory(administrative):
        return False
    commondir_value = _read_plain_single_line(administrative / "commondir")
    gitdir_value = _read_plain_single_line(administrative / "gitdir")
    if commondir_value is None or gitdir_value is None:
        return False
    common = _resolve_git_metadata_path(administrative, commondir_value)
    linked_gitdir = _resolve_git_metadata_path(administrative, gitdir_value)
    layout_common = _resolve_git_metadata_path(administrative.parent, "..")
    try:
        expected_gitdir = pointer.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return False
    return (
        common is not None
        and linked_gitdir is not None
        and layout_common is not None
        and administrative.parent.name == "worktrees"
        and _same_path(layout_common, common)
        and _same_path(linked_gitdir, expected_gitdir)
        and _is_git_common_directory(common)
    )


def _is_verified_root_git_metadata(root: Path, entry: Path) -> bool:
    if not _same_path(
        Path(os.path.abspath(root)),
        Path(os.path.abspath(_REFERENCE_REPOSITORY_ROOT)),
    ):
        return False
    try:
        metadata = entry.lstat()
    except OSError:
        return False
    if _is_link_or_reparse(metadata):
        return False
    if stat.S_ISDIR(metadata.st_mode):
        return _is_git_common_directory(entry)
    if stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1:
        return _is_verified_worktree_pointer(root, entry)
    return False


def is_contained_plain_path(
    root: Path,
    candidate: Path,
    *,
    expected: str,
) -> bool:
    """Return whether one existing path is plain and componentwise contained."""
    if expected not in {"file", "directory"}:
        return False
    try:
        lexical_root = Path(os.path.abspath(root))
        lexical_candidate = Path(os.path.abspath(candidate))
        relative = lexical_candidate.relative_to(lexical_root)
        root_metadata = lexical_root.lstat()
    except (OSError, RuntimeError, ValueError):
        return False
    if _is_link_or_reparse(root_metadata) or not stat.S_ISDIR(root_metadata.st_mode):
        return False

    current = lexical_root
    final_metadata = root_metadata
    for index, component in enumerate(relative.parts):
        current = current / component
        try:
            final_metadata = current.lstat()
        except OSError:
            return False
        if _is_link_or_reparse(final_metadata):
            return False
        if index < len(relative.parts) - 1 and not stat.S_ISDIR(
            final_metadata.st_mode
        ):
            return False

    if expected == "file" and not stat.S_ISREG(final_metadata.st_mode):
        return False
    if expected == "directory" and not stat.S_ISDIR(final_metadata.st_mode):
        return False
    try:
        resolved_root = lexical_root.resolve(strict=True)
        resolved_candidate = lexical_candidate.resolve(strict=True)
        resolved_candidate.relative_to(resolved_root)
    except (OSError, RuntimeError, ValueError):
        return False
    return True


def _canonical_windows_path(value: str) -> str:
    return ntpath.normpath(value.replace("/", "\\")).casefold()


def _is_windows_system_path(value: str) -> bool:
    if len(value) < 4 or value[1:3] != ":\\":
        return False
    relative = value[3:]
    return any(
        relative == root or relative.startswith(f"{root}\\")
        for root in ("windows", "program files", "program files (x86)")
    )


def _windows_drive_candidates(text: str) -> Iterator[str]:
    starts = tuple(_WINDOWS_DRIVE_START.finditer(text))
    previous_end: int | None = None
    for index, start in enumerate(starts):
        position = start.start()
        # Exclude suffixes of identifiers such as ``jobs:\n`` and URI schemes.
        # A directly adjacent later drive start is still an independent candidate.
        preceded_by_ascii_alnum = (
            position > 0
            and text[position - 1].isascii()
            and text[position - 1].isalnum()
        )
        if preceded_by_ascii_alnum and previous_end != position:
            previous_end = None
            continue
        limit = starts[index + 1].start() if index + 1 < len(starts) else len(text)
        match = _WINDOWS_DRIVE_CANDIDATE.match(text, position, limit)
        if match is not None:
            previous_end = match.end()
            yield match.group(0)
        else:
            previous_end = None


def _contains_private_absolute_path(
    text: str, *, allow_self_validation_examples: bool
) -> bool:
    text = _URI_SPAN.sub("", text)
    windows_paths = _windows_drive_candidates(text)
    unc_paths = (match.group("path") for match in _WINDOWS_UNC_PATH.finditer(text))
    for value in chain(windows_paths, unc_paths):
        canonical = _canonical_windows_path(value)
        if _is_windows_system_path(canonical):
            continue
        if (
            allow_self_validation_examples
            and canonical in _SELF_VALIDATION_WINDOWS_EXAMPLES
        ):
            continue
        return True
    return _POSIX_PRIVATE_PATH.search(text) is not None


def _json_strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for child in value:
            yield from _json_strings(child)
    elif isinstance(value, dict):
        for key, child in value.items():
            yield str(key)
            yield from _json_strings(child)


def _path_scan_values(path: Path, text: str) -> tuple[str, ...]:
    if path.suffix.casefold() != ".json":
        return (text,)
    try:
        value = loads_strict_json(text)
    except JsonDocumentError:
        return (text,)
    return tuple(_json_strings(value))


def _repository_entries(
    root: Path,
    *,
    allow_root_git: bool = False,
) -> Iterator[tuple[Path, str]]:
    if not is_contained_plain_path(root, root, expected="directory"):
        yield root, "io"
        return

    def walk(directory: Path, *, at_root: bool) -> Iterator[tuple[Path, str]]:
        try:
            entries = sorted(
                os.scandir(directory), key=lambda item: (item.name.casefold(), item.name)
            )
        except OSError:
            yield directory, "io"
            return

        for entry in entries:
            path = Path(entry.path)
            if at_root and allow_root_git and entry.name == ".git":
                if _is_verified_root_git_metadata(root, path):
                    continue
                yield path, "git"
                continue
            if entry.name.casefold() == ".git":
                yield path, "git"
                continue
            try:
                metadata = path.lstat()
                if at_root and entry.name in _ROOT_IGNORED_DIRS:
                    if _is_link_or_reparse(metadata):
                        yield path, "symlink"
                    continue
                if _is_link_or_reparse(metadata):
                    yield path, "symlink"
                elif stat.S_ISDIR(metadata.st_mode):
                    if is_contained_plain_path(root, path, expected="directory"):
                        yield from walk(path, at_root=False)
                    else:
                        yield path, "io"
                elif stat.S_ISREG(metadata.st_mode):
                    if is_contained_plain_path(root, path, expected="file"):
                        yield path, "file"
                    else:
                        yield path, "io"
                else:
                    yield path, "io"
            except OSError:
                yield path, "io"

    yield from walk(root, at_root=True)


def iter_repository_files(root: Path) -> Iterator[Path]:
    for path, kind in _repository_entries(root):
        if kind == "file":
            yield path


def _relative(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return "."


def _contains_unfinished_markdown(text: str) -> bool:
    fence: tuple[str, int] | None = None
    for line in text.splitlines():
        match = _FENCE.match(line)
        if fence is not None:
            if (
                match
                and match.group("run")[0] == fence[0]
                and len(match.group("run")) >= fence[1]
                and not match.group("rest").strip()
            ):
                fence = None
            continue
        if match:
            run = match.group("run")
            fence = (run[0], len(run))
            continue
        if _UNFINISHED.match(line):
            return True
    return False


def _has_invalid_template_variables(relative: str, text: str) -> bool:
    if not relative.startswith("templates/"):
        return False
    match = _TEMPLATE_VARIABLE_SECTION.search(text)
    if match is None:
        return True
    declarations = _TEMPLATE_VARIABLE.findall(match.group("section"))
    body = text[: match.start()] + text[match.end() :]
    used = _TEMPLATE_VARIABLE.findall(body)
    return (
        not declarations
        or len(declarations) != len(set(declarations))
        or set(declarations) != set(used)
    )


def validate_content(
    root: Path, *, allow_root_git: bool | None = None
) -> list[Finding]:
    is_reference_repository = Path(os.path.abspath(root)) == Path(
        os.path.abspath(_REFERENCE_REPOSITORY_ROOT)
    )
    if allow_root_git is None:
        allow_root_git = is_reference_repository
    findings: set[Finding] = set()
    for path, kind in _repository_entries(
        root,
        allow_root_git=allow_root_git,
    ):
        relative = _relative(root, path)
        if kind == "symlink":
            findings.add(
                Finding("CONTENT_SYMLINK", relative, "symbolic links are not allowed")
            )
            continue
        if kind == "git":
            findings.add(
                Finding(
                    "CONTENT_GIT_DIR",
                    relative,
                    "Git metadata entries are not allowed in synchronized content",
                )
            )
            continue
        if kind == "io":
            findings.add(
                Finding("CONTENT_IO", relative, "repository content could not be read")
            )
            continue
        if path.name == ".agentic-folders-managed.json":
            findings.add(
                Finding(
                    "CONTENT_MANAGED_MARKER",
                    relative,
                    "managed installation markers are not allowed in canonical source",
                )
            )
        if path.suffix.casefold() not in CONTROLLED_SUFFIXES:
            continue

        try:
            data = path.read_bytes()
        except OSError:
            findings.add(
                Finding("CONTENT_IO", relative, "repository content could not be read")
            )
            continue
        if data.startswith(b"\xef\xbb\xbf"):
            findings.add(
                Finding("CONTENT_BOM", relative, "controlled text must not use a BOM")
            )
            try:
                text = data.decode("utf-8-sig", errors="strict")
            except UnicodeDecodeError:
                findings.add(
                    Finding(
                        "CONTENT_ENCODING",
                        relative,
                        "controlled text must be valid UTF-8",
                    )
                )
                continue
        else:
            try:
                text = data.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                findings.add(
                    Finding(
                        "CONTENT_ENCODING",
                        relative,
                        "controlled text must be valid UTF-8",
                    )
                )
                continue

        if any(pattern.search(text) for pattern in _SECRET_PATTERNS):
            findings.add(
                Finding(
                    "CONTENT_SECRET",
                    relative,
                    "controlled text contains a potential secret",
                )
            )
        if any(
            _contains_private_absolute_path(
                value,
                allow_self_validation_examples=is_reference_repository,
            )
            for value in _path_scan_values(path, text)
        ):
            findings.add(
                Finding(
                    "CONTENT_USER_PATH",
                    relative,
                    "controlled text contains a private absolute path",
                )
            )
        if path.suffix.casefold() == ".md" and _contains_unfinished_markdown(text):
            findings.add(
                Finding(
                    "CONTENT_UNFINISHED",
                    relative,
                    "Markdown contains an unfinished prose marker",
                )
            )
        if path.suffix.casefold() == ".md" and _has_invalid_template_variables(
            relative, text
        ):
            findings.add(
                Finding(
                    "CONTENT_TEMPLATE_VARIABLES",
                    relative,
                    "Markdown template variables must be declared exactly once and used",
                )
            )

    return sorted(findings, key=lambda finding: (finding.path, finding.code, finding.message))
