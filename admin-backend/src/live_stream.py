"""Keep WebSocket subscribers independent of Kafka consumption speed."""

import asyncio

from fastapi import WebSocket, WebSocketDisconnect


class LiveStream:
    """Broadcast live events with a small, bounded queue for each client."""

    def __init__(self) -> None:
        """Start with no connected clients."""
        self.subscribers: set[asyncio.Queue] = set()

    def publish(self, event: dict) -> None:
        """Queue an event without waiting for slow clients."""
        for queue in self.subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    async def connect(self, socket: WebSocket) -> None:
        """Send queued events until the client or connection closes."""
        await socket.accept()
        queue = asyncio.Queue(maxsize=100)
        self.subscribers.add(queue)
        tasks = [
            asyncio.create_task(self._send(socket, queue)),
            asyncio.create_task(self._wait_for_disconnect(socket)),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except WebSocketDisconnect:
            pass
        finally:
            self.subscribers.discard(queue)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    @staticmethod
    async def _send(socket: WebSocket, queue: asyncio.Queue) -> None:
        """Send outbound events serially over one socket."""
        while True:
            await socket.send_json(await queue.get())

    @staticmethod
    async def _wait_for_disconnect(socket: WebSocket) -> None:
        """Read until the browser disconnects, including when there are no events."""
        async for _ in socket.iter_text():
            pass
