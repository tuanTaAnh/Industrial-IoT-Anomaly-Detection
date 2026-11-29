"""Create a simulated alert linked to its triggering sensor reading."""

from datetime import datetime, timezone
from random import choice
from uuid import uuid4


SIMULATED_FAULTS = (
    ("high_vibration", "High vibration"),
    ("motor_speed_deviation", "Motor speed deviation"),
    ("abnormal_load", "Abnormal load"),
    ("sensor_signal_fault", "Sensor signal fault"),
)


def build_alert(reading: dict) -> dict:
    """Assign a simulated category and keep the triggering readings unchanged."""
    fault_type, fault_label = choice(SIMULATED_FAULTS)
    return {
        "event_id": str(uuid4()),
        "sensor_event_id": reading["event_id"],
        "sensor_timestamp": reading["timestamp"],
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "machine_id": reading["machine_id"],
        "vibration_rms_mm_s": reading["vibration_rms_mm_s"],
        "motor_rpm": reading["motor_rpm"],
        "load_pct": reading["load_pct"],
        "fault_type": fault_type,
        "fault_label": fault_label,
        "simulated": True,
    }
