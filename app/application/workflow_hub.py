import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any


class WorkflowHub:
    """In-process fan-out for SSE; the database outbox remains authoritative."""
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._lock = asyncio.Lock()

    async def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        async with self._lock:
            self._subscribers.add(queue)
        return queue

    async def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        async with self._lock:
            self._subscribers.discard(queue)

    async def publish(self, message: dict[str, Any]) -> None:
        async with self._lock:
            subscribers = tuple(self._subscribers)
        for queue in subscribers:
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                # A slow browser can reconnect and recover from the outbox.
                pass

    async def stream(self, queue: asyncio.Queue[dict[str, Any]]) -> AsyncIterator[str]:
        while True:
            message = await queue.get()
            yield f"event: workflow\ndata: {json.dumps(message, ensure_ascii=False, default=str)}\n\n"


workflow_hub = WorkflowHub()
