# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Shared clinical SQLite schema and deterministic embedding stub for unit tests."""

from __future__ import annotations

import numpy as np

SAMPLE_SCHEMA = """CREATE TABLE patients (
    subject_id INT PRIMARY KEY,
    gender TEXT,
    anchor_age INT
);

CREATE TABLE admissions (
    hadm_id INT PRIMARY KEY,
    subject_id INT,
    admittime TEXT,
    FOREIGN KEY (subject_id) REFERENCES patients(subject_id)
);

CREATE TABLE labevents (
    labevent_id INT PRIMARY KEY,
    hadm_id INT,
    itemid INT,
    valuenum REAL,
    FOREIGN KEY (hadm_id) REFERENCES admissions(hadm_id)
);
"""


class FakeEncoder:
    def encode(self, texts: str | list[str], convert_to_numpy: bool = True) -> np.ndarray:
        del convert_to_numpy
        if isinstance(texts, str):
            single = True
            items = [texts]
        else:
            single = False
            items = list(texts)
        rows: list[list[float]] = []
        for item in items:
            lowered = item.lower()
            rows.append(
                [
                    1.0 if "patient" in lowered or "gender" in lowered else 0.0,
                    1.0 if "admission" in lowered or "admittime" in lowered else 0.0,
                    1.0 if "lab" in lowered or "valuenum" in lowered else 0.0,
                    0.1,
                ]
            )
        arr = np.asarray(rows, dtype=np.float32)
        return arr[0] if single else arr
