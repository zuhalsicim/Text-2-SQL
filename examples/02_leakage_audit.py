# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Train-to-test SQL template and AST overlap check for clinical fine-tuning splits."""

from __future__ import annotations

from scripts.check_data_leakage import canonicalize_sql_ast, normalize_sql_simple, normalize_text


def main() -> None:
    train_q = "What was the last creatinine value of patient 10004235 during 2150-03-12?"
    eval_q = "What was the last creatinine value of patient 10019003 during 2154-11-08?"

    train_sql = (
        "SELECT valuenum FROM labevents WHERE subject_id = 10004235 AND charttime >= '2150-03-12 00:00:00'"
    )
    eval_sql = (
        "SELECT valuenum FROM labevents WHERE subject_id = 10019003 AND charttime >= '2154-11-08 00:00:00'"
    )

    exact_text_match = normalize_text(train_q) == normalize_text(eval_q)
    template_sql_match = normalize_sql_simple(train_sql) == normalize_sql_simple(eval_sql)
    train_ast = canonicalize_sql_ast(train_sql)
    eval_ast = canonicalize_sql_ast(eval_sql)

    assert exact_text_match is False
    assert template_sql_match is True
    assert train_ast is not None and eval_ast is not None

    print(f"Exact normalized question match: {exact_text_match}")
    print(f"Normalized SQL template match:   {template_sql_match}")
    print(f"Normalized template:             {normalize_sql_simple(eval_sql)}")


if __name__ == "__main__":
    main()
