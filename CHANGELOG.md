# Changelog

All notable changes to `Text-2-SQL` are recorded in this file.

## [Unreleased]

### Added
- Split `scripts/error_analysis.py` into `<350`-line focused modules (`error_sql.py`, `error_batch.py`, and backwards-compatible `error_analysis.py`) and replaced the monolithic `tests/test_pipeline.py` with 1:1 mirrored test modules.
- Offline runnable examples (`examples/01_quickstart.py`, `examples/02_leakage_audit.py`) and `scripts/check_spdx.py` executed in CI.
- `ARCHITECTURE.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `NOTICE`, `.typos.toml`, `.github/pull_request_template.md`, weekly grouped Dependabot cooldowns, and `zizmor` + `typos` CI gates.

## [0.2.0] - 2026-12-08

### Changed
- Centralized all seven prompt variants and Chain-of-Thought-safe stop sequences in `scripts/benchmarks/prompts.py`.
- Added token-level multi-CTE and set-operation SQL extraction (`extract_sql_cleverly`) verified across all 931 answerable EHRSQL gold queries.
- Made `ErrorAnalyzer` syntax leaf buckets strictly disjoint and transaction-safe on multi-statement SQL predictions.
- Added `scripts/check_data_leakage.py` auditing exact, template, canonical `sqlglot` AST, and embedding-similarity train-to-test overlap.
