# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0

"""Disjoint execution-based error analyzer for clinical Text-to-SQL predictions."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from scripts.error_batch import discover_prediction_files, run_batch_analysis
from scripts.error_sql import (
    FENCE_TAG_RE,
    SYNTAX_LEAF_CATEGORIES,
    _advance_quoted,
    _split_sql_statements,
    classify_sqlite_error,
    clean_fenced_sql,
    compare_result_rows,
    format_error_report,
)

try:
    from tqdm import tqdm

    TQDM_AVAILABLE = True
except ImportError:
    TQDM_AVAILABLE = False

DB_PATH = "./evaluation_data/mimic_iv.sqlite"
GROUND_TRUTH_PATH = "./evaluation_data/annotated.json"
PREDICTION_PATH = (
    "./text-to-sql/evaluation_results/Arctic-Text2SQL-R1-7B.Q4_K_S_evaluation/"
    "basic_2025-10-17-00-14-00/prediction.json"
)
OUTPUT_DIR = "./error_analysis_results"


class ErrorAnalyzer:
    def __init__(self, db_path: str, ground_truth_path: str, prediction_path: str) -> None:
        self.db_path = db_path
        self.ground_truth_path = ground_truth_path
        self.prediction_path = prediction_path
        self.output_dir = OUTPUT_DIR

        self.ground_truth: dict[str, dict[str, Any]] = {}
        self.predictions: dict[str, str] = {}
        self.errors: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.statistics: dict[str, int] = defaultdict(int)

        if not self._validate_config():
            raise FileNotFoundError("Required files are missing. Please check paths.")

        try:
            self.conn = sqlite3.connect(db_path)
            self.conn.execute("PRAGMA busy_timeout = 30000")
            self.cursor = self.conn.cursor()
        except sqlite3.Error as exc:
            raise ConnectionError(f"Failed to connect to database: {exc}") from exc

    def _validate_config(self) -> bool:
        required_files = {
            "Database": self.db_path,
            "Ground Truth": self.ground_truth_path,
            "Predictions": self.prediction_path,
        }
        missing = [f"{name}: {path}" for name, path in required_files.items() if not os.path.exists(path)]
        if missing:
            print("ERROR: Missing required files:")
            for item in missing:
                print(f"  - {item}")
            return False
        return True

    def load_data(self) -> None:
        try:
            with open(self.ground_truth_path, encoding="utf-8") as handle:
                data = json.load(handle)
                for item in data:
                    query_id = item.get("id")
                    query = item.get("query")
                    question = item.get("question")
                    if query_id and query and query != "null":
                        self.ground_truth[query_id] = {
                            "query": query,
                            "question": question,
                        }
        except (OSError, json.JSONDecodeError, UnicodeError, TypeError) as exc:
            print(f"Error loading ground truth: {exc}")
            return

        try:
            with open(self.prediction_path, encoding="utf-8") as handle:
                self.predictions = json.load(handle)
        except (OSError, json.JSONDecodeError, UnicodeError, TypeError) as exc:
            print(f"Error loading predictions: {exc}")
            return

        print(f"Loaded {len(self.ground_truth)} ground truth queries")
        print(f"Loaded {len(self.predictions)} predictions")

        matching = sum(1 for qid in self.predictions if qid in self.ground_truth)
        extra = len(self.predictions) - matching
        missing = sum(1 for qid in self.ground_truth if qid not in self.predictions)

        if extra > 0:
            print(f"    Note: {extra} predictions have no matching ground truth (will be skipped)")
        if missing > 0:
            print(f"   Warning: {missing} ground truth queries have no predictions")
        if matching == len(self.ground_truth):
            print("  All ground truth queries have predictions")

    def _recover_transaction(self) -> None:
        if self.conn.in_transaction:
            self.conn.rollback()

    def _execute_query_safely(self, query: str) -> list[tuple[Any, ...]]:
        """Run ground truth and return the last statement's rows."""
        statements = _split_sql_statements(query)
        if not statements:
            raise sqlite3.Error("empty query")

        try:
            for stmt in statements[:-1]:
                cur = self.cursor.execute(stmt)
                for _ in cur:
                    pass

            return self.cursor.execute(statements[-1]).fetchall()
        except (sqlite3.Error, TypeError, ValueError, MemoryError):
            self._recover_transaction()
            raise

    def _prefix_failed(self, statements: list[str]) -> bool:
        """True when a statement before the answer is rejected by SQLite."""
        for stmt in statements:
            try:
                cur = self.cursor.execute(stmt)
                for _ in cur:
                    pass
            except sqlite3.Error:
                self._recover_transaction()
                return True
        return False

    def _compare_results(
        self,
        pred_result: list[tuple[Any, ...]] | None,
        gt_result: list[tuple[Any, ...]] | None,
    ) -> bool:
        return compare_result_rows(pred_result, gt_result)

    def _clean_sql_prediction(self, prediction: str) -> str:
        return clean_fenced_sql(prediction)

    @staticmethod
    def _classify_sqlite_error(exc: sqlite3.Error) -> tuple[str, str]:
        return classify_sqlite_error(exc)

    def _categorize_error(
        self,
        query_id: str,
        prediction: str,
        ground_truth_query: str,
        question: str,
    ) -> str:
        del query_id, question
        if not prediction or prediction.strip() == "":
            self.statistics["no_output"] += 1
            return "no_output"

        if "ERROR" in prediction.upper():
            self.statistics["error_message"] += 1
            return "error_message"

        cleaned = self._clean_sql_prediction(prediction)
        statements = _split_sql_statements(cleaned)
        if len(cleaned) > 10000 or not statements:
            stat_key = "query_too_long" if len(cleaned) > 10000 else "no_output"
            self.statistics[stat_key] += 1
            return stat_key

        try:
            if self._prefix_failed(statements[:-1]):
                stat_key = "execution_error"
                category = "execution_error"
            else:
                try:
                    pred_result = self.cursor.execute(statements[-1]).fetchall()
                except sqlite3.Error as exc:
                    self._recover_transaction()
                    stat_key, category = self._classify_sqlite_error(exc)
                else:
                    try:
                        gt_result = self._execute_query_safely(ground_truth_query)
                    except (sqlite3.Error, TypeError, ValueError, MemoryError):
                        stat_key = "execution_error"
                        category = "execution_error"
                    else:
                        category = (
                            "correct" if self._compare_results(pred_result, gt_result) else "semantic_error"
                        )
                        stat_key = category
        except (TypeError, ValueError, MemoryError):
            self._recover_transaction()
            stat_key = "execution_error"
            category = "execution_error"
        self.statistics[stat_key] += 1
        return category

    def analyze(self) -> None:
        """Categorize all predictions that have matching ground-truth entries."""
        print("\nAnalyzing predictions...")
        valid_predictions = {qid: pred for qid, pred in self.predictions.items() if qid in self.ground_truth}

        total_predictions = len(valid_predictions)
        if total_predictions == 0:
            print("WARNING: No matching predictions found in ground truth")
            return

        print(f"Found {total_predictions} predictions with matching ground truth")
        if len(self.predictions) > total_predictions:
            skipped = len(self.predictions) - total_predictions
            print(f"Skipping {skipped} predictions without ground truth")

        processed = 0
        iterator = (
            tqdm(valid_predictions.items(), desc="Analyzing", total=total_predictions)
            if TQDM_AVAILABLE
            else valid_predictions.items()
        )

        for query_id, prediction in iterator:
            ground_truth_item = self.ground_truth[query_id]
            ground_truth_query = ground_truth_item["query"]
            question = ground_truth_item.get("question", "")

            error_category = self._categorize_error(query_id, prediction, ground_truth_query, question)
            self.errors[error_category].append(
                {
                    "query_id": query_id,
                    "question": question,
                    "prediction": prediction[:200],
                    "ground_truth": ground_truth_query[:200],
                    "full_prediction": prediction,
                    "full_ground_truth": ground_truth_query,
                }
            )

            if not TQDM_AVAILABLE:
                processed += 1
                if processed % 100 == 0:
                    print(f"  Processed {processed}/{total_predictions}")

        print(f"\nAnalysis complete. Processed {total_predictions} predictions.")

    def syntax_error_total(self) -> int:
        return sum(self.statistics.get(cat, 0) for cat in SYNTAX_LEAF_CATEGORIES)

    def generate_report(self) -> str:
        return format_error_report(self.statistics, self.errors, self.syntax_error_total())

    def save_report(self, filename: str | None = None) -> None:
        os.makedirs(self.output_dir, exist_ok=True)
        if filename is None:
            pred_name = Path(self.prediction_path).stem
            filename = f"error_analysis_{pred_name}.txt"

        filepath = os.path.join(self.output_dir, filename)
        report = self.generate_report()
        with open(filepath, "w", encoding="utf-8") as handle:
            handle.write(report)

        print(f"\nReport saved to: {filepath}")
        try:
            print("\n" + report)
        except UnicodeEncodeError:
            print("\n" + report.encode("ascii", "replace").decode("ascii"))

    def save_detailed_json(self, filename: str | None = None) -> None:
        os.makedirs(self.output_dir, exist_ok=True)
        if filename is None:
            pred_name = Path(self.prediction_path).stem
            filename = f"error_details_{pred_name}.json"

        filepath = os.path.join(self.output_dir, filename)
        output_data = {
            "statistics": dict(self.statistics),
            "syntax_errors_total": self.syntax_error_total(),
            "errors_by_category": dict(self.errors),
        }
        with open(filepath, "w", encoding="utf-8") as handle:
            json.dump(output_data, handle, indent=2, ensure_ascii=False)
        print(f"Detailed JSON saved to: {filepath}")

    def close(self) -> None:
        self.conn.close()


def analyze_all_results(db_path: str, ground_truth_path: str, base_dir: str, save_local: bool = True) -> None:
    run_batch_analysis(
        db_path=db_path,
        ground_truth_path=ground_truth_path,
        base_dir=base_dir,
        default_output_dir=OUTPUT_DIR,
        analyzer_factory=ErrorAnalyzer,
        save_local=save_local,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze NL-to-SQL prediction errors and categorize them")
    parser.add_argument("--db", default=DB_PATH, help=f"Path to SQLite database (default: {DB_PATH})")
    parser.add_argument(
        "--ground-truth",
        default=GROUND_TRUTH_PATH,
        help=f"Path to ground truth JSON file (default: {GROUND_TRUTH_PATH})",
    )
    parser.add_argument(
        "--predictions",
        default=PREDICTION_PATH,
        help=f"Path to predictions JSON file (default: {PREDICTION_PATH})",
    )
    parser.add_argument(
        "--output-dir",
        default=OUTPUT_DIR,
        help=f"Output directory for results (default: {OUTPUT_DIR})",
    )
    parser.add_argument(
        "--analyze-all",
        action="store_true",
        help="Analyze all prediction files in the base directory",
    )
    parser.add_argument(
        "--base-dir",
        default="./text-to-sql/evaluation_results",
        help="Base directory to search for prediction files (used with --analyze-all)",
    )
    parser.add_argument(
        "--save-local",
        action="store_true",
        default=True,
        help="Save error reports in same directory as predictions (default: True)",
    )
    parser.add_argument(
        "--save-central",
        action="store_true",
        help="Save all reports in central output directory instead of locally",
    )

    args = parser.parse_args()
    save_local = not args.save_central if args.save_central else args.save_local

    try:
        if args.analyze_all:
            analyze_all_results(args.db, args.ground_truth, args.base_dir, save_local=save_local)
        else:
            analyzer = ErrorAnalyzer(args.db, args.ground_truth, args.predictions)
            analyzer.output_dir = args.output_dir
            analyzer.load_data()
            analyzer.analyze()
            analyzer.save_report()
            analyzer.save_detailed_json()
            analyzer.close()
        return 0
    except (FileNotFoundError, ConnectionError) as exc:
        print(f"\n{exc}")
        return 1
    except KeyboardInterrupt:
        print("\n\nAnalysis interrupted by user.")
        return 1


__all__ = [
    "DB_PATH",
    "FENCE_TAG_RE",
    "GROUND_TRUTH_PATH",
    "OUTPUT_DIR",
    "PREDICTION_PATH",
    "SYNTAX_LEAF_CATEGORIES",
    "ErrorAnalyzer",
    "_advance_quoted",
    "_split_sql_statements",
    "analyze_all_results",
    "discover_prediction_files",
    "main",
]

if __name__ == "__main__":
    raise SystemExit(main())
