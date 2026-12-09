"""Run the Kafka consumer and expose the live WebSocket endpoint."""

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Literal

from aiokafka import AIOKafkaConsumer
from fastapi import FastAPI, WebSocket

from benchmark_results import router as benchmark_router
from event_statistics import EventStatistics
from incident_evidence import router as incident_evidence_router
from kafka_events import EVENT_TYPES, forward_events
from live_stream import LiveStream
from streaming_control import router as streaming_control_router


stream = LiveStream()
statistics = EventStatistics()


def publish_event(event: dict) -> None:
    """Aggregate the event and forward it to live WebSocket clients."""
    statistics.record(event)
    stream.publish(event)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and stop the backend's Kafka consumer with the API."""
    kafka = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    consumer = AIOKafkaConsumer(
        *EVENT_TYPES,
        bootstrap_servers=kafka,
        group_id="admin-backend",
        auto_offset_reset="latest",
    )
    async with consumer:
        task = asyncio.create_task(forward_events(consumer, publish_event))
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=lifespan)
app.include_router(benchmark_router)
app.include_router(incident_evidence_router)
app.include_router(streaming_control_router)


@app.get("/api/statistics")
async def event_statistics(window: Literal["15m", "24h", "7d"] = "15m") -> dict:
    """Return counts for the selected dashboard period."""
    return statistics.snapshot(window)


@app.websocket("/ws")
async def live_events(socket: WebSocket) -> None:
    """Stream sensor readings and simulated alerts to the Live Monitor."""
    await stream.connect(socket)
