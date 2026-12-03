"""Fit, calibrate, evaluate, and export the SKAB replay detector."""

import csv
import json
from shutil import copyfile
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import IsolationForest

from skab_data import REVISION
from windowing import AlertStreak, WINDOW_SECONDS, WARMUP_SECONDS, WindowFeatures


def build_windows(rows):
    """Run the same chronological feature extraction as the streaming detector."""
    features = WindowFeatures()
    for seconds, _, sensors, _, _ in rows:
        window = features.add(seconds, sensors)
        if window is not None:
            end, observed, values, _, _ = window
            yield end, observed, values


def fit_detector(normal):
    """Fit on normal SKAB windows using periodic baseline resets."""
    windows = []
    for start in range(0, normal[-1][0] + 1, 600):
        segment = [(seconds - start, stamp, sensors, anomaly, change)
                   for seconds, stamp, sensors, anomaly, change in normal
                   if start <= seconds < start + 600]
        windows.extend(build_windows(segment))
    model = IsolationForest(n_estimators=150, random_state=516)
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


def calibrate(scored):
    """Select threshold and alert streak using validation experiments alone."""
    normal_scores = [
        score for run in scored.values() for end, _, score in run["scores"]
        if not any(start < end and stop > end - WINDOW_SECONDS for start, stop in run["intervals"])
    ]
    candidates = []
    for threshold in np.quantile(normal_scores, [.75, .85, .9, .93, .95, .97, .98, .99, 1]):
        for consecutive in (1, 2, 3):
            results = evaluate(scored, threshold, consecutive)
            detected = sum(row["detected"] for row in results)
            episodes = sum(row["episodes"] for row in results)
            false = sum(row["false_alerts"] + row["duplicate_alerts"] for row in results)
            delays = [delay for row in results for delay in row["detection_delays_seconds"]]
            rank = (2 * detected / max(episodes + detected + false, 1), -false,
                    -float(np.median(delays)) if delays else -float("inf"))
            candidates.append((rank, float(threshold), consecutive))
    _, threshold, consecutive = max(candidates)
    return threshold, consecutive


def export(root: Path, model, threshold, consecutive, test, results):
    """Export runtime artifacts and store identifying labels outside runtime paths."""
    model_dir = root / "iot-processor" / "model"
    model_dir.mkdir(exist_ok=True)
    bundle = {"model": model, "threshold": threshold, "consecutive": consecutive,
              "version": "skab-iforest-v1", "sklearn_version": sklearn.__version__}
    folder = root / "notebooks" / "artifacts"
    folder.mkdir(exist_ok=True)
    baseline = folder / "skab_baseline.joblib"
    if not baseline.exists():
        with baseline.open("xb") as target:
            joblib.dump(bundle, target, compress=3)
    active = model_dir / "skab.joblib"
    if not active.exists():
        copyfile(baseline, active)
    fixture = root / "machine-simulator" / "data" / "skab_replay.json"
    with fixture.open("w") as replay, (folder / "skab_ground_truth.csv").open("w") as truth:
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
    (folder / "skab_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    return metrics
