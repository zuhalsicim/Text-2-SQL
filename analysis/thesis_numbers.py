# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Numbers transcribed from the thesis and everything derived from them.

Source: Z. Sicim, "Text-to-SQL Translation for Medical Database Queries",
B.Sc. thesis, Philipps-Universitaet Marburg, 14 Nov 2025
(file ZuhalSicim_Bachelorarbeit_Unterschrieben.pdf).
  T8 = thesis Table 8, p. 79 (Execution F1 per model and retrieval strategy, baseline prompt)
  T9 = thesis Table 9, p. 80 (Execution F1 per model and prompt variant, Basic strategy)

Usage: python -I thesis_numbers.py   (standard library only)
Writes thesis_derived.json next to this file and the pgfplots data files in ../figures/.
"""

import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIG = HERE.parent / "figures"

N_ALL, N_ANS = 1163, 931  # thesis Sec. 3.2.3/3.2.4; recomputed in audit_static.py
STRATS = [
    "Basic",
    "RAG",
    "RAG+KeywordPruning",
    "ZeroShotVector",
    "FewShotRandom",
    "FewShotSimilar",
    "FewShotSimilarVector",
]
T8 = {  # model: [7 strategies]
    "Arctic-7B f16": [31.14, 33.14, 31.71, 31.04, 25.60, 11.75, 12.70],
    "OmniSQL-7B f16": [29.80, 28.65, 28.18, 31.61, 24.74, 12.13, 12.61],
    "CodeS-7B f16": [9.55, 10.79, 9.93, 10.41, 5.92, 9.36, 9.26],
    "Arctic-7B Q4_K_S": [30.09, 31.52, 30.28, 31.81, 26.36, 12.61, 12.51],
    "OmniSQL-7B Q4_K_S": [29.61, 27.41, 28.18, 28.65, 24.16, 10.98, 11.75],
    "CodeS-7B-Spider Q4_K_S": [13.18, 11.84, 12.70, 13.56, 14.90, 11.84, 11.65],
    "FT Arctic-7B Q4_K_S": [32.66, 31.61, 31.52, 32.28, 26.07, 12.42, 13.09],
    "FT OmniSQL-7B f16": [29.13, 29.42, 30.28, 29.23, 24.64, 12.23, 11.94],
    "FT CodeS-7B Q8_0": [10.51, 10.22, 9.26, 9.84, 2.67, 9.65, 9.65],
    "OmniSQL-14B Q8_0": [26.36, 26.46, 26.84, 26.93, 20.15, 15.28, 14.33],
    "FT OmniSQL-14B Q8_0": [27.22, 26.93, 26.74, 25.69, 22.16, 14.90, 15.00],
    "CodeS-15B Q8_0": [7.45, 8.79, 8.12, 7.74, 4.58, 9.36, 9.26],
}
PROMPTS = [
    "baseline",
    "chain_of_thought",
    "detailed_cot",
    "instruction_driven",
    "minimal",
    "role_enhanced",
    "schema_explanation",
]
T9 = {
    "Arctic-7B f16": [31.52, 16.91, 32.66, 29.61, 31.04, 31.71, 30.18],
    "OmniSQL-7B f16": [28.18, 14.23, 31.14, 27.41, 29.04, 28.75, 28.18],
    "CodeS-7B f16": [8.02, 12.51, 9.26, 9.17, 3.72, 9.55, 9.17],
    "Arctic-7B Q4_K_S": [31.42, 16.62, 31.81, 29.61, 30.85, 30.18, 31.23],
    "OmniSQL-7B Q4_K_S": [27.89, 14.23, 30.18, 28.65, 25.88, 30.09, 27.51],
    "CodeS-7B-Spider Q4_K_S": [13.09, 8.50, 13.28, 12.80, 14.33, 12.89, 11.94],
    "OmniSQL-14B Q8_0": [26.55, 12.61, 28.56, 29.99, 20.34, 25.02, 27.41],
    "CodeS-15B Q8_0": [8.12, 12.61, 9.65, 5.25, 3.25, 8.69, 7.93],
    "FT OmniSQL-7B f16": [29.23, 15.95, 30.47, 28.94, 28.18, 29.51, 27.79],
    "FT Arctic-7B Q4_K_S": [32.86, 17.19, 31.23, 32.00, 31.33, 32.38, 29.23],
    "FT CodeS-7B Q8_0": [9.07, 12.61, 9.36, 9.84, 4.39, 8.21, 8.69],
    "FT OmniSQL-14B Q8_0": [25.60, 12.61, 28.75, 30.95, 23.11, 26.36, 26.27],
}
REPLICATION = [28.75, 30.09, 31.42]  # thesis Table 3, Arctic-7B Q4_K_S, Basic
ARCTIC_F16_BASIC_P, ARCTIC_F16_BASIC_R = 28.03, 35.02  # thesis Sec. 5.2

# from audit_static.py (repository data): answerable gold queries kept intact by the cleaner
GOLD_SINGLE_SELECT = 114


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * (c - h), 100 * (c + h)


def main():
    out = {}
    # 1. Execution F1 of a system that never abstains: P = k/1163, R = k/931,
    #    F1 = 2k/(1163+931) = k/1047. Test every reported value against this grid.
    denom = (N_ALL + N_ANS) / 2
    grid = []
    for tab, data in (("T8", T8), ("T9", T9)):
        for m, vals in data.items():
            for i, v in enumerate(vals):
                k = round(v * denom / 100)
                res = v - 100 * k / denom
                grid.append(
                    {"table": tab, "model": m, "col": i, "f1": v, "k": k, "on_grid": abs(res) <= 0.0051}
                )
    out["grid_denominator"] = denom
    out["grid_values_total"] = len(grid)
    out["grid_values_on_grid"] = sum(g["on_grid"] for g in grid)
    out["grid_off_grid"] = [g for g in grid if not g["on_grid"]]
    # chance level: share of all two-decimal values that lie within 0.0051 of some k/1047 point
    # (about 1.02 two-decimal values per grid point, grid spacing 100/1047 = 0.0955)
    out["grid_chance_rate"] = round((2 * 0.0051 / 0.01) / ((100 / denom) / 0.01), 3)
    # correct-answer counts that recur across different models (possible fixed floor)
    by_k = {}
    for g in grid:
        by_k.setdefault(g["k"], []).append(
            f"{g['table']}:{g['model']}:{(STRATS if g['table'] == 'T8' else PROMPTS)[g['col']]}"
        )
    out["k_recurring_3plus"] = {k: v for k, v in sorted(by_k.items()) if len(v) >= 3 and k < 200}
    out["arctic_f16_basic_P_over_R"] = round(ARCTIC_F16_BASIC_P / ARCTIC_F16_BASIC_R, 4)
    out["share_answerable"] = round(N_ANS / N_ALL, 4)
    out["f1_ans_never_abstain"] = round(100 * 2 * (N_ANS / N_ALL) / (N_ANS / N_ALL + 1), 2)
    out["f1_over_recall_never_abstain"] = round(2 * N_ANS / (N_ALL + N_ANS), 4)

    # 2. correct-answer counts and 95% Wilson intervals of accuracy on answerable items
    best = {}
    for m, vals in T8.items():
        b = max(vals)
        k = round(b * denom / 100)
        lo, hi = wilson(k, N_ANS)
        best[m] = {
            "best_f1": b,
            "best_strategy": STRATS[vals.index(b)],
            "mean_f1": round(sum(vals) / len(vals), 2),
            "gap": round(b - sum(vals) / len(vals), 2),
            "k_correct": k,
            "acc_answerable": round(100 * k / N_ANS, 2),
            "acc_ci95": [round(lo, 2), round(hi, 2)],
            "f1_ci95_halfwidth": round((hi - lo) / 2 * 2 * N_ANS / (N_ALL + N_ANS), 2),
        }
    out["per_model_T8"] = best

    # 3. thesis Table 6 deltas, re-derived
    out["delta_quant_arctic"] = round(max(T8["Arctic-7B f16"]) - max(T8["Arctic-7B Q4_K_S"]), 2)
    out["delta_quant_omnisql"] = round(max(T8["OmniSQL-7B f16"]) - max(T8["OmniSQL-7B Q4_K_S"]), 2)
    out["delta_quant_codes_different_checkpoints"] = round(
        max(T8["CodeS-7B f16"]) - max(T8["CodeS-7B-Spider Q4_K_S"]), 2
    )
    out["delta_ft_thesis_arctic"] = round(max(T8["FT Arctic-7B Q4_K_S"]) - max(T8["Arctic-7B Q4_K_S"]), 2)
    out["delta_ft_thesis_omnisql"] = round(max(T8["FT OmniSQL-7B f16"]) - max(T8["OmniSQL-7B Q4_K_S"]), 2)
    out["delta_ft_thesis_codes"] = round(max(T8["FT CodeS-7B Q8_0"]) - max(T8["CodeS-7B-Spider Q4_K_S"]), 2)
    out["delta_scale_omnisql"] = round(max(T8["OmniSQL-14B Q8_0"]) - max(T8["OmniSQL-7B f16"]), 2)
    out["delta_scale_codes"] = round(max(T8["CodeS-15B Q8_0"]) - max(T8["CodeS-7B f16"]), 2)
    # precision-matched fine-tuning deltas (same base model, same number format)
    pm = {
        "Arctic-7B Q4_K_S": ("FT Arctic-7B Q4_K_S", "Arctic-7B Q4_K_S"),
        "OmniSQL-7B f16": ("FT OmniSQL-7B f16", "OmniSQL-7B f16"),
        "OmniSQL-14B Q8_0": ("FT OmniSQL-14B Q8_0", "OmniSQL-14B Q8_0"),
    }
    out["delta_ft_matched_best"] = {k: round(max(T8[a]) - max(T8[b]), 2) for k, (a, b) in pm.items()}
    out["delta_ft_matched_basic"] = {k: round(T8[a][0] - T8[b][0], 2) for k, (a, b) in pm.items()}
    out["delta_ft_matched_mean"] = {k: round(sum(T8[a]) / 7 - sum(T8[b]) / 7, 2) for k, (a, b) in pm.items()}

    # 4. run-to-run variation: two runs of the Basic strategy with the baseline prompt
    pairs = {m: round(abs(T8[m][0] - T9[m][0]), 2) for m in T8}
    out["paired_basic_vs_baseline_absdiff"] = pairs
    out["paired_absdiff_max"] = max(pairs.values())
    out["paired_absdiff_mean"] = round(sum(pairs.values()) / len(pairs), 2)
    out["replication_range"] = round(max(REPLICATION) - min(REPLICATION), 2)

    # 5. retrieval effects relative to Basic (strong 7B models)
    strong = [
        "Arctic-7B f16",
        "OmniSQL-7B f16",
        "Arctic-7B Q4_K_S",
        "OmniSQL-7B Q4_K_S",
        "FT Arctic-7B Q4_K_S",
        "FT OmniSQL-7B f16",
    ]
    out["zero_shot_best_minus_basic"] = {m: round(max(T8[m][1:4]) - T8[m][0], 2) for m in strong}
    out["random_examples_minus_basic"] = {m: round(T8[m][4] - T8[m][0], 2) for m in strong}
    out["similar_examples_minus_basic"] = {m: round(T8[m][5] - T8[m][0], 2) for m in strong}
    sim = [v for m in T8 for v in T8[m][5:7]]
    out["similar_strategies_min"] = min(sim)
    out["similar_strategies_max"] = max(sim)
    out["ceiling_recall_unfenced_gold"] = round(100 * GOLD_SINGLE_SELECT / N_ANS, 2)
    out["ceiling_f1_unfenced_gold_never_abstain"] = round(100 * GOLD_SINGLE_SELECT / denom, 2)
    out["ceiling_f1_unfenced_gold_perfect_abstain"] = round(100 * GOLD_SINGLE_SELECT / N_ANS, 2)

    # 6. prompt variants: mean over the 12 models (thesis Table 7, "Average")
    out["prompt_mean_over_models"] = {
        p: round(sum(T9[m][i] for m in T9) / len(T9), 2) for i, p in enumerate(PROMPTS)
    }
    out["prompt_range_per_model"] = {m: round(max(v) - min(v), 2) for m, v in T9.items()}
    out["prompt_range_without_cot_per_model"] = {
        m: round(max(v[:1] + v[2:]) - min(v[:1] + v[2:]), 2) for m, v in T9.items()
    }

    (HERE / "thesis_derived.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    # pgfplots data: one row per strategy, one column per model (no spaces in names)
    FIG.mkdir(exist_ok=True)
    cols = {m: m.replace(" ", "_").replace("-", "").replace(".", "") for m in T8}
    lines = ["x " + " ".join(cols[m] for m in T8)]
    for i in range(7):
        lines.append(f"{i + 1} " + " ".join(f"{T8[m][i]:.2f}" for m in T8))
    (FIG / "strategy_f1.dat").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("grid_off_grid",)}, indent=1))
    print("off-grid values:", [(g["table"], g["model"], g["col"], g["f1"]) for g in out["grid_off_grid"]])


if __name__ == "__main__":
    main()
