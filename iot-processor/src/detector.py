"""Score independent SKAB replay sessions and publish evidence of an anomaly."""

from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5

from windowing import AlertStreak, SENSORS, WINDOW_SECONDS, WindowFeatures


class Detector:
    """Apply the trained forest and reset state at each recording boundary."""

    def __init__(self, bundle: dict):
        """
        bundle: Trained model, score threshold, and required number of consecutive windows.
        session: Current replay ID.
        window_features: Collects sensor readings and computes features for each window.
        alert_streak: Counts consecutive windows that exceed the score threshold.
        previous_reading: Last sensor reading, saved for the next call to add().
        """
        self.bundle = bundle
        self.session = None
        self.window_features = WindowFeatures()
        self.alert_streak = AlertStreak(bundle["threshold"], bundle["consecutive"])
        self.previous_reading = None

    def add(self, reading: dict) -> dict | None:
        """Return an alert when a new completed window confirms an anomaly."""
        session = reading["replay_id"]
        if session != self.session:
            self.session = session
            self.window_features = WindowFeatures()
            self.alert_streak = AlertStreak(self.bundle["threshold"], self.bundle["consecutive"])
            self.previous_reading = None

        # Add the reading to a 30-second window and extract features when a window is ready.
        window = self.window_features.add(reading["elapsed_seconds"], reading["sensors"])
        last_window_reading, self.previous_reading = self.previous_reading, reading

        if window is None:
            return None

        window_end, observed, feature_vector, median, reference = window

        # Score the window with the model and flip the sign so higher means more anomalous.
        score = float(-self.bundle["model"].score_samples([feature_vector])[0])

        if not self.alert_streak.update(window_end, score):
            return None
        return build_alert(last_window_reading, self.bundle, window_end, observed, score, median, reference)


def build_alert(reading, bundle, end, observed, score, median, reference):
    """Attach the scored window and its last observation to a stable incident event."""
    identifier = uuid5(NAMESPACE_URL, f"skab:{reading['replay_id']}:{end}")
    return {
        "event_id": str(identifier),
        "sensor_event_id": reading["event_id"],
        "sensor_timestamp": reading["timestamp"],
        "source_timestamp": reading["source_timestamp"],
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "machine_id": reading["machine_id"],
        "recording_id": reading["recording_id"],
        "replay_id": reading["replay_id"],
        "sensors": reading["sensors"],
        "fault_type": "anomaly",
        "fault_label": "Anomaly detected",
        "detector": {
            "model": bundle["version"], "score": score, "threshold": bundle["threshold"],
            **({"provenance": bundle["provenance"]} if bundle.get("provenance") else {}),
            "consecutive_windows": bundle["consecutive"],
            "window_start_seconds": end - WINDOW_SECONDS, "window_end_seconds": end,
            "observed_seconds": observed,
            "median": dict(zip(SENSORS, median.tolist(), strict=True)),
            "reference_median": dict(zip(SENSORS, reference.tolist(), strict=True)),
        },
    }
