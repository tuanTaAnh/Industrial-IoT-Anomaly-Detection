"""Settings for SKAB training, MLflow registration, and local deployment."""

import os
from pathlib import Path

# Experiment
FOREST_N_ESTIMATORS = 150
N_ESTIMATORS_OPTIONS = (FOREST_N_ESTIMATORS, 75, 300)
FOREST_RANDOM_STATE = 516
MAX_SAMPLES_OPTIONS = ("auto", 128)
THRESHOLD_QUANTILES = (0.75, 0.85, 0.90, 0.93, 0.95, 0.97, 0.98, 0.99, 1.0)

BASELINE_RULE = "baseline-3-windows"
ALERT_RULES = {BASELINE_RULE: 3, "candidate-2-windows": 2}

# Paths
TRAINING_DIR = Path(__file__).resolve().parent
ROOT = TRAINING_DIR.parent
SKAB_ARCHIVE = TRAINING_DIR / "data" / "skab-source" / "skab.zip"
ARTIFACTS_DIR = TRAINING_DIR / "artifacts"
BASELINE = ARTIFACTS_DIR / "skab_baseline.joblib"
PROCESSOR_SRC = ROOT / "iot-processor" / "src"
ACTIVE = ROOT / "iot-processor" / "model" / "skab.joblib"
REPLAY_FIXTURE = ROOT / "machine-simulator" / "data" / "skab_replay.json"

# MLflow and deployment
TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5050")
EXPERIMENT_NAME = "skab-anomaly-detection"
MODEL_NAME = "skab-isolation-forest"
CHAMPION_ALIAS = "champion"
COMPOSE_FILE = ROOT / "deployment" / "compose.yaml"
SERVICE = "iot-processor"

# Repository-relative paths copied and hashed for each comparison.
PROVENANCE_FILES = (
    "training/__init__.py",
    "training/config.py",
    "training/mlflow_tools/compare_skab.py",
    "training/mlflow_tools/skab_registry.py",
    "training/mlflow_tools/skab_mlflow_model.py",
    "training/skab_data.py",
    "training/train_skab.py",
    "training/validation_experiments.py",
    "iot-processor/src/windowing.py",
)
