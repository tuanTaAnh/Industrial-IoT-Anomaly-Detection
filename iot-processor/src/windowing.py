"""Build identical SKAB features in the training notebook and Kafka detector."""

import numpy as np


SENSORS = (
    "accel_1_rms_g", "accel_2_rms_g", "motor_current_a", "outlet_pressure_bar",
    "motor_temp_c", "fluid_temp_c", "motor_voltage_v", "flow_rate_l_min",
)
WINDOW_SECONDS = 30
WARMUP_SECONDS = 90
MIN_SAMPLES = 15
# Engineering floors prevent near-zero reference values from dominating ratios.
SCALE_FLOOR = np.array([.01, .01, .2, .5, 5, 5, 20, 5])


class WindowFeatures:
    """Track one run and emit features when the next time window begins."""

    def __init__(self):
        self.bucket = None
        self.values = []
        self.warmup = []
        self.reference = None

    def add(self, seconds: int, sensors: dict) -> tuple | None:
        """Return the previous completed window, if it has enough readings."""
        bucket = seconds // WINDOW_SECONDS
        window = None
        if self.bucket is not None and bucket < self.bucket:
            return None
        if bucket != self.bucket:
            if self.reference is not None and len(self.values) >= MIN_SAMPLES:
                window = self.summarize(seconds)
            self.values = []
            self.bucket = bucket
        values = [float(sensors[name]) for name in SENSORS]
        if seconds < WARMUP_SECONDS:
            self.warmup.append(values)
        elif self.reference is None and len(self.warmup) >= 2 * MIN_SAMPLES:
            self.reference = np.median(self.warmup, axis=0)
        self.values.append(values)
        return window

    def summarize(self, observed_at: int) -> tuple:
        """Summarize robust location and spread relative to the run baseline."""
        lower, median, upper = np.quantile(self.values, [.25, .5, .75], axis=0)
        scale = np.maximum(np.abs(self.reference), SCALE_FLOOR)
        features = np.concatenate(((median - self.reference) / scale, (upper - lower) / scale))
        end = (self.bucket + 1) * WINDOW_SECONDS
        return end, observed_at, features, median, self.reference


class AlertStreak:
    """Emit one alert per uninterrupted run of high anomaly scores."""

    def __init__(self, threshold: float, consecutive: int):
        self.threshold = threshold
        self.consecutive = consecutive
        self.previous_end = None
        self.count = 0

    def update(self, end: int, score: float) -> bool:
        if self.previous_end is None or end != self.previous_end + WINDOW_SECONDS:
            self.count = 0
        self.previous_end = end
        self.count = self.count + 1 if score > self.threshold else 0
        return self.count == self.consecutive
