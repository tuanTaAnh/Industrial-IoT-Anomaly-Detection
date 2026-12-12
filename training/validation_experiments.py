"""Validation grid search for SKAB forest and confirmation settings."""

from itertools import product

import numpy as np
import pandas as pd

from training.config import ALERT_RULES, MAX_SAMPLES_OPTIONS, N_ESTIMATORS_OPTIONS, THRESHOLD_QUANTILES
from training.mlflow_tools.compare_skab import choose, summarize
from training.train_skab import evaluate, fit_detector, score_runs
from windowing import WINDOW_SECONDS


def run_validation_experiments(normal, validation):
    """Fit the configured forests and score each threshold and alert rule on validation."""
    trials, forests = [], {}
    for n_trees, sample_setting in product(N_ESTIMATORS_OPTIONS, MAX_SAMPLES_OPTIONS):
        forest, training_windows = fit_detector(normal, max_samples=sample_setting, n_estimators=n_trees)
        forests[n_trees, sample_setting] = forest
        scored = score_runs(forest, validation)
        healthy_scores = [
            score for run in scored.values() for end, _, score in run["scores"]
            if not any(start < end and stop > end - WINDOW_SECONDS for start, stop in run["intervals"])
        ]
        for quantile in THRESHOLD_QUANTILES:
            cutoff = float(np.quantile(healthy_scores, quantile))
            outcomes = {name: evaluate(scored, cutoff, streak) for name, streak in ALERT_RULES.items()}
            selected, _ = choose(outcomes)
            for rule, rows in outcomes.items():
                summary = summarize(rows)
                trials.append({
                    "trees": n_trees, "max_samples": sample_setting, "quantile": quantile, "threshold": cutoff,
                    "rule": rule, "finalist": rule == selected, "detected": summary["detected"],
                    "false_alerts": summary["false_alerts"], "duplicates": summary["duplicate_alerts"],
                    "nuisance_alerts": summary["false_alerts"] + summary["duplicate_alerts"],
                    "median_delay_s": summary["median_detection_delay_seconds"],
                })
    return pd.DataFrame(trials), forests, training_windows


def rank_validation_trials(trial_table):
    """Rank rule finalists by coverage, nuisance alerts, and median delay."""
    return trial_table.loc[trial_table.finalist].sort_values(
        ["detected", "nuisance_alerts", "median_delay_s"], ascending=[False, True, True], kind="stable")
