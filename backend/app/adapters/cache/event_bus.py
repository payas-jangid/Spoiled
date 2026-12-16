"""In-memory and Redis Pub/Sub EventBus implementations for watch-club rooms."""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator

import redis.asyncio as redis


class InMemoryEventBus:
    """In-process EventBus fallback for single-node dev and fast unit tests."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)

    async def publish(self, channel: str, payload: str) -> None:
        for queue in list(self._subscribers.get(channel, ())):
            await queue.put(payload)

    async def subscribe(self, channel: str) -> AsyncIterator[str]:
        queue: asyncio.Queue[str] = asyncio.Queue()
        self._subscribers[channel].add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self._subscribers[channel].discard(queue)
            if not self._subscribers[channel]:
                self._subscribers.pop(channel, None)


class RedisPubSubEventBus:
    """Horizontally scalable Redis Pub/Sub EventBus for multi-worker WebSockets."""

    def __init__(self, client: redis.Redis) -> None:
        self._client = client

    async def publish(self, channel: str, payload: str) -> None:
        await self._client.publish(channel, payload)

    async def subscribe(self, channel: str) -> AsyncIterator[str]:
        async with self._client.pubsub() as pubsub:
            await pubsub.subscribe(channel)
            try:
                while True:
                    msg = await pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=0.25,
                    )
                    if msg is None:
                        await asyncio.sleep(0.01)
                        continue
                    data = msg.get("data")
                    if isinstance(data, bytes):
                        yield data.decode()
                    elif data is not None:
                        yield str(data)
            finally:
                await pubsub.unsubscribe(channel)
