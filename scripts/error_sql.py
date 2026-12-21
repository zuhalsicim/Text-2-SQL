# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""SQL statement splitting, fenced-block cleaning, result-multiset comparison, and error report formatting."""

from __future__ import annotations

from collections import Counter
import re
import sqlite3
from typing import Any

FENCE_TAG_RE = re.compile(r"^[a-zA-Z0-9_-]+\s*\n", re.IGNORECASE)
SYNTAX_LEAF_CATEGORIES = (
    "syntax_hallucinated_column",
    "syntax_hallucinated_table",
    "syntax_malformed",
    "syntax_other",
)


def _advance_quoted(sql: str, pos: int, quote: str) -> int:
    """Return the index just past a quoted literal or identifier starting at ``pos``."""
    end_char = "]" if quote == "[" else quote
    length = len(sql)
    pos += 1
    while pos < length:
        if sql[pos] == end_char:
            if end_char != "]" and pos + 1 < length and sql[pos + 1] == end_char:
                pos += 2
                continue
            return pos + 1
        pos += 1
    return length


def _split_sql_statements(sql: str) -> list[str]:
    """Split SQL text on semicolons outside quotes and comments."""
    statements: list[str] = []
    start = 0
    pos = 0
    length = len(sql)
    has_code = False

    while pos < length:
        ch = sql[pos]
        if ch in ("'", '"', "`", "["):
            has_code = True
            pos = _advance_quoted(sql, pos, ch)
        elif ch == "-" and pos + 1 < length and sql[pos + 1] == "-":
            newline = sql.find("\n", pos + 2)
            pos = length if newline == -1 else newline + 1
        elif ch == "/" and pos + 1 < length and sql[pos + 1] == "*":
            close = sql.find("*/", pos + 2)
            if close == -1:
                has_code = True
                pos = length
            else:
                pos = close + 2
        elif ch == ";":
            chunk = sql[start:pos].strip()
            if chunk and has_code:
                statements.append(chunk)
            pos += 1
            start = pos
            has_code = False
        else:
            if not ch.isspace():
                has_code = True
            pos += 1

    tail = sql[start:].strip()
    if tail and has_code:
        statements.append(tail)
    return statements


def clean_fenced_sql(prediction: str) -> str:
    """Strip markdown code fences from raw predicted SQL text."""
    prediction = prediction.strip()
    if "```" in prediction:
        parts = prediction.split("```")
        for idx, raw_part in enumerate(parts):
            if idx % 2 == 1:
                cleaned = FENCE_TAG_RE.sub("", raw_part.lstrip()).strip()
                if cleaned.lower().startswith("sql "):
                    cleaned = cleaned[4:].strip()
                return cleaned
    return prediction


def classify_sqlite_error(exc: sqlite3.Error) -> tuple[str, str]:
    """Map a SQLite execution exception into disjoint leaf statistic and report bucket names."""
    error_str = str(exc).lower()
    if "no such column" in error_str:
        return "syntax_hallucinated_column", "syntax_error_hallucinated_column"
    if "no such table" in error_str:
        return "syntax_hallucinated_table", "syntax_error_hallucinated_table"
    if "syntax error" in error_str or "near" in error_str:
        return "syntax_malformed", "syntax_error_malformed"
    return "syntax_other", "syntax_error_other"


def compare_result_rows(
    pred_result: list[tuple[Any, ...]] | None,
    gt_result: list[tuple[Any, ...]] | None,
) -> bool:
    """Compare SQL result multisets, preserving row multiplicity while ignoring outer ordering."""
    if pred_result is None or gt_result is None:
        return False
    if len(pred_result) != len(gt_result):
        return False
    if pred_result == gt_result:
        return True
    try:
        return Counter(map(tuple, pred_result)) == Counter(map(tuple, gt_result))
    except (TypeError, ValueError):
        return False


def format_error_report(
    statistics: dict[str, int],
    errors_by_category: dict[str, list[dict[str, Any]]],
    syntax_errors: int,
) -> str:
    """Render the human-readable error breakdown table and sample failure listings."""
    report = [
        "=" * 80,
        "ERROR ANALYSIS REPORT - NL-to-SQL TRANSLATION",
        "=" * 80,
        "",
        "SUMMARY STATISTICS",
        "-" * 80,
    ]

    total = sum(statistics.values())
    for category in sorted(statistics.keys()):
        count = statistics[category]
        percentage = (count / total * 100) if total > 0 else 0.0
        report.append(f"{category:.<50} {count:>5} ({percentage:>5.1f}%)")

    report.extend(["", "-" * 80, "", "DETAILED ERROR BREAKDOWN", "-" * 80, ""])

    semantic_errors = statistics.get("semantic_error", 0)
    no_output = statistics.get("no_output", 0) + statistics.get("error_message", 0)
    correct = statistics.get("correct", 0)
    execution_errors = statistics.get("execution_error", 0) + statistics.get("query_too_long", 0)

    denom = max(total, 1)
    report.append(f"Correct predictions:            {correct:>5} ({correct / denom * 100:>5.1f}%)")
    report.append(
        f"Syntax errors:                  {syntax_errors:>5} ({syntax_errors / denom * 100:>5.1f}%)"
    )
    report.append(f"  - Hallucinated columns:       {statistics.get('syntax_hallucinated_column', 0):>5}")
    report.append(f"  - Hallucinated tables:        {statistics.get('syntax_hallucinated_table', 0):>5}")
    report.append(f"  - Malformed SQL:              {statistics.get('syntax_malformed', 0):>5}")
    report.append(f"  - Other syntax errors:        {statistics.get('syntax_other', 0):>5}")
    report.append(
        f"Semantic errors:                {semantic_errors:>5} ({semantic_errors / denom * 100:>5.1f}%)"
    )
    report.append(f"No output/Error messages:       {no_output:>5} ({no_output / denom * 100:>5.1f}%)")
    report.append(
        f"Execution errors:               {execution_errors:>5} ({execution_errors / denom * 100:>5.1f}%)"
    )
    report.append(f"  - Query too long:             {statistics.get('query_too_long', 0):>5}")
    report.extend(["", "EXAMPLE ERRORS BY CATEGORY", "-" * 80, ""])

    for category in sorted(errors_by_category.keys()):
        errors = errors_by_category[category]
        if errors:
            report.append(f"\n{category.upper()} ({len(errors)} examples)")
            report.append("-" * 80)

            for idx, error in enumerate(errors[:3]):
                report.append(f"\nExample {idx + 1}:")
                report.append(f"  ID: {error['query_id']}")
                report.append(f"  Question: {error['question'][:100]}...")
                report.append(f"  Prediction: {error['prediction']}")
                report.append(f"  Ground Truth: {error['ground_truth']}")

            if len(errors) > 3:
                report.append(f"\n... and {len(errors) - 3} more examples of this error type")

    return "\n".join(report)
