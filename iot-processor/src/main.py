"""Score SKAB telemetry and publish confirmed anomalies to Kafka."""

import asyncio
import json
import os
from pathlib import Path

import joblib
import sklearn
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from detector import Detector


async def main() -> None:
    """Load the fitted notebook artifact and apply it to incoming replay windows."""
    # Load the trained Isolation Forest model and its detector settings.
    bundle = joblib.load(Path(__file__).resolve().parents[1] / "model" / "skab.joblib")
    if bundle["sklearn_version"] != sklearn.__version__:
        raise ValueError("The SKAB artifact requires the scikit-learn version used for training.")
    detector = Detector(bundle)

    kafka = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    consumer = AIOKafkaConsumer(
        "telemetry",
        bootstrap_servers=kafka,
        group_id="iot-processor-skab",
        auto_offset_reset="latest",
    )
    async with AIOKafkaProducer(bootstrap_servers=kafka) as producer, consumer:
        # Wait for Kafka to assign partitions and initialize their offsets.
        while not consumer.assignment():
            await asyncio.sleep(0.1)
        for partition in consumer.assignment():
            await consumer.position(partition)
        print(f"Listening to SKAB telemetry with {bundle['version']}.")
        provenance = bundle.get("provenance")
        if provenance:
            print("SKAB model loaded " + json.dumps(provenance, sort_keys=True))
        # Feed replay readings from telemetry into the detector.
        async for message in consumer:
            reading = json.loads(message.value)
            if "replay_id" not in reading:
                continue
            alert = detector.add(reading)
            if alert is None:
                continue
            # Publish the confirmed anomaly to Kafka.
            await producer.send_and_wait(
                "anomaly.detected", value=json.dumps(alert).encode(), key=message.key
            )
            print(f"Anomaly for {alert['machine_id']}: {alert['event_id']}")


if __name__ == "__main__":
    asyncio.run(main())
