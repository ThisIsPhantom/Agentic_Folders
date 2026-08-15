from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path

from .findings import Finding


CONTROLLED_SUFFIXES = {".md", ".json", ".py", ".yml", ".yaml", ".txt"}

_ROOT_IGNORED_DIRS = {
    ".git",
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
)
_USER_PATH_PATTERNS = (
    re.compile(r"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/]Users[\\/][^\\/\s]+"),
    re.compile(r"/(?:home|Users)/[^/\s]+"),
)
_UNFINISHED = re.compile(
    r"^\s*(?:(?:[-*+]\s+)|(?:\d+[.)]\s+))?(?:TODO|TBD|PLACEHOLDER)\b",
    re.IGNORECASE,
)
_FENCE = re.compile(r"^ {0,3}(?P<run>`{3,}|~{3,})(?P<rest>.*)$")


def _repository_entries(root: Path) -> Iterator[tuple[Path, str]]:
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
            if at_root and entry.name in _ROOT_IGNORED_DIRS:
                continue
            try:
                if entry.is_symlink():
                    yield path, "symlink"
                elif entry.is_dir(follow_symlinks=False):
                    if entry.name == ".git":
                        yield path, "git"
                    else:
                        yield from walk(path, at_root=False)
                elif entry.is_file(follow_symlinks=False):
                    yield path, "file"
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


def validate_content(root: Path) -> list[Finding]:
    findings: set[Finding] = set()
    for path, kind in _repository_entries(root):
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
                    "nested Git metadata is not allowed",
                )
            )
            continue
        if kind == "io":
            findings.add(
                Finding("CONTENT_IO", relative, "repository content could not be read")
            )
            continue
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
        if any(pattern.search(text) for pattern in _USER_PATH_PATTERNS):
            findings.add(
                Finding(
                    "CONTENT_USER_PATH",
                    relative,
                    "controlled text contains a user-specific absolute path",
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

    return sorted(findings, key=lambda finding: (finding.path, finding.code, finding.message))
