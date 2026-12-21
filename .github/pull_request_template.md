## Summary

- What retrieval, extraction, leakage-audit, or error-analysis behavior does this change modify?
- How was it verified?

## Checklist

- [ ] `uv run python scripts/check_spdx.py` passes
- [ ] `uv run ruff check .` and `uv run ruff format --check .` pass
- [ ] `uv run mypy`, `uv run vulture`, and `uv run lint-imports` pass
- [ ] `uv run pytest -q` and `examples/*.py` pass
