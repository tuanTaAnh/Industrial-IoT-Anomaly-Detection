"""Create a simulated alert linked to its triggering sensor reading."""

from datetime import datetime, timezone
from uuid import uuid4


def build_alert(reading: dict) -> dict:
    """Create an alert carrying the sensor event ID and its original readings."""
    return {
        "event_id": str(uuid4()),
        "sensor_event_id": reading["event_id"],
        "sensor_timestamp": reading["timestamp"],
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "machine_id": reading["machine_id"],
        "vibration_rms_mm_s": reading["vibration_rms_mm_s"],
        "motor_rpm": reading["motor_rpm"],
        "load_pct": reading["load_pct"],
        "simulated": True,
    }
