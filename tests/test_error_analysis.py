# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Unit tests mirroring scripts.error_analysis, scripts.error_sql, and scripts.error_batch."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from scripts.error_analysis import ErrorAnalyzer, analyze_all_results, discover_prediction_files
from tests.conftest import SAMPLE_SCHEMA


def test_error_analyzer_counts_disjoint_syntax_leaves(tmp_path: Path) -> None:
    db_path = tmp_path / "mini.sqlite"
    conn = sqlite3.connect(db_path)
    conn.executescript(SAMPLE_SCHEMA)
    conn.execute("INSERT INTO patients VALUES (1, 'F', 70), (2, 'M', 45);")
    conn.execute("INSERT INTO admissions VALUES (10, 1, '2150-01-01');")
    conn.commit()
    conn.close()

    gt_path = tmp_path / "gt.json"
    gt_items = [
        {"id": "q1", "question": "How many patients?", "query": "SELECT COUNT(*) FROM patients;"},
        {
            "id": "q2",
            "question": "Female patients?",
            "query": "SELECT subject_id FROM patients WHERE gender = 'F';",
        },
        {"id": "q3", "question": "Ages?", "query": "SELECT anchor_age FROM patients;"},
        {"id": "q4", "question": "Admissions?", "query": "SELECT hadm_id FROM admissions;"},
        {"id": "q5", "question": "All ids?", "query": "SELECT subject_id FROM patients;"},
        {"id": "q6", "question": "Empty?", "query": "SELECT subject_id FROM patients;"},
        {"id": "q_null", "question": "Unanswerable?", "query": "null"},
    ]
    gt_path.write_text(json.dumps(gt_items), encoding="utf-8")

    pred_path = tmp_path / "pred.json"
    predictions = {
        "q1": "```sql\nSELECT COUNT(*) FROM patients;\n```",
        "q2": "SELECT subject_id FROM patients WHERE gender = 'M';",
        "q3": "SELECT nonexistent_col FROM patients;",
        "q4": "SELECT hadm_id FROM nonexistent_table;",
        "q5": "SELECT FROM WHERE (",
        "q6": "   ",
        "q_null": "SELECT 1;",
    }
    pred_path.write_text(json.dumps(predictions), encoding="utf-8")

    analyzer = ErrorAnalyzer(str(db_path), str(gt_path), str(pred_path))
    analyzer.output_dir = str(tmp_path / "out")
    analyzer.load_data()
    analyzer.analyze()
    report = analyzer.generate_report()
    analyzer.close()

    assert sum(analyzer.statistics.values()) == 6
    assert analyzer.statistics["correct"] == 1
    assert analyzer.statistics["semantic_error"] == 1
    assert analyzer.statistics["syntax_hallucinated_column"] == 1
    assert analyzer.statistics["syntax_hallucinated_table"] == 1
    assert analyzer.statistics["syntax_malformed"] == 1
    assert analyzer.statistics["no_output"] == 1
    assert "syntax_error" not in analyzer.statistics
    assert analyzer.syntax_error_total() == 3
    assert "Syntax errors:                      3 ( 50.0%)" in report


def test_ground_truth_failure_is_execution_error(tmp_path: Path) -> None:
    db_path = tmp_path / "mini.sqlite"
    conn = sqlite3.connect(db_path)
    conn.executescript(SAMPLE_SCHEMA)
    conn.commit()
    conn.close()

    gt_path = tmp_path / "gt.json"
    gt_path.write_text(
        json.dumps(
            [
                {"id": "q1", "question": "Broken?", "query": "SELECT missing FROM patients;"},
                {"id": "q2", "question": "Ids?", "query": "SELECT subject_id FROM patients;"},
                {
                    "id": "q3",
                    "question": "Gold prefix?",
                    "query": "SELECT missing FROM patients; SELECT subject_id FROM patients;",
                },
            ]
        ),
        encoding="utf-8",
    )
    pred_path = tmp_path / "pred.json"
    pred_path.write_text(
        json.dumps(
            {
                "q1": "SELECT subject_id FROM patients;",
                "q2": "SELECT missing FROM patients; SELECT subject_id FROM patients;",
                "q3": "SELECT subject_id FROM patients;",
            }
        ),
        encoding="utf-8",
    )

    analyzer = ErrorAnalyzer(str(db_path), str(gt_path), str(pred_path))
    analyzer.load_data()
    analyzer.analyze()
    analyzer.close()
    assert analyzer.statistics["execution_error"] == 3
    assert analyzer.statistics["correct"] == 0
    assert "syntax_hallucinated_column" not in analyzer.statistics


def test_prefix_sql_splitting_lazy_errors_surrogates_and_transactions(tmp_path: Path) -> None:
    db_path = tmp_path / "mini.sqlite"
    conn = sqlite3.connect(db_path)
    conn.executescript(SAMPLE_SCHEMA)
    conn.commit()
    conn.close()

    overflow_prefix = (
        "WITH vals(x) AS (VALUES (1), (-9223372036854775808)) SELECT abs(x) FROM vals; SELECT 1;"
    )
    gt_path = tmp_path / "gt.json"
    gt_path.write_text(
        json.dumps(
            [
                {"id": "q_quoted", "question": "Quoted semi", "query": "SELECT 1;"},
                {"id": "q_comment", "question": "Comment semi", "query": "SELECT 1;"},
                {"id": "q_overflow", "question": "Lazy overflow", "query": "SELECT 1;"},
                {"id": "q_gold_overflow", "question": "Gold lazy overflow", "query": overflow_prefix},
                {"id": "q_surrogate", "question": "Lone surrogate", "query": "SELECT 1;"},
                {"id": "q_tx_fail", "question": "Failed txn", "query": "SELECT 1;"},
                {"id": "q_tx_next", "question": "Next txn", "query": "SELECT 1;"},
            ]
        ),
        encoding="utf-8",
    )
    pred_path = tmp_path / "pred.json"
    pred_path.write_text(
        json.dumps(
            {
                "q_quoted": "SELECT 'a;b', 'it''s;ok', \"c;d\"; SELECT 1;",
                "q_comment": "SELECT 1 -- semi;here\n; SELECT /* block;semi */ 1; -- trailing",
                "q_overflow": overflow_prefix,
                "q_gold_overflow": "SELECT 1;",
                "q_surrogate": "SELECT '\ud800'; SELECT 1;",
                "q_tx_fail": "BEGIN; SELECT missing FROM patients; ROLLBACK; SELECT 1;",
                "q_tx_next": "BEGIN; SELECT 1; ROLLBACK; SELECT 1;",
            }
        ),
        encoding="utf-8",
    )

    analyzer = ErrorAnalyzer(str(db_path), str(gt_path), str(pred_path))
    analyzer.load_data()
    analyzer.analyze()
    analyzer.close()

    assert analyzer.statistics["correct"] == 3
    assert analyzer.statistics["execution_error"] == 4
    assert sum(analyzer.statistics.values()) == 7


def test_duplicate_counts_and_batch_discovery_prefer_cleaned(tmp_path: Path) -> None:
    analyzer = ErrorAnalyzer.__new__(ErrorAnalyzer)
    assert analyzer._compare_results([(1,), (1,), (2,)], [(1,), (2,), (2,)]) is False
    assert analyzer._compare_results([(2,), (1,)], [(1,), (2,)]) is True

    db_path = tmp_path / "batch.sqlite"
    conn = sqlite3.connect(db_path)
    conn.executescript(SAMPLE_SCHEMA)
    conn.execute("INSERT INTO patients VALUES (1, 'F', 70);")
    conn.commit()
    conn.close()

    gt_path = tmp_path / "gt.json"
    gt_path.write_text(
        json.dumps([{"id": "q1", "question": "Count", "query": "SELECT COUNT(*) FROM patients;"}]),
        encoding="utf-8",
    )

    run_dir = tmp_path / "runs" / "m1"
    run_dir.mkdir(parents=True)
    (run_dir / "prediction_base.json").write_text(json.dumps({"q1": "BAD SQL"}), encoding="utf-8")
    (run_dir / "prediction_base_cleaned.json").write_text(
        json.dumps({"q1": "SELECT COUNT(*) FROM patients;"}), encoding="utf-8"
    )

    found = discover_prediction_files(str(tmp_path / "runs"))
    assert len(found) == 1 and found[0].endswith("prediction_base_cleaned.json")

    analyze_all_results(str(db_path), str(gt_path), str(tmp_path / "runs"), save_local=True)
    summary = json.loads((tmp_path / "runs" / "batch_analysis_summary.json").read_text(encoding="utf-8"))
    assert len(summary) == 1 and summary[0]["correct"] == 1
