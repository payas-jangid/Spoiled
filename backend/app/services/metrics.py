"""Default no-op MetricsRecorder implementation for pure unit testing."""


class NoOpMetricsRecorder:
    """No-op implementation of domain.ports.MetricsRecorder."""

    def record_retrieval(self, duration_seconds: float) -> None:
        return None

    def record_qa_outcome(self, outcome: str) -> None:
        return None

    def record_ttft(self, duration_seconds: float) -> None:
        return None

    def record_llm_error(self, provider: str) -> None:
        return None

    def record_masked_spoiler(self) -> None:
        return None
