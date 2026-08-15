from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

from .content import iter_repository_files
from .findings import Finding


_INLINE_LINK = re.compile(
    r"!?\[[^\]]*\]\(\s*(?:<(?P<angle>[^>]+)>|(?P<plain>[^\s)]+))"
    r"(?:\s+[^)]*)?\)"
)
_ATX_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^ {0,3}(?P<run>`{3,}|~{3,})(?P<rest>.*)$")
_DRIVE_PATH = re.compile(r"^[A-Za-z]:(?:[\\/]|$)")


def github_heading_slug(heading: str) -> str:
    lowered = heading.strip().casefold()
    kept = "".join(
        character
        for character in lowered
        if character.isalnum() or character in {" ", "-", "_"}
    )
    return re.sub(r"\s", "-", kept)


def _outside_fences(text: str) -> list[tuple[int, str]]:
    lines: list[tuple[int, str]] = []
    fence: tuple[str, int] | None = None
    for line_number, line in enumerate(text.splitlines(), start=1):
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
        lines.append((line_number, line))
    return lines


def _headings(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return set()
    return {
        github_heading_slug(match.group(1))
        for _, line in _outside_fences(text)
        if (match := _ATX_HEADING.match(line))
    }


def _is_absolute_local(value: str) -> bool:
    lowered = value.casefold()
    return (
        value.startswith(("/", "\\"))
        or bool(_DRIVE_PATH.match(value))
        or lowered.startswith("file:")
    )


def validate_markdown_links(root: Path) -> list[Finding]:
    root = root.resolve()
    findings: set[Finding] = set()
    heading_cache: dict[Path, set[str]] = {}

    for source in iter_repository_files(root):
        if source.suffix.casefold() != ".md":
            continue
        relative = source.relative_to(root).as_posix()
        try:
            text = source.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        for line_number, line in _outside_fences(text):
            for match in _INLINE_LINK.finditer(line):
                target = match.group("angle") or match.group("plain")
                lowered = target.casefold()
                if lowered.startswith(("https://", "http://", "mailto:")):
                    continue

                raw_path, separator, raw_fragment = target.partition("#")
                decoded_path = unquote(raw_path)
                fragment = unquote(raw_fragment) if separator else ""
                if _is_absolute_local(decoded_path):
                    findings.add(
                        Finding(
                            "MARKDOWN_ABSOLUTE",
                            relative,
                            f"Markdown link uses an absolute local path at line {line_number}",
                        )
                    )
                    continue

                candidate = source if not decoded_path else source.parent / decoded_path
                try:
                    resolved = candidate.resolve(strict=False)
                except OSError:
                    findings.add(
                        Finding(
                            "MARKDOWN_ESCAPE",
                            relative,
                            f"Markdown link cannot be contained in the repository at line {line_number}",
                        )
                    )
                    continue
                if not resolved.is_relative_to(root):
                    findings.add(
                        Finding(
                            "MARKDOWN_ESCAPE",
                            relative,
                            f"Markdown link escapes the repository at line {line_number}",
                        )
                    )
                    continue
                if not resolved.is_file():
                    findings.add(
                        Finding(
                            "MARKDOWN_MISSING",
                            relative,
                            f"Markdown link target does not exist at line {line_number}",
                        )
                    )
                    continue
                if fragment:
                    headings = heading_cache.setdefault(resolved, _headings(resolved))
                    if fragment.casefold() not in headings:
                        findings.add(
                            Finding(
                                "MARKDOWN_FRAGMENT",
                                relative,
                                f"Markdown heading fragment does not exist at line {line_number}",
                            )
                        )

    return sorted(findings, key=lambda finding: (finding.path, finding.code, finding.message))
