"""Redis readiness probe adapter."""

import redis.asyncio as redis

from app.domain.ports import ProbeResult


class RedisProbe:
    """Checks Redis connectivity using PING."""

    name = "redis"

    def __init__(self, redis_url: str, timeout_seconds: float = 2.0) -> None:
        self._redis_url = redis_url
        self._timeout_seconds = timeout_seconds

    async def check(self) -> ProbeResult:
        """Ping Redis and return a ProbeResult."""
        client = redis.from_url(
            self._redis_url,
            socket_connect_timeout=self._timeout_seconds,
            socket_timeout=self._timeout_seconds,
        )
        try:
            pong = await client.ping()
            return ProbeResult(
                name=self.name,
                healthy=bool(pong),
                detail="ok" if pong else "unexpected ping response",
            )
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(name=self.name, healthy=False, detail=str(exc))
        finally:
            await client.aclose()
