"""Unit tests for liveness and readiness endpoints."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.container import get_readiness_service
from app.domain.ports import ProbeResult
from app.main import create_app
from app.services.health import ReadinessService


class FakeProbe:
    """Deterministic test double implementing DependencyProbe."""

    def __init__(self, name: str, healthy: bool, detail: str | None = None) -> None:
        self.name = name
        self._healthy = healthy
        self._detail = detail

    async def check(self) -> ProbeResult:
        return ProbeResult(name=self.name, healthy=self._healthy, detail=self._detail)


@pytest.fixture
def test_app() -> Iterator[FastAPI]:
    app = create_app()
    yield app
    app.dependency_overrides.clear()


async def test_liveness_returns_ok(test_app: FastAPI) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "Spoiled"


async def test_readiness_returns_200_when_all_probes_pass(test_app: FastAPI) -> None:
    test_app.dependency_overrides[get_readiness_service] = lambda: ReadinessService(
        probes=[
            FakeProbe("postgres", healthy=True, detail="ok"),
            FakeProbe("redis", healthy=True, detail="ok"),
        ]
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert len(body["checks"]) == 2
    assert all(item["healthy"] for item in body["checks"])


async def test_readiness_returns_503_when_dependency_unhealthy(test_app: FastAPI) -> None:
    test_app.dependency_overrides[get_readiness_service] = lambda: ReadinessService(
        probes=[
            FakeProbe("postgres", healthy=True, detail="ok"),
            FakeProbe("redis", healthy=False, detail="connection refused"),
        ]
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    checks_by_name = {item["name"]: item for item in body["checks"]}
    assert checks_by_name["postgres"]["healthy"] is True
    assert checks_by_name["redis"]["healthy"] is False
    assert checks_by_name["redis"]["detail"] == "connection refused"


async def test_readiness_service_with_no_probes() -> None:
    service = ReadinessService(probes=[])
    report = await service.evaluate()
    assert report.ready is True
    assert report.checks == []


async def test_cors_preflight_allows_configured_frontend_origin(test_app: FastAPI) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.options(
            "/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
