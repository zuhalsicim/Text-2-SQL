# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Unit tests mirroring scripts.validate_ground_truth."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from scripts.validate_ground_truth import validate_ground_truth_queries


def test_validate_ground_truth_queries_executes_readonly(tmp_path: Path) -> None:
    db_path = tmp_path / "gt.sqlite"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE patients (subject_id INT PRIMARY KEY);")
    conn.execute("INSERT INTO patients VALUES (1);")
    conn.commit()
    conn.close()

    gt_path = tmp_path / "annotated.json"
    gt_path.write_text(
        json.dumps(
            [
                {"id": "1", "question": "Count", "query": "SELECT COUNT(*) FROM patients;"},
                {"id": "2", "question": "Bad", "query": "SELECT missing FROM patients;"},
                {"id": "3", "question": "Null", "query": "null"},
            ]
        ),
        encoding="utf-8",
    )

    summary = validate_ground_truth_queries(db_path, gt_path)
    assert summary["total"] == 2
    assert summary["successful"] == 1
    failed = summary["failed"]
    assert isinstance(failed, list) and len(failed) == 1
