# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Unit tests mirroring scripts.classify_questions_difficulty."""

from __future__ import annotations

from scripts.classify_questions_difficulty import classify_difficulty


def test_classify_difficulty_tiers() -> None:
    assert classify_difficulty("null") == "Unanswerable"
    assert classify_difficulty(None) == "Unanswerable"
    assert classify_difficulty("SELECT subject_id FROM patients WHERE anchor_age > 50;") == "Easy"
    medium_sql = (
        "SELECT p.gender, COUNT(*) FROM patients p "
        "JOIN admissions a ON p.subject_id = a.subject_id "
        "GROUP BY p.gender HAVING COUNT(*) > 1;"
    )
    assert classify_difficulty(medium_sql) == "Medium"
    hard_sql = (
        "SELECT subject_id FROM ("
        "SELECT p.subject_id, DENSE_RANK() OVER (PARTITION BY p.gender ORDER BY a.admittime) AS rnk "
        "FROM patients p JOIN admissions a ON p.subject_id = a.subject_id "
        "JOIN labevents l ON a.hadm_id = l.hadm_id "
        "GROUP BY p.subject_id HAVING COUNT(*) > 2"
        ") WHERE rnk = 1;"
    )
    assert classify_difficulty(hard_sql) == "Hard"
