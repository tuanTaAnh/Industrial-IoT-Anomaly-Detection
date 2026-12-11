"""Publish the sample readings to Kafka in a continuous loop."""

import asyncio
import json
import math
import os
from contextlib import asynccontextmanager
from itertools import cycle
from pathlib import Path
from uuid import uuid4

from aiokafka import AIOKafkaProducer
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, StrictBool

from readings import load_readings, stamp_reading


class Replay:
    """Pause the Kafka publisher without losing its position in the file."""

    def __init__(self, *, start_paused: bool) -> None:
        self._running = asyncio.Event()
        if not start_paused:
            self._running.set()
        self._publish_lock = asyncio.Lock()

    @property
    def running(self) -> bool:
        return self._running.is_set()

    async def set_running(self, running: bool) -> None:
        """Wait for an in-flight publish before acknowledging a pause."""
        async with self._publish_lock:
            if running:
                self._running.set()
            else:
                self._running.clear()

    async def publish(self, producer: AIOKafkaProducer, readings: list[dict], interval: float) -> None:
        """Publish the next reading only while the replay is running."""
        sequence = cycle(readings)
        reading = next(sequence)
        replay_id = str(uuid4())
        while True:
            await self._running.wait()
            async with self._publish_lock:
                if not self.running:
                    continue
                event = stamp_reading(reading, replay_id)
                await producer.send_and_wait(
                    "telemetry", value=json.dumps(event).encode(), key=event["machine_id"].encode(),
                )
            following = next(sequence)
            delta = following["elapsed_seconds"] - reading["elapsed_seconds"]
            if following["recording_id"] != reading["recording_id"] or delta <= 0:
                replay_id = str(uuid4())
                delta = 1
            reading = following
            await asyncio.sleep(delta * interval)


class StreamingState(BaseModel):
    running: StrictBool


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load the replay and own the publisher for the lifetime of the control API."""
    data_path = Path(__file__).resolve().parents[1] / "data" / "skab_replay.json"
    readings = load_readings(data_path)
    recording_id = os.getenv("SKAB_RECORDING_ID")
    if recording_id:
        readings = [reading for reading in readings if reading["recording_id"] == recording_id]
        if not readings or readings[0]["elapsed_seconds"] != 0:
            raise ValueError(f"No complete SKAB recording found for {recording_id}.")
    interval = float(os.getenv("SAMPLE_INTERVAL_SECONDS", "1"))
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("SAMPLE_INTERVAL_SECONDS must be a positive finite number.")

    kafka = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    async with AIOKafkaProducer(bootstrap_servers=kafka) as producer:
        print(f"Replaying {len(readings)} SKAB samples at {1 / interval:g}x source speed.", flush=True)
        app.state.replay = Replay(start_paused=os.getenv("STREAMING_START_PAUSED", "false").lower() == "true")
        app.state.publisher = asyncio.create_task(app.state.replay.publish(producer, readings, interval))
        try:
            yield
        finally:
            app.state.publisher.cancel()
            await asyncio.gather(app.state.publisher, return_exceptions=True)


app = FastAPI(lifespan=lifespan)


def active_replay(request: Request) -> Replay:
    """Reject controls if the background publisher has exited."""
    if request.app.state.publisher.done():
        raise HTTPException(503, "The telemetry publisher is unavailable.")
    return request.app.state.replay


@app.get("/streaming")
async def get_streaming(request: Request) -> StreamingState:
    """Return whether the telemetry replay is currently running."""
    return StreamingState(running=active_replay(request).running)


@app.put("/streaming")
async def update_streaming(state: StreamingState, request: Request) -> StreamingState:
    """Pause or resume the telemetry replay at its current position."""
    await active_replay(request).set_running(state.running)
    return state
