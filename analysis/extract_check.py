# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Compare the thesis cleaner with a first-statement extractor on the gold SQL.

Usage:
    python -I extract_check.py <Text-2-SQL checkout> <sql-under-compression checkout>

Thesis cleaner:   Text-2-SQL/scripts/clean_predictions.py, extract_sql_cleverly
First statement:  sql-under-compression/sqlbench/sqlclean.py, extract_sql
                  wrapped so that the EHRSQL abstention token 'null' survives.
Every gold query is fed in three forms: bare, inside a ```sql fence, and after
a one-line preamble. The 232 'null' items test whether abstention survives.
"""

import importlib.util
import json
import sys
from pathlib import Path


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    t2s, suc = Path(sys.argv[1]), Path(sys.argv[2])
    old = load("clean_predictions", t2s / "scripts" / "clean_predictions.py").extract_sql_cleverly
    first = load("sqlclean", suc / "sqlbench" / "sqlclean.py").extract_sql

    def new(text: str) -> str:
        if text.strip().strip("`").strip().lower() in ("null", "sql\nnull"):
            return "null"
        return first(text)

    ev = json.loads((t2s / "evaluation_data" / "annotated.json").read_text(encoding="utf-8"))
    gold = [x["query"] for x in ev if x["query"] != "null"]
    forms = {
        "bare": lambda g: g,
        "fenced": lambda g: "```sql\n" + g + "\n```",
        "preamble": lambda g: "Here is the query:\n" + g,
    }

    def same(a: str, b: str) -> bool:  # equal up to surrounding blanks and a final ';'
        return a.strip().rstrip(";").strip() == b.strip().rstrip(";").strip()

    res = {
        "n_answerable": len(gold),
        "n_null": len(ev) - len(gold),
        "gold_ending_with_semicolon": sum(g.strip().endswith(";") for g in gold),
    }
    for name, f in forms.items():
        res[f"thesis_cleaner_intact_{name}"] = sum(same(old(f(g)), g) for g in gold)
        res[f"first_statement_intact_{name}"] = sum(same(new(f(g)), g) for g in gold)
    res["thesis_cleaner_keeps_null"] = sum(old("null") == "null" for _ in range(1))
    res["first_statement_keeps_null"] = sum(new("null") == "null" for _ in range(1))
    res["thesis_cleaner_output_for_null"] = old("null")
    out = Path(__file__).with_name("extract_check_results.json")
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
