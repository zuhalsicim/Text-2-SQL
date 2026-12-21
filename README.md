# Text-to-SQL for medical database queries

[![ci](https://github.com/zuhalsicim/Text-2-SQL/actions/workflows/ci.yml/badge.svg)](https://github.com/zuhalsicim/Text-2-SQL/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

`Text-2-SQL` is an empirical clinical SQL evaluation, schema-retrieval, train-to-test leakage-audit, and disjoint execution error-analysis toolkit over the 1,163-question EHRSQL 2024 benchmark on MIMIC-IV demo (B.Sc. thesis at Philipps-Universitaet Marburg, submitted 14 November 2025). Across 12 open `7B` to `15B` model configurations, 7 retrieval strategies, and 7 prompt variants on a single 23 GB GPU, Arctic-Text2SQL-R1 7B (`f16`) reached `33.14 %` Execution F1, its 4-bit `Q4_K_S` copy lost `1.33` points (inside the three-run spread of `28.75 %, 30.09 % and 31.42 %`), OmniSQL 14B in `Q8_0` (`26.93 %`) stayed below OmniSQL 7B in `f16` (`31.61 %`, where the precisions differ), similarity-retrieved few-shot examples collapsed syntax validity above `91 %` error rate, and template-leakage auditing flagged `68.53 %` (`797 / 1,163`) of official test items.

**Author:** [Zuhal Karadavut](https://zuhalsicimkaradavut.com) · **Follow-up SQL 3VL proofs:** [sql-rewrite-scorecard](https://github.com/zuhalsicim/sql-rewrite-scorecard) · **Paired quantization power:** [how-many-questions](https://github.com/zuhalsicim/how-many-questions)

```bash
# Run offline SQL extraction, leakage audit, and disjoint execution error examples (CPU only, no MIMIC-IV download):
uv sync --frozen
uv run python examples/01_quickstart.py
uv run python examples/02_leakage_audit.py

# Full GPU benchmark sweep (requires MIMIC-IV demo SQLite + EHRSQL 2024 evaluator on one 23 GB GPU):
bash run_all_models_all_benchmarks_all_prompts.sh
```

## Where teams use this

- **Auditing train-to-test template and AST leakage before trusting fine-tuning gains:** Run `scripts/check_data_leakage.py` to separate `0.00 %` exact-question overlap from `57.35 %` normalized SQL template overlap and `10.06 %` canonical `sqlglot` AST overlap on template-generated clinical benchmarks.
- **Disjoint execution-based SQL failure diagnosis:** Classify predicted queries on read-only SQLite databases into mutually exclusive leaf buckets (`correct`, `semantic_error`, `syntax_hallucinated_column`, `syntax_hallucinated_table`, `syntax_malformed`, `syntax_other`, `no_output`, `execution_error`) with row-multiset comparison and transaction recovery.
- **Benchmarking schema pruning and few-shot retrieval without prompt corruption:** Compare full DDL, dynamic DB DDL, keyword table pruning, and cached foreign-key-expanded vector pruning across 7 prompt templates with Chain-of-Thought-safe stop sequences.
- **Extracting clean multi-CTE and set-operation SQL from noisy LLM completions:** Strip Chain-of-Thought reasoning and markdown fences via `extract_sql_cleverly`, verified lossless across all `931` answerable EHRSQL gold queries.

## How it compares to existing tools

| Approach | SQL evaluation ground truth | Quantization & multi-run variance audit | Train-to-test template / AST leakage check | Error taxonomy | Typical blind spot |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Execution-free string or AST match benchmarks** | Surface token / AST match only | Rarely | None | Pass / Fail | Rejects equivalent SQL joins or accepts non-executing queries that hallucinate clinical columns. |
| **Uncompressed single-run clinical leaderboards** | Official evaluator (`Execution F1`) | Single `f16`/`bf16` run | Assumes `0 %` exact text overlap means clean split | Aggregate F1 + answerability | Treats `1-2` point fine-tuning or prompt gains as real when they sit inside the `2.67`-point three-run spread (`28.75 %` to `31.42 %`) or reflect `57.35 %` SQL template overlap. |
| **Naive regex SQL fence splitters & error counters** | Ad-hoc `sqlite3.execute` | None | None | Overlapping regex buckets | Truncates `WITH ... SELECT ... UNION` chains on CoT preambles and double-counts syntax errors in summary denominators. |
| **`Text-2-SQL`** | **Official EHRSQL Execution F1 + read-only gold validation (`924 / 931`)** | **`f16` vs `Q8_0` vs `Q4_K_S` + 3-run spread check** | **4-criterion audit (`0 %` text, `57.35 %` SQL, `10.06 %` AST, `51.68 %` cosine)** | **10 strictly disjoint leaf categories** | Single GPU (`14B`/`15B` in `Q8_0` only) and single clinical schema (see [Architecture & Honest Limits](#architecture--honest-limits)). |

## Drop into your codebase in 3 lines

```python
from scripts.classify_questions_difficulty import classify_difficulty
from scripts.clean_predictions import extract_sql_cleverly

sql = extract_sql_cleverly("Step 1: patients.\n### SQL:\nSELECT COUNT(*) FROM patients;")
print(classify_difficulty(sql), sql)
```

**Part of the `v1.2.0` verification stack:** Drop read-only SQLite result-set and RAG table-chunking parity gates directly into CI with [`invaria`](https://github.com/zuhalsicim/invaria) (`v1.2.0`, checks `safety.rag_sql_integrity`, `stats.split_leakage`, and `stats.paired_release_gate`, [0-install browser runner](https://zuhalsicimkaradavut.com/invaria/)), verify Kleene three-valued `NULL` SQL rewrite soundness formally in [`vericore`](https://github.com/zuhalsicim/vericore) (`v1.2.0`, `vericore-sql` backed by Lean 4 theorems, [live WebAssembly kernel](https://zuhalsicimkaradavut.com/vericore/)), and inspect failure traces in [`physdeck`](https://github.com/zuhalsicim/physdeck) (`v1.2.0`, [interactive browser lab](https://zuhalsicimkaradavut.com/physdeck/)).

## Results at a glance

- **Benchmark:** 1,163 questions of the EHRSQL 2024 shared task on the MIMIC-IV demo database. 232 of them have no answer in the data.
- **Metric:** Execution F1 from the official evaluator: the predicted SQL is run and its result is compared with the gold result.
- **Reading the table:** each model ran with seven retrieval strategies. "Best" is the best of the seven, "Mean" the average over all seven.

| Model | Size, precision | Best Execution F1 | Reached with | Mean |
|---|---|---|---|---|
| Arctic-Text2SQL-R1 | 7B, f16 | **33.14 %** | schema from the database + 3 random examples | 25.30 % |
| Arctic-Text2SQL-R1 | 7B, Q4_K_S | 31.81 % | tables picked by embedding | 25.03 % |
| Arctic-Text2SQL-R1, fine-tuned | 7B | 32.66 % | no retrieval | 25.66 % |
| OmniSQL | 7B, f16 | 31.61 % | tables picked by embedding | 23.96 % |
| OmniSQL | 7B, Q4_K_S | 29.61 % | no retrieval | 22.96 % |
| OmniSQL, fine-tuned | 7B | 30.28 % | tables picked by keyword | 23.84 % |
| OmniSQL | 14B, Q8_0 | 26.93 % | tables picked by embedding | 22.34 % |
| OmniSQL, fine-tuned | 14B, Q8_0 | 27.22 % | no retrieval | 22.66 % |
| CodeS | 7B, f16 | 10.79 % | schema from the database + 3 random examples | 9.32 % |
| CodeS | 7B, Q4_K_S | 14.90 % | keyword tables + 3 random examples | 12.81 % |
| CodeS, fine-tuned | 7B | 10.51 % | no retrieval | 8.83 % |
| CodeS | 15B, Q8_0 | 9.36 % | keyword tables + 3 similar examples | 7.90 % |

## What the numbers say

1. **Bigger was not better.** OmniSQL 14B in 8-bit reached 26.93 %, its 7B version 31.61 %. CodeS 15B stayed below CodeS 7B as well.
2. **4-bit quantisation cost little for the strong models:** 1.33 points for Arctic and 2.00 points for OmniSQL, compared with f16.
3. **Fine-tuning barely moved the best score:** +0.85 points for Arctic and +0.67 for OmniSQL over their 4-bit base models. Even these gains are upper bounds, see the leakage check below.
4. **Examples picked by similarity backfired.** With three training questions retrieved by similarity, the 7B models in f16 fell to about 12 % (Arctic 11.75 % and 12.70 %, OmniSQL 12.13 % and 11.94 %), and more than 91 % of their outputs were syntax errors. Three random examples did less damage (25.60 % and 24.74 %).
5. **The hard part is meaning, not syntax.** For the best model, semantic errors were the largest error class (60.5 % for the Arctic baseline).
6. **The models guess instead of declining.** For the Arctic f16 baseline, execution recall was 35.02 % and precision 28.03 %: it attempts almost every question and has no way to decline, so many attempts are wrong.
7. **Prompt wording matters.** A plain chain-of-thought prompt averaged 13.88 % across all models; the other six prompt variants averaged between 20.46 % and 23.86 %.

## How far to trust the numbers

**Run-to-run variation.** Three runs of one configuration (Arctic 7B Q4_K_S, no retrieval) gave 28.75 %, 30.09 % and 31.42 %. Differences of one or two points between rows are inside that spread.

**Evaluator check.** All 931 answerable gold queries were run again through the same pipeline; 924 executed. The evaluator's answerability score was identical in every run (88.92 %). The evaluation set and the official evaluator were left unchanged.

**Leakage between fine-tuning data and test set** (`scripts/check_data_leakage.py`, 4,674 training pairs against 1,163 test questions):

| Criterion | Test questions affected |
|---|---|
| Same question text | 0 (0.00 %) |
| Same SQL after normalising | 667 (57.35 %) |
| Same canonical SQL tree | 117 (10.06 %) |
| A training question with cosine similarity of 0.85 or more | 601 (51.68 %) |
| Flagged by at least one criterion | 797 (68.53 %) |

The test set is the official one, so nothing was removed from it. The scores of the fine-tuned models therefore contain memorisation and are upper bounds.

## Architecture & Honest Limits

```mermaid
flowchart LR
  M["Model weights"] --> Q["Convert & quantise (GGUF)"]
  Q --> S["Local inference server"]
  D["Clinical question & MIMIC-IV DDL"] --> B["Benchmark runner: 7 retrieval strategies x 7 prompts"]
  B --> S
  S --> C["extract_sql_cleverly"]
  C --> E["Official EHRSQL 2024 evaluator + ErrorAnalyzer"]
  E --> R["Execution F1 & 10 disjoint error buckets"]
```

Full module boundaries (`prompts.py`, `rag_components*.py`, `clean_predictions.py`, `check_data_leakage.py`, `error_analysis.py`, `error_sql.py`, `error_batch.py`) and extension instructions live in [ARCHITECTURE.md](ARCHITECTURE.md); evaluation decisions live in [DECISIONS.md](DECISIONS.md).

The seven retrieval strategies:

| Script in `scripts/benchmarks/` | Schema in the prompt | Examples in the prompt |
|---|---|---|
| `run_benchmark.py` | full schema from a file | none |
| `run_benchmark_rag.py` | read from the database | 3 random |
| `run_benchmark_rag_with_schema_pruning.py` | tables named in the question first, then the full schema | none |
| `run_benchmark_rag_zero_shot_vector.py` | tables picked by embedding similarity, plus foreign-key neighbours | none |
| `run_benchmark_rag_few_shot_random.py` | tables named in the question first | 3 random |
| `run_benchmark_rag_few_shot_similar.py` | tables named in the question first | 3 most similar training questions |
| `run_benchmark_rag_few_shot_similar_vector.py` | tables picked by embedding similarity | 3 most similar training questions |

Fine-tuning uses QLoRA: base model loaded in 4-bit (`NF4`), LoRA rank `8`, alpha `16`, dropout `0.05` on all linear layers, learning rate `2e-4`, `3` epochs, effective batch size `4`, then merged and evaluated through the same harness.

### Known limits

- **Single 23 GB GPU memory ceiling:** The `14B` and `15B` models ran in 8-bit (`Q8_0`) rather than `f16`, so `7B f16` versus `14B Q8_0` compares both parameter count and precision together.
- **Single clinical schema and dataset:** All experiments target the MIMIC-IV demo schema under the EHRSQL 2024 task; transfer to multi-hospital schemas or PostgreSQL dialects requires separate measurement.
- **Template overlap in official EHRSQL splits:** `68.53 %` of test items share normalized SQL templates, canonical ASTs, or `>= 0.85` question cosine similarity with the official training split, making fine-tuned scores upper bounds.
- **Post-thesis harness refactoring:** The tables report the November 2025 thesis runs unchanged; subsequent refactoring centralized prompt stop-tokens, lazy embedding caches, `<400`-line error-analysis modules, and strictly disjoint syntax leaf counters without re-running the 23 GB GPU sweep.

## Running the full GPU sweep

1. **Database:** Build `mimic_iv.sqlite` with the preprocessing scripts of the [EHRSQL 2024 repository](https://github.com/glee4810/ehrsql-2024) and place it in `evaluation_data/`.
2. **Evaluator:** Clone EHRSQL 2024 and create its Conda environment with `conda env create -f ehrsql_eval.yml`.
3. **Models & paths:** Place model files in `models/` and override `MODELS_DIR`, `LLAMA_CPP_PATH`, `EHRSQL_EVAL_SCRIPT`, `CONDA_BASE_PATH`, or `SERVER_PORT` via environment variables as needed.
4. **Run:** `bash run_all_models_all_benchmarks_all_prompts.sh` (or run a single strategy such as `python scripts/benchmarks/run_benchmark.py --prompt-variant baseline`).

## Thesis & License

"Text-to-SQL Translation for Medical Database Queries", B.Sc. thesis, Philipps-Universitaet Marburg, 14 November 2025. Supervisors: Prof. Dr. Thorsten Papenbrock and Prof. Dr. Elmar Tischhauser.

The code is licensed under Apache-2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). The questions and queries in `evaluation_data/` and `train_data/` come from the [EHRSQL 2024 shared task](https://github.com/glee4810/ehrsql-2024) (CC BY 4.0), built on the MIMIC-IV demo database (Open Data Commons ODbL v1.0), and retain those licenses. See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [CHANGELOG.md](CHANGELOG.md).
