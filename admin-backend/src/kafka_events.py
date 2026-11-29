"""Forward Kafka messages to the live WebSocket broadcast."""

import json
import logging

from aiokafka import AIOKafkaConsumer


EVENT_TYPES = {
    "telemetry": "sensor",
    "anomaly.detected": "alert",
    "explanation.ready": "explanation",
    "explanation.failed": "explanation",
}
logger = logging.getLogger("uvicorn.error")


async def forward_events(consumer: AIOKafkaConsumer, publish) -> None:
    """Wrap each Kafka object with its UI event type and send it to subscribers."""
    async for message in consumer:
        try:
            payload = json.loads(message.value)
        except (UnicodeDecodeError, ValueError):
            logger.warning("Skipping invalid JSON on %s at offset %s", message.topic, message.offset)
            continue
        if isinstance(payload, dict):
            publish({"type": EVENT_TYPES[message.topic], "payload": payload})
