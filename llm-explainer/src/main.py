"""Consume simulated alerts and publish explanation results through Kafka."""

import asyncio
import json
import logging
import os

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from evidence import build_evidence
from ollama_client import explain, model_is_available


logger = logging.getLogger(__name__)


async def wait_for_model(url: str, model: str) -> None:
    """Wait for the local server and model before subscribing to Kafka alerts."""
    logger.info("Waiting for %s at %s", model, url)
    while True:
        try:
            if await asyncio.to_thread(model_is_available, url, model):
                return
        except (OSError, KeyError, TypeError, ValueError):
            pass
        await asyncio.sleep(10)


async def process_alert(message, producer, url: str, model: str, timeout: float) -> None:
    """Publish one ready or failed result carrying the original alert ID."""
    try:
        evidence = build_evidence(json.loads(message.value))
        alert_id = evidence["alert_event_id"]
        if not isinstance(alert_id, str) or not alert_id:
            raise ValueError("Missing alert event ID.")
    except (KeyError, TypeError, ValueError):
        logger.warning("Ignoring malformed alert at Kafka offset %s", message.offset)
        return

    result = {"alert_event_id": alert_id, "model": model, "context_source": "hardcoded_demo"}
    try:
        result["explanation"] = await asyncio.to_thread(explain, url, model, evidence, timeout)
        result["status"] = "ready"
    except (OSError, KeyError, TypeError, ValueError) as error:
        logger.warning("Explanation failed for %s: %s", alert_id, error)
        result["status"] = "failed"
    await producer.send_and_wait(
        f"explanation.{result['status']}", json.dumps(result).encode(), key=alert_id.encode()
    )
    logger.info("Published %s explanation for %s", result["status"], alert_id)


async def main() -> None:
    """Subscribe as a separate consumer group and process alerts sequentially."""
    kafka = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    url = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
    model = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
    timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))
    await wait_for_model(url, model)
    consumer = AIOKafkaConsumer(
        "anomaly.detected", bootstrap_servers=kafka, group_id="llm-explainer",
        auto_offset_reset="latest", enable_auto_commit=False,
    )
    async with AIOKafkaProducer(bootstrap_servers=kafka) as producer, consumer:
        logger.info("Listening for alerts; model=%s, Ollama=%s", model, url)
        async for message in consumer:
            await process_alert(message, producer, url, model, timeout)
            await consumer.commit()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
