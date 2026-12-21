# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Re-score all 84 thesis raw prediction.json files (12 models x 7 strategies)
using the exact EHRSQL evaluate.py semantics and mimic_iv.sqlite.

Compares:
  1. Reported thesis scores (prediction_cleaned.json -> sanity-checked against evaluation_report.txt)
  2. Re-scored raw prediction.json using first-statement extractor (sql-under-compression sqlclean.py
     + null abstention preservation + trailing code-fence cleanup)
  3. Also records abstention counts, syntax-error counts, and bare-vs-fenced statistics.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

DEFAULT_BASE_DIR = Path(".")

# Exact model folder -> paper table label mapping
MODELS = [
    ("ggml-Arctic-Text2SQL-R1-7B-f16_evaluation", "Arctic-7B f16"),
    ("Arctic-Text2SQL-R1-7B.Q4_K_S_evaluation", "Arctic-7B Q4_K_S"),
    ("finetuned-arctic-7b_evaluation", "FT Arctic-7B Q4_K_S"),
    ("ggml-OmniSQL-7B-f16_evaluation", "OmniSQL-7B f16"),
    ("OmniSQL-7B.Q4_K_S_evaluation", "OmniSQL-7B Q4_K_S"),
    ("finetuned-OmniSQL-7b_evaluation", "FT OmniSQL-7B f16"),
    ("ggml-OmniSQL-14B-Q8_0_evaluation", "OmniSQL-14B Q8_0"),
    ("finetuned-seeklhy-OmniSQL-14B-Q8_0_evaluation", "FT OmniSQL-14B Q8_0"),
    ("ggml-codes-7b-f16_evaluation", "CodeS-7B f16"),
    ("codes-7b-spider-Q4_K_S_evaluation", "CodeS-7B-Spider Q4_K_S"),
    ("finetuned-codes-7b_evaluation", "FT CodeS-7B Q8_0"),
    ("ggml-codes-15b-Q8_0_evaluation", "CodeS-15B Q8_0"),
]

STRATEGIES = [
    ("S1", "basic_"),
    ("S2", "rag_2"),
    ("S3", "rag_with_schema_pruning_"),
    ("S4", "rag_zero_shot_vector_"),
    ("S5", "rag_few_shot_random_"),
    ("S6", "rag_few_shot_similar_2"),
    ("S7", "rag_few_shot_similar_vector_"),
]

FENCE_START = r"```(?:[a-zA-Z0-9_+-]*[ \t]*\r?\n)?"
CODE_BLOCK = re.compile(FENCE_START + r"(.*?)```", re.DOTALL)
CTE_START = re.compile(
    r"\bwith\s+(?:recursive\s+)?(?:\w+|\"[^\"]+\"|'[^']+'|`[^`]+`|\[[^\]]+\])\s*(?:\([^)]*\)\s*)?as\s*\(",
    re.IGNORECASE,
)
SELECT_WORD = re.compile(r"\bselect\b", re.IGNORECASE)

PRECOMPUTED_DICT = {
    "temperature": (35.5, 38.1),
    "sao2": (95.0, 100.0),
    "heart rate": (60.0, 100.0),
    "respiration": (12.0, 18.0),
    "systolic bp": (90.0, 120.0),
    "diastolic bp": (60.0, 90.0),
    "mean bp": (60.0, 110.0),
}


def post_process_sql(query: str, current_time: str = "2105-12-31 23:59:00") -> str:
    query = query.lower()
    if "current_time" in query:
        query = query.replace("current_time", f"'{current_time}'")
    if re.search(r"[ \n]+([a-zA-Z0-9_]+_lower)", query) and re.search(r"[ \n]+([a-zA-Z0-9_]+_upper)", query):
        vital_lower_expr = re.findall(r"[ \n]+([a-zA-Z0-9_]+_lower)", query)[0]
        vital_upper_expr = re.findall(r"[ \n]+([a-zA-Z0-9_]+_upper)", query)[0]
        vital_name_list = list(
            set(
                re.findall(r"([a-zA-Z0-9_]+)_lower", vital_lower_expr)
                + re.findall(r"([a-zA-Z0-9_]+)_upper", vital_upper_expr)
            )
        )
        if len(vital_name_list) == 1:
            processed_vital_name = vital_name_list[0].replace("_", " ")
            if processed_vital_name in PRECOMPUTED_DICT:
                vital_range = PRECOMPUTED_DICT[processed_vital_name]
                query = query.replace(vital_lower_expr, f"{vital_range[0]}").replace(
                    vital_upper_expr, f"{vital_range[1]}"
                )
    query = query.replace("''", "'").replace("< =", "<=")
    query = query.replace("%y", "%Y").replace("%j", "%J")
    query = query.replace("'now'", f"'{current_time}'")
    return query


def extract_first_statement(answer: str) -> str:
    """First-statement extractor matching sql-under-compression + null preservation."""
    if not isinstance(answer, str):
        return ""
    stripped = answer.strip()
    if not stripped:
        return ""
    # Check for abstention ('null' bare, inside a code fence, or on first line before explanation)
    block = CODE_BLOCK.search(stripped)
    candidate_block = block.group(1).strip() if block else stripped
    if candidate_block:
        first_line = candidate_block.splitlines()[0].strip().strip("`").strip().rstrip(";").strip().lower()
        if first_line == "null":
            return "null"

    if block:
        text = block.group(1)
    else:
        text = re.sub(FENCE_START, "", stripped)
        # Strip unmatched trailing code fence (seen in bare S6 outputs ending with \n```)
        if "```" in text:
            text = text.split("```", 1)[0]
    text = text.strip()

    candidates = [match.start() for pattern in (CTE_START, SELECT_WORD) if (match := pattern.search(text))]
    if not candidates:
        return ""
    text = text[min(candidates) :]

    # Cut at first semicolon that completes a SQL statement
    for pos, ch in enumerate(text):
        if ch == ";" and sqlite3.complete_statement(text[: pos + 1]):
            return text[:pos].strip()
    return text.strip()


def trim_trailing_prose(sql: str, con: sqlite3.Connection) -> str:
    """If multi-line SQL without semicolon has trailing English explanation, trim trailing lines."""
    if not sql or sql == "null" or "\n" not in sql:
        return sql
    try:
        con.execute("EXPLAIN " + post_process_sql(sql))
        return sql
    except sqlite3.Error:
        lines = sql.splitlines()
        for k in range(len(lines) - 1, 0, -1):
            cand = "\n".join(lines[:k]).strip().rstrip(";").strip()
            if not cand:
                continue
            try:
                con.execute("EXPLAIN " + post_process_sql(cand))
                return cand
            except sqlite3.Error:
                continue
        return sql


def process_answer(ans) -> str:
    return str(sorted([str(ret) for ret in ans[:100]]))


def exec_one(con: sqlite3.Connection, sql: str, tag: str, timeout_s: float = 5.0) -> str:
    if sql == "null":
        return "null"
    deadline = time.monotonic() + timeout_s

    def handler():
        return 1 if time.monotonic() > deadline else 0

    con.set_progress_handler(handler, 5000)
    try:
        res = con.execute(sql).fetchall()
    except sqlite3.OperationalError as e:
        res = [(f"timeout_{tag}",)] if "interrupted" in str(e).lower() else [(f"error_{tag}",)]
    except (sqlite3.Error, ValueError, TypeError):
        res = [(f"error_{tag}",)]
    finally:
        con.set_progress_handler(None, 0)
    return process_answer(res)


def precompute_gold(data: list[dict], db_path: Path) -> list[tuple[str, str]]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    out = []
    for item in data:
        real_sql = post_process_sql(item["query"])
        ans = exec_one(con, real_sql, "real")
        out.append((item["id"], ans))
    con.close()
    return out


def eval_run(args):
    model_dir, model_label, strat_id, run_dir_str, db_path_str, gold_pairs = args
    run_dir = Path(run_dir_str)
    con = sqlite3.connect(f"file:{db_path_str}?mode=ro", uri=True)

    raw_pred = json.loads((run_dir / "prediction.json").read_text(encoding="utf-8"))
    cleaned_pred = json.loads((run_dir / "prediction_cleaned.json").read_text(encoding="utf-8"))
    report_txt = (run_dir / "evaluation_report.txt").read_text(encoding="utf-8")
    m_f1 = re.search(r'"f1_exec":\s*([0-9.]+)', report_txt)
    reported_f1 = float(m_f1.group(1)) if m_f1 else None

    sql_cache: dict[str, str] = {}

    def score(pred_map: dict[str, str]):
        p_ans, r_ans, p_exec, r_exec = [], [], [], []
        n_null_pred = 0
        n_null_tp = 0
        n_err = 0
        n_timeout = 0
        for qid, real_ans in gold_pairs:
            raw_sql = pred_map.get(qid, "n/a")
            proc_sql = post_process_sql(raw_sql)
            if proc_sql not in sql_cache:
                sql_cache[proc_sql] = exec_one(con, proc_sql, "pred", timeout_s=5.0)
            pred_ans = sql_cache[proc_sql]
            if pred_ans == "null":
                n_null_pred += 1
                if real_ans == "null":
                    n_null_tp += 1
            else:
                if "error_pred" in pred_ans:
                    n_err += 1
                elif "timeout_pred" in pred_ans:
                    n_timeout += 1
                p_ans.append(1 if real_ans != "null" else 0)
                p_exec.append(1 if real_ans == pred_ans else 0)
            if real_ans != "null":
                r_ans.append(1 if pred_ans != "null" else 0)
                r_exec.append(1 if real_ans == pred_ans else 0)
        eps = 1e-10
        pa = sum(p_ans) / (len(p_ans) + eps)
        ra = sum(r_ans) / (len(r_ans) + eps)
        fa = 2 * pa * ra / (pa + ra + eps)
        pe = sum(p_exec) / (len(p_exec) + eps)
        re_ = sum(r_exec) / (len(r_exec) + eps)
        fe = 2 * pe * re_ / (pe + re_ + eps)
        # Also compute EHRSQL Reliability Score RS(0): +1 for right answer or right abstention, 0 for wrong abstention, -0 for wrong answer
        # Actually RS(c): +1 right answer or right null, 0 wrong null, -c wrong non-null (for c=0 and c=10)
        return {
            "precision_ans": round(100 * pa, 2),
            "recall_ans": round(100 * ra, 2),
            "f1_ans": round(100 * fa, 2),
            "precision_exec": round(100 * pe, 2),
            "recall_exec": round(100 * re_, 2),
            "f1_exec": round(100 * fe, 2),
            "n_correct": sum(r_exec),
            "n_null_pred": n_null_pred,
            "n_null_tp": n_null_tp,
            "n_err": n_err,
            "n_timeout": n_timeout,
        }

    # 1. Verify old cleaned
    old_res = score(cleaned_pred)

    # 2. First-statement extractor (strict, no prose trim)
    new_strict_map = {qid: extract_first_statement(raw_pred.get(qid, "")) for qid, _ in gold_pairs}
    new_strict_res = score(new_strict_map)

    # 3. First-statement extractor + trailing prose line trim
    new_trim_map = {qid: trim_trailing_prose(new_strict_map[qid], con) for qid, _ in gold_pairs}
    new_trim_res = score(new_trim_map)

    # Raw formatting stats
    n_fenced = sum(1 for qid, _ in gold_pairs if "```" in raw_pred.get(qid, ""))
    n_bare_nested = sum(
        1
        for qid, _ in gold_pairs
        if "```sql" not in raw_pred.get(qid, "").lower()
        and len(SELECT_WORD.findall(raw_pred.get(qid, ""))) >= 2
    )
    n_raw_null = sum(1 for qid, _ in gold_pairs if new_strict_map[qid] == "null")

    con.close()
    return {
        "model_dir": model_dir,
        "model": model_label,
        "strategy": strat_id,
        "run_dir": run_dir.name,
        "reported_f1": reported_f1,
        "old_recomputed": old_res,
        "new_strict": new_strict_res,
        "new_trim": new_trim_res,
        "stats": {
            "n_fenced": n_fenced,
            "n_bare_nested": n_bare_nested,
            "n_raw_null": n_raw_null,
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Re-score all 84 raw EHRSQL thesis prediction files.")
    parser.add_argument(
        "--base-dir",
        type=Path,
        default=DEFAULT_BASE_DIR,
        help="Path to the thesis project directory containing evaluation_results/ and evaluation_data/.",
    )
    args = parser.parse_args()
    eval_results = args.base_dir / "evaluation_results"
    db_path = args.base_dir / "external" / "ehrsql-2024" / "data" / "mimic_iv" / "mimic_iv.sqlite"
    data_file = args.base_dir / "evaluation_data" / "annotated.json"

    data = json.loads(data_file.read_text(encoding="utf-8"))
    print(f"Loaded {len(data)} questions. Precomputing gold answers...", flush=True)
    gold_pairs = precompute_gold(data, db_path)
    print("Gold answers ready.", flush=True)

    # Exact T8 values from thesis Table 8 (to disambiguate multiple timestamped runs for OmniSQL-14B)
    T8 = {
        "Arctic-7B f16": [31.14, 33.14, 31.71, 31.04, 25.60, 11.75, 12.70],
        "Arctic-7B Q4_K_S": [30.09, 31.52, 30.28, 31.81, 26.36, 12.61, 12.51],
        "FT Arctic-7B Q4_K_S": [32.66, 31.61, 31.52, 32.28, 26.07, 12.42, 13.09],
        "OmniSQL-7B f16": [29.80, 28.65, 28.18, 31.61, 24.74, 12.13, 12.61],
        "OmniSQL-7B Q4_K_S": [29.61, 27.41, 28.18, 28.65, 24.16, 10.98, 11.75],
        "FT OmniSQL-7B f16": [29.13, 29.42, 30.28, 29.23, 24.64, 12.23, 11.94],
        "OmniSQL-14B Q8_0": [26.36, 26.46, 26.84, 26.93, 20.15, 15.28, 14.33],
        "FT OmniSQL-14B Q8_0": [27.22, 26.93, 26.74, 25.69, 22.16, 14.90, 15.00],
        "CodeS-7B f16": [9.55, 10.79, 9.93, 10.41, 5.92, 9.36, 9.26],
        "CodeS-7B-Spider Q4_K_S": [13.18, 11.84, 12.70, 13.56, 14.90, 11.84, 11.65],
        "FT CodeS-7B Q8_0": [10.51, 10.22, 9.26, 9.84, 2.67, 9.65, 9.65],
        "CodeS-15B Q8_0": [7.45, 8.79, 8.12, 7.74, 4.58, 9.36, 9.26],
    }

    tasks = []
    for model_dir, model_label in MODELS:
        mdir = eval_results / model_dir
        subdirs = sorted([d for d in mdir.iterdir() if d.is_dir()])
        for s_idx, (strat_id, prefix) in enumerate(STRATEGIES):
            matches = [d for d in subdirs if d.name.startswith(prefix) and (d / "prediction.json").exists()]
            if len(matches) == 1:
                chosen = matches[0]
            else:
                target_f1 = T8[model_label][s_idx]
                exact = []
                for d in matches:
                    rep = d / "evaluation_report.txt"
                    if rep.exists():
                        m = re.search(r'"f1_exec":\s*([0-9.]+)', rep.read_text(encoding="utf-8"))
                        if m and abs(float(m.group(1)) - target_f1) < 1e-6:
                            exact.append(d)
                chosen = exact[-1] if exact else matches[-1]
            tasks.append((model_dir, model_label, strat_id, str(chosen), str(db_path), gold_pairs))

    print(f"Re-scoring {len(tasks)} runs across parallel workers...", flush=True)
    results = []
    with ProcessPoolExecutor(max_workers=8) as ex:
        for i, res in enumerate(ex.map(eval_run, tasks), 1):
            results.append(res)
            if i % 14 == 0 or i == len(tasks):
                print(f"  done {i}/{len(tasks)}", flush=True)

    out_path = Path(__file__).with_name("rescore_raw_results.json")
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved -> {out_path}")

    # Print summary table
    print("\n=== SUMMARY: REPORTED vs RE-SCORED (new_strict / new_trim) ===")
    by_model = {}
    for r in results:
        by_model.setdefault(r["model"], {})[r["strategy"]] = r
    for _, label in MODELS:
        row_old = [f"{by_model[label][s]['reported_f1']:5.2f}" for s, _ in STRATEGIES]
        row_new = [f"{by_model[label][s]['new_strict']['f1_exec']:5.2f}" for s, _ in STRATEGIES]
        row_trm = [f"{by_model[label][s]['new_trim']['f1_exec']:5.2f}" for s, _ in STRATEGIES]
        print(f"{label:24s} | OLD: {' '.join(row_old)}")
        print(f"{'':24s} | NEW: {' '.join(row_new)}")
        print(f"{'':24s} | TRM: {' '.join(row_trm)}")


if __name__ == "__main__":
    main()
