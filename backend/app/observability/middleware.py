"""Pure ASGI middleware for request_id correlation, JSON logs, and Prometheus HTTP metrics."""

import logging
import time
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.observability.logging import request_id_ctx
from app.observability.metrics import PrometheusMetricsRecorder

logger = logging.getLogger("spoiled.http")


class ObservabilityMiddleware:
    """Lightweight ASGI middleware attaching X-Request-ID and recording HTTP metrics."""

    def __init__(self, app: ASGIApp, metrics: PrometheusMetricsRecorder) -> None:
        self.app = app
        self._metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        req_id = uuid4().hex[:12]
        for raw_key, raw_val in scope.get("headers", ()):
            if raw_key == b"x-request-id":
                req_id = raw_val.decode(errors="ignore") or req_id
                break

        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        status_code = 500
        req_id_bytes = req_id.encode()

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", req_id_bytes))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration = time.perf_counter() - start
            route = scope.get("route")
            path_template = getattr(route, "path", scope.get("path", "/"))
            method = str(scope.get("method", "GET"))
            if path_template != "/metrics":
                self._metrics.record_http_request(
                    method=method,
                    path=path_template,
                    status_code=status_code,
                    duration_seconds=duration,
                )
            logger.debug(
                "http_request",
                extra={
                    "method": method,
                    "path": path_template,
                    "status_code": status_code,
                    "duration_ms": round(duration * 1000, 2),
                },
            )
            request_id_ctx.reset(token)
