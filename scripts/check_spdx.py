# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Verify that every tracked Python source, test, script, and example carries the 2-line SPDX header."""

from __future__ import annotations

from pathlib import Path
import sys

COPYRIGHT_LINE = "# Copyright 2026 Zuhal Karadavut"
SPDX_LINE = "# SPDX-License-Identifier: Apache-2.0"
EXCLUDED_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "build",
        "dist",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
    }
)


def has_valid_header(path: Path) -> bool:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = 1 if lines and lines[0].startswith("#!") else 0
    return lines[start : start + 2] == [COPYRIGHT_LINE, SPDX_LINE]


def check_repo(root: Path) -> list[Path]:
    failures: list[Path] = []
    for py_file in sorted(root.rglob("*.py")):
        rel = py_file.relative_to(root)
        if any(part in EXCLUDED_PARTS or part.endswith(".egg-info") for part in rel.parts):
            continue
        if not has_valid_header(py_file):
            failures.append(rel)
    return failures


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    failures = check_repo(root)
    if failures:
        for rel in failures:
            sys.stderr.write(f"Missing 2-line SPDX header: {rel.as_posix()}\n")
        return 1
    sys.stdout.write("All Python files carry the 2-line Apache-2.0 SPDX header.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
