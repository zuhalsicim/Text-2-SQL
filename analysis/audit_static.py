# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Static checks on the thesis repository (github.com/zuhalsicim/Text-2-SQL).

Needs only the Python standard library and a local checkout of the repository.
No model, no GPU and no MIMIC-IV data rows are needed: SQL statements are only
compiled (SQLite EXPLAIN) against the empty schema in evaluation_data/mimic_iv.sql.

Usage:
    python -I audit_static.py <path-to-Text-2-SQL-checkout> [out.json]

What it computes:
  A. Benchmark composition (answerable / unanswerable items).
  B. Train-test overlap, recomputed with the thesis's own normalisation
     (scripts/check_data_leakage.py: normalize_sql_simple) and, additionally,
     with the EHRSQL "template" field that both files carry.
  C. Nesting of the gold SQL (number of SELECT keywords per query).
  D. What the thesis's prediction cleaner (scripts/clean_predictions.py,
     extract_sql_cleverly) does to a correct answer that arrives without a
     ```sql fence: we feed it every answerable gold query and compile the result.
  E. Whether the five hand-written few-shot examples compile against the schema.
"""

import importlib.util
import json
import re
import sqlite3
import sys
import types
from pathlib import Path


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VITALS = {  # EHRSQL 2024 scoring_program/postprocessing.py, PRECOMPUTED_DICT
    "temperature": (35.5, 38.1),
    "sao2": (95.0, 100.0),
    "heart_rate": (60.0, 100.0),
    "respiration": (12.0, 18.0),
    "systolic_bp": (90.0, 120.0),
    "diastolic_bp": (60.0, 90.0),
    "mean_bp": (60.0, 110.0),
}


def fill_placeholders(sql: str) -> str:
    def rep(m):
        name, side = m.group(1), m.group(2)
        lo, hi = VITALS[name]
        return str(lo if side == "lower" else hi)

    return re.sub(r"\b(" + "|".join(VITALS) + r")_(lower|upper)\b", rep, sql)


def compiles(conn, sql: str):
    try:
        conn.execute("EXPLAIN " + sql)
        return True, ""
    except sqlite3.Error as e:
        return False, str(e)


def n_select(sql: str) -> int:
    return len(re.findall(r"(?i)\bselect\b", sql))


def main():
    repo = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).with_name("audit_results.json")

    # check_data_leakage.py imports jsonlines at module level; it is only used for
    # reading, which we do ourselves, so a stub is enough.
    sys.modules.setdefault("jsonlines", types.ModuleType("jsonlines"))
    leak = load_module("check_data_leakage", repo / "scripts" / "check_data_leakage.py")
    clean = load_module("clean_predictions", repo / "scripts" / "clean_predictions.py")

    ev = json.loads((repo / "evaluation_data" / "annotated.json").read_text(encoding="utf-8"))
    tr = json.loads((repo / "train_data" / "annotated.json").read_text(encoding="utf-8"))
    ft = [
        json.loads(line)
        for line in (repo / "train_data" / "finetune_data.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    fewshot = json.loads((repo / "evaluation_data" / "few_shot_examples.json").read_text(encoding="utf-8"))

    res = {}

    # A. composition
    ans = [x for x in ev if x["query"] != "null"]
    res["A_eval_items"] = len(ev)
    res["A_eval_answerable"] = len(ans)
    res["A_eval_unanswerable"] = len(ev) - len(ans)
    res["A_train_annotated_items"] = len(tr)
    res["A_train_annotated_null"] = sum(1 for x in tr if x["query"] == "null")
    res["A_finetune_pairs"] = len(ft)
    res["A_share_answerable"] = round(len(ans) / len(ev), 6)

    # B. overlap with the thesis normalisation (template-level: literals replaced)
    ft_sql_norm = {leak.normalize_sql_simple(leak.get_sql(d)) for d in ft}
    ev_hits = [x for x in ev if leak.normalize_sql_simple(x["query"]) in ft_sql_norm]
    res["B_exact_normsql_dup_items"] = len(ev_hits)
    res["B_exact_normsql_dup_pct_of_all"] = round(100 * len(ev_hits) / len(ev), 2)
    res["B_exact_normsql_dup_pct_of_answerable"] = round(100 * len(ev_hits) / len(ans), 2)
    ft_q_norm = {leak.normalize_text(leak.get_question(d)) for d in ft}
    res["B_exact_question_dup_items"] = sum(1 for x in ev if leak.normalize_text(x["question"]) in ft_q_norm)
    # template field (EHRSQL question templates)
    tr_tpl_ans = {x["template"] for x in tr if x["query"] != "null"}
    tr_tpl_all = {x["template"] for x in tr}
    res["B_eval_distinct_templates"] = len({x["template"] for x in ev})
    res["B_answerable_items_template_seen_in_train"] = sum(1 for x in ans if x["template"] in tr_tpl_ans)
    res["B_answerable_items_template_seen_pct"] = round(
        100 * res["B_answerable_items_template_seen_in_train"] / len(ans), 2
    )
    res["B_all_items_template_seen_in_train"] = sum(1 for x in ev if x["template"] in tr_tpl_all)

    # C. nesting of the gold SQL
    sel = [n_select(x["query"]) for x in ans]
    res["C_answerable_single_select"] = sum(1 for k in sel if k == 1)
    res["C_answerable_nested_2plus_select"] = sum(1 for k in sel if k >= 2)
    res["C_answerable_nested_pct"] = round(100 * res["C_answerable_nested_2plus_select"] / len(ans), 2)
    res["C_max_select_per_query"] = max(sel)
    res["C_answerable_current_time"] = sum(
        1 for x in ans if re.search(r"(?i)current_time|\bnow\b", x["query"])
    )
    res["C_answerable_current_time_pct"] = round(100 * res["C_answerable_current_time"] / len(ans), 2)
    res["C_schema_tables"] = len(
        re.findall(
            r"(?i)CREATE TABLE", (repo / "evaluation_data" / "mimic_iv.sql").read_text(encoding="utf-8")
        )
    )
    ft_sql = [leak.get_sql(d) for d in ft]
    res["C_finetune_targets_nested"] = sum(1 for s in ft_sql if n_select(s) >= 2)
    res["C_finetune_targets_nested_pct"] = round(100 * res["C_finetune_targets_nested"] / len(ft_sql), 2)
    res["C_finetune_targets_fenced"] = sum(1 for s in ft_sql if "```" in s)
    tr_ans = [x["query"] for x in tr if x["query"] != "null"]
    res["C_train_pool_nested_pct"] = round(100 * sum(1 for s in tr_ans if n_select(s) >= 2) / len(tr_ans), 2)

    # D. cleaner applied to unfenced gold SQL, compiled against the empty schema
    conn = sqlite3.connect(":memory:")
    conn.executescript((repo / "evaluation_data" / "mimic_iv.sql").read_text(encoding="utf-8"))
    gold_ok = changed = changed_compile_fail = unchanged_ok = 0
    fenced_unchanged = 0
    fail_kinds = {}
    examples = []
    for x in ans:
        g = fill_placeholders(x["query"])
        ok, _ = compiles(conn, g)
        gold_ok += ok
        c = clean.extract_sql_cleverly(g)
        if clean.extract_sql_cleverly("```sql\n" + g + "\n```") == g.strip():
            fenced_unchanged += 1
        if c.strip() != g.strip():
            changed += 1
            ok2, err = compiles(conn, c)
            if not ok2:
                changed_compile_fail += 1
                key = (
                    "syntax error"
                    if "syntax error" in err
                    else ("no such column" if "no such column" in err else err.split(":")[0])
                )
                fail_kinds[key] = fail_kinds.get(key, 0) + 1
            if len(examples) < 2:
                examples.append({"id": x["id"], "gold": x["query"], "after_cleaner": c})
        elif ok:
            unchanged_ok += 1
    res["D_gold_answerable_compile_ok"] = gold_ok
    res["D_cleaner_changes_unfenced_gold"] = changed
    res["D_cleaner_changes_pct_of_answerable"] = round(100 * changed / len(ans), 2)
    res["D_changed_and_no_longer_compiles"] = changed_compile_fail
    res["D_changed_failure_kinds"] = fail_kinds
    res["D_unchanged_and_compiles"] = unchanged_ok
    res["D_fenced_gold_kept_intact"] = fenced_unchanged
    res["D_upper_bound_recall_exec_if_all_unfenced_gold_pct"] = round(100 * unchanged_ok / len(ans), 2)
    res["D_examples"] = examples

    # E. few-shot examples file
    res["E_fewshot_examples"] = []
    for x in fewshot:
        ok, err = compiles(conn, x["query"])
        res["E_fewshot_examples"].append({"query": x["query"], "compiles": ok, "error": err})
    res["E_fewshot_examples_compile_ok"] = sum(1 for x in res["E_fewshot_examples"] if x["compiles"])

    out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps({k: v for k, v in res.items() if k not in ("D_examples", "E_fewshot_examples")}, indent=2)
    )


if __name__ == "__main__":
    main()
