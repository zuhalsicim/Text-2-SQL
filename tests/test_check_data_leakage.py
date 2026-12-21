# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Unit tests mirroring scripts.check_data_leakage."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_data_leakage import (
    canonicalize_sql_ast,
    get_question,
    get_sql,
    load_finetune_jsonl,
    normalize_sql_simple,
    normalize_text,
)


def test_leakage_normalizers_and_jsonl_loader(tmp_path: Path) -> None:
    sample_jsonl = tmp_path / "train.jsonl"
    row = {"text": "### Instruction:\nWrite SQL\n\n### Question:\nHow many   patients?\n\n### SQL:\nSELECT 1"}
    sample_jsonl.write_text(json.dumps(row) + "\n", encoding="utf-8")

    loaded = load_finetune_jsonl(sample_jsonl)
    assert len(loaded) == 1
    assert get_question(loaded[0]) == "How many   patients?"
    assert get_sql(loaded[0]) == "SELECT 1"
    assert normalize_text("  How MANY\n patients? ") == "how many patients?"
    assert (
        normalize_sql_simple("SELECT * FROM `patients` WHERE admittime = '2150-01-01 12:00:00' AND age > 65")
        == "select * from patients where admittime = <DATE> and age > <NUM>"
    )
    assert canonicalize_sql_ast("SELECT subject_id FROM patients WHERE anchor_age >= 65") is not None
