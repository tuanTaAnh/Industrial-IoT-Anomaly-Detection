"""Generate simulated alerts from Kafka telemetry."""

import asyncio
import json
import os
import random

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from alert_rule import build_alert


async def main() -> None:
    """Sample an independent alert decision for each sensor event."""
    probability = float(os.getenv("ANOMALY_PROBABILITY", "0.01"))
    if not 0 <= probability <= 1:
        raise ValueError("ANOMALY_PROBABILITY must be between 0 and 1.")

    kafka = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    consumer = AIOKafkaConsumer(
        "telemetry",
        bootstrap_servers=kafka,
        group_id="iot-processor",
        auto_offset_reset="latest",
    )
    async with AIOKafkaProducer(bootstrap_servers=kafka) as producer, consumer:
        print(f"Listening to telemetry with alert probability {probability:g}.")
        async for message in consumer:
            if random.random() >= probability:
                continue
            alert = build_alert(json.loads(message.value))
            await producer.send_and_wait(
                "anomaly.detected", value=json.dumps(alert).encode(), key=message.key
            )
            print(f"Simulated alert for {alert['machine_id']}: {alert['sensor_event_id']}")


if __name__ == "__main__":
    asyncio.run(main())
