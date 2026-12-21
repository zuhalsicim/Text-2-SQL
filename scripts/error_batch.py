# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Batch discovery and directory-wide evaluation runner for Text-to-SQL error analysis."""

from __future__ import annotations

from collections.abc import Callable
import glob
import json
import os
import sqlite3
from typing import Any


def discover_prediction_files(base_dir: str) -> list[str]:
    """Find prediction JSON files under ``base_dir``, preferring ``*_cleaned.json`` over raw siblings."""
    prediction_files: list[str] = []
    cleaned_files = glob.glob(f"{base_dir}/**/prediction*_cleaned.json", recursive=True)
    cleaned_index: dict[tuple[str, str], str] = {}
    for cleaned_file in cleaned_files:
        directory = os.path.dirname(cleaned_file)
        name = os.path.basename(cleaned_file)
        raw_equivalent = name.replace("_cleaned", "") if name.endswith("_cleaned.json") else name
        cleaned_index[(directory, raw_equivalent)] = cleaned_file

    for regular_file in glob.glob(f"{base_dir}/**/prediction_*.json", recursive=True):
        name = os.path.basename(regular_file)
        if name.endswith("_cleaned.json"):
            continue
        directory = os.path.dirname(regular_file)
        if (directory, name) in cleaned_index:
            continue
        prediction_files.append(regular_file)

    prediction_files.extend(cleaned_files)
    return sorted(set(prediction_files))


def run_batch_analysis(
    db_path: str,
    ground_truth_path: str,
    base_dir: str,
    default_output_dir: str,
    analyzer_factory: Callable[[str, str, str], Any],
    *,
    save_local: bool = True,
) -> list[dict[str, Any]]:
    """Run ``analyzer_factory`` across every discovered prediction file and write ``batch_analysis_summary.json``."""
    print("=" * 80)
    print("BATCH ANALYSIS MODE - Analyzing all prediction files")
    print("=" * 80)

    prediction_files = discover_prediction_files(base_dir)
    if not prediction_files:
        print(f"No prediction files found in {base_dir}")
        print("Looking for patterns: prediction*_cleaned.json or prediction_*.json")
        return []

    print(f"\nFound {len(prediction_files)} prediction file(s) to analyze:")
    for idx, pf in enumerate(prediction_files, 1):
        print(f"  {idx:3d}. {os.path.relpath(pf, base_dir)}")
    print()

    results_summary: list[dict[str, Any]] = []
    success_count = 0

    for idx, pred_file in enumerate(prediction_files, 1):
        pred_dir = os.path.dirname(pred_file)
        rel_path = os.path.relpath(pred_file, base_dir)

        print(f"\n{'=' * 80}")
        print(f"[{idx}/{len(prediction_files)}] {rel_path}")
        print(f"{'=' * 80}")

        try:
            analyzer = analyzer_factory(db_path, ground_truth_path, pred_file)
            if save_local:
                analyzer.output_dir = pred_dir

            analyzer.load_data()
            analyzer.analyze()

            if save_local:
                analyzer.save_report(filename="error_analysis.txt")
                analyzer.save_detailed_json(filename="error_details.json")
            else:
                analyzer.save_report()
                analyzer.save_detailed_json()

            analyzer.close()

            total = sum(analyzer.statistics.values())
            correct = analyzer.statistics.get("correct", 0)
            accuracy = (correct / total * 100) if total > 0 else 0.0

            results_summary.append(
                {
                    "file": rel_path,
                    "total": total,
                    "correct": correct,
                    "accuracy": accuracy,
                    "statistics": dict(analyzer.statistics),
                }
            )

            success_count += 1
            print(f"\nAnalysis complete - Accuracy: {accuracy:.2f}% ({correct}/{total})")
        except (OSError, sqlite3.Error, json.JSONDecodeError, ValueError, TypeError, RuntimeError) as exc:
            print(f"\nFailed: {exc}")
            results_summary.append({"file": rel_path, "error": str(exc)})

    summary_dir = base_dir if save_local else default_output_dir
    os.makedirs(summary_dir, exist_ok=True)
    summary_path = os.path.join(summary_dir, "batch_analysis_summary.json")

    with open(summary_path, "w", encoding="utf-8") as handle:
        json.dump(results_summary, handle, indent=2, ensure_ascii=False)

    print(f"Summary saved to: {summary_path}\n")
    print(f"{'File':<80} {'Accuracy':>10} {'Correct':>8} {'Total':>8}")
    print("-" * 110)
    for result in results_summary:
        file_str = str(result["file"])[:78]
        if "error" in result:
            print(f"{file_str:<80} {'ERROR':>10}")
        else:
            print(f"{file_str:<80} {result['accuracy']:>9.2f}% {result['correct']:>8} {result['total']:>8}")

    print(f"\nSuccessfully analyzed: {success_count}/{len(prediction_files)} files")
    return results_summary
