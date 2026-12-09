"""Serve saved offline LLM benchmark results to the dashboard."""

import csv
import json
import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/benchmarks")
RUN_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-zA-Z0-9_-]+")
RUNS_DIR = Path(os.getenv(
    "BENCHMARK_RUNS_DIR", Path(__file__).resolve().parents[2] / "evaluation/llm/runs",
))
REFERENCE_FIELDS = {
    "gold_observed_condition • examples": "Observed readings",
    "gold_detector or legacy": "Detector context",
    "gold_possible_causes policy": "Possible causes",
    "gold_next_steps • example": "Recommended checks",
    "gold_missing_information • example": "Missing information",
    "gold_critical error to reject": "Critical error to reject",
}


def run_manifest(folder: Path) -> tuple[dict, list[str]]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    case_ids = manifest["case_ids"]
    if not isinstance(case_ids, list) or not all(isinstance(case_id, str) for case_id in case_ids):
        raise ValueError("Invalid benchmark case IDs.")
    return {
        "id": folder.name,
        "started_at": manifest["started_at"],
        "model": manifest["model"],
        "prompt_source": manifest.get("prompt_source", "workbook"),
        "prompt_sha256": manifest.get("system_prompt_sha256"),
        "case_count": len(case_ids),
    }, case_ids


@router.get("")
def benchmark_runs() -> dict:
    """List run manifests without loading any model responses."""
    runs = []
    if RUNS_DIR.is_dir():
        for folder in RUNS_DIR.iterdir():
            if folder.is_symlink() or not folder.is_dir() or not RUN_ID.fullmatch(folder.name):
                continue
            try:
                run, _ = run_manifest(folder)
            except (OSError, KeyError, TypeError, ValueError):
                continue
            runs.append(run)
    return {"runs": sorted(runs, key=lambda run: run["id"], reverse=True)}


def read_attempts(path: Path) -> dict:
    latest = {}
    if path.is_file():
        with path.open(encoding="utf-8") as source:
            for line in source:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    # The runner may be writing the final line while the page is opened.
                    if not line.endswith("\n"):
                        break
                    raise
                latest[record["case_id"]] = record
    return latest


@router.get("/{run_id}")
def benchmark_run(run_id: str) -> dict:
    """Join the latest recorded attempt with the case metadata and reference answers."""
    folder = RUNS_DIR / run_id
    if not RUN_ID.fullmatch(run_id) or folder.is_symlink() or not folder.is_dir():
        raise HTTPException(404, "Benchmark run not found.")
    try:
        run, case_ids = run_manifest(folder)
        attempts = read_attempts(folder / "results.jsonl")
        review_path = folder / "review.csv"
        review = {}
        if review_path.is_file():
            with review_path.open(encoding="utf-8-sig", newline="") as source:
                review = {row["case_id"]: row for row in csv.DictReader(source)}

        cases = []
        for case_id in case_ids:
            attempt = attempts.get(case_id, {})
            row = review.get(case_id, {})
            cases.append({
                "case_id": case_id,
                "focus": row.get("case_focus"),
                "split": attempt.get("split") or row.get("split"),
                "family": attempt.get("family") or row.get("family"),
                "status": attempt.get("status", "not_run"),
                "schema_pass": attempt.get("schema_pass"),
                "attempt": attempt.get("attempt"),
                "latency_ms": attempt.get("latency_ms"),
                "error": attempt.get("error"),
                "parsed": attempt.get("parsed") if attempt.get("schema_pass") else None,
                "raw_output": attempt.get("raw_output"),
                "reference": {label: row[key] for key, label in REFERENCE_FIELDS.items() if row.get(key)},
            })
    except (OSError, TypeError, ValueError, KeyError) as error:
        raise HTTPException(422, "The benchmark run could not be read.") from error
    return {**run, "cases": cases}
