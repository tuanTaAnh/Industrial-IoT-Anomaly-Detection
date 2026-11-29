"""Build the evidence supplied to the model for a demo alert."""

# TODO(DB/RAG): Replace this fixture with machine records and retrieved documents.
DEMO_CONTEXT = {
    "evidence_id": "DEMO-OPS",
    "source": "hardcoded_demo",
    "content": (
        "Simulated guidance: a single vibration reading is insufficient to confirm a fault. "
        "Review readings from the same load conditions and verify sensor data quality."
    ),
}


def build_evidence(alert: dict) -> dict:
    """Combine the triggering sensor sample with explicitly synthetic context."""
    return {
        "alert_event_id": alert["event_id"],
        "machine_id": alert["machine_id"],
        "simulated_fault_category": alert.get("fault_label", "Unclassified"),
        "detector": "This demo alert was generated randomly. No anomaly score is available.",
        "reading": {
            "evidence_id": "SENSOR",
            "timestamp": alert["sensor_timestamp"],
            "vibration_rms_mm_s": alert["vibration_rms_mm_s"],
            "motor_rpm": alert["motor_rpm"],
            "load_pct": alert["load_pct"],
        },
        "context": DEMO_CONTEXT,
    }
