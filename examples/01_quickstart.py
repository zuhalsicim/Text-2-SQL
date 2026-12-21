# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Quickstart: SQL extraction from CoT output, schema pruning, difficulty classification, and disjoint error audit."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile

from scripts.benchmarks.rag_components_with_schema_pruning import get_pruned_schema
from scripts.classify_questions_difficulty import classify_difficulty
from scripts.clean_predictions import extract_sql_cleverly
from scripts.error_analysis import ErrorAnalyzer

CLINICAL_SCHEMA = """CREATE TABLE patients (
    subject_id INT PRIMARY KEY,
    gender TEXT,
    anchor_age INT
);

CREATE TABLE admissions (
    hadm_id INT PRIMARY KEY,
    subject_id INT,
    admittime TEXT,
    FOREIGN KEY (subject_id) REFERENCES patients(subject_id)
);

CREATE TABLE labevents (
    labevent_id INT PRIMARY KEY,
    hadm_id INT,
    valuenum REAL,
    FOREIGN KEY (hadm_id) REFERENCES admissions(hadm_id)
);
"""


def main() -> None:
    cot_output = (
        "### Step 1 - Relevant tables:\npatients, admissions\n"
        "### SQL:\n"
        "SELECT COUNT(DISTINCT p.subject_id) FROM patients p "
        "JOIN admissions a ON p.subject_id = a.subject_id WHERE p.anchor_age >= 65;"
    )
    sql = extract_sql_cleverly(cot_output)
    difficulty = classify_difficulty(sql)
    pruned = get_pruned_schema(CLINICAL_SCHEMA, "Show patients and admissions above age 65")

    assert sql.startswith("SELECT COUNT(DISTINCT p.subject_id)")
    assert difficulty in {"Easy", "Medium", "Hard"}
    assert "CREATE TABLE patients" in pruned and "CREATE TABLE labevents" not in pruned

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db_path = tmp_dir / "mini_mimic.sqlite"
        conn = sqlite3.connect(db_path)
        conn.executescript(CLINICAL_SCHEMA)
        conn.execute("INSERT INTO patients VALUES (1, 'F', 72), (2, 'M', 48);")
        conn.execute("INSERT INTO admissions VALUES (100, 1, '2150-05-01');")
        conn.commit()
        conn.close()

        gt_path = tmp_dir / "gt.json"
        gt_path.write_text(
            json.dumps(
                [
                    {"id": "q1", "question": "Older admitted patients?", "query": sql},
                    {"id": "q2", "question": "All genders?", "query": "SELECT gender FROM patients;"},
                    {"id": "q3", "question": "Bad column?", "query": "SELECT subject_id FROM patients;"},
                ]
            ),
            encoding="utf-8",
        )
        pred_path = tmp_dir / "pred.json"
        pred_path.write_text(
            json.dumps(
                {
                    "q1": sql,
                    "q2": "SELECT gender FROM patients WHERE anchor_age > 80;",
                    "q3": "SELECT missing_col FROM patients;",
                }
            ),
            encoding="utf-8",
        )

        analyzer = ErrorAnalyzer(str(db_path), str(gt_path), str(pred_path))
        analyzer.load_data()
        analyzer.analyze()
        analyzer.close()

        assert analyzer.statistics["correct"] == 1
        assert analyzer.statistics["semantic_error"] == 1
        assert analyzer.statistics["syntax_hallucinated_column"] == 1

    print(f"Extracted SQL ({difficulty}): {sql}")
    print(f"Disjoint categories: {dict(analyzer.statistics)}")


if __name__ == "__main__":
    main()
