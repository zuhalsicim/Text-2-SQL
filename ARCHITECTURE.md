# Architecture

`Text-2-SQL` is an empirical evaluation, retrieval, train-to-test leakage-audit, and disjoint SQL error-analysis pipeline for clinical natural-language-to-SQL generation on the 1,163-question EHRSQL 2024 shared task (MIMIC-IV demo database).

## Subsystem Overview

```mermaid
flowchart LR
  DATA["evaluation_data/ & train_data/<br/>1,163 eval items, 4,674 train pairs, MIMIC-IV DDL"] --> LEAK["scripts/check_data_leakage.py<br/>Exact, template, SQLGlot AST & cosine overlap"]
  DATA --> RAG["scripts/benchmarks/rag_components*.py<br/>Keyword, FK-graph & cached vector schema pruning"]
  RAG --> PRM["scripts/benchmarks/prompts.py<br/>7 prompt variants & CoT-safe stop sequences"]
  PRM --> RUN["scripts/benchmarks/run_benchmark*.py<br/>Resumable HTTP benchmark runners"]
  RUN --> CLN["scripts/clean_predictions.py<br/>Multi-CTE, nested subquery & set-op SQL extractor"]
  CLN --> ERR["scripts/error_analysis.py<br/>Disjoint execution error taxonomy"]
  ERR --> ESQL["scripts/error_sql.py & error_batch.py<br/>Quote-aware splitter & multiset row comparator"]
```

## Module Responsibilities

| Path | Lines | Responsibility |
| :--- | ---: | :--- |
| `scripts/benchmarks/prompts.py` | <215 | Seven centralized prompt variants (`baseline`, `chain_of_thought`, `clinical`, etc.), template rendering, and section-level stop-token selection so CoT reasoning is not truncated on bare `###`. |
| `scripts/benchmarks/rag_components*.py` | 3 files (<160 each) | Dynamic SQLite schema loading, keyword table pruning, and cached vector table pruning (`@lru_cache` schema index + foreign-key neighbor expansion). |
| `scripts/benchmarks/resume.py` & `run_benchmark*.py` | 8 files (<210 each) | Durable per-question checkpointed benchmark runners across all seven retrieval strategies. |
| `scripts/clean_predictions.py` | <155 | Token-level SQL slice extractor handling fenced markdown blocks, CoT preambles, recursive and multi-table `WITH` CTEs, quoted keywords, and `UNION`/`INTERSECT`/`EXCEPT` chains across all 931 answerable EHRSQL gold queries. |
| `scripts/check_data_leakage.py` | <340 | Train-to-test split auditor measuring exact question overlap (`0.00 %`), normalized literal-stripped SQL template overlap (`57.35 %`), canonical `sqlglot` AST overlap (`10.06 %`), and `>= 0.85` embedding similarity (`51.68 %`). |
| `scripts/error_analysis.py`, `error_sql.py`, `error_batch.py` | 3 files (<345 each) | Quote- and comment-aware multi-statement SQLite splitter, transaction-safe prefix validation, row-multiset comparator, and strictly disjoint leaf error taxonomy (`correct`, `semantic_error`, `syntax_hallucinated_column`, `syntax_hallucinated_table`, `syntax_malformed`, `syntax_other`, `no_output`, `error_message`, `query_too_long`, `execution_error`). |
| `scripts/classify_questions_difficulty.py` & `validate_ground_truth.py` | <160 each | Weighted SQL structural difficulty classifier (`Easy`, `Medium`, `Hard`, `Unanswerable`) and read-only URI (`?mode=ro`) gold-query execution check. |

## Key Invariants

1. **Disjoint error denominator:** Every evaluated prediction increments exactly one leaf category in `ErrorAnalyzer.statistics`, so category counts sum to the exact evaluated sample size without double-counting syntax sub-buckets.
2. **Offline utility independence (`import-linter`):** `clean_predictions`, `error_analysis`, `classify_questions_difficulty`, `validate_ground_truth`, and `check_data_leakage` are mutually independent and never import benchmark runner scripts.
3. **Unmodified official Execution F1:** Headline scores in `README.md` come strictly from the unmodified EHRSQL 2024 `evaluate.py`, while `tests/test_readme_spread.py` verifies that reported quantization deltas remain anchored against the measured three-run spread (`28.75 %`, `30.09 %`, `31.42 %`).

## Extending the Pipeline

1. **Adding a new schema-retrieval strategy:**
   - Implement a pure schema helper under `scripts/benchmarks/` (never importing `run_benchmark*.py`, enforced by `import-linter`).
   - Add deterministic unit tests with `FakeEncoder` in `tests/benchmarks/test_rag_components.py`.
2. **Adding a new SQL failure sub-category:**
   - Extend `classify_sqlite_error` in `scripts/error_sql.py` (and `SYNTAX_LEAF_CATEGORIES` if it is a syntax leaf) while preserving the invariant that every prediction maps to exactly one leaf key.
   - Add a synthetic SQLite test case in `tests/test_error_analysis.py`.
