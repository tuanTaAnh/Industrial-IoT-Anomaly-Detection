"""Read and timestamp the simulator's sample data."""

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def load_readings(path: Path) -> list[dict]:
    """Read a nonempty JSON array of sensor records from disk."""
    readings = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(readings, list) or not readings:
        raise ValueError("The sensor data file must contain a nonempty JSON array.")
    required = {"machine_id", "vibration_rms_mm_s", "motor_rpm", "load_pct"}
    if any(not isinstance(row, dict) or not required <= row.keys() for row in readings):
        raise ValueError(f"Each sensor record must include {', '.join(sorted(required))}.")
    return readings


def stamp_reading(reading: dict) -> dict:
    """Preserve the original test timestamp and add a fresh live timestamp and ID."""
    return {
        **reading,
        "source_timestamp": reading.get("timestamp"),
        "event_id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
    }
