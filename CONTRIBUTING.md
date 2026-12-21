# Contributing

Setup, local verification commands, and engineering rules for `Text-2-SQL`. Module boundaries live in [ARCHITECTURE.md](ARCHITECTURE.md); evaluation design decisions live in [DECISIONS.md](DECISIONS.md).

## Local Setup and Verification

Uses [`uv`](https://docs.astral.sh/uv/) with a locked `uv.lock` environment (CPU-only, no MIMIC-IV database download or GPU needed for unit tests and examples):

```bash
uv sync --frozen

uv run python scripts/check_spdx.py
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run vulture
uv run lint-imports
uv run python examples/01_quickstart.py
uv run python examples/02_leakage_audit.py
uv run pytest -q
```

Run workflow security and spell checks locally:

```bash
uvx zizmor .github/workflows
uvx typos
```

## Change Guidelines

- **Keep modules under 400 lines:** Split growing analysis or retrieval modules into focused `<400`-line files and mirror them under `tests/`.
- **Enforced SPDX headers:** Every `.py` file must start with the 2-line Apache-2.0 header verified by `scripts/check_spdx.py`:
  ```python
  # Copyright 2026 Zuhal Karadavut
  # SPDX-License-Identifier: Apache-2.0
  ```
- **Respect data licenses and thesis reproducibility:** The November 2025 thesis benchmark tables in `README.md` are historical experimental records verified by `tests/test_readme_spread.py`; never alter measured scores without a documented full re-run.
