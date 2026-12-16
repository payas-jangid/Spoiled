"""FastAPI middleware for request ID propagation, JSON logs, and HTTP Prometheus metrics."""

import logging
import time
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.observability.logging import request_id_ctx
from app.observability.metrics import PrometheusMetricsRecorder

logger = logging.getLogger("spoiled.http")


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """Attaches request_id, logs JSON request timings, and records HTTP metrics."""

    def __init__(self, app, metrics: PrometheusMetricsRecorder) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self._metrics = metrics

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        req_id = request.headers.get("x-request-id") or uuid4().hex[:12]
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            duration = time.perf_counter() - start
            route = request.scope.get("route")
            path_template = getattr(route, "path", request.url.path)
            if path_template != "/metrics":
                self._metrics.record_http_request(
                    method=request.method,
                    path=path_template,
                    status_code=status_code,
                    duration_seconds=duration,
                )
            logger.info(
                "http_request",
                extra={
                    "method": request.method,
                    "path": path_template,
                    "status_code": status_code,
                    "duration_ms": round(duration * 1000, 2),
                },
            )
            request_id_ctx.reset(token)
