"""Publish the sample readings to Kafka in a continuous loop."""

import asyncio
import json
import math
import os
from itertools import cycle
from pathlib import Path

from aiokafka import AIOKafkaProducer

from readings import load_readings, stamp_reading


async def main() -> None:
    """Load the sample file once and publish one reading per configured interval."""
    data_path = Path(__file__).resolve().parents[1] / "data" / "sensor_readings.json"
    readings = load_readings(data_path)
    interval = float(os.getenv("SAMPLE_INTERVAL_SECONDS", "1"))
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("SAMPLE_INTERVAL_SECONDS must be a positive finite number.")

    kafka = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    async with AIOKafkaProducer(bootstrap_servers=kafka) as producer:
        print(f"Publishing {len(readings)} sample readings to telemetry every {interval:g}s.")
        for reading in cycle(readings):
            event = stamp_reading(reading)
            await producer.send_and_wait(
                "telemetry",
                value=json.dumps(event).encode(),
                key=event["machine_id"].encode(),
            )
            await asyncio.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main())
