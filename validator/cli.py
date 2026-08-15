from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from .repository import validate_repository


def main(argv: Sequence[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Validate the Agentic Folders kit.")
    parser.add_argument("root", nargs="?", default=str(default_root))
    arguments = parser.parse_args(argv)
    root = Path(arguments.root)
    if not root.is_dir():
        print(
            "VALIDATOR_ROOT .: validation root must be an existing directory",
            file=sys.stderr,
        )
        return 2

    findings = sorted(
        validate_repository(root),
        key=lambda finding: (finding.path, finding.code, finding.message),
    )
    if findings:
        for finding in findings:
            print(finding.render(), file=sys.stderr)
        return 1

    print("Agentic Folders validation passed.")
    return 0
