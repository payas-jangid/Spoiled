"""Prometheus MetricsRecorder adapter tracking HTTP, RAG, TTFT, and spoiler metrics."""

from functools import lru_cache

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)


class PrometheusMetricsRecorder:
    """Prometheus-backed implementation of domain.ports.MetricsRecorder."""

    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()
        self.http_requests_total = Counter(
            "spoiled_http_requests_total",
            "Total HTTP requests handled by Spoiled",
            ["method", "path", "status_code"],
            registry=self.registry,
        )
        self.http_request_duration_seconds = Histogram(
            "spoiled_http_request_duration_seconds",
            "HTTP request latency in seconds",
            ["method", "path"],
            registry=self.registry,
        )
        self.retrieval_duration_seconds = Histogram(
            "spoiled_retrieval_duration_seconds",
            "Hybrid pgvector + tsvector + RRF retrieval latency in seconds",
            registry=self.registry,
        )
        self.qa_requests_total = Counter(
            "spoiled_qa_requests_total",
            "Total Q&A requests partitioned by outcome",
            ["outcome"],
            registry=self.registry,
        )
        self.qa_ttft_seconds = Histogram(
            "spoiled_qa_ttft_seconds",
            "Streaming Q&A time-to-first-token latency in seconds",
            registry=self.registry,
        )
        self.llm_errors_total = Counter(
            "spoiled_llm_errors_total",
            "Total upstream LLM errors by provider adapter",
            ["provider"],
            registry=self.registry,
        )
        self.masked_spoilers_total = Counter(
            "spoiled_watch_club_masked_spoilers_total",
            "Total watch-club messages masked to protect viewer progress",
            registry=self.registry,
        )

    def record_http_request(
        self,
        method: str,
        path: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        self.http_requests_total.labels(
            method=method,
            path=path,
            status_code=str(status_code),
        ).inc()
        self.http_request_duration_seconds.labels(method=method, path=path).observe(
            duration_seconds
        )

    def record_retrieval(self, duration_seconds: float) -> None:
        self.retrieval_duration_seconds.observe(duration_seconds)

    def record_qa_outcome(self, outcome: str) -> None:
        self.qa_requests_total.labels(outcome=outcome).inc()

    def record_ttft(self, duration_seconds: float) -> None:
        self.qa_ttft_seconds.observe(duration_seconds)

    def record_llm_error(self, provider: str) -> None:
        self.llm_errors_total.labels(provider=provider).inc()

    def record_masked_spoiler(self) -> None:
        self.masked_spoilers_total.inc()

    def render_latest(self) -> tuple[bytes, str]:
        return generate_latest(self.registry), CONTENT_TYPE_LATEST


@lru_cache(maxsize=1)
def get_prometheus_metrics() -> PrometheusMetricsRecorder:
    """Return the process-wide PrometheusMetricsRecorder singleton."""
    return PrometheusMetricsRecorder()
