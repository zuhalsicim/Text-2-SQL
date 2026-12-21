# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Unit tests mirroring scripts.benchmarks.prompts."""

from __future__ import annotations

from typing import Any

from scripts.benchmarks.prompts import (
    PROMPTS,
    build_completion_payload,
    render_prompt,
    resolve_template,
    stop_tokens_for,
)
from tests.conftest import SAMPLE_SCHEMA


def test_prompts_variants_render_and_choose_stop_tokens() -> None:
    default_tpl = "### Schema:\n{important_tables}\n{full_schema}\n{few_shot_examples}\n### Question:\n{question}\n### SQL:\n"
    for variant in ["default", *PROMPTS.keys()]:
        tpl = resolve_template(variant, default_tpl)
        rendered = render_prompt(
            tpl,
            question="How many admissions?",
            important_tables="-- IMPORTANT TABLES:\nCREATE TABLE admissions (hadm_id INT);",
            full_schema=SAMPLE_SCHEMA,
            examples="### Question:\nQ1\n\n### SQL:\nSELECT 1;",
        )
        assert "How many admissions?" in rendered
        assert "CREATE TABLE admissions" in rendered
        assert "SELECT 1;" in rendered

        payload: dict[str, Any] = build_completion_payload(rendered, template=tpl)
        assert payload["temperature"] == 0.0
        stops = stop_tokens_for(tpl)
        if variant == "chain_of_thought":
            assert "###" not in stops
            assert "### Question:" in stops
        else:
            assert "###" in stops
