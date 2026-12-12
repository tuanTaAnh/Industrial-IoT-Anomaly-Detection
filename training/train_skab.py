"""Fit, calibrate, evaluate, and export the SKAB replay detector."""

import csv
import json
from pathlib import Path
from shutil import copyfile
from tempfile import mkdtemp

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import IsolationForest

from training.config import (
    ACTIVE, ALERT_RULES, ARTIFACTS_DIR, BASELINE, BASELINE_RULE, FOREST_N_ESTIMATORS,
    FOREST_RANDOM_STATE, MAX_SAMPLES_OPTIONS, REPLAY_FIXTURE,
)
from training.skab_data import REVISION
from windowing import AlertStreak, WINDOW_SECONDS, WARMUP_SECONDS, WindowFeatures


def build_windows(rows):
    """Run the same chronological feature extraction as the streaming detector."""
    features = WindowFeatures()
    for seconds, _, sensors, _, _ in rows:
        window = features.add(seconds, sensors)
        if window is not None:
            end, observed, values, _, _ = window
            yield end, observed, values


def fit_detector(normal, max_samples=MAX_SAMPLES_OPTIONS[0], *, n_estimators=FOREST_N_ESTIMATORS):
    """Fit on normal SKAB windows using periodic baseline resets."""
    windows = []
    for start in range(0, normal[-1][0] + 1, 600):
        segment = [(seconds - start, stamp, sensors, anomaly, change)
                   for seconds, stamp, sensors, anomaly, change in normal
                   if start <= seconds < start + 600]
        windows.extend(build_windows(segment))
    model = IsolationForest(n_estimators=n_estimators, max_samples=max_samples,
                            random_state=FOREST_RANDOM_STATE)
    model.fit(np.stack([values for _, _, values in windows]))
    return model, len(windows)


def score_runs(model, runs):
    """Score each independent recording and derive event intervals from offline labels."""
    scored = {}
    for name, rows in runs.items():
        windows = list(build_windows(rows))
        scores = -model.score_samples(np.stack([values for _, _, values in windows]))
        intervals = []
        for seconds, _, _, anomaly, _ in rows:
            if anomaly and (not intervals or intervals[-1][1] is not None):
                intervals.append([seconds, None])
            elif not anomaly and intervals and intervals[-1][1] is None:
                intervals[-1][1] = seconds
        if intervals and intervals[-1][1] is None:
            intervals[-1][1] = rows[-1][0] + 1
        scored[name] = {
            "scores": [(end, observed, float(score)) for (end, observed, _), score in zip(windows, scores)],
            "intervals": intervals, "duration": rows[-1][0] + 1,
        }
    return scored


def evaluate(scored, threshold, consecutive):
    """Match alerts to labeled episodes and count false and repeated alerts."""
    results = []
    for name, run in scored.items():
        streak = AlertStreak(threshold, consecutive)
        alerts = [observed for end, observed, score in run["scores"] if streak.update(end, score)]
        episode_results = []
        for start, end in run["intervals"]:
            matching = [alert for alert in alerts if start <= alert < end]
            episode_results.append({
                "start_seconds": start, "end_seconds": end,
                "delay_seconds": matching[0] - start if matching else None,
            })
        delays = [episode["delay_seconds"] for episode in episode_results
                  if episode["delay_seconds"] is not None]
        matched_count = sum(any(start <= alert < end for start, end in run["intervals"]) for alert in alerts)
        results.append({
            "experiment": name, "episodes": len(run["intervals"]), "detected": len(delays),
            "false_alerts": len(alerts) - matched_count, "duplicate_alerts": matched_count - len(delays),
            "detection_delays_seconds": delays, "replay_seconds": run["duration"],
            "episode_results": episode_results, "alert_times_seconds": alerts,
        })
    return results


def save_baseline(model, threshold):
    """Save this run's forest and initialize the demo's original bundles once."""
    bundle = {"model": model, "threshold": threshold, "consecutive": ALERT_RULES[BASELINE_RULE],
              "version": "skab-iforest-v1", "sklearn_version": sklearn.__version__}
    runs = ARTIFACTS_DIR / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    run_baseline = Path(mkdtemp(prefix="skab-", dir=runs)) / BASELINE.name
    joblib.dump(bundle, run_baseline, compress=3)

    BASELINE.parent.mkdir(parents=True, exist_ok=True)
    try:
        BASELINE.hardlink_to(run_baseline)
    except FileExistsError:
        pass
    ACTIVE.parent.mkdir(parents=True, exist_ok=True)
    if not ACTIVE.exists():
        copyfile(BASELINE, ACTIVE)
    return run_baseline


def export(threshold, consecutive, test, results):
    """Export the replay fixture and the selected detector's held-out results."""
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    REPLAY_FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    with REPLAY_FIXTURE.open("w") as replay, (ARTIFACTS_DIR / "skab_ground_truth.csv").open("w") as truth:
        writer = csv.writer(truth)
        writer.writerow(["recording_id", "experiment", "elapsed_seconds", "source_timestamp",
                         "anomaly", "changepoint"])
        replay.write("[\n")
        separator = ""
        for index, (name, rows) in enumerate(test.items(), 1):
            recording_id = f"SKAB-R{index:02}"
            for seconds, timestamp, sensors, anomaly, change in rows:
                writer.writerow([recording_id, name, seconds, timestamp, anomaly, change])
                event = {"machine_id": "PUMP-01", "recording_id": recording_id, "elapsed_seconds": seconds,
                         "timestamp": timestamp, "sensors": sensors}
                replay.write(separator + json.dumps(event, separators=(",", ":"), allow_nan=False))
                separator = ",\n"
        replay.write("\n]\n")
    metrics = {"source_revision": REVISION, "threshold": threshold, "consecutive_windows": consecutive,
               "window_seconds": WINDOW_SECONDS, "warmup_seconds": WARMUP_SECONDS,
               "test_recordings": len(test), "replay_rows": sum(map(len, test.values())),
               "episodes": sum(row["episodes"] for row in results),
               "detected": sum(row["detected"] for row in results),
               "false_alerts": sum(row["false_alerts"] for row in results),
               "duplicate_alerts": sum(row["duplicate_alerts"] for row in results)}
    duration = sum(row["replay_seconds"] for row in results)
    delays = [delay for row in results for delay in row["detection_delays_seconds"]]
    metrics["false_alerts_per_recorded_hour"] = metrics["false_alerts"] * 3600 / duration
    metrics["median_detection_delay_seconds"] = float(np.median(delays)) if delays else None
    metrics["per_recording"] = results
    (ARTIFACTS_DIR / "skab_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    return metrics
