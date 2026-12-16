"""Prometheus /metrics scrape endpoint."""

from fastapi import APIRouter, Response

from app.observability.metrics import get_prometheus_metrics

router = APIRouter(tags=["observability"])


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics() -> Response:
    """Expose Prometheus text exposition metrics."""
    payload, content_type = get_prometheus_metrics().render_latest()
    return Response(content=payload, media_type=content_type)
