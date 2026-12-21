# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Execute runnable examples and scripts/check_spdx.py inside pytest."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_examples_and_spdx_checker_succeed() -> None:
    scripts = [ROOT / "scripts" / "check_spdx.py", *sorted((ROOT / "examples").glob("*.py"))]
    assert len(scripts) >= 3
    for script in scripts:
        proc = subprocess.run(
            [sys.executable, str(script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{script.name} failed:\n{proc.stderr}\n{proc.stdout}"
