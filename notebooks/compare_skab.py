"""Compare two SKAB confirmation rules and publish the validation winner."""

import argparse
import json
import subprocess
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from uuid import uuid4

import joblib
import mlflow
from mlflow import MlflowClient

from skab_registry import BASELINE, MODEL_NAME, ROOT, TRACKING_URI, read_bundle, sha256

from skab_data import REVISION, load_runs
from train_skab import evaluate, score_runs
from windowing import SENSORS, WINDOW_SECONDS, WARMUP_SECONDS

CONFIGURATIONS = {"baseline-3-windows": 3, "candidate-2-windows": 2}
EVALUATION_FILES = (
    "notebooks/compare_skab.py", "notebooks/skab_registry.py", "notebooks/skab_mlflow_model.py",
    "notebooks/skab_data.py", "notebooks/train_skab.py", "iot-processor/src/windowing.py",
)


def summarize(rows):
    totals = {key: sum(row[key] for row in rows) for key in
              ("episodes", "detected", "false_alerts", "duplicate_alerts", "replay_seconds")}
    delays = [delay for row in rows for delay in row["detection_delays_seconds"]]
    return {
        **totals,
        "detection_rate": totals["detected"] / totals["episodes"] if totals["episodes"] else None,
        "false_alerts_per_recorded_hour": totals["false_alerts"] * 3600 / totals["replay_seconds"],
        "median_detection_delay_seconds": median(delays) if delays else None,
    }


def detected_episodes(rows):
    return {(row["experiment"], ep["start_seconds"], ep["end_seconds"]): ep["delay_seconds"]
            for row in rows for ep in row["episode_results"] if ep["delay_seconds"] is not None}


def choose(validation):
    baseline, candidate = CONFIGURATIONS
    rows = [validation[name] for name in (baseline, candidate)]
    left, right = map(summarize, rows)
    if left["detected"] != right["detected"]:
        return (baseline if left["detected"] > right["detected"] else candidate), "More episodes detected."
    left_noise, right_noise = (item["false_alerts"] + item["duplicate_alerts"] for item in (left, right))
    if left_noise != right_noise:
        return (baseline if left_noise < right_noise else candidate), "Fewer false and duplicate alerts combined."
    left_delays, right_delays = map(detected_episodes, rows)
    shared = left_delays.keys() & right_delays.keys()
    if shared:
        before = median(left_delays[key] for key in shared)
        after = median(right_delays[key] for key in shared)
        if before != after:
            return (baseline if before < after else candidate), "Lower median delay on jointly detected episodes."
    return baseline, "Validation tie or no jointly detected episodes for the delay comparison."


def git_state(*args):
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def log_results(split, rows):
    metrics = summarize(rows)
    mlflow.log_metrics({f"{split}_{key}": value for key, value in metrics.items() if value is not None})
    mlflow.log_dict({"summary": metrics, "recordings": [{**row, **summarize([row])} for row in rows]},
                    f"{split}_recordings.json")
    return metrics


def compare(baseline_path=BASELINE, tracking_uri=TRACKING_URI):
    """Freeze the decision in Tracking before scoring any held-out windows."""
    bundle = read_bundle(baseline_path)
    if bundle["consecutive"] != 3 or "provenance" in bundle:
        raise ValueError("Use the original, undeployed three-window baseline bundle.")
    threshold = bundle["threshold"]
    _, validation, test = load_runs(ROOT / "notebooks" / "data" / "skab-source")
    scores = score_runs(bundle["model"], validation)
    results = {name: evaluate(scores, threshold, count) for name, count in CONFIGURATIONS.items()}
    comparison_id = str(uuid4())
    source = {
        "evaluation_git_commit": git_state("rev-parse", "HEAD") or "unknown",
        "evaluation_worktree_dirty": bool(git_state("status", "--porcelain")),
        "training_git_commit": bundle.get("training_git_commit", "unknown"),
        "skab_revision": REVISION,
        "training_files": ["anomaly-free/anomaly-free.csv"],
        "validation_files": list(validation),
        "test_files": list(test),
        "baseline_sha256": sha256(baseline_path),
        "sensors": list(SENSORS),
        "window_seconds": WINDOW_SECONDS,
        "warmup_seconds": WARMUP_SECONDS,
        "evaluation_files_sha256": {name: sha256(ROOT / name) for name in EVALUATION_FILES},
    }
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_registry_uri(tracking_uri)
    mlflow.set_experiment("skab-anomaly-detection")
    client = MlflowClient()
    registered = {}
    for name, count in CONFIGURATIONS.items():
        with mlflow.start_run(run_name=name) as run, TemporaryDirectory() as work:
            mlflow.set_tag("comparison_id", comparison_id)
            mlflow.log_params({
                "configuration": name, "threshold": threshold, "consecutive_windows": count,
                "window_seconds": WINDOW_SECONDS, "warmup_seconds": WARMUP_SECONDS,
                "feature_count": bundle["model"].n_features_in_,
                **{f"forest_{key}": value for key, value in bundle["model"].get_params().items()},
                **{key: source[key] for key in ("evaluation_git_commit", "evaluation_worktree_dirty",
                                                "training_git_commit", "skab_revision", "baseline_sha256")},
            })
            mlflow.log_dict(source, "source.json")
            for file in EVALUATION_FILES:
                mlflow.log_artifact(str(ROOT / file), artifact_path=str(Path("evaluation-code") / Path(file).parent))
            validation_metrics = log_results("val", results[name])
            path = Path(work) / "skab.joblib"
            joblib.dump({**bundle, "consecutive": count, "source": source, "comparison_id": comparison_id},
                        path, compress=3)
            logged = mlflow.pyfunc.log_model(
                name=name, python_model=str(Path(__file__).with_name("skab_mlflow_model.py")),
                artifacts={"bundle": str(path)}, metadata={"comparison_id": comparison_id},
                pip_requirements=["mlflow==3.8.1", "joblib==1.5.2", "numpy==2.3.5",
                                  f"scikit-learn=={bundle['sklearn_version']}"],
            )
            version = mlflow.register_model(logged.model_uri, MODEL_NAME, tags={
                "comparison_id": comparison_id, "configuration": name,
            })
            registered[name] = {"version": str(version.version), "run_id": run.info.run_id,
                                "validation": validation_metrics}

    logged_validation = {
        name: mlflow.artifacts.load_dict(f"runs:/{record['run_id']}/val_recordings.json")["recordings"]
        for name, record in registered.items()
    }
    winner, reason = choose(logged_validation)
    decision = {"comparison_id": comparison_id, "winner": winner, "reason": reason}
    for name, record in registered.items():
        client.set_model_version_tag(MODEL_NAME, record["version"], "selection_reason", reason)
        with mlflow.start_run(run_id=record["run_id"]):
            mlflow.set_tags({"validation_winner": winner, "selection_reason": reason,
                             "validation_selected": name == winner})
            mlflow.log_dict(decision, "validation_decision.json")

    selected = registered[winner]
    client.set_registered_model_alias(MODEL_NAME, "champion", selected["version"])
    with mlflow.start_run(run_id=selected["run_id"]):
        test_scores = score_runs(bundle["model"], test)
        test_metrics = log_results("test", evaluate(test_scores, threshold, CONFIGURATIONS[winner]))
    return {"decision": decision, "source": source, "models": registered, "test": test_metrics}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--tracking-uri", default=TRACKING_URI)
    args = parser.parse_args()
    print(json.dumps(compare(args.baseline, args.tracking_uri), indent=2))
