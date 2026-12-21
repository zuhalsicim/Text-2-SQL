# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Unit tests mirroring scripts.clean_predictions."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.clean_predictions import extract_sql_cleverly


def test_extract_sql_cleverly_handles_fences_cot_and_ctes() -> None:
    fenced = "Here is the query:\n```sqlite3\nSELECT subject_id FROM patients;\n```"
    assert extract_sql_cleverly(fenced) == "SELECT subject_id FROM patients;"

    cot = (
        "Step 1: We should SELECT from patients.\n"
        "### SQL:\n"
        "SELECT COUNT(DISTINCT subject_id) FROM patients WHERE anchor_age > 65;"
    )
    assert (
        extract_sql_cleverly(cot) == "SELECT COUNT(DISTINCT subject_id) FROM patients WHERE anchor_age > 65;"
    )

    cte_after_cot = (
        "Step 1: consider SELECT hadm_id FROM admissions.\n"
        "### SQL:\n"
        "WITH recent AS (SELECT subject_id FROM admissions) SELECT subject_id FROM recent;"
    )
    assert (
        extract_sql_cleverly(cte_after_cot)
        == "WITH recent AS (SELECT subject_id FROM admissions) SELECT subject_id FROM recent;"
    )

    prose_with = "The query with a join is: SELECT p.subject_id FROM patients p JOIN admissions a ON p.subject_id = a.subject_id"
    assert (
        extract_sql_cleverly(prose_with)
        == "SELECT p.subject_id FROM patients p JOIN admissions a ON p.subject_id = a.subject_id"
    )

    assert extract_sql_cleverly("I cannot answer this clinical question.") == ""


def test_extract_sql_cleverly_preserves_nested_subqueries_and_set_operations() -> None:
    nested = "SELECT subject_id FROM patients WHERE subject_id IN (SELECT subject_id FROM admissions);"
    assert extract_sql_cleverly(nested) == nested
    assert extract_sql_cleverly(f"Here is the query:\n```sql\n{nested}\n```") == nested
    assert (
        extract_sql_cleverly(f"Step 1: We don't want to SELECT every column.\n### SQL:\n{nested}") == nested
    )

    union_sql = "SELECT a FROM t1 UNION SELECT b FROM t2"
    assert extract_sql_cleverly(union_sql) == union_sql
    assert extract_sql_cleverly(f"```sql\n{union_sql}\n```") == union_sql

    set_ops = (
        "Step 1: SELECT from each table.\n"
        "### SQL:\n"
        "SELECT a FROM t1 UNION ALL SELECT b FROM t2 INTERSECT SELECT c FROM t3 EXCEPT SELECT d FROM t4;"
    )
    assert (
        extract_sql_cleverly(set_ops)
        == "SELECT a FROM t1 UNION ALL SELECT b FROM t2 INTERSECT SELECT c FROM t3 EXCEPT SELECT d FROM t4;"
    )

    multi_cte_union = (
        "Step 1: SELECT draft.\n"
        "### SQL:\n"
        "WITH a AS (SELECT id FROM t1), b AS (SELECT id FROM t2 WHERE id IN (SELECT id FROM t3)) "
        "SELECT id FROM a UNION SELECT id FROM b;"
    )
    assert (
        extract_sql_cleverly(multi_cte_union)
        == "WITH a AS (SELECT id FROM t1), b AS (SELECT id FROM t2 WHERE id IN (SELECT id FROM t3)) "
        "SELECT id FROM a UNION SELECT id FROM b;"
    )

    quoted_select = "SELECT subject_id FROM patients WHERE note = 'SELECT (1)' AND subject_id IN (SELECT subject_id FROM admissions);"
    assert extract_sql_cleverly(quoted_select) == quoted_select

    compact_cte = "WITH a AS(SELECT 1) SELECT * FROM a;"
    assert extract_sql_cleverly(compact_cte) == compact_cte

    multiline_quoted = "SELECT '(\n' AS note;\nSELECT subject_id FROM patients;"
    assert extract_sql_cleverly(multiline_quoted) == "SELECT subject_id FROM patients;"

    adjacent_keyword = "SELECT 'SELECT'AS note;"
    assert extract_sql_cleverly(adjacent_keyword) == adjacent_keyword


def test_extract_sql_cleverly_keeps_all_annotated_reference_queries_intact() -> None:
    annotated_path = Path(__file__).resolve().parents[1] / "evaluation_data" / "annotated.json"
    rows = json.loads(annotated_path.read_text(encoding="utf-8"))
    answerable = [row for row in rows if row.get("query") and str(row["query"]).lower() != "null"]
    assert len(answerable) == 931
    for row in answerable:
        expected = row["query"].strip()
        assert extract_sql_cleverly(expected) == expected
        assert extract_sql_cleverly(f"```sql\n{expected}\n```") == expected
