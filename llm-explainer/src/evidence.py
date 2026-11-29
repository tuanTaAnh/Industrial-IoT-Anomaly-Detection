"""Build the evidence supplied to the model for a demo alert."""

def build_evidence(alert: dict) -> dict:
    """Extract the triggering sensor sample and detector details from Kafka."""
    return {
        "alert_event_id": alert["event_id"],
        "machine_id": alert["machine_id"],
        "fault_type": alert.get("fault_type"),
        "simulated_fault_category": alert.get("fault_label", "Unclassified"),
        "detector": "This demo alert was generated randomly. No anomaly score is available.",
        "reading": {
            "evidence_id": "SENSOR",
            "timestamp": alert["sensor_timestamp"],
            "vibration_rms_mm_s": alert["vibration_rms_mm_s"],
            "motor_rpm": alert["motor_rpm"],
            "load_pct": alert["load_pct"],
        },
    }
