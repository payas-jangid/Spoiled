"""Unit tests for JSON structured logging, X-Request-ID middleware, and Prometheus /metrics."""

import json
import logging

from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.observability.logging import JsonLogFormatter, request_id_ctx
from app.observability.metrics import PrometheusMetricsRecorder


def test_json_log_formatter_includes_request_id_and_extra_fields() -> None:
    formatter = JsonLogFormatter()
    token = request_id_ctx.set("req-abc-123")
    try:
        record = logging.LogRecord(
            name="spoiled.http",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="http_request",
            args=(),
            exc_info=None,
        )
        record.method = "GET"
        record.path = "/health"
        record.status_code = 200
        record.duration_ms = 1.25

        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "req-abc-123"
        assert parsed["method"] == "GET"
        assert parsed["path"] == "/health"
        assert parsed["status_code"] == 200
        assert parsed["duration_ms"] == 1.25
    finally:
        request_id_ctx.reset(token)


def test_prometheus_metrics_recorder_renders_expected_families() -> None:
    recorder = PrometheusMetricsRecorder()
    recorder.record_retrieval(0.012)
    recorder.record_qa_outcome("cache_hit")
    recorder.record_ttft(0.008)
    recorder.record_llm_error("MockLLM")
    recorder.record_masked_spoiler()

    payload, content_type = recorder.render_latest()
    text = payload.decode()
    assert "text/plain" in content_type
    assert "spoiled_retrieval_duration_seconds_count 1.0" in text
    assert 'spoiled_qa_requests_total{outcome="cache_hit"} 1.0' in text
    assert "spoiled_qa_ttft_seconds_count 1.0" in text
    assert 'spoiled_llm_errors_total{provider="MockLLM"} 1.0' in text
    assert "spoiled_watch_club_masked_spoilers_total 1.0" in text


async def test_metrics_endpoint_and_request_id_middleware() -> None:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        health = await client.get("/health", headers={"X-Request-ID": "trace-42"})
        assert health.status_code == 200
        assert health.headers["X-Request-ID"] == "trace-42"

        metrics = await client.get("/metrics")
        assert metrics.status_code == 200
        assert "spoiled_http_requests_total" in metrics.text
        assert 'path="/health"' in metrics.text
