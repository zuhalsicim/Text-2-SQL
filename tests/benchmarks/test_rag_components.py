# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Unit tests mirroring scripts.benchmarks.rag_components* and similarity retrieval."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

from scripts.benchmarks.rag_components import get_dynamic_schema, get_few_shot_examples
from scripts.benchmarks.rag_components_vector_based import (
    _build_schema_index,
    create_table_descriptions,
    extract_foreign_key_relationships,
    get_pruned_schema_vector,
    get_related_tables,
)
from scripts.benchmarks.rag_components_with_schema_pruning import get_pruned_schema
from scripts.benchmarks.run_benchmark_rag_few_shot_similar import (
    encode_examples,
    format_few_shot_examples,
    get_similar_examples,
)
from tests.conftest import SAMPLE_SCHEMA, FakeEncoder


def test_schema_and_vector_retrieval_helpers(tmp_path: Path) -> None:
    db_path = tmp_path / "schema.sqlite"
    conn = sqlite3.connect(db_path)
    conn.executescript(SAMPLE_SCHEMA)
    conn.close()

    dyn_schema = get_dynamic_schema(str(db_path))
    assert "CREATE TABLE patients" in dyn_schema
    assert "\\n" not in dyn_schema

    ex_path = tmp_path / "examples.json"
    examples = [
        {"question": "How many patients?", "query": "SELECT COUNT(*) FROM patients;"},
        {"question": "List lab values", "query": "SELECT valuenum FROM labevents;"},
    ]
    ex_path.write_text(json.dumps(examples), encoding="utf-8")
    formatted = get_few_shot_examples(str(ex_path), k=2)
    assert "\\n" not in formatted
    assert "Question: " in formatted

    keyword_pruned = get_pruned_schema(SAMPLE_SCHEMA, "Show gender from patients")
    assert "CREATE TABLE patients" in keyword_pruned
    assert "CREATE TABLE labevents" not in keyword_pruned

    stmts = [s + ";" for s in SAMPLE_SCHEMA.strip().split(";") if s.strip()]
    descriptions = create_table_descriptions(stmts)
    assert len(descriptions) == 3
    fks = extract_foreign_key_relationships(stmts)
    assert fks["admissions"] == ["patients"]
    assert get_related_tables({"patients"}, fks) == {"patients", "admissions"}

    _build_schema_index.cache_clear()
    fake_encoder = FakeEncoder()
    with patch(
        "scripts.benchmarks.rag_components_vector_based.get_embedding_model",
        return_value=fake_encoder,
    ):
        vec_pruned = get_pruned_schema_vector(
            SAMPLE_SCHEMA,
            "What is the patient gender?",
            top_k=1,
            threshold=0.5,
            include_related=True,
        )
    assert "CREATE TABLE patients" in vec_pruned
    assert "CREATE TABLE admissions" in vec_pruned
    assert "CREATE TABLE labevents" not in vec_pruned

    emb_matrix = encode_examples(examples, model=fake_encoder)
    top_ex = get_similar_examples(
        "lab test valuenum",
        examples,
        1,
        example_embeddings=emb_matrix,
        model=fake_encoder,
    )
    assert len(top_ex) == 1
    assert top_ex[0]["question"] == "List lab values"
    assert "### SQL:" in format_few_shot_examples(top_ex)
